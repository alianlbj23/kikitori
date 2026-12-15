"""`kikitori.remote.sockets`：同一條 TLS 連線的 OpenSSL 物件一次只給一條執行緒用。

websockets 的同步 API 在背景執行緒讀、在呼叫端執行緒寫；CPython 與 OpenSSL 都不保證同一個
SSLSocket 能被兩條執行緒同時使用（Windows CI 上配對測試因此 access violation）。
"""

import socket
import ssl
import tempfile
import threading
import time
import unittest
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any
from unittest import mock

from websockets.sync.client import connect
from websockets.sync.server import ServerConnection, serve

from kikitori.remote.identity import load_or_create_identity
from kikitori.remote.sockets import (
    SafeClientConnection,
    SafeServerConnection,
    SerializedTLSSocket,
    peer_certificate,
    shutdown_socket,
)

WAIT = 10.0


def tls_contexts() -> tuple[
    ssl.SSLContext, ssl.SSLContext, tempfile.TemporaryDirectory[str]
]:
    """配對埠同樣的設定：TLS 1.3、不發 session ticket、用戶端不驗證伺服器憑證。"""
    tmp = tempfile.TemporaryDirectory()
    identity = load_or_create_identity(Path(tmp.name))
    server = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server.minimum_version = ssl.TLSVersion.TLSv1_3
    server.num_tickets = 0
    server.load_cert_chain(identity.cert_path, identity.key_path)
    client = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    client.minimum_version = ssl.TLSVersion.TLSv1_3
    client.check_hostname = False
    client.verify_mode = ssl.CERT_NONE
    return server, client, tmp


class OverlapProbe:
    """記錄同一個 SSLSocket 的 read（`recv` 經過它）與 send 是否被兩條執行緒同時進入。"""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._active: dict[int, set[int]] = {}
        self.overlaps: list[str] = []

    def wrap(self, name: str, real: Callable[..., Any]) -> Callable[..., Any]:
        def probe(sock: ssl.SSLSocket, *args: Any, **kwargs: Any) -> Any:
            me = threading.get_ident()
            with self._lock:
                inside = self._active.setdefault(id(sock), set())
                if inside - {me}:
                    self.overlaps.append(name)
                inside.add(me)
            try:
                time.sleep(
                    0.001
                )  # 撐開時間窗：websockets 先 select 才 recv，重疊本來只在一瞬間
                return real(sock, *args, **kwargs)
            finally:
                with self._lock:
                    self._active[id(sock)].discard(me)

        return probe

    @contextmanager
    def installed(self) -> Iterator["OverlapProbe"]:
        with (
            mock.patch.object(
                ssl.SSLSocket, "read", self.wrap("read", ssl.SSLSocket.read)
            ),
            # `send` 直接呼叫 `_sslobj.write`（不經過 `SSLSocket.write`）
            mock.patch.object(
                ssl.SSLSocket, "send", self.wrap("send", ssl.SSLSocket.send)
            ),
        ):
            yield self


class WebSocketOverTlsTest(unittest.TestCase):
    """真正的 websockets 伺服器與用戶端（kikitori 用的連線類別）走 TLS 來回傳訊息再關閉。"""

    def setUp(self) -> None:
        self.server_ctx, self.client_ctx, tmp = tls_contexts()
        self.addCleanup(tmp.cleanup)

    def exchange(self, messages: int) -> tuple[list[str], list[str]]:
        """兩邊同時各送 `messages` 則（讀與寫在同一條連線上同時發生），再關閉。

        回傳 (用戶端收到的, 伺服器收到的)。
        """
        server_got: list[str] = []

        def handler(ws: ServerConnection) -> None:
            for i in range(messages):
                ws.send(f"server {i}")
            for _ in range(messages):
                server_got.append(str(ws.recv(WAIT)))

        server = serve(
            handler,
            "127.0.0.1",
            0,
            ssl=self.server_ctx,
            create_connection=SafeServerConnection,
        )
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            port = server.socket.getsockname()[1]
            client_got: list[str] = []
            with connect(
                f"wss://127.0.0.1:{port}",
                ssl=self.client_ctx,
                server_hostname="kikitori",
                create_connection=SafeClientConnection,
                open_timeout=WAIT,
            ) as ws:
                sender = threading.Thread(
                    target=lambda: [ws.send(f"client {i}") for i in range(messages)]
                )
                sender.start()
                for _ in range(messages):
                    client_got.append(str(ws.recv(WAIT)))
                sender.join(WAIT)
                deadline = time.monotonic() + WAIT
                while len(server_got) < messages and time.monotonic() < deadline:
                    time.sleep(0.01)
            return client_got, server_got
        finally:
            server.shutdown()
            thread.join(WAIT)

    def test_no_two_threads_use_one_tls_connection_at_once(self) -> None:
        with OverlapProbe().installed() as probe:
            client_got, server_got = self.exchange(50)
        self.assertEqual((len(client_got), len(server_got)), (50, 50))
        self.assertEqual(probe.overlaps, [])

    def test_messages_arrive_whole_and_in_order(self) -> None:
        client_got, server_got = self.exchange(200)
        self.assertEqual(client_got, [f"server {i}" for i in range(200)])
        self.assertEqual(server_got, [f"client {i}" for i in range(200)])


class SerializedTLSSocketTest(unittest.TestCase):
    """包裝本身：逾時、EOF、大量寫入、從別條執行緒 shutdown、讀憑證。"""

    def setUp(self) -> None:
        server_ctx, client_ctx, tmp = tls_contexts()
        self.addCleanup(tmp.cleanup)
        listener = socket.socket()
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        self.addCleanup(listener.close)
        accepted: list[ssl.SSLSocket] = []

        def accept() -> None:
            raw, _ = listener.accept()
            accepted.append(server_ctx.wrap_socket(raw, server_side=True))

        thread = threading.Thread(target=accept)
        thread.start()
        raw = socket.create_connection(listener.getsockname(), timeout=WAIT)
        client = client_ctx.wrap_socket(raw, server_hostname=None)
        client.settimeout(None)
        thread.join(WAIT)
        self.client = SerializedTLSSocket(client)
        self.server = SerializedTLSSocket(accepted[0])
        self.addCleanup(self.client.close)
        self.addCleanup(self.server.close)

    def test_recv_gets_what_the_peer_sent(self) -> None:
        self.server.sendall(b"hello")
        self.assertEqual(self.client.recv(100), b"hello")

    def test_a_large_write_arrives_whole_while_the_peer_reads(self) -> None:
        payload = (
            bytes(range(256)) * 40_000
        )  # 10 MB：一定會遇到送出緩衝區滿（WantWrite）
        got = bytearray()

        def read_all() -> None:
            while len(got) < len(payload):
                chunk = self.client.recv(65536)
                if not chunk:
                    return
                got.extend(chunk)

        reader = threading.Thread(target=read_all)
        reader.start()
        self.server.sendall(payload)
        reader.join(WAIT)
        self.assertEqual(bytes(got), payload)

    def test_reading_and_writing_at_once_in_both_directions(self) -> None:
        payload = b"y" * 2_000_000
        results: dict[str, int] = {}

        def pump(name: str, sock: SerializedTLSSocket) -> None:
            writer = threading.Thread(target=sock.sendall, args=(payload,))
            writer.start()
            total = 0
            while total < len(payload):
                chunk = sock.recv(65536)
                if not chunk:
                    break
                total += len(chunk)
            writer.join(WAIT)
            results[name] = total

        threads = [
            threading.Thread(target=pump, args=("client", self.client)),
            threading.Thread(target=pump, args=("server", self.server)),
        ]
        for t in threads:
            t.start()
        for t in threads:
            t.join(WAIT)
        self.assertEqual(results, {"client": len(payload), "server": len(payload)})

    def test_recv_times_out_like_a_socket(self) -> None:
        self.client.settimeout(0.05)
        self.assertEqual(self.client.gettimeout(), 0.05)
        started = time.monotonic()
        with self.assertRaises(TimeoutError):
            self.client.recv(100)
        self.assertLess(time.monotonic() - started, 2.0)

    def test_recv_returns_empty_when_the_peer_closes(self) -> None:
        self.server.close()
        self.assertEqual(self.client.recv(100), b"")

    def test_shutdown_from_another_thread_wakes_a_blocked_recv(self) -> None:
        result: list[bytes | BaseException] = []

        def read() -> None:
            try:
                result.append(self.client.recv(100))
            except OSError as exc:
                result.append(exc)

        reader = threading.Thread(target=read)
        reader.start()
        time.sleep(0.1)
        shutdown_socket(self.client)
        reader.join(WAIT)
        self.assertFalse(reader.is_alive())
        self.assertEqual(len(result), 1)

    def test_shutdown_for_writing_lets_the_peer_see_the_end(self) -> None:
        self.client.shutdown(socket.SHUT_WR)
        self.assertEqual(self.server.recv(100), b"")

    def test_the_peer_certificate_is_readable(self) -> None:
        der = peer_certificate(self.client)
        self.assertTrue(der)
        self.assertIsNone(peer_certificate(self.server))  # 用戶端沒有出示憑證
        self.assertEqual(self.client.getsockname(), self.server.getpeername())

    def test_a_plain_socket_has_no_certificate(self) -> None:
        with socket.socket() as plain:
            self.assertIsNone(peer_certificate(plain))


if __name__ == "__main__":
    unittest.main()
