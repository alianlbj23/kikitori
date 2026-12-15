"""遠端運算的 socket 層：TLS 一次只給一條執行緒用、中斷連線、「先等讀取執行緒結束才關閉」的 websockets 連線類別。

位於 remote 模組的最底層（不依賴 engine），主埠（`remote.server`／`remote.client`）與配對埠
（`remote.pair_net`）共用。

為什麼要等讀取執行緒：websockets 的 `close_socket()` 會在它的讀取執行緒還活著時直接關閉
socket（逾時、送出失敗、握手被拒）。那條執行緒可能正要進入阻塞的 `SSL_read`，而 OpenSSL 用的
是建立時記下的 handle；Windows 會立刻把同一個 handle 值配給下一個新 socket，那條執行緒就悄悄
讀走別條連線的資料（2026-11-20 實測：下一條連線的 HTTP 升級請求憑空消失、5 秒後握手逾時）。
先 shutdown，讀取執行緒幾毫秒內就讀到 EOF 結束，之後才真的關閉。

為什麼要 `SerializedTLSSocket`：websockets 的同步 API 在背景執行緒讀、在呼叫端執行緒寫，同一個
OpenSSL SSL 物件會被兩條執行緒同時使用；CPython 與 OpenSSL 都不保證這樣安全（CPython
bpo-32533、gh-151508）。Windows CI 上配對埠關閉時，讀取執行緒在 `SSL_read`、連線執行緒在
`SSL_write` 送關閉訊框，整個程序 access violation（2026-12-15）。先前關掉 TLS session
ticket 只避開了其中一種情形。
"""

import errno
import logging
import select
import socket
import ssl
import threading
import time
from collections.abc import Callable
from typing import Any, TypeVar, cast

from websockets.sync.client import ClientConnection
from websockets.sync.connection import Connection
from websockets.sync.server import ServerConnection

logger = logging.getLogger(__name__)

READER_JOIN_SECS = 5.0
"""關閉前等讀取執行緒結束的上限（shutdown 後通常幾毫秒內就結束）。"""

WAIT_SLICE_SECS = 1.0
"""等 socket 可讀／可寫時每次 select 的上限：handle 在等待中被關掉時也能在這之內發現。"""

_T = TypeVar("_T")


class SerializedTLSSocket:
    """同一時間只讓一條執行緒進入 OpenSSL 的 SSLSocket（websockets 連線用）。

    底層 socket 改成非阻塞：每次 `SSL_read`／`SSL_write` 都在鎖內、而且立刻返回；要等資料或
    送出緩衝區時在鎖外 `select`，所以讀與寫仍可同時進行，只是不會同時碰到 SSL 物件。
    逾時語意與 socket 相同（`settimeout(None)` 一直等、逾時丟 `TimeoutError`）。
    """

    def __init__(self, tls: ssl.SSLSocket) -> None:
        """
        Args:
            tls: 已完成 TLS 握手的 SSLSocket；之後只能透過這個物件使用它。
        """
        self.tls = tls
        self._lock = threading.Lock()
        self._timeout: float | None = tls.gettimeout()
        tls.setblocking(False)

    def recv(self, bufsize: int) -> bytes:
        """讀最多 `bufsize` 位元組；對方關閉時回傳 b""。"""
        return self._io(lambda: self.tls.recv(bufsize))

    def sendall(self, data: bytes | bytearray | memoryview) -> None:
        """全部送出（送出緩衝區滿時在鎖外等）。"""
        view = memoryview(data).cast("B")
        while view:
            # 沒送出時 OpenSSL 要求用同樣的內容重試：只有成功送出才往後移
            sent = self._io(lambda chunk=view: self.tls.send(chunk))
            view = view[sent:]

    def shutdown(self, how: int) -> None:
        """關掉底層連線的讀或寫（`SSLSocket.shutdown` 會清掉別條執行緒正在用的 `_sslobj`）。"""
        socket.socket.shutdown(self.tls, how)

    def close(self) -> None:
        """關閉連線（等進行中的 OpenSSL 呼叫結束；那些呼叫都不阻塞）。"""
        with self._lock:
            self.tls.close()

    def settimeout(self, timeout: float | None) -> None:
        """之後的 `recv`／`sendall` 最多等這麼久；None 一直等。"""
        self._timeout = timeout

    def gettimeout(self) -> float | None:
        """目前的逾時秒數；None 表示一直等。"""
        return self._timeout

    def fileno(self) -> int:
        """底層 handle（websockets 用它 select）；關閉後為 -1。"""
        return self.tls.fileno()

    def getsockname(self) -> Any:
        """本機位址。"""
        return self.tls.getsockname()

    def getpeername(self) -> Any:
        """對方位址。"""
        return self.tls.getpeername()

    def getpeercert(self, binary_form: bool = False) -> Any:
        """對方的憑證（與 `SSLSocket.getpeercert` 相同）。"""
        with self._lock:
            return self.tls.getpeercert(binary_form)

    def _io(self, call: Callable[[], _T]) -> _T:
        deadline = None if self._timeout is None else time.monotonic() + self._timeout
        while True:
            with self._lock:
                try:
                    return call()
                except ssl.SSLWantReadError:
                    want_write = False
                except ssl.SSLWantWriteError:
                    want_write = True
            self._wait(want_write, deadline)

    def _wait(self, want_write: bool, deadline: float | None) -> None:
        wait = WAIT_SLICE_SECS
        if deadline is not None:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("timed out")
            wait = min(wait, remaining)
        fd = self.tls.fileno()
        if fd < 0:
            raise OSError(errno.EBADF, "socket is closed")
        if want_write:
            select.select([], [fd], [], wait)
        else:
            select.select([fd], [], [], wait)


def _serialized(sock: socket.socket) -> socket.socket:
    """TLS 連線換成 `SerializedTLSSocket`（websockets 只用到 socket 的一小部分介面）。"""
    if isinstance(sock, ssl.SSLSocket):
        return cast(socket.socket, SerializedTLSSocket(sock))
    return sock


def peer_certificate(sock: object) -> bytes | None:
    """對方憑證的 DER；不是 TLS 連線或對方沒出示憑證時為 None。

    Raises:
        AttributeError, OSError, ValueError: 連線已被關閉（CPython 的 SSLSocket 這時讀不到憑證）。
    """
    if isinstance(sock, (SerializedTLSSocket, ssl.SSLSocket)):
        der = sock.getpeercert(binary_form=True)
        return der or None
    return None


def shutdown_socket(sock: socket.socket | SerializedTLSSocket) -> None:
    """關掉底層連線的讀寫（不釋放 handle）：卡在 `sendall`／`recv` 的執行緒會立刻收到錯誤。

    用 `socket.socket.shutdown`（基底類別）而不是 `SSLSocket.shutdown`：後者會清掉
    `_sslobj`，另一條執行緒正在用它時會出現難以預料的錯誤。
    """
    raw = sock.tls if isinstance(sock, SerializedTLSSocket) else sock
    try:
        socket.socket.shutdown(raw, socket.SHUT_RDWR)
    except OSError:
        pass  # 還沒連上或已經關閉：目的（不能再讀寫）已達成


def join_reader_before_close(connection: Connection) -> None:
    """別的執行緒要關閉 socket 前，先 shutdown 並等 websockets 的讀取執行緒結束。"""
    reader = connection.recv_events_thread
    if reader is threading.current_thread() or not reader.is_alive():
        return
    shutdown_socket(connection.socket)
    reader.join(READER_JOIN_SECS)
    if reader.is_alive():
        logger.warning("a connection reader did not stop before closing")


class SafeServerConnection(ServerConnection):
    """TLS 一次只給一條執行緒用、關閉 socket 前先等讀取執行緒結束（`serve(create_connection=...)`）。"""

    def __init__(self, sock: socket.socket, *args: Any, **kwargs: Any) -> None:
        # 讀取執行緒在 Connection.__init__ 裡就啟動：必須在那之前換掉 socket
        super().__init__(_serialized(sock), *args, **kwargs)

    def close_socket(self) -> None:
        join_reader_before_close(self)
        super().close_socket()


class SafeClientConnection(ClientConnection):
    """TLS 一次只給一條執行緒用、關閉 socket 前先等讀取執行緒結束（`connect(create_connection=...)`）。"""

    def __init__(self, sock: socket.socket, *args: Any, **kwargs: Any) -> None:
        super().__init__(_serialized(sock), *args, **kwargs)

    def close_socket(self) -> None:
        join_reader_before_close(self)
        super().close_socket()
