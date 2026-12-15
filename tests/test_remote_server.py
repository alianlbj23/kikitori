"""遠端運算的運算主機：真的 TLS 連線（127.0.0.1）＋假的 pipeline 元件（docs/specs/remote-compute.md）。

涵蓋威脅模型筆記的安全測試：未配對的電腦在握手時被拒、移除配對後舊憑證失效、帶 Origin 的
（瀏覽器）連線被拒、錯誤路徑、壞 JSON、亂序音訊、超過上限的電腦 busy，以及正常的一場字幕；
一對多（ADR 0008）：多台同時跑、共用一組模型、上限、彙總負荷、別台在用時不能換模型。
"""

import json
import os
import ssl
import tempfile
import threading
import unittest
from collections.abc import Mapping
from pathlib import Path
from typing import Any
from unittest import mock

import numpy as np
from websockets.exceptions import ConnectionClosed, InvalidHandshake, InvalidStatus
from websockets.sync.client import ClientConnection, connect

from kikitori.config import Settings
from kikitori.engine import events
from kikitori.engine.testing import _speech_track, fake_services
from kikitori.hardware.nvidia import GpuUsage
from kikitori.hardware.speed import SpeedStore
from kikitori.pipeline import Pipeline
from kikitori.pipeline.metrics import PipelineMetrics
from kikitori.remote import protocol as rp
from kikitori.remote import server as server_module
from kikitori.remote.identity import Identity, load_or_create_identity
from kikitori.remote.manage import HostManageError, ProgressFn
from kikitori.remote.pairing import TrustStore
from kikitori.remote.server import PATH, RemoteServer, is_allowed_source
from kikitori.remote.sockets import SafeClientConnection, SerializedTLSSocket

WAIT = 20.0


def client_context(client: Identity, server: Identity) -> ssl.SSLContext:
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.minimum_version = ssl.TLSVersion.TLSv1_3
    context.check_hostname = False  # 身分靠 pin 的憑證，不靠主機名稱
    context.load_cert_chain(client.cert_path, client.key_path)
    context.load_verify_locations(cadata=server.cert_path.read_text(encoding="ascii"))
    return context


class Gate:
    """GPU 使用權：一次一個。"""

    def __init__(self) -> None:
        self.held = False
        self.lock = threading.Lock()

    def acquire(self) -> bool:
        with self.lock:
            if self.held:
                return False
            self.held = True
            return True

    def release(self) -> None:
        with self.lock:
            self.held = False


HOST_INFO: dict[str, Any] = {
    "gpu": {"name": "NVIDIA GeForce GTX 1080 Ti", "vram_total_mb": 11264},
    "device": "cuda",
    "compute_type": "int8_float16",
    "current": {
        "fast": "base",
        "final": "small",
        "translation": {"fast": "qwen3.5:4b", "final": "qwen3.5:4b"},
    },
    "recommended": {"fast": "large-v3-turbo", "final": "large-v3"},
    "models": [
        {
            "id": "base",
            "downloaded": True,
            "need_mb": 450,
            "fit": "ok",
            "fit_as_fast": "ok",
            "speed": None,
        },
        {
            "id": "small",
            "downloaded": True,
            "need_mb": 650,
            "fit": "over",
            "fit_as_fast": "tight",
            "speed": None,
        },
        {
            "id": "large-v3",
            "downloaded": False,
            "need_mb": 2140,
            "fit": "ok",
            "fit_as_fast": "over",
            "speed": None,
        },
    ],
    "translation_model": "qwen3.5:4b",
    "translation_models": ["qwen3.5:4b", "qwen3.5:9b"],
    "translation_catalog": None,
}


class FakeCapacity:
    """B 的能力（`remote.capacity.HostCapacity` 的介面）：固定的 HostInfo 與已下載的模型。"""

    def __init__(self, downloaded: set[str]) -> None:
        self.downloaded = downloaded
        self.calls = 0
        self.info: dict[str, Any] = HOST_INFO
        self.after_invalidate: dict[str, Any] | None = None
        self.invalidated = 0
        self.detects: list[bool] = []
        """每次 `host_info` 的 `detect`（True＝快取過期時會重新偵測）。"""
        self.list_error: Exception | None = None

    def host_info(self, *, detect: bool = True) -> dict[str, Any]:
        self.calls += 1
        self.detects.append(detect)
        return self.info

    def downloaded_models(self) -> frozenset[str]:
        if self.list_error is not None:
            raise self.list_error
        return frozenset(self.downloaded)

    def invalidate(self) -> None:
        self.invalidated += 1
        if self.after_invalidate is not None:
            self.info = self.after_invalidate


class FakeManager:
    """B 的宿主（`remote.manage.HostManager`）：記下要求；下載的進度由測試自己回報。"""

    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, str], dict[str, str]]] = []
        self.downloads: list[tuple[str, str]] = []
        self.pulls: list[tuple[str, str]] = []
        self.progress: dict[str, ProgressFn] = {}
        self.fail: Exception | None = None

    def set_models(
        self, by: str, asr: Mapping[str, str], translation: Mapping[str, str]
    ) -> None:
        if self.fail is not None:
            raise self.fail
        self.calls.append((by, dict(asr), dict(translation)))

    def start_download(self, by: str, model: str, progress: ProgressFn) -> None:
        if self.fail is not None:
            raise self.fail
        self.downloads.append((by, model))
        self.progress[model] = progress

    def start_translation_pull(self, by: str, model: str, progress: ProgressFn) -> None:
        if self.fail is not None:
            raise self.fail
        self.pulls.append((by, model))
        self.progress[model] = progress


class CountingComponents:
    """包裝假的 `SharedComponentBuilder`：記下載入與每場建立的次數，可以讓載入停住。"""

    def __init__(self) -> None:
        self.inner = fake_services().shared_components
        self.loads = 0
        self.builds = 0
        self.shared: list[Any] = []
        self.gate: threading.Event | None = None
        """設定時載入停在這裡，直到它被 set（模擬載入模型數秒）。"""
        self.loading = threading.Event()
        self.on_build: Any = None
        self.fail_load: Exception | None = None

    def load_shared(self, settings: Settings, mode: Any, **kwargs: Any) -> Any:
        self.loads += 1
        self.loading.set()
        if self.gate is not None:
            self.gate.wait(WAIT)
        if self.fail_load is not None:
            raise self.fail_load
        shared = self.inner.load_shared(settings, mode, **kwargs)
        self.shared.append(shared)
        return shared

    def build_session(self, shared: Any, settings: Settings, mode: Any) -> Any:
        self.builds += 1
        components = self.inner.build_session(shared, settings, mode)
        if self.on_build is not None:
            self.on_build(components)
        return components


class RemoteServerCase(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        env = mock.patch.dict(os.environ, {"KIKITORI_CONFIG_DIR": str(root / "config")})
        env.start()
        self.addCleanup(env.stop)
        self.server_id = load_or_create_identity(root / "b")
        self.client_id = load_or_create_identity(root / "a")
        self.stranger = load_or_create_identity(root / "x")
        self.trust = TrustStore(root / "b" / "trusted.json")
        self.trust.add(self.client_id.cert_path.read_bytes(), "A")
        # 另一台也配對過的電腦（測一對多與上限）：信任錨在伺服器啟動時載入，要先加
        self.other = load_or_create_identity(root / "c")
        self.trust.add(self.other.cert_path.read_bytes(), "C")
        self.third = load_or_create_identity(root / "d")
        self.trust.add(self.third.cert_path.read_bytes(), "D")
        self.settings = Settings()
        self.components = CountingComponents()
        self.gate = Gate()
        self.capacity = FakeCapacity({"base", "small"})
        self.manager = FakeManager()
        self.server = RemoteServer(
            identity=self.server_id,
            trust=self.trust,
            settings=lambda: self.settings,
            components=self.components,
            acquire_gpu=self.gate.acquire,
            release_gpu=self.gate.release,
            host="127.0.0.1",
            port=0,
            app_version="0.3.1",
            metrics_interval=0.2,
            capacity=self.capacity,
            manager=self.manager,
            progress_interval=0.1,
        )
        self.server.start()
        self.addCleanup(self.server.stop)

    def connect(self, who: Identity | None = None, **kwargs: Any) -> ClientConnection:
        return connect(
            f"wss://127.0.0.1:{self.server.port}{kwargs.pop('path', PATH)}",
            ssl=client_context(who or self.client_id, self.server_id),
            proxy=None,
            compression=None,
            open_timeout=5,
            # 關閉前等讀取執行緒結束（見 remote.sockets：Windows 的 handle 重用）
            create_connection=SafeClientConnection,
            **kwargs,
        )

    def wait_gpu_released(self) -> bool:
        for _ in range(200):
            if not self.gate.held:
                return True
            threading.Event().wait(0.05)
        return False

    def hello(self, ws: ClientConnection) -> dict[str, Any]:
        ws.send(rp.client_hello("0.3.1"))
        return rp.parse_server(ws.recv(timeout=WAIT))

    def peer_spkis(self) -> list[bytes]:
        return [peer.spki for peer in self.server.peers()]

    def wait_peer_spkis(self, expected: list[bytes]) -> list[bytes]:
        # 被斷開的連線要等它的處理執行緒收尾才離開清單，A 端先看到斷線是常態
        for _ in range(200):
            spkis = self.peer_spkis()
            if spkis == expected:
                return spkis
            threading.Event().wait(0.05)
        return self.peer_spkis()

    def limit(self, max_clients: int) -> None:
        self.settings = Settings().merged({"compute": {"max_clients": max_clients}})


class HandshakeTest(RemoteServerCase):
    def test_paired_client_gets_welcome_with_the_servers_models(self) -> None:
        with self.connect() as ws:
            welcome = self.hello(ws)
        self.assertEqual(welcome["type"], "welcome")
        self.assertEqual(
            welcome["models"],
            {"fast": Settings().asr.fast_model, "final": Settings().asr.final_model},
        )

    def test_unpaired_computer_is_refused_in_the_tls_handshake(self) -> None:
        # TLS 1.3 的用戶端憑證在用戶端以為握手完成之後才被拒：依時機，用戶端看到的是 TLS
        # 錯誤、連線被關，或（Linux 上常見）讀 HTTP 回應時連線已關閉（InvalidMessage）
        with (
            self.assertRaises(
                (
                    ssl.SSLError,
                    ConnectionError,
                    OSError,
                    ConnectionClosed,
                    InvalidHandshake,
                )
            ),
            self.connect(self.stranger) as ws,
        ):
            self.hello(ws)

    def test_removing_the_pairing_closes_the_door_at_once(self) -> None:
        # 握手用的信任錨是啟動時載入的；握手後再比對目前的清單，移除後立刻失效
        self.trust.remove(self.client_id.spki)
        with (
            self.assertRaises((ConnectionClosed, ssl.SSLError, OSError)),
            self.connect() as ws,
        ):
            self.hello(ws)
            ws.recv(timeout=WAIT)

    def test_a_computer_paired_while_running_can_connect(self) -> None:
        # 信任錨在啟動時載入：配對成功後要通知伺服器，不必重新啟動
        late = load_or_create_identity(
            Path(self.server_id.cert_path).parent.parent / "late"
        )
        self.trust.add(late.cert_path.read_bytes(), "late")
        self.server.trust_changed()
        with self.connect(late) as ws:
            self.assertEqual(self.hello(ws)["type"], "welcome")

    def test_disconnect_kicks_the_current_computer(self) -> None:
        with self.connect() as ws:
            self.hello(ws)
            self.assertEqual(self.peer_spkis(), [self.client_id.spki])
            self.assertTrue(self.server.disconnect())
            with self.assertRaises(ConnectionClosed):
                ws.recv(timeout=WAIT)
        self.assertTrue(self.wait_gpu_released())
        self.assertEqual(self.peer_spkis(), [])
        self.assertFalse(self.server.disconnect(self.other.spki))

    def test_no_session_tickets_are_sent(self) -> None:
        # TLS 1.3 的 session ticket 在握手後才送：A 的讀取執行緒處理它的同時另一條執行緒在送
        # 第一則訊息，同一個 OpenSSL SSL 物件被兩條執行緒同時使用（負載高時訊息消失、甚至
        # segfault）。運算主機不續用 TLS session，關掉 ticket 沒有副作用。
        with self.connect() as ws:
            self.hello(ws)
            sock = ws.socket
            # 連線的 TLS 一次只給一條執行緒用（remote.sockets.SerializedTLSSocket）
            assert isinstance(sock, SerializedTLSSocket)
            session = sock.tls.session
            assert session is not None
            self.assertFalse(session.has_ticket)

    def test_a_browser_origin_is_refused(self) -> None:
        # 跨站 WebSocket 劫持：瀏覽器發起的連線一定帶 Origin
        with self.assertRaises(InvalidStatus) as ctx:
            self.connect(origin="https://evil.example")
        self.assertEqual(ctx.exception.response.status_code, 403)

    def test_unknown_path_is_refused(self) -> None:
        with self.assertRaises(InvalidStatus) as ctx:
            self.connect(path="/admin")
        self.assertEqual(ctx.exception.response.status_code, 404)

    def test_wrong_protocol_version_is_incompatible(self) -> None:
        with self.connect() as ws:
            ws.send(
                json.dumps(
                    {"type": "hello", "protocol_version": 99, "app_version": "9.9.9"}
                )
            )
            reply = rp.parse_server(ws.recv(timeout=WAIT))
        self.assertEqual(reply["type"], "incompatible")

    def test_malformed_messages_close_the_connection(self) -> None:
        for bad in (
            "not json",
            json.dumps({"type": "models.pull_translation", "model": "x"}),
        ):
            with self.subTest(bad=bad[:30]), self.connect() as ws:
                self.hello(ws)
                ws.send(bad)
                with self.assertRaises(ConnectionClosed):
                    ws.recv(timeout=WAIT)

    def test_a_second_computer_is_welcome_too(self) -> None:
        # 一對多：上限內的第二台電腦照常連上，兩台都佔名額，GPU 使用權只取得一次
        with self.connect() as first:
            self.hello(first)
            with self.connect(self.other) as second:
                reply = self.hello(second)
                self.assertEqual(
                    self.peer_spkis(), [self.client_id.spki, self.other.spki]
                )
            # 第一台不受影響
            first.send(json.dumps({"type": "ping", "nonce": 7}))
            self.assertEqual(rp.parse_server(first.recv(timeout=WAIT))["type"], "pong")
        self.assertEqual(reply["type"], "welcome")
        self.assertTrue(self.wait_gpu_released())

    def test_a_computer_beyond_the_limit_is_told_busy(self) -> None:
        # compute-capacity 三：B 先握手（看 hello 的 intent）才決定佔不佔名額，busy 在 hello 之後
        self.limit(1)
        with self.connect() as first:
            self.hello(first)
            with self.connect(self.other) as second:
                reply = self.hello(second)
            # 第一台不受影響
            first.send(json.dumps({"type": "ping", "nonce": 7}))
            self.assertEqual(rp.parse_server(first.recv(timeout=WAIT))["type"], "pong")
        self.assertEqual(reply["type"], "busy")
        self.assertEqual(reply["reason"], server_module.FULL_REASON)

    def test_this_computers_own_subtitles_make_everyone_busy(self) -> None:
        # GPU 使用權仍是「本機」對「遠端」二選一
        self.assertTrue(self.gate.acquire())
        with self.connect() as ws:
            reply = self.hello(ws)
        self.assertEqual(reply["type"], "busy")
        self.assertEqual(reply["reason"], server_module.BUSY_REASON)
        self.assertEqual(self.peer_spkis(), [])

    def test_the_same_computer_reconnecting_replaces_its_old_connection(self) -> None:
        # Wi-Fi 斷線通常沒有 FIN／RST：B 還沒發現舊連線斷了，A 就重連；不能回 busy
        with self.connect() as first:
            self.hello(first)
            with self.connect() as second:
                welcome = self.hello(second)
                self.assertEqual(welcome["type"], "welcome")
                with self.assertRaises(ConnectionClosed):
                    first.recv(timeout=WAIT)
                second.send(json.dumps({"type": "ping", "nonce": 8}))
                self.assertEqual(
                    rp.parse_server(second.recv(timeout=WAIT))["type"], "pong"
                )
        self.assertTrue(self.wait_gpu_released())

    def test_ping_pong(self) -> None:
        with self.connect() as ws:
            self.hello(ws)
            ws.send(json.dumps({"type": "ping", "nonce": 42}))
            self.assertEqual(
                rp.parse_server(ws.recv(timeout=WAIT)), {"type": "pong", "nonce": 42}
            )


class SessionTest(RemoteServerCase):
    def run_session(
        self, ws: ClientConnection, audio: np.ndarray
    ) -> list[dict[str, Any]]:
        self.hello(ws)
        ws.send(rp.client_session_start("media", Settings()))
        chunk = 1600
        for seq, start in enumerate(range(0, len(audio), chunk)):
            ws.send(rp.encode_audio(seq, start, audio[start : start + chunk]))
        # 停止是「立刻停」（和本機按停止一樣，丟掉還沒處理的工作）：先等到完整字幕回來再停
        messages: list[dict[str, Any]] = []
        stopped = False
        while True:
            m = rp.parse_server(ws.recv(timeout=WAIT))
            messages.append(m)
            if m["type"] == "status" and m["state"] in ("idle", "error"):
                return messages
            final = (
                m["type"] == "event"
                and m["name"] == "subtitle"
                and m["data"]["is_final"]
            )
            if final and not stopped:
                ws.send(json.dumps({"type": "session.stop"}))
                stopped = True

    def test_a_session_streams_subtitles_back(self) -> None:
        audio = _speech_track()
        with self.connect() as ws:
            messages = self.run_session(ws, audio)
        states = [m["state"] for m in messages if m["type"] == "status"]
        self.assertEqual(states[0], "loading")
        self.assertIn("running", states)
        self.assertEqual(states[-1], "idle")
        finals = [
            m["data"]
            for m in messages
            if m["type"] == "event"
            and m["name"] == "subtitle"
            and m["data"]["is_final"]
            and m["data"]["original"]
        ]
        self.assertTrue(finals, "no final subtitle came back")
        # 時間軸是 A 的樣本計數：字幕的位置落在送出的音訊範圍內
        self.assertTrue(all(0 <= d["end_sample"] <= len(audio) for d in finals))
        acks = [m["sample"] for m in messages if m["type"] == "ack"]
        self.assertTrue(acks and acks == sorted(acks))
        # 伺服器在連線關閉後的收尾才歸還 GPU 使用權：等一下，不要假設已經完成
        self.assertTrue(self.wait_gpu_released())

    def test_stop_while_loading_answers_idle_at_once(self) -> None:
        # 審查第 7 點：B 還在載入模型時 A 按停止，B 要回 idle（否則 A 每次白等 2 秒）
        release = threading.Event()
        self.components.gate = release
        self.addCleanup(release.set)
        with self.connect() as ws:
            self.hello(ws)
            ws.send(rp.client_session_start("media", Settings()))
            ws.send(json.dumps({"type": "session.stop"}))
            states = []
            while True:
                m = rp.parse_server(ws.recv(timeout=5))
                if m["type"] == "status":
                    states.append(m["state"])
                    if m["state"] in ("idle", "error"):
                        break
        self.assertEqual(states[-1], "idle")

    def test_a_slow_cold_start_skips_the_oldest_audio_instead_of_failing(self) -> None:
        # gx10 實測：Ollama 冷啟動約 60 秒，載入期間 A 照常送音訊，超過緩衝上限就斷線。
        # 載入中只留最新的音訊；字幕時間仍是 A 的時間軸（加回丟掉的樣本數）
        audio = _speech_track()
        silence = np.zeros(len(audio), dtype=np.int16)
        stream = np.concatenate((silence, audio))
        limit = mock.patch.object(server_module, "MAX_PENDING_SAMPLES", len(audio))
        limit.start()
        self.addCleanup(limit.stop)
        release = threading.Event()
        self.components.gate = release
        self.addCleanup(release.set)
        messages: list[dict[str, Any]] = []
        with self.connect() as ws:
            self.hello(ws)
            ws.send(rp.client_session_start("media", Settings()))
            self.assertTrue(self.components.loading.wait(WAIT))
            chunk = 1600
            for seq, start in enumerate(range(0, len(stream), chunk)):
                ws.send(rp.encode_audio(seq, start, stream[start : start + chunk]))
            # B 依序處理訊息：回了 pong 就表示音訊全部收到了，這時才讓載入完成
            ws.send(json.dumps({"type": "ping", "nonce": 1}))
            while True:
                m = rp.parse_server(ws.recv(timeout=WAIT))
                messages.append(m)
                if m["type"] == "pong":
                    break
            release.set()
            stopped = False
            while True:
                m = rp.parse_server(ws.recv(timeout=WAIT))
                messages.append(m)
                if m["type"] == "status" and m["state"] in ("idle", "error"):
                    break
                final = (
                    m["type"] == "event"
                    and m["name"] == "subtitle"
                    and m["data"]["is_final"]
                    and m["data"]["original"]
                )
                if final and not stopped:
                    ws.send(json.dumps({"type": "session.stop"}))
                    stopped = True
        states = [m["state"] for m in messages if m["type"] == "status"]
        self.assertIn("running", states)
        self.assertEqual(states[-1], "idle")
        finals = [
            m["data"]
            for m in messages
            if m["type"] == "event"
            and m["name"] == "subtitle"
            and m["data"]["is_final"]
            and m["data"]["original"]
        ]
        self.assertTrue(finals, "no final subtitle came back")
        # 前面的靜音被丟掉：字幕落在後半段（A 送出的語音）裡，而不是從 0 重新起算
        for data in finals:
            self.assertGreaterEqual(data["start_sample"], len(silence))
            self.assertLessEqual(data["end_sample"], len(stream))
        # A 的使用者看得到開頭的音訊被略過
        logs = [
            m["data"]["message"]
            for m in messages
            if m["type"] == "event" and m["name"] == "log"
        ]
        self.assertTrue(any("still loading" in text for text in logs), logs)
        self.assertTrue(self.wait_gpu_released())

    def test_audio_out_of_order_closes_the_connection(self) -> None:
        with self.connect() as ws:
            self.hello(ws)
            ws.send(rp.client_session_start("media", Settings()))
            ws.send(rp.encode_audio(0, 0, np.zeros(1600, dtype=np.int16)))
            ws.send(rp.encode_audio(5, 9999, np.zeros(1600, dtype=np.int16)))
            with self.assertRaises(ConnectionClosed):
                while True:
                    ws.recv(timeout=WAIT)

    def test_audio_before_a_session_closes_the_connection(self) -> None:
        with self.connect() as ws:
            self.hello(ws)
            ws.send(rp.encode_audio(0, 0, np.zeros(1600, dtype=np.int16)))
            with self.assertRaises(ConnectionClosed):
                ws.recv(timeout=WAIT)

    def test_session_start_cannot_reconfigure_the_server(self) -> None:
        with self.connect() as ws:
            self.hello(ws)
            ws.send(
                json.dumps(
                    {
                        "type": "session.start",
                        "mode": "media",
                        "settings": {"translation": {"base_url": "http://evil/"}},
                    }
                )
            )
            with self.assertRaises(ConnectionClosed):
                ws.recv(timeout=WAIT)

    def test_stop_never_runs_while_the_pipeline_is_starting(self) -> None:
        # Pipeline.stop() 與 start() 不能同時進行（stop 會 join 還沒啟動的執行緒而丟
        # RuntimeError）：停止剛好落在「pipeline 建好 → start()」之間時，B 要等 start 完成
        entered, proceed = threading.Event(), threading.Event()
        overlaps: list[bool] = []
        starting = threading.Event()

        class SlowStart(Pipeline):
            def start(self, source: Any) -> None:
                starting.set()
                entered.set()
                proceed.wait(WAIT)
                try:
                    super().start(source)
                finally:
                    starting.clear()

            def stop(self, timeout: float = 5.0) -> None:
                overlaps.append(starting.is_set())
                super().stop(timeout)

        with (
            mock.patch("kikitori.remote.server.Pipeline", SlowStart),
            self.connect() as ws,
        ):
            self.hello(ws)
            ws.send(rp.client_session_start("media", Settings()))
            self.assertTrue(entered.wait(WAIT))
            ws.send(json.dumps({"type": "session.stop"}))
            threading.Event().wait(0.3)  # 讓 B 開始處理停止
            proceed.set()
            ws.send(json.dumps({"type": "ping", "nonce": 1}))
            while rp.parse_server(ws.recv(timeout=WAIT))["type"] != "pong":
                pass
        self.assertTrue(self.wait_gpu_released())
        self.assertTrue(overlaps, "the pipeline was never stopped")
        self.assertFalse(any(overlaps), "stop() ran while start() was in progress")

    def first_metrics(self) -> dict[str, Any]:
        with self.connect() as ws:
            self.hello(ws)
            ws.send(rp.client_session_start("media", Settings()))
            ws.send(rp.encode_audio(0, 0, np.zeros(1600, dtype=np.int16)))
            while True:
                m = rp.parse_server(ws.recv(timeout=WAIT))
                if m["type"] == "event" and m["name"] == "metrics":
                    ws.send(json.dumps({"type": "session.stop"}))
                    return m["data"]

    def test_metrics_carry_the_load_fields(self) -> None:
        # compute-capacity 一：B 的負荷欄位原樣送回 A；假元件不是 CUDA，所以沒有 gpu
        data = self.first_metrics()
        self.assertIn("final_busy", data)
        self.assertIn("rtf", data)
        self.assertIsNone(data["gpu"])

    def test_metrics_carry_the_gpu_usage_when_b_uses_cuda(self) -> None:
        def on_cuda(components: Any) -> None:
            components.final_transcriber.device = "cuda"

        self.components.on_build = on_cuda
        usage = GpuUsage("NVIDIA GeForce GTX 1080 Ti", 6144, 11264, 37)
        with (
            mock.patch.object(events, "find_nvidia_smi", return_value=Path("smi")),
            mock.patch.object(events, "sample_gpu_usage", return_value=usage),
        ):
            data = self.first_metrics()
        self.assertEqual(
            data["gpu"],
            {
                "name": "NVIDIA GeForce GTX 1080 Ti",
                "vram_used_mb": 6144,
                "vram_total_mb": 11264,
                "util_pct": 37,
            },
        )

    def test_the_hosts_speed_is_recorded_for_each_session(self) -> None:
        # hardware.md「速度校正」：B 替別台跑的每一場也記進 B 的 speed.json
        saved = threading.Event()
        observed: list[Any] = []

        class Recorder:
            def observe(self, metrics: Any) -> None:
                observed.append(metrics)

            def save(self) -> None:
                saved.set()

        stores: list[Any] = []

        def recorder_for(components: Any, settings: Any, store: Any) -> Recorder:
            stores.append(store)
            return Recorder()

        self.server._speed = SpeedStore(Path(self._testMethodName) / "speed.json")
        with mock.patch.object(server_module, "speed_recorder_for", recorder_for):
            self.first_metrics()
            self.assertTrue(saved.wait(WAIT))
        self.assertIs(stores[0], self.server._speed)
        self.assertTrue(observed)

    def test_a_failing_speed_save_is_only_a_warning(self) -> None:
        # 速度校正只是輔助：存檔失敗記 warning（error 會變成 A 端介面上的錯誤提醒）
        saved = threading.Event()

        class Broken:
            def observe(self, metrics: Any) -> None:
                pass

            def save(self) -> None:
                saved.set()
                raise RuntimeError("bug")

        with (
            mock.patch.object(server_module, "speed_recorder_for", lambda *a: Broken()),
            self.assertLogs("kikitori.remote.server", "WARNING") as logs,
        ):
            self.first_metrics()
            self.assertTrue(saved.wait(WAIT))
            self.assertTrue(self.wait_gpu_released())
        speed_logs = [r for r in logs.records if "speed" in r.getMessage()]
        self.assertTrue(speed_logs)
        self.assertEqual({r.levelname for r in speed_logs}, {"WARNING"})

    def test_the_gpu_is_released_after_disconnect(self) -> None:
        with self.connect() as ws:
            self.hello(ws)
        self.assertTrue(self.wait_gpu_released())


class ProbeTest(RemoteServerCase):
    """compute-capacity 三：`hello {intent: probe}` 只查能力，不佔 GPU，B 忙碌時也回答。"""

    def probe(self, who: Identity | None = None) -> tuple[dict[str, Any], int | None]:
        """送 probe，回傳 welcome 與 B 關閉連線的 close code。"""
        with self.connect(who) as ws:
            ws.send(rp.client_hello("0.3.1", "probe"))
            welcome = rp.parse_server(ws.recv(timeout=WAIT))
            with self.assertRaises(ConnectionClosed) as ctx:
                ws.recv(timeout=WAIT)
        rcvd = ctx.exception.rcvd
        return welcome, None if rcvd is None else rcvd.code

    def test_probe_answers_the_host_info_and_closes(self) -> None:
        welcome, code = self.probe()
        self.assertEqual(welcome["type"], "welcome")
        self.assertEqual(welcome["host"], HOST_INFO)
        self.assertEqual(code, 1000)
        # 沒有佔 GPU、沒有變成「正在使用這台的電腦」
        self.assertFalse(self.gate.held)
        self.assertEqual(self.server.peers(), [])

    def test_probe_is_answered_while_another_computer_runs_a_session(self) -> None:
        with self.connect() as first:
            self.hello(first)
            first.send(rp.client_session_start("media", Settings()))
            self.assertTrue(self.gate.held)
            welcome, _ = self.probe(self.other)
            self.assertEqual(welcome["host"], HOST_INFO)
            # 正在用的那台不受影響：GPU 仍是它的，連線照常
            self.assertEqual(self.peer_spkis(), [self.client_id.spki])
            first.send(json.dumps({"type": "ping", "nonce": 3}))
            while rp.parse_server(first.recv(timeout=WAIT))["type"] != "pong":
                pass
            # 主動停止（直接斷線的話 B 會保留 session 等續接）
            first.send(json.dumps({"type": "session.stop"}))
        self.assertTrue(self.wait_gpu_released())

    def test_probe_is_answered_while_this_computer_runs_its_own_subtitles(self) -> None:
        self.assertTrue(self.gate.acquire())  # B 自己在跑字幕
        welcome, code = self.probe()
        self.assertEqual((welcome["type"], code), ("welcome", 1000))
        self.assertTrue(self.gate.held)  # 沒有被 probe 放掉

    def test_the_same_computer_probing_does_not_kick_its_session(self) -> None:
        # 同一台電腦在字幕進行中打開設定頁（又 probe 一次）：不能被當成重連而取代舊連線
        with self.connect() as first:
            self.hello(first)
            self.probe()
            first.send(json.dumps({"type": "ping", "nonce": 4}))
            while rp.parse_server(first.recv(timeout=WAIT))["type"] != "pong":
                pass

    def test_session_welcome_also_carries_the_host_info(self) -> None:
        with self.connect() as ws:
            welcome = self.hello(ws)
        self.assertEqual(welcome["host"], HOST_INFO)

    def test_a_failing_capacity_still_welcomes_without_host(self) -> None:
        def broken() -> dict[str, Any]:
            raise RuntimeError("boom")

        self.capacity.host_info = broken  # type: ignore[method-assign]
        with self.assertLogs("kikitori.remote.server", "ERROR"):
            welcome, _ = self.probe()
        self.assertEqual(welcome["type"], "welcome")
        self.assertIsNone(welcome["host"])

    def test_a_probe_with_a_wrong_version_is_incompatible(self) -> None:
        with self.connect() as ws:
            ws.send(
                json.dumps(
                    {
                        "type": "hello",
                        "protocol_version": 99,
                        "app_version": "9.9.9",
                        "intent": "probe",
                    }
                )
            )
            self.assertEqual(
                rp.parse_server(ws.recv(timeout=WAIT))["type"], "incompatible"
            )
        self.assertFalse(self.gate.held)


class ManageCase(RemoteServerCase):
    """compute-capacity 七：`hello intent manage` → 一則 `host.set_models`／`host.download`。"""

    def manage(
        self, request: str, who: Identity | None = None
    ) -> tuple[list[dict[str, Any]], int | None]:
        """送一則管理請求，收到 B 關閉為止；回傳 B 的回覆（不含 welcome）與關閉碼。"""
        replies: list[dict[str, Any]] = []
        with self.connect(who) as ws:
            ws.send(rp.client_hello("0.3.1", "manage"))
            self.assertEqual(rp.parse_server(ws.recv(timeout=WAIT))["type"], "welcome")
            ws.send(request)
            try:
                while True:
                    replies.append(rp.parse_server(ws.recv(timeout=WAIT)))
            except ConnectionClosed as exc:
                code = None if exc.rcvd is None else exc.rcvd.code
        return replies, code


class SetModelsTest(ManageCase):
    def test_set_models_applies_and_answers_the_new_host_info(self) -> None:
        replies, code = self.manage(
            rp.client_set_models(
                {"final_model": "small"}, {"final_model": "qwen3.5:9b"}
            )
        )
        self.assertEqual(code, 1000)
        self.assertEqual([r["type"] for r in replies], ["host.updated"])
        self.assertEqual(replies[0]["host"], HOST_INFO)
        self.assertEqual(
            self.manager.calls,
            [("A", {"final_model": "small"}, {"final_model": "qwen3.5:9b"})],
        )
        # 管理不佔 GPU
        self.assertFalse(self.gate.held)
        self.assertEqual(self.server.peers(), [])

    def test_a_model_that_may_overload_this_computer_is_still_applied(self) -> None:
        # 使用者補充：超出負荷由 A 的介面警告，執意要選時 B 不能拒絕（fit 不是 B 的檢查項目）
        over = next(m for m in HOST_INFO["models"] if m["fit"] == "over")
        replies, _ = self.manage(
            rp.client_set_models(
                {"fast_model": over["id"], "final_model": over["id"]}, {}
            )
        )
        self.assertEqual(replies[0]["type"], "host.updated")
        self.assertEqual(
            self.manager.calls,
            [("A", {"fast_model": over["id"], "final_model": over["id"]}, {})],
        )

    def test_works_while_this_computer_is_busy(self) -> None:
        self.assertTrue(self.gate.acquire())  # 自己在跑字幕，或別台正在用
        replies, _ = self.manage(rp.client_set_models({"final_model": "base"}, {}))
        self.assertEqual(replies[0]["type"], "host.updated")
        self.assertTrue(self.gate.held)  # 沒有被管理連線放掉

    def test_errors(self) -> None:
        for asr, translation, code in (
            ({"final_model": "huge-v9"}, {}, "unknown_model"),
            ({"fast_model": "large-v3"}, {}, "model_not_downloaded"),
            ({}, {"final_model": "llama3:70b"}, "translation_model_missing"),
        ):
            with self.subTest(code=code):
                replies, close = self.manage(rp.client_set_models(asr, translation))
                self.assertEqual(
                    [(r["type"], r.get("code")) for r in replies],
                    [("host.error", code)],
                )
                self.assertEqual(close, 1000)
        self.assertEqual(self.manager.calls, [])  # 驗證不過就不套用

    def test_a_missing_translation_model_is_rechecked_once(self) -> None:
        # 使用者剛在 B 拉了翻譯模型：快取的清單還沒有它時重新偵測一次再判斷
        self.capacity.info = dict(HOST_INFO, translation_models=["qwen3.5:4b"])
        fresh = dict(HOST_INFO, translation_models=["qwen3.5:4b", "gemma3:12b"])
        self.capacity.after_invalidate = fresh
        replies, _ = self.manage(rp.client_set_models({}, {"fast_model": "gemma3:12b"}))
        self.assertEqual(replies[0]["type"], "host.updated")
        self.assertEqual(self.capacity.invalidated, 1)
        # 整個請求最多偵測一次：welcome 與第一次比對只用快取，重新偵測一次，
        # 套用後的 host.updated 用剛偵測的快取（不再偵測）
        self.assertEqual(self.capacity.detects, [False, False, True, False])

    def test_a_cached_translation_model_needs_no_detection(self) -> None:
        replies, _ = self.manage(
            rp.client_set_models({}, {"final_model": "qwen3.5:9b"})
        )
        self.assertEqual(replies[0]["type"], "host.updated")
        self.assertEqual(self.capacity.invalidated, 0)
        self.assertEqual(self.capacity.detects, [False, False, False])

    def test_a_cold_cache_is_detected_once(self) -> None:
        # 快取過期（detect=False 拿不到翻譯伺服器的清單）：偵測一次，不是兩次
        self.capacity.info = dict(HOST_INFO, translation_models=None)
        self.capacity.after_invalidate = HOST_INFO
        replies, _ = self.manage(
            rp.client_set_models({}, {"final_model": "qwen3.5:9b"})
        )
        self.assertEqual(replies[0]["type"], "host.updated")
        self.assertEqual(self.capacity.invalidated, 1)
        self.assertEqual(self.capacity.detects.count(True), 1)

    def test_only_asr_changes_detect_at_most_once(self) -> None:
        # 沒有翻譯模型要比對：套用前不偵測，套用後的 fit 才用一次 detect（快取有效時不會真的偵測）
        replies, _ = self.manage(rp.client_set_models({"final_model": "base"}, {}))
        self.assertEqual(replies[0]["type"], "host.updated")
        self.assertEqual(self.capacity.detects.count(True), 1)
        self.assertEqual(self.capacity.invalidated, 0)

    def test_an_unreachable_translation_server_is_translation_model_missing(
        self,
    ) -> None:
        self.capacity.info = dict(HOST_INFO, translation_models=None)
        replies, _ = self.manage(
            rp.client_set_models({}, {"final_model": "qwen3.5:9b"})
        )
        self.assertEqual(replies[0]["code"], "translation_model_missing")

    def test_settings_that_cannot_be_saved(self) -> None:
        self.manager.fail = HostManageError("settings_error", "disk full")
        replies, _ = self.manage(rp.client_set_models({"final_model": "base"}, {}))
        self.assertEqual(
            (replies[0]["type"], replies[0]["code"], replies[0]["detail"]),
            ("host.error", "settings_error", "disk full"),
        )

    def test_unexpected_errors_do_not_reveal_this_computers_details(self) -> None:
        # 例外原文可能含這台的檔案路徑：只寫 log，A 收到通用字句
        secret = r"C:\Users\bob\AppData\kikitori\settings.json"
        self.manager.fail = RuntimeError(f"cannot write {secret}")
        with self.assertLogs("kikitori.remote.server", "ERROR") as logs:
            replies, _ = self.manage(rp.client_set_models({"final_model": "base"}, {}))
        self.assertEqual(replies[0]["code"], "settings_error")
        self.assertNotIn("bob", replies[0]["detail"])
        self.assertNotIn("RuntimeError", replies[0]["detail"])
        self.assertTrue(any("bob" in line for line in logs.output))
        # 列不出已下載的模型
        self.manager.fail = None
        self.capacity.list_error = PermissionError(f"denied: {secret}")
        with self.assertLogs("kikitori.remote.server", "ERROR"):
            replies, _ = self.manage(rp.client_set_models({"final_model": "base"}, {}))
        self.assertEqual(replies[0]["code"], "model_not_downloaded")
        self.assertNotIn("bob", replies[0]["detail"])
        # 開始下載時的程式錯誤
        self.capacity.list_error = None
        self.manager.fail = RuntimeError(f"cannot start: {secret}")
        with self.assertLogs("kikitori.remote.server", "ERROR"):
            replies, _ = self.manage(rp.client_download("large-v3"))
        self.assertEqual(replies[0]["type"], "host.error")
        self.assertNotIn("bob", replies[0]["detail"])
        self.assertNotIn("RuntimeError", replies[0]["detail"])

    def test_anything_but_one_manage_request_is_a_protocol_violation(self) -> None:
        for request in (
            rp.client_session_start("media", Settings()),
            rp.client_ping(1),
            rp.client_hello("0.3.1"),
        ):
            with self.subTest(request=request[:30]):
                replies, code = self.manage(request)
                self.assertEqual((replies, code), ([], 1008))
        self.assertFalse(self.gate.held)


class HostDownloadTest(ManageCase):
    def test_progress_is_relayed_until_done(self) -> None:
        with self.connect() as ws:
            ws.send(rp.client_hello("0.3.1", "manage"))
            rp.parse_server(ws.recv(timeout=WAIT))
            ws.send(rp.client_download("large-v3"))
            started = rp.parse_server(ws.recv(timeout=WAIT))
            self.assertEqual(
                started, {"type": "host.download_started", "model": "large-v3"}
            )
            self.assertEqual(self.manager.downloads, [("A", "large-v3")])
            report = self.manager.progress["large-v3"]
            report(10, 100, "downloading", None)
            while (m := rp.parse_server(ws.recv(timeout=WAIT)))[
                "downloaded_bytes"
            ] != 10:
                self.assertEqual(m["state"], "downloading")
            report(100, 100, "done", None)
            while (m := rp.parse_server(ws.recv(timeout=WAIT)))[
                "state"
            ] == "downloading":
                pass
            self.assertEqual(
                (m["type"], m["model"], m["downloaded_bytes"], m["state"], m["error"]),
                ("host.download_progress", "large-v3", 100, "done", None),
            )
            with self.assertRaises(ConnectionClosed) as ctx:
                ws.recv(timeout=WAIT)
        assert ctx.exception.rcvd is not None
        self.assertEqual(ctx.exception.rcvd.code, 1000)
        self.assertFalse(self.gate.held)

    def failed_download(self, app_version: str) -> dict[str, Any]:
        with self.connect() as ws:
            ws.send(rp.client_hello(app_version, "manage"))
            rp.parse_server(ws.recv(timeout=WAIT))
            ws.send(rp.client_download("medium"))
            rp.parse_server(ws.recv(timeout=WAIT))
            self.manager.progress["medium"](
                0, 100, "error", "OSError: disk full", "disk_full"
            )
            while (m := rp.parse_server(ws.recv(timeout=WAIT)))[
                "state"
            ] == "downloading":
                pass
        return m

    def test_a_failed_download_is_reported(self) -> None:
        m = self.failed_download("0.3.1")
        self.assertEqual((m["state"], m["error"]), ("error", "OSError: disk full"))
        # 舊版 A 不認得 code 欄位（會當成違反協定）：不送
        self.assertNotIn("code", m)

    def test_a_failed_download_carries_its_code_to_a_new_app(self) -> None:
        # A 的介面依代碼說下一步（清出空間、重新下載…），與這台自己的下載一樣
        m = self.failed_download("0.5.0")
        self.assertEqual((m["state"], m["code"]), ("error", "disk_full"))

    def test_errors(self) -> None:
        replies, _ = self.manage(rp.client_download("huge-v9"))
        self.assertEqual([r.get("code") for r in replies], ["unknown_model"])
        self.assertEqual(self.manager.downloads, [])
        self.manager.fail = HostManageError("download_in_progress", "already")
        replies, _ = self.manage(rp.client_download("large-v3"))
        self.assertEqual([r.get("code") for r in replies], ["download_in_progress"])

    def test_the_download_goes_on_after_the_asker_leaves(self) -> None:
        # A 斷線不中斷 B 的下載：B 只是不再轉送進度，下載本身在 B 的宿主手上
        with self.connect() as ws:
            ws.send(rp.client_hello("0.3.1", "manage"))
            rp.parse_server(ws.recv(timeout=WAIT))
            ws.send(rp.client_download("large-v3"))
            rp.parse_server(ws.recv(timeout=WAIT))
        report = self.manager.progress["large-v3"]
        report(50, 100, "downloading", None)
        report(100, 100, "done", None)
        # B 照常回答下一個請求（轉送迴圈已經結束，沒有卡住）
        replies, _ = self.manage(rp.client_set_models({"final_model": "base"}, {}))
        self.assertEqual(replies[0]["type"], "host.updated")


class PullTranslationTest(ManageCase):
    """host-translation-download：A 請這台的 Ollama 下載內建清單裡的翻譯模型。"""

    def test_progress_is_relayed_until_done(self) -> None:
        with self.connect() as ws:
            ws.send(rp.client_hello("0.9.0", "manage"))
            rp.parse_server(ws.recv(timeout=WAIT))
            # 沒寫標籤的名稱以內建清單的正式名稱下載與回報
            ws.send(rp.client_pull_translation("hy-mt1.5-7b"))
            started = rp.parse_server(ws.recv(timeout=WAIT))
            self.assertEqual(
                started,
                {"type": "host.download_started", "model": "hy-mt1.5-7b:latest"},
            )
            self.assertEqual(self.manager.pulls, [("A", "hy-mt1.5-7b:latest")])
            self.assertEqual(self.manager.downloads, [])
            report = self.manager.progress["hy-mt1.5-7b:latest"]
            report(10, 100, "downloading", None)
            while (m := rp.parse_server(ws.recv(timeout=WAIT)))[
                "downloaded_bytes"
            ] != 10:
                self.assertEqual(m["state"], "downloading")
            report(100, 100, "done", None)
            while (m := rp.parse_server(ws.recv(timeout=WAIT)))[
                "state"
            ] == "downloading":
                pass
            self.assertEqual(
                (m["model"], m["downloaded_bytes"], m["state"]),
                ("hy-mt1.5-7b:latest", 100, "done"),
            )
            with self.assertRaises(ConnectionClosed) as ctx:
                ws.recv(timeout=WAIT)
        assert ctx.exception.rcvd is not None
        self.assertEqual(ctx.exception.rcvd.code, 1000)
        self.assertFalse(self.gate.held)

    def test_a_failed_pull_carries_its_code(self) -> None:
        with self.connect() as ws:
            ws.send(rp.client_hello("0.9.0", "manage"))
            rp.parse_server(ws.recv(timeout=WAIT))
            ws.send(rp.client_pull_translation("gemma4:e4b-it-q4_K_M"))
            rp.parse_server(ws.recv(timeout=WAIT))
            self.manager.progress["gemma4:e4b-it-q4_K_M"](
                0, 0, "error", "the download failed", "network"
            )
            while (m := rp.parse_server(ws.recv(timeout=WAIT)))[
                "state"
            ] == "downloading":
                pass
        self.assertEqual((m["state"], m["code"]), ("error", "network"))

    def test_an_installed_model_is_done_at_once(self) -> None:
        # 已安裝（HOST_INFO 的 translation_models 有 qwen3.5:9b）：不重下，直接回 done
        replies, code = self.manage(rp.client_pull_translation("qwen3.5:9b"))
        self.assertEqual(
            [(r["type"], r.get("state")) for r in replies],
            [("host.download_started", None), ("host.download_progress", "done")],
        )
        self.assertEqual(self.manager.pulls, [])
        self.assertEqual(code, 1000)

    def test_when_installed_models_are_unknown_it_asks_the_host(self) -> None:
        # 翻譯伺服器連不上時清單是 null：交給宿主判斷（它會回 translation_server_unreachable）
        self.capacity.info = dict(HOST_INFO, translation_models=None)
        self.manager.fail = HostManageError(
            "translation_server_unreachable", "cannot reach the translation server"
        )
        replies, _ = self.manage(rp.client_pull_translation("qwen3.5:9b"))
        self.assertEqual(
            [r.get("code") for r in replies], ["translation_server_unreachable"]
        )

    def test_only_built_in_models_are_pulled(self) -> None:
        # 配對過的電腦也不能叫這台下載任意模型
        for name in ("llama3:8b", "hf.co/evil/model:Q4", "qwen3.5:9b-instruct"):
            with self.subTest(name=name):
                replies, _ = self.manage(rp.client_pull_translation(name))
                self.assertEqual([r.get("code") for r in replies], ["unknown_model"])
        self.assertEqual(self.manager.pulls, [])

    def test_host_errors_are_answered(self) -> None:
        for code in (
            "download_in_progress",
            "translation_server_unreachable",
            "translation_server_auth_failed",
            "pull_unsupported",
        ):
            with self.subTest(code=code):
                self.manager.fail = HostManageError(code, "no")
                replies, _ = self.manage(rp.client_pull_translation("hy-mt1.5-7b"))
                self.assertEqual([r.get("code") for r in replies], [code])
        # 宿主的程式錯誤：固定字句，例外原文（可能含路徑）只留在 log
        self.manager.fail = RuntimeError("C:/Users/secret/ollama broke")
        with self.assertLogs("kikitori.remote.server", "ERROR"):
            replies, _ = self.manage(rp.client_pull_translation("hy-mt1.5-7b"))
        self.assertEqual([r.get("code") for r in replies], ["settings_error"])
        self.assertNotIn("secret", replies[0]["detail"])

    def test_the_pull_goes_on_after_the_asker_leaves(self) -> None:
        with self.connect() as ws:
            ws.send(rp.client_hello("0.9.0", "manage"))
            rp.parse_server(ws.recv(timeout=WAIT))
            ws.send(rp.client_pull_translation("hy-mt1.5-7b"))
            rp.parse_server(ws.recv(timeout=WAIT))
        report = self.manager.progress["hy-mt1.5-7b:latest"]
        report(50, 100, "downloading", None)
        report(100, 100, "done", None)
        replies, _ = self.manage(rp.client_set_models({"final_model": "base"}, {}))
        self.assertEqual(replies[0]["type"], "host.updated")


class OwnModelsTest(RemoteServerCase):
    """compute-capacity 七：A 不能再指定這一場的模型，B 用自己的設定。"""

    def test_session_start_with_asr_is_a_protocol_violation(self) -> None:
        with self.connect() as ws:
            self.hello(ws)
            ws.send(
                json.dumps(
                    {
                        "type": "session.start",
                        "mode": "media",
                        "settings": {"asr": {"final_model": "base"}},
                    }
                )
            )
            with self.assertRaises(ConnectionClosed) as ctx:
                while True:
                    ws.recv(timeout=WAIT)
        assert ctx.exception.rcvd is not None
        self.assertEqual(ctx.exception.rcvd.code, 1008)
        self.assertTrue(self.wait_gpu_released())

    def test_a_session_uses_and_remembers_this_computers_models(self) -> None:
        own = Settings().asr
        seen: list[tuple[str, ...]] = []
        with self.connect() as ws:
            self.hello(ws)
            ws.send(rp.client_session_start("media", Settings()))
            while True:
                m = rp.parse_server(ws.recv(timeout=WAIT))
                if m["type"] == "status" and m["state"] == "running":
                    seen.append(self.server.session_models())
                    break
                self.assertNotEqual(m.get("state"), "error", m)
            ws.send(json.dumps({"type": "session.stop"}))
        self.assertEqual(seen, [(own.fast_model, own.final_model)])
        self.assertTrue(self.wait_gpu_released())
        self.assertEqual(self.server.session_models(), ())


class ServingInfoTest(RemoteServerCase):
    """compute-capacity 八：B 的畫面顯示「正在替誰處理・幾句・負荷」，不含字幕內容。"""

    def session_info(self) -> dict[str, Any] | None:
        peers = self.server.peers()
        return peers[0].session if peers else None

    def test_session_info_counts_the_final_subtitles(self) -> None:
        self.assertIsNone(self.session_info())
        audio = _speech_track()
        infos: list[dict[str, Any] | None] = []
        finals = 0
        with self.connect() as ws:
            self.hello(ws)
            ws.send(rp.client_session_start("interpret", Settings()))
            chunk = 1600
            for seq, start in enumerate(range(0, len(audio), chunk)):
                ws.send(rp.encode_audio(seq, start, audio[start : start + chunk]))
            ws.send(rp.client_end_audio())
            while True:
                m = rp.parse_server(ws.recv(timeout=WAIT))
                if (
                    m["type"] == "event"
                    and m["name"] == "subtitle"
                    and m["data"]["is_final"]
                    and (m["data"]["original"] or m["data"]["translation"])
                ):
                    finals += 1
                    infos.append(self.session_info())
                if m["type"] == "status" and m["state"] in ("idle", "error"):
                    break
        self.assertGreater(finals, 0)
        last = infos[-1]
        assert last is not None
        self.assertEqual(last["sentences"], finals)
        self.assertEqual(last["mode"], "interpret")
        self.assertIsInstance(last["started_at_ms"], int)
        self.assertEqual(set(last), {"started_at_ms", "sentences", "mode"})
        self.assertTrue(self.wait_gpu_released())
        self.assertIsNone(self.session_info())

    def test_current_load_while_running(self) -> None:
        self.assertIsNone(self.server.current_load())
        with self.connect() as ws:
            self.hello(ws)
            ws.send(rp.client_session_start("media", Settings()))
            ws.send(rp.encode_audio(0, 0, np.zeros(1600, dtype=np.int16)))
            while True:
                m = rp.parse_server(ws.recv(timeout=WAIT))
                if m["type"] == "event" and m["name"] == "metrics":
                    load = self.server.current_load()
                    ws.send(json.dumps({"type": "session.stop"}))
                    break
        assert load is not None
        self.assertEqual(set(load), {"final_busy", "rtf", "backlog", "gpu"})
        self.assertEqual(load["backlog"], m["data"]["backlog"])
        self.assertIsNone(load["gpu"])  # 假元件不是 CUDA
        self.assertTrue(self.wait_gpu_released())
        self.assertIsNone(self.server.current_load())


class _Recorder:
    """收下 `Link.send` 的假連線（直接測 `_Session` 的送出）。"""

    def __init__(self) -> None:
        self.sent: list[str] = []

    def send(self, text: str) -> None:
        self.sent.append(text)


class _RunningPipeline:
    """只有 `state` 與 `metrics()` 的假 pipeline（測整台負荷的彙總）。"""

    state = "running"

    def __init__(self, metrics: PipelineMetrics) -> None:
        self._metrics = metrics

    def metrics(self) -> PipelineMetrics:
        return self._metrics


class SessionHelpers(RemoteServerCase):
    """開始／停止一場的小工具（沒有測試；給一對多的測試類別共用）。"""

    def start(self, who: Identity, mode: str = "media") -> ClientConnection:
        """連上、開始一場，等到 running；回傳連線（呼叫端負責關閉）。"""
        ws = self.connect(who)
        self.addCleanup(ws.close)
        self.hello(ws)
        ws.send(rp.client_session_start(mode, Settings()))  # type: ignore[arg-type]
        self.wait_state(ws, "running")
        return ws

    def wait_state(self, ws: ClientConnection, state: str) -> dict[str, Any]:
        while True:
            m = rp.parse_server(ws.recv(timeout=WAIT))
            if m["type"] == "status":
                self.assertNotEqual(m["state"], "error", m)
                if m["state"] == state:
                    return m

    def stop(self, ws: ClientConnection) -> None:
        ws.send(json.dumps({"type": "session.stop"}))
        self.wait_state(ws, "idle")

    def feed(self, ws: ClientConnection, audio: np.ndarray) -> None:
        chunk = 1600
        for seq, start in enumerate(range(0, len(audio), chunk)):
            ws.send(rp.encode_audio(seq, start, audio[start : start + chunk]))
        ws.send(rp.client_end_audio())

    def finals_until_idle(self, ws: ClientConnection) -> list[dict[str, Any]]:
        finals: list[dict[str, Any]] = []
        while True:
            m = rp.parse_server(ws.recv(timeout=WAIT))
            if (
                m["type"] == "event"
                and m["name"] == "subtitle"
                and m["data"]["is_final"]
                and m["data"]["original"]
            ):
                finals.append(m["data"])
            if m["type"] == "status" and m["state"] in ("idle", "error"):
                self.assertEqual(m["state"], "idle", m)
                return finals


class ManyComputersTest(SessionHelpers):
    """docs/specs/remote-compute.md「一對多」：多台電腦同時用一台運算主機（ADR 0008）。"""

    def test_two_computers_run_at_once_on_one_set_of_models(self) -> None:
        audio = _speech_track()
        first = self.start(self.client_id)
        second = self.start(self.other)
        self.feed(first, audio)
        self.feed(second, audio)
        self.assertTrue(self.finals_until_idle(first))
        self.assertTrue(self.finals_until_idle(second))
        # 模型只載入一次；兩場各自從它建自己的元件（真實實作是 with_options）
        self.assertEqual(self.components.loads, 1)
        self.assertEqual(self.components.builds, 2)
        first.close()
        second.close()
        self.assertTrue(self.wait_gpu_released())

    def test_the_models_and_gpu_are_released_after_the_last_computer(self) -> None:
        first = self.start(self.client_id)
        second = self.start(self.other)
        shared = self.components.shared[0]
        self.stop(first)
        first.close()
        # 中間一台離開不影響另一台：模型與 GPU 使用權都還在
        second.send(json.dumps({"type": "ping", "nonce": 9}))
        while rp.parse_server(second.recv(timeout=WAIT))["type"] != "pong":
            pass
        self.assertEqual(shared.closed, 0)
        self.assertTrue(self.gate.held)
        self.assertEqual(self.server.session_models(), shared.models)
        self.stop(second)
        second.close()
        self.assertTrue(self.wait_gpu_released())
        self.assertEqual(shared.closed, 1)
        self.assertEqual(self.server.session_models(), ())

    def test_a_computer_beyond_the_limit_is_busy_and_waiting_sessions_count(
        self,
    ) -> None:
        self.limit(2)
        first = self.start(self.client_id)
        # 第二台斷線（沒有 FIN）：它的 session 保留等續接，仍佔名額
        second = self.start(self.other)
        sock = second.socket
        sock.shutdown(2)
        for _ in range(200):
            states = {p.spki: p.state for p in self.server.peers()}
            if states.get(self.other.spki) == "waiting_resume":
                break
            threading.Event().wait(0.05)
        self.assertEqual(states.get(self.other.spki), "waiting_resume")
        with self.connect(self.third) as third:
            reply = self.hello(third)
        self.assertEqual(reply["type"], "busy")
        self.assertEqual(reply["reason"], server_module.FULL_REASON)
        self.stop(first)

    def test_a_second_session_waits_for_the_same_load(self) -> None:
        release = threading.Event()
        self.components.gate = release
        self.addCleanup(release.set)
        first = self.connect(self.client_id)
        self.addCleanup(first.close)
        self.hello(first)
        first.send(rp.client_session_start("media", Settings()))
        self.assertTrue(self.components.loading.wait(WAIT))
        second = self.connect(self.other)
        self.addCleanup(second.close)
        self.hello(second)
        second.send(rp.client_session_start("media", Settings()))
        threading.Event().wait(0.3)  # 讓第二場也進入等待
        # 第一台在載入中停止：第二台還在等，載入照常完成、交給它
        first.send(json.dumps({"type": "session.stop"}))
        self.wait_state(first, "idle")
        release.set()
        self.wait_state(second, "running")
        self.assertEqual(self.components.loads, 1)
        self.assertEqual(self.components.builds, 1)
        self.stop(second)

    def test_the_gpu_stays_taken_until_an_abandoned_load_is_closed(self) -> None:
        # 載入中唯一的一場停止、連線也斷了：載入本身不能中斷，模型還在顯示卡上載入，
        # 這時歸還 GPU 使用權會讓這台自己的字幕同時載入另一份（審查：_release_if_idle）
        release = threading.Event()
        self.components.gate = release
        self.addCleanup(release.set)
        ws = self.connect(self.client_id)
        self.addCleanup(ws.close)
        self.hello(ws)
        ws.send(rp.client_session_start("media", Settings()))
        self.assertTrue(self.components.loading.wait(WAIT))
        ws.send(json.dumps({"type": "session.stop"}))
        self.wait_state(ws, "idle")
        ws.close()
        threading.Event().wait(0.5)
        self.assertTrue(self.gate.held)
        release.set()
        self.assertTrue(self.wait_gpu_released())
        self.assertEqual(self.components.shared[0].closed, 1)

    def test_a_new_session_after_one_ended_by_itself_releases_the_old_one(
        self,
    ) -> None:
        # 上一場自己結束（音訊送完、pipeline 回 idle）後同一條連線再開一場：舊的那場的元件與
        # 共用模型的名額要先放掉，否則最後一台離開時模型也不會關閉
        audio = _speech_track()
        ws = self.start(self.client_id)
        self.feed(ws, audio)
        self.finals_until_idle(ws)
        shared = self.components.shared[0]
        ws.send(rp.client_session_start("media", Settings()))  # type: ignore[arg-type]
        self.wait_state(ws, "running")
        self.stop(ws)
        ws.close()
        self.assertTrue(self.wait_gpu_released())
        self.assertEqual(shared.closed, 1)

    def test_a_failed_load_reaches_every_waiting_session(self) -> None:
        release = threading.Event()
        self.components.gate = release
        self.components.fail_load = RuntimeError("out of memory")
        self.addCleanup(release.set)
        sockets = []
        for who in (self.client_id, self.other):
            ws = self.connect(who)
            self.addCleanup(ws.close)
            self.hello(ws)
            ws.send(rp.client_session_start("media", Settings()))
            sockets.append(ws)
        self.assertTrue(self.components.loading.wait(WAIT))
        threading.Event().wait(0.3)
        with self.assertLogs("kikitori.remote.server", "ERROR"):
            release.set()
            errors = []
            for ws in sockets:
                while True:
                    m = rp.parse_server(ws.recv(timeout=WAIT))
                    if m["type"] == "status" and m["state"] == "error":
                        errors.append((m["code"], m["detail"]))
                        break
        self.assertEqual(len(set(errors)), 1)
        self.assertEqual(errors[0][0], "load_error")
        self.assertEqual(self.components.loads, 1)
        # 下一場重新載入
        self.components.fail_load = None
        for ws in sockets:
            ws.close()
        self.assertTrue(self.wait_gpu_released())
        again = self.start(self.client_id)
        self.assertEqual(self.components.loads, 2)
        self.stop(again)

    def test_welcome_counts_the_computers(self) -> None:
        first = self.connect(self.client_id)
        self.addCleanup(first.close)
        self.assertEqual(
            self.hello(first)["serving"], {"computers": 1, "others": 0, "max": 4}
        )
        second = self.connect(self.other)
        self.addCleanup(second.close)
        self.assertEqual(
            self.hello(second)["serving"], {"computers": 2, "others": 1, "max": 4}
        )
        # probe 不佔名額：問的那台不在裡面，others 就是全部
        with self.connect(self.third) as probe:
            probe.send(rp.client_hello("0.3.1", "probe"))
            welcome = rp.parse_server(probe.recv(timeout=WAIT))
        self.assertEqual(welcome["serving"], {"computers": 2, "others": 2, "max": 4})
        # 正在用的那台 probe：自己不算在 others
        with self.connect(self.client_id) as probe:
            probe.send(rp.client_hello("0.3.1", "probe"))
            welcome = rp.parse_server(probe.recv(timeout=WAIT))
        self.assertEqual(welcome["serving"], {"computers": 2, "others": 1, "max": 4})
        self.assertEqual(len(self.server.peers()), 2)

    def test_disconnecting_one_computer_leaves_the_others(self) -> None:
        first = self.start(self.client_id)
        second = self.start(self.other)
        self.assertTrue(self.server.disconnect(self.client_id.spki))
        with self.assertRaises(ConnectionClosed):
            while True:
                first.recv(timeout=WAIT)
        second.send(json.dumps({"type": "ping", "nonce": 5}))
        while rp.parse_server(second.recv(timeout=WAIT))["type"] != "pong":
            pass
        self.assertEqual(self.wait_peer_spkis([self.other.spki]), [self.other.spki])
        self.assertTrue(self.gate.held)
        self.assertFalse(self.server.disconnect(self.client_id.spki))
        # 不指定：全部斷開
        self.assertTrue(self.server.disconnect())
        self.assertTrue(self.wait_gpu_released())

    def test_overlapping_sessions_do_not_record_speed(self) -> None:
        saved: list[int] = []

        class Recorder:
            def observe(self, metrics: Any) -> None:
                pass

            def save(self) -> None:
                saved.append(1)

        self.server._speed = SpeedStore(Path(self._testMethodName) / "speed.json")
        with mock.patch.object(
            server_module, "speed_recorder_for", lambda *a: Recorder()
        ):
            first = self.start(self.client_id)
            second = self.start(self.other)
            self.stop(first)
            self.stop(second)
            first.close()
            second.close()
            self.assertTrue(self.wait_gpu_released())
            self.assertEqual(saved, [])
            # 自己一台跑的那場照常記
            alone = self.start(self.client_id)
            self.stop(alone)
            alone.close()
            self.assertTrue(self.wait_gpu_released())
        self.assertEqual(saved, [1])

    def test_metrics_carry_the_whole_hosts_final_busy(self) -> None:
        a = server_module._Session(1, "media", b"a")
        b = server_module._Session(2, "media", b"b")
        out = _Recorder()
        a.attach(out)  # type: ignore[arg-type]
        with self.server._lock:
            self.server._sessions = {b"a": a, b"b": b}
        b.final_busy = 0.5
        self.server._send_metrics(a, "metrics", {"final_busy": 0.3, "backlog": 2})
        sent = json.loads(out.sent[-1])["data"]
        self.assertEqual(sent["final_busy"], 0.8)
        self.assertEqual(sent["backlog"], 2)  # backlog 維持自己的
        self.assertEqual(a.final_busy, 0.3)
        # 加總上限 1；已結束的場次不算
        b.final_busy = 0.9
        self.server._send_metrics(a, "metrics", {"final_busy": 0.3, "backlog": 0})
        self.assertEqual(json.loads(out.sent[-1])["data"]["final_busy"], 1.0)
        b.ended.set()
        self.server._send_metrics(a, "metrics", {"final_busy": 0.3, "backlog": 0})
        self.assertEqual(json.loads(out.sent[-1])["data"]["final_busy"], 0.3)
        self.server._send_metrics(a, "metrics", {"final_busy": None, "backlog": 0})
        self.assertIsNone(json.loads(out.sent[-1])["data"]["final_busy"])
        with self.server._lock:
            self.server._sessions = {}

    def test_current_load_sums_busy_and_takes_the_worst_rtf_and_backlog(self) -> None:
        a = server_module._Session(1, "media", b"a")
        b = server_module._Session(2, "media", b"b")
        a.pipeline = _RunningPipeline(  # type: ignore[assignment]
            PipelineMetrics(-20.0, 1, None, final_busy=0.4, rtf=0.2)
        )
        b.pipeline = _RunningPipeline(  # type: ignore[assignment]
            PipelineMetrics(-20.0, 3, None, final_busy=0.3, rtf=0.5)
        )
        b.gpu = {"name": "GPU", "vram_used_mb": 1, "vram_total_mb": 2, "util_pct": 3}
        with self.server._lock:
            self.server._sessions = {b"a": a, b"b": b}
        load = self.server.current_load()
        with self.server._lock:
            self.server._sessions = {}
        self.assertEqual(
            load, {"final_busy": 0.7, "rtf": 0.5, "backlog": 3, "gpu": b.gpu}
        )


class SetModelsWhileServingTest(ManageCase, SessionHelpers):
    """「一對多」第 3 點：別台在用時不能換模型；只有自己在用時可以。"""

    def test_refused_while_another_computer_uses_the_models(self) -> None:
        first = self.start(self.client_id)
        replies, _ = self.manage(
            rp.client_set_models({"final_model": "base"}, {}), self.other
        )
        self.assertEqual(
            [(r["type"], r.get("code"), r.get("detail")) for r in replies],
            [("host.error", "settings_error", server_module.OTHERS_USING_DETAIL)],
        )
        self.assertEqual(self.manager.calls, [])
        # 正在用的那台自己可以換（下一場生效）
        replies, _ = self.manage(rp.client_set_models({"final_model": "base"}, {}))
        self.assertEqual(replies[0]["type"], "host.updated")
        self.assertEqual(self.manager.calls, [("A", {"final_model": "base"}, {})])
        self.stop(first)


class SourceAddressTest(unittest.TestCase):
    def test_private_and_tailscale_addresses_only(self) -> None:
        for ok in (
            "127.0.0.1",
            "192.168.1.5",
            "10.0.0.2",
            "172.16.4.1",
            "100.88.94.10",
            "fd7a:115c:a1e0::1",
            "fe80::1%eth0",
            "::ffff:192.168.1.5",
        ):
            with self.subTest(ok=ok):
                self.assertTrue(is_allowed_source(ok))
        for bad in ("8.8.8.8", "1.1.1.1", "2001:4860:4860::8888", "not-an-ip", ""):
            with self.subTest(bad=bad):
                self.assertFalse(is_allowed_source(bad))


if __name__ == "__main__":
    unittest.main()
