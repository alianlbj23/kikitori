"""引擎的 `remote.*` 方法（docs/specs/remote-compute.md「T13 契約」）。

一個行程只能有一個設定資料夾，所以每個測試只跑一個引擎，另一台電腦用 `kikitori.remote` 直接扮演：

- 這台是運算主機（B）：開伺服器、開配對窗口、輸入 A 的數字；A 連進來跑一場時，本機
  `session.start` 回 `session_active`、刪除使用中的模型回 `model_in_use`；斷開、移除配對。
- 這台是 A：連到 B 的配對埠、確認、記下 B；錯誤路徑。
"""

import dataclasses
import json
import os
import queue
import socket
import tempfile
import threading
import time
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from kikitori import storage
from kikitori.asr.registry import MODELS
from kikitori.capture import ArraySource
from kikitori.config import Settings, SettingsStore
from kikitori.engine import remote_service
from kikitori.engine.io import MessageWriter
from kikitori.engine.server import EngineServer
from kikitori.engine.services import TranslationServerState
from kikitori.engine.testing import (
    ENDLESS_DEVICE,
    FAKE_BROKEN_PULL,
    _speech_track,
    fake_services,
)
from kikitori.remote import pair_net as pn
from kikitori.remote.client import (
    HostDownload,
    RemoteClientSession,
    RemoteError,
    probe_host_info,
    set_host_models,
)
from kikitori.remote.identity import load_or_create_identity
from kikitori.remote.manage import (
    DOWNLOAD_FAILED_DETAIL,
    PULL_UNSUPPORTED_DETAIL,
    SETTINGS_INVALID_DETAIL,
    SETTINGS_SAVE_DETAIL,
    STORAGE_UNAVAILABLE_DETAIL,
    HostManageError,
)
from kikitori.remote.pairing import TrustStore
from kikitori.remote.paths import compute_dir, servers_path

WAIT = 20.0


def free_port_pair() -> int:
    """回傳一個主埠，它與「主埠＋1」（配對埠）目前都沒人用。"""
    for _ in range(50):
        with socket.socket() as a:
            a.bind(("127.0.0.1", 0))
            port = int(a.getsockname()[1])
        if port >= 65534:
            continue
        try:
            with socket.socket() as b:
                b.bind(("127.0.0.1", port + 1))
        except OSError:
            continue
        return port
    raise RuntimeError("no free port pair")


class Sink:
    def __init__(self) -> None:
        self.messages: list[dict[str, Any]] = []
        self.cond = threading.Condition()
        self.buffer = b""

    def write(self, data: bytes) -> int:
        with self.cond:
            self.buffer += data
            *lines, self.buffer = self.buffer.split(b"\n")
            self.messages.extend(json.loads(line) for line in lines if line)
            self.cond.notify_all()
        return len(data)

    def flush(self) -> None:
        pass

    def wait(self, predicate: Any) -> dict[str, Any]:
        found: list[dict[str, Any]] = []

        def seen() -> bool:
            found[:] = [m for m in self.messages if predicate(m)]
            return bool(found)

        with self.cond:
            if not self.cond.wait_for(seen, WAIT):
                raise AssertionError("message not seen")
        return found[0]

    def remote_event(self, **match: Any) -> dict[str, Any]:
        return self.wait(
            lambda m: (
                m.get("event") == "remote"
                and all(m["data"].get(k) == v for k, v in match.items())
            )
        )["data"]


class EngineCase(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        env = mock.patch.dict(
            os.environ, {"KIKITORI_CONFIG_DIR": str(self.root / "me")}
        )
        env.start()
        self.addCleanup(env.stop)
        self.services = fake_services()
        self.services.settings_store.load()
        self.sink = Sink()
        self.engine = EngineServer(
            dataclasses.replace(self.services),
            MessageWriter(self.sink),  # type: ignore[arg-type]
            version="0.3.1",
            metrics_interval=0.2,
        )
        self.addCleanup(self.engine.close)
        self.next_id = 0

    def call(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        """送一個請求並等它的回應（`result` 或 `error`）。"""
        self.next_id += 1
        request_id = self.next_id
        message: dict[str, Any] = {"id": request_id, "method": method}
        if params is not None:
            message["params"] = params
        self.engine.handle_line(json.dumps(message).encode())
        return self.sink.wait(lambda m: m.get("id") == request_id)

    def ok(self, method: str, params: dict[str, Any] | None = None) -> Any:
        reply = self.call(method, params)
        self.assertIn("result", reply, reply)
        return reply["result"]

    def error(self, method: str, params: dict[str, Any] | None = None) -> str:
        reply = self.call(method, params)
        self.assertIn("error", reply, reply)
        return str(reply["error"]["code"])


class ComputeHostTest(EngineCase):
    """這台引擎是運算主機（B）。"""

    def start_server(self) -> int:
        port = free_port_pair()
        status = self.ok(
            "remote.server_set",
            {"enabled": True, "listen_host": "127.0.0.1", "port": port},
        )
        self.assertTrue(status["server"]["listening"])
        self.sink.remote_event(kind="server", listening=True)
        return port

    def pair_a(self, port: int) -> Any:
        """開配對窗口，讓另一台（A）來配對，在這台輸入 A 顯示的數字。"""
        a_id = load_or_create_identity(self.root / "a")
        a_servers = TrustStore(self.root / "a" / "servers.json")
        self.ok("remote.pair_open")
        self.sink.remote_event(kind="pairing", role="server", state="waiting")
        a_updates: queue.Queue[pn.PairingUpdate] = queue.Queue()
        client = pn.PairingClient(
            identity=a_id,
            trust=a_servers,
            name="Living room PC",
            host="127.0.0.1",
            port=pn.pairing_port(port),
            on_update=a_updates.put,
        )
        client.start()
        while (shown := a_updates.get(timeout=WAIT)).state != "show_digits":
            pass
        asking = self.sink.remote_event(kind="pairing", state="enter_digits")
        self.assertEqual(asking["peer_name"], "Living room PC")
        self.assertIsNone(asking["digits"])  # B 不顯示自己的數字
        assert shown.digits is not None
        # 全形與空白也可以（日文輸入法）
        wide = "".join(chr(ord(c) + 0xFEE0) for c in shown.digits)
        self.ok("remote.pair_confirm", {"digits": wide[:3] + " " + wide[3:]})
        self.sink.remote_event(kind="pairing", role="server", state="done")
        while a_updates.get(timeout=WAIT).state != "confirm":
            pass
        client.confirm(True)
        self.assertTrue(client.join(WAIT))
        return a_id, a_servers

    def test_status_before_anything(self) -> None:
        status = self.ok("remote.status")
        self.assertIsNotNone(status["identity"]["fingerprint"])
        self.assertFalse(status["server"]["listening"])
        self.assertEqual((status["peers"], status["servers"]), ([], []))
        self.assertIsNone(status["pairing"])

    def test_enabling_needs_a_listen_address(self) -> None:
        self.assertEqual(
            self.error("remote.server_set", {"enabled": True}), "remote_no_listen_host"
        )
        self.assertEqual(self.error("remote.pair_open"), "remote_no_listen_host")
        self.assertEqual(
            self.error("remote.server_set", {"enabled": "yes"}), "invalid_params"
        )
        self.assertEqual(
            self.error(
                "remote.server_set", {"enabled": True, "listen_host": "gpu-box"}
            ),
            "invalid_settings",
        )

    def test_port_in_use(self) -> None:
        with socket.socket() as busy:
            busy.bind(("127.0.0.1", 0))
            busy.listen()
            port = busy.getsockname()[1]
            code = self.error(
                "remote.server_set",
                {"enabled": True, "listen_host": "127.0.0.1", "port": port},
            )
        self.assertEqual(code, "remote_port_in_use")
        self.assertIsNotNone(self.ok("remote.status")["server"]["error"])

    def test_pair_then_serve_a_session_and_share_the_gpu(self) -> None:
        port = self.start_server()
        a_id, a_servers = self.pair_a(port)
        status = self.ok("remote.status")
        self.assertEqual([p["name"] for p in status["peers"]], ["Living room PC"])
        self.assertIsNone(status["pairing"])
        # A 連進來跑一場（剛配對完，不必重新啟動伺服器）
        ended = threading.Event()
        session = RemoteClientSession(
            identity=a_id,
            servers=a_servers,
            host="127.0.0.1",
            port=port,
            app_version="0.3.1",
            mode="media",
            settings=Settings(),
            on_status=lambda state, *_: (
                ended.set() if state in ("idle", "error") else None
            ),
            on_event=lambda *_: None,
            capture_code=str,
        )
        self.addCleanup(session.stop, 5.0)
        session.connect()
        session.start(ArraySource(_speech_track(), chunk_samples=800, realtime=True))
        self.sink.wait(
            lambda m: (
                m.get("event") == "remote"
                and [p["state"] for p in m["data"].get("peers", [])] == ["connected"]
            )
        )
        # 同一張 GPU：替 A 運算時這台不能自己開始字幕，A 用的模型也不能刪
        self.assertEqual(
            self.error("session.start", {"mode": "media", "device_id": ENDLESS_DEVICE}),
            "session_active",
        )
        model = self.services.settings_store.get().asr.final_model
        self.assertEqual(self.error("models.delete", {"model": model}), "model_in_use")
        # 有電腦正在用這台：不重建身分（會把它斷掉），要先斷開或等它結束
        self.assertEqual(self.error("remote.identity_reset"), "session_active")
        self.assertEqual(
            [p["name"] for p in self.ok("remote.status")["server"]["peers"]],
            ["Living room PC"],
        )
        self.assertTrue(ended.wait(WAIT))
        session.stop(5.0)
        # A 離開後 GPU 歸還：這台可以自己開始（收拾是非同步的，重試一下）
        for _ in range(int(WAIT / 0.05)):
            reply = self.call(
                "session.start", {"mode": "media", "device_id": ENDLESS_DEVICE}
            )
            if "result" in reply:
                break
            threading.Event().wait(0.05)
        self.assertIn("result", reply, reply)
        self.ok("session.stop")

    def test_server_port_is_the_listen_port_and_serving_computes_here(self) -> None:
        # 連別台用 compute.port、被別台連用 compute.listen_port；當運算主機時這台自己用就是本機運算
        self.ok(
            "settings.set",
            {"compute": {"mode": "remote", "host": "gpu-box", "port": 50000}},
        )
        port = self.start_server()
        compute = self.services.settings_store.get().compute
        self.assertEqual(
            (compute.port, compute.listen_port, compute.mode), (50000, port, "local")
        )
        self.assertEqual(self.ok("remote.status")["server"]["port"], port)
        # 關掉提供運算不改 mode
        self.ok("remote.server_set", {"enabled": False})
        self.assertEqual(self.services.settings_store.get().compute.mode, "local")

    def test_identity_reset_forgets_every_pairing(self) -> None:
        port = self.start_server()
        a_id, _ = self.pair_a(port)
        # 這台當 A 時配對過的運算主機（直接寫清單）
        TrustStore(servers_path()).add(a_id.cert_path.read_bytes(), "GPU box")
        before = self.ok("remote.status")
        self.assertEqual((len(before["peers"]), len(before["servers"])), (1, 1))
        self.assertEqual(
            self.error("remote.identity_reset", {"keep": True}), "invalid_params"
        )
        status = self.ok("remote.identity_reset")
        self.assertNotEqual(
            status["identity"]["fingerprint"], before["identity"]["fingerprint"]
        )
        self.assertEqual((status["peers"], status["servers"]), ([], []))
        self.assertTrue(status["server"]["listening"])  # 原本開著：用新身分繼續監聽
        self.sink.remote_event(kind="server", listening=True)

    def test_identity_reset_repairs_a_damaged_identity(self) -> None:
        self.ok("remote.status")
        (compute_dir() / "identity.crt").write_text("garbage", encoding="utf-8")
        with mock.patch.object(self.engine._remote, "_identity", None):
            damaged = self.ok("remote.status")
        self.assertIsNone(damaged["identity"])
        self.assertIsNotNone(damaged["identity_error"])
        status = self.ok("remote.identity_reset")
        self.assertIsNotNone(status["identity"])
        self.assertIsNone(status["identity_error"])
        self.assertFalse(status["server"]["listening"])

    def test_identity_reset_keeps_the_identity_when_the_lists_cannot_be_cleared(
        self,
    ) -> None:
        # 先清配對清單、再換身分：清單清不掉時身分還是原本的，可以安全重試
        before = self.ok("remote.status")["identity"]["fingerprint"]
        with mock.patch.object(
            TrustStore, "clear", side_effect=PermissionError("locked")
        ):
            self.assertEqual(self.error("remote.identity_reset"), "settings_io_error")
        self.assertEqual(self.ok("remote.status")["identity"]["fingerprint"], before)

    def test_an_unreadable_identity_folder_does_not_break_the_engine(self) -> None:
        # OSError（權限、防毒鎖檔）與損毀一樣回報在 identity_error，不讓 remote.status 或
        # 引擎啟動失敗（否則連本機字幕都不能用，也走不到「重建身分」）
        self.ok(
            "settings.set",
            {"compute": {"listen_host": "127.0.0.1", "server_enabled": True}},
        )
        with mock.patch(
            "kikitori.engine.remote_service.load_or_create_identity",
            side_effect=PermissionError("access denied"),
        ):
            status = self.ok("remote.status")
            self.engine._remote.start_if_enabled()
        self.assertIsNone(status["identity"])
        self.assertIn("access denied", status["identity_error"])
        self.assertFalse(self.ok("remote.status")["server"]["listening"])

    def test_listen_address_must_be_private_or_tailscale(self) -> None:
        # 威脅模型：不綁所有介面、不綁公用位址（引擎自己擋，不只靠介面）
        for host in ("0.0.0.0", "::", "8.8.8.8"):
            with self.subTest(host=host):
                self.assertEqual(
                    self.error(
                        "remote.server_set", {"enabled": True, "listen_host": host}
                    ),
                    "invalid_params",
                )
        self.assertEqual(self.services.settings_store.get().compute.listen_host, "")

    def test_serving_cannot_start_during_a_remote_session(self) -> None:
        # 遠端字幕進行中把 mode 改成 local 會讓畫面與正在跑的 session 不一致
        self.ok("settings.set", {"compute": {"mode": "remote", "host": "gpu-box"}})
        with mock.patch.object(self.engine, "_session", object()):
            self.assertEqual(
                self.error(
                    "remote.server_set", {"enabled": True, "listen_host": "127.0.0.1"}
                ),
                "session_active",
            )
        self.assertEqual(self.services.settings_store.get().compute.mode, "remote")

    def test_identity_reset_waits_for_the_session_to_end(self) -> None:
        self.ok("session.start", {"mode": "media", "device_id": ENDLESS_DEVICE})
        self.assertEqual(self.error("remote.identity_reset"), "session_active")
        self.ok("session.stop")

    def test_disconnect_one_computer_by_fingerprint(self) -> None:
        # 「一對多」：remote.disconnect {fingerprint} 只斷那一台；不帶時全部斷開
        port = self.start_server()
        a_id, a_servers = self.pair_a(port)
        session = RemoteClientSession(
            identity=a_id,
            servers=a_servers,
            host="127.0.0.1",
            port=port,
            app_version="0.3.1",
            mode="media",
            settings=Settings(),
            on_status=lambda *_: None,
            on_event=lambda *_: None,
            capture_code=str,
        )
        self.addCleanup(session.stop, 5.0)
        session.connect()
        self.sink.wait(
            lambda m: (
                m.get("event") == "remote"
                and m["data"]["kind"] == "server"
                and len(m["data"]["peers"]) == 1
            )
        )
        peers = self.ok("remote.status")["server"]["peers"]
        self.assertEqual([p["state"] for p in peers], ["connected"])
        self.assertEqual(
            self.ok("remote.disconnect", {"fingerprint": "0000 0000"}),
            {"disconnected": False},
        )
        self.assertEqual(
            self.ok("remote.disconnect", {"fingerprint": peers[0]["fingerprint"]}),
            {"disconnected": True},
        )
        for _ in range(int(WAIT / 0.05)):
            if not self.ok("remote.status")["server"]["peers"]:
                break
            threading.Event().wait(0.05)
        self.assertEqual(self.ok("remote.status")["server"]["peers"], [])
        self.assertEqual(self.ok("remote.disconnect"), {"disconnected": False})
        for bad in ("ABCD", "0000-0000", 5, ""):
            with self.subTest(bad=bad):
                self.assertEqual(
                    self.error("remote.disconnect", {"fingerprint": bad}),
                    "invalid_params",
                )
        self.assertEqual(
            self.error("remote.disconnect", {"spki": "00"}), "invalid_params"
        )

    def test_disconnect_and_unpair(self) -> None:
        port = self.start_server()
        a_id, _ = self.pair_a(port)
        self.assertEqual(self.ok("remote.disconnect"), {"disconnected": False})
        spki = a_id.spki.hex()
        status = self.ok("remote.unpair", {"spki": spki, "role": "peer"})
        self.assertEqual(status["peers"], [])
        self.assertEqual(
            self.error("remote.unpair", {"spki": spki, "role": "peer"}),
            "remote_not_found",
        )
        self.assertEqual(
            self.error("remote.unpair", {"spki": "zz", "role": "peer"}),
            "invalid_params",
        )
        self.assertEqual(
            self.error("remote.unpair", {"spki": spki, "role": "admin"}),
            "invalid_params",
        )
        status = self.ok("remote.server_set", {"enabled": False})
        self.assertFalse(status["server"]["listening"])
        self.assertFalse(self.services.settings_store.get().compute.server_enabled)

    def test_cancel_pairing_and_busy(self) -> None:
        self.start_server()
        self.ok("remote.pair_open")
        self.assertEqual(self.error("remote.pair_open"), "remote_pairing_busy")
        self.assertEqual(
            self.error("remote.pair_confirm", {"digits": "12"}), "invalid_params"
        )
        self.ok("remote.pair_cancel")
        failed = self.sink.remote_event(kind="pairing", state="failed")
        self.assertEqual(failed["code"], "cancelled")
        self.assertEqual(
            self.error("remote.pair_confirm", {"digits": "123456"}),
            "remote_pairing_closed",
        )

    def test_a_paired_computer_sees_this_computers_capabilities(self) -> None:
        # compute-capacity 二：這台當運算主機時，用引擎的硬體偵測與模型清單回報能力
        port = self.start_server()
        a_id, a_servers = self.pair_a(port)
        host = probe_host_info(
            identity=a_id,
            servers=a_servers,
            host="127.0.0.1",
            port=port,
            app_version="0.3.1",
        )
        assert host is not None
        settings = self.services.settings_store.get()
        asr, translation = settings.asr, settings.translation
        self.assertEqual(
            host["current"],
            {
                "fast": asr.fast_model,
                "final": asr.final_model,
                "translation": {
                    "fast": translation.fast_model,
                    "final": translation.final_model,
                },
            },
        )
        # compute-capacity 七：這台的翻譯伺服器已安裝的模型（假伺服器）
        self.assertEqual(host["translation_models"], ["qwen3.5:4b"])
        # host-translation-download：還沒安裝的內建翻譯模型，假伺服器是 Ollama（能下載）
        catalog = host["translation_catalog"]
        self.assertEqual(catalog["pull"], "ok")
        names = [m["name"] for m in catalog["models"]]
        self.assertIn("qwen3.5:9b", names)
        self.assertNotIn("qwen3.5:4b", names)
        models = {m["id"]: m for m in host["models"]}
        self.assertEqual(set(models), set(MODELS))
        # 假的模型清單：base、small、large-v3-turbo 已下載
        downloaded = {
            m.id for m in self.services.models.asr_models() if m.downloaded
        } & set(MODELS)
        self.assertEqual({k for k, m in models.items() if m["downloaded"]}, downloaded)
        # 只是查詢：沒有佔用這台
        self.assertEqual(self.ok("remote.status")["server"]["peers"], [])
        self.assertEqual(
            self.error("remote.host_info"), "remote_not_configured"
        )  # 這台自己沒有設定要連的運算主機


class ManagedHostTest(EngineCase):
    """這台是運算主機（B），另一台（A）改這台的模型、請這台下載（compute-capacity 七）。"""

    start_server = ComputeHostTest.start_server
    pair_a = ComputeHostTest.pair_a

    def setUp(self) -> None:
        super().setUp()
        self.port = self.start_server()
        self.a_id, self.a_servers = self.pair_a(self.port)

    def a_options(self) -> dict[str, Any]:
        return {
            "identity": self.a_id,
            "servers": self.a_servers,
            "host": "127.0.0.1",
            "port": self.port,
            "app_version": "0.3.1",
        }

    def test_another_computer_changes_this_computers_models(self) -> None:
        host = set_host_models(
            asr={"final_model": "large-v3-turbo"},
            translation={"final_model": "qwen3.5:4b"},
            **self.a_options(),
        )
        settings = self.services.settings_store.get()
        self.assertEqual(settings.asr.final_model, "large-v3-turbo")
        changed = self.sink.remote_event(kind="host_changed")
        self.assertEqual(
            changed,
            {
                "kind": "host_changed",
                "by": "Living room PC",
                "asr": {"fast": settings.asr.fast_model, "final": "large-v3-turbo"},
                "translation": {
                    "fast": settings.translation.fast_model,
                    "final": "qwen3.5:4b",
                },
            },
        )
        # 回覆的能力是套用後的（介面據此顯示目前組合會不會超出負荷）
        assert host is not None
        self.assertEqual(host["current"]["final"], "large-v3-turbo")
        self.assertEqual(host["translation_models"], ["qwen3.5:4b"])
        self.assertTrue(all(m["fit"] is not None for m in host["models"]))
        # 寫進設定檔（持久），不是只改記憶體裡的
        saved = json.loads(
            self.services.settings_store.path.read_text(encoding="utf-8")
        )
        self.assertEqual(saved["asr"]["final_model"], "large-v3-turbo")

    def test_refused_changes_leave_the_settings_alone(self) -> None:
        before = self.services.settings_store.get()
        for asr, translation, code in (
            ({"final_model": "medium"}, {}, "remote_model_not_downloaded"),
            ({}, {"final_model": "qwen3.5:9b"}, "remote_translation_model_missing"),
        ):
            with self.subTest(code=code), self.assertRaises(RemoteError) as ctx:
                set_host_models(asr=asr, translation=translation, **self.a_options())
            self.assertEqual(ctx.exception.code, code)
        self.assertEqual(self.services.settings_store.get(), before)
        self.assertFalse(
            any(
                m.get("event") == "remote" and m["data"]["kind"] == "host_changed"
                for m in self.sink.messages
            )
        )

    def slow_downloads(self) -> threading.Event:
        """讓這台的下載停在一半，直到回傳的事件被設定。"""
        release = threading.Event()
        catalog = self.services.models
        real = catalog.download

        def slow(model: str, progress: Any, cancel: threading.Event) -> None:
            progress(1, 4)
            release.wait(WAIT)
            real(model, progress, cancel)

        patcher = mock.patch.object(catalog, "download", side_effect=slow)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(release.set)
        catalog._downloaded["medium"] = False  # type: ignore[attr-defined]
        return release

    def test_the_download_shows_here_and_reaches_the_other_computer(self) -> None:
        release = self.slow_downloads()
        download = HostDownload(model="medium", **self.a_options())
        self.addCleanup(download.cancel)
        download.start()
        seen: list[dict[str, Any]] = []
        follower = threading.Thread(target=download.follow, args=(seen.append,))
        follower.start()
        # 同一個模型已在下載：第二個請求被拒
        with self.assertRaises(RemoteError) as ctx:
            HostDownload(model="medium", **self.a_options()).start()
        self.assertEqual(ctx.exception.code, "remote_download_in_progress")
        release.set()
        follower.join(WAIT)
        self.assertEqual(seen[-1]["state"], "done", seen)
        # 這台的介面也收到同一個下載的進度（走 models.download 的機制）
        done = self.sink.wait(
            lambda m: (
                m.get("event") == "download_progress"
                and m["data"]["model"] == "medium"
                and m["data"]["state"] == "done"
            )
        )
        self.assertEqual(done["data"]["kind"], "asr")
        self.assertTrue(
            any(
                m.id == "medium" and m.downloaded
                for m in self.services.models.asr_models()
            )
        )

    def test_the_download_goes_on_after_the_other_computer_leaves(self) -> None:
        release = self.slow_downloads()
        download = HostDownload(model="medium", **self.a_options())
        download.start()
        download.cancel()  # A 關掉視窗或斷線
        release.set()
        self.sink.wait(
            lambda m: (
                m.get("event") == "download_progress"
                and m["data"]["model"] == "medium"
                and m["data"]["state"] == "done"
            )
        )
        # 管理連線沒有佔 GPU：這台照樣能自己開始字幕
        self.ok("session.start", {"mode": "media", "device_id": ENDLESS_DEVICE})
        self.ok("session.stop")


class ManagedTranslationPullTest(ManagedHostTest):
    """host-translation-download：別台請這台的翻譯伺服器下載內建清單裡的翻譯模型。"""

    def pull(self, model: str) -> HostDownload:
        download = HostDownload(model=model, kind="translation", **self.a_options())
        self.addCleanup(download.cancel)
        return download

    def test_the_pull_shows_here_and_the_model_becomes_choosable(self) -> None:
        download = self.pull("qwen3.5:9b")
        download.start()
        seen: list[dict[str, Any]] = []
        download.follow(seen.append)
        self.assertEqual(seen[-1]["state"], "done", seen)
        # 這台的介面收到同一個下載（走 models.pull_translation 的登記）
        done = self.sink.wait(
            lambda m: (
                m.get("event") == "download_progress"
                and m["data"]["model"] == "qwen3.5:9b"
                and m["data"]["state"] == "done"
            )
        )
        self.assertEqual(done["data"]["kind"], "translation")
        # 能力快取已清：那台馬上看得到新模型，而且可以選用
        host = probe_host_info(**self.a_options())
        assert host is not None
        self.assertIn("qwen3.5:9b", host["translation_models"])
        self.assertNotIn(
            "qwen3.5:9b", [m["name"] for m in host["translation_catalog"]["models"]]
        )
        set_host_models(
            asr={}, translation={"final_model": "qwen3.5:9b"}, **self.a_options()
        )
        self.assertEqual(
            self.services.settings_store.get().translation.final_model, "qwen3.5:9b"
        )

    def test_translation_server_problems_are_reported(self) -> None:
        translation = self.services.translation_models
        for state, code in (
            (
                TranslationServerState(False, False, None, "connection refused"),
                "remote_translation_server_unreachable",
            ),
            (
                TranslationServerState(True, False, None, "HTTP 401", auth_failed=True),
                "remote_translation_server_auth_failed",
            ),
            (
                TranslationServerState(True, False, None, "HTTP 404 from /api/version"),
                "remote_pull_unsupported",
            ),
        ):
            with (
                self.subTest(code=code),
                mock.patch.object(translation, "server_state", return_value=state),
                self.assertRaises(RemoteError) as ctx,
            ):
                self.pull("qwen3.5:9b").start()
            self.assertEqual(ctx.exception.code, code)
        # 沒有開始任何下載
        self.assertFalse(
            any(m.get("event") == "download_progress" for m in self.sink.messages)
        )


class PullStateTest(unittest.TestCase):
    """`HostInfo.translation_catalog.pull` 與真的要求下載時的檢查一致。"""

    def test_each_server_state(self) -> None:
        # 引擎的 TranslationServerState 直接適用（GUI 與無介面主機共用同一條規則）
        from kikitori.remote.capacity import pull_state_of

        for state, pull in (
            (TranslationServerState(True, True, ("qwen3.5:4b",)), "ok"),
            (TranslationServerState(False, False, None, "refused"), "unreachable"),
            (
                TranslationServerState(True, False, None, "401", auth_failed=True),
                "auth_failed",
            ),
            (TranslationServerState(True, False, None, "404"), "not_ollama"),
        ):
            with self.subTest(pull=pull):
                self.assertEqual(pull_state_of(state), pull)


class EngineHostManagerTest(unittest.TestCase):
    """GUI 引擎套用別台要改的模型（`_EngineHostManager`）：設定檔的錯誤路徑。"""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "settings.json"
        self.store = SettingsStore(self.path)
        self.events: list[tuple[str, Any]] = []
        self.manager = remote_service._EngineHostManager(
            self.store,
            lambda name, data: self.events.append((name, data)),
            lambda model, progress: None,
            start_translation_pull=lambda model, progress: None,
        )

    def test_a_damaged_settings_file_is_not_overwritten(self) -> None:
        self.path.write_text('{"schema_version": 1, "mode": "karaoke"}', "utf-8")
        with self.assertLogs("kikitori.config.store", "WARNING"):
            self.store.load()  # 引擎啟動時讀到壞掉的檔案，以預設值運作
        with self.assertRaises(HostManageError) as ctx:
            self.manager.set_models("A", {"final_model": "base"}, {})
        self.assertEqual(ctx.exception.code, "settings_error")
        self.assertEqual(ctx.exception.detail, SETTINGS_INVALID_DETAIL)
        self.assertIn("karaoke", self.path.read_text(encoding="utf-8"))
        self.assertFalse(self.path.with_name("settings.json.invalid").exists())
        self.assertEqual(self.events, [])

    def test_a_save_failure_does_not_reveal_paths(self) -> None:
        self.store.load()
        secret = str(self.path)
        with (
            mock.patch.object(
                self.store,
                "update",
                side_effect=PermissionError(13, "Access is denied", secret),
            ),
            self.assertLogs("kikitori.engine.remote_service", "ERROR") as logs,
            self.assertRaises(HostManageError) as ctx,
        ):
            self.manager.set_models("A", {"final_model": "base"}, {})
        self.assertEqual(ctx.exception.code, "settings_error")
        self.assertEqual(ctx.exception.detail, SETTINGS_SAVE_DETAIL)
        # 完整的例外（含路徑）留在這台的 log
        self.assertTrue(any("Access is denied" in line for line in logs.output))
        self.assertEqual(self.events, [])


class PeerDownloadTest(EngineCase):
    """別台請這台下載（`_download_for_peer`）：下載執行緒開不起來時撤銷登記。"""

    def test_a_thread_that_cannot_start_is_unregistered(self) -> None:
        self.services.models._downloaded["medium"] = False  # type: ignore[attr-defined]
        real = self.engine._register_download

        def unstartable(*args: Any, **kwargs: Any) -> threading.Thread:
            thread = real(*args, **kwargs)
            thread.start = mock.Mock(  # type: ignore[method-assign]
                side_effect=RuntimeError("can't start new thread")
            )
            return thread

        with (
            mock.patch.object(self.engine, "_register_download", unstartable),
            self.assertLogs("kikitori.engine.server", "ERROR"),
            self.assertRaises(HostManageError) as ctx,
        ):
            self.engine._download_for_peer("medium", lambda *report: None)
        self.assertEqual(ctx.exception.code, "settings_error")
        self.assertNotIn("thread", ctx.exception.detail)
        # 登記已撤銷：再要求一次照常下載（不是 download_in_progress）
        done = threading.Event()

        def listener(
            downloaded: int, total: int, state: str, error: Any, code: Any = None
        ) -> None:
            if state != "downloading":
                done.set()

        self.engine._download_for_peer("medium", listener)
        self.assertTrue(done.wait(WAIT))

    def test_a_missing_model_folder_is_refused_without_the_path(self) -> None:
        # 外接硬碟沒插：不改下載到預設位置；回給那台的字句不含這台的路徑
        self.services.models._downloaded["medium"] = False  # type: ignore[attr-defined]
        missing = str(Path(tempfile.gettempdir()) / "kikitori-unplugged-drive")
        with (
            mock.patch.object(storage, "configured_dir", return_value=missing),
            self.assertLogs("kikitori.engine.server", "WARNING") as logs,
            self.assertRaises(HostManageError) as ctx,
        ):
            self.engine._download_for_peer("medium", lambda *report: None)
        self.assertEqual(ctx.exception.code, "settings_error")
        self.assertEqual(ctx.exception.detail, STORAGE_UNAVAILABLE_DETAIL)
        self.assertTrue(any(missing in line for line in logs.output))

    def test_the_peer_gets_the_failure_code_but_not_the_message(self) -> None:
        # 例外原文可能含這台的路徑，只給通用字句；代碼不含個資，讓那台說得出下一步
        reports: list[tuple[str, Any, Any]] = []
        done = threading.Event()

        def listener(
            downloaded: int, total: int, state: str, error: Any, code: Any = None
        ) -> None:
            reports.append((state, error, code))
            if state != "downloading":
                done.set()

        with self.assertLogs("kikitori.engine.server", "ERROR"):
            self.engine._download_for_peer("fake-broken", listener)
            self.assertTrue(done.wait(WAIT))
        self.assertEqual(reports[-1], ("error", DOWNLOAD_FAILED_DETAIL, "network"))

    def test_a_failed_translation_pull_gives_the_peer_only_the_code(self) -> None:
        reports: list[tuple[str, Any, Any]] = []
        done = threading.Event()

        def listener(
            downloaded: int, total: int, state: str, error: Any, code: Any = None
        ) -> None:
            reports.append((state, error, code))
            if state != "downloading":
                done.set()

        with self.assertLogs("kikitori.engine.server", "ERROR"):
            self.engine._pull_translation_for_peer(FAKE_BROKEN_PULL, listener)
            self.assertTrue(done.wait(WAIT))
        state, error, code = reports[-1]
        self.assertEqual((state, error), ("error", DOWNLOAD_FAILED_DETAIL))
        self.assertIsNotNone(code)

    def test_a_pull_already_running_is_refused(self) -> None:
        release = threading.Event()
        self.addCleanup(release.set)
        translation = self.services.translation_models

        def slow(*args: Any) -> None:
            release.wait(WAIT)

        with mock.patch.object(translation, "pull", side_effect=slow):
            self.engine._pull_translation_for_peer("qwen3.5:9b", lambda *r: None)
            with self.assertRaises(HostManageError) as ctx:
                self.engine._pull_translation_for_peer("qwen3.5:9b", lambda *r: None)
        self.assertEqual(ctx.exception.code, "download_in_progress")

    def test_the_peer_gets_a_fixed_sentence_for_a_server_that_is_not_ollama(
        self,
    ) -> None:
        state = TranslationServerState(
            True, False, None, "HTTP 404 from http://user:secret@10.0.0.5/api/version"
        )
        with (
            mock.patch.object(
                self.services.translation_models, "server_state", return_value=state
            ),
            self.assertRaises(HostManageError) as ctx,
        ):
            self.engine._pull_translation_for_peer("qwen3.5:9b", lambda *r: None)
        self.assertEqual(
            (ctx.exception.code, ctx.exception.detail),
            ("pull_unsupported", PULL_UNSUPPORTED_DETAIL),
        )


class ServingEventTest(EngineCase):
    """這台是運算主機時的 `remote` 事件 `serving`（compute-capacity 八）。"""

    start_server = ComputeHostTest.start_server
    pair_a = ComputeHostTest.pair_a

    def serving(self) -> list[dict[str, Any]]:
        with self.sink.cond:
            return [
                m["data"]
                for m in self.sink.messages
                if m.get("event") == "remote" and m["data"]["kind"] == "serving"
            ]

    def test_idle_events_every_few_seconds(self) -> None:
        with mock.patch.object(remote_service, "SERVING_IDLE_SECS", 0.3):
            began = time.monotonic()
            self.start_server()
            self.sink.wait(lambda m: len(self.serving()) >= 4)
            elapsed = time.monotonic() - began
        events = self.serving()
        self.assertGreaterEqual(elapsed, 0.8)  # 不是一直送
        self.assertEqual(
            events[0],
            {"kind": "serving", "peers": [], "max_clients": 4, "metrics": None},
        )
        self.ok("remote.server_set", {"enabled": False})
        count = len(self.serving())
        threading.Event().wait(0.7)
        self.assertLessEqual(len(self.serving()), count + 1)  # 停止提供運算後不再送

    def test_events_follow_a_session_without_its_subtitles(self) -> None:
        # 沒有連線時 30 秒一次：下面看到的事件只可能來自「狀態改變立即送」與「有 session 每秒」
        idle = mock.patch.object(remote_service, "SERVING_IDLE_SECS", 30.0)
        busy = mock.patch.object(remote_service, "SERVING_SECS", 0.1)
        idle.start()
        busy.start()
        self.addCleanup(idle.stop)
        self.addCleanup(busy.stop)
        port = self.start_server()
        a_id, a_servers = self.pair_a(port)
        texts: list[str] = []
        ended = threading.Event()

        def on_event(name: str, data: dict[str, Any]) -> None:
            if name == "subtitle" and data["original"]:
                texts.extend([data["original"], data["translation"]])

        session = RemoteClientSession(
            identity=a_id,
            servers=a_servers,
            host="127.0.0.1",
            port=port,
            app_version="0.3.1",
            mode="media",
            settings=Settings(),
            on_status=lambda state, *_: (
                ended.set() if state in ("idle", "error") else None
            ),
            on_event=on_event,
            capture_code=str,
        )
        self.addCleanup(session.stop, 5.0)
        session.connect()
        # 連上就立刻送（不等 30 秒）
        connected = self.sink.wait(
            lambda m: (
                m.get("event") == "remote"
                and m["data"]["kind"] == "serving"
                and [p["state"] for p in m["data"]["peers"]] == ["connected"]
            )
        )["data"]
        self.assertEqual(connected["peers"][0]["name"], "Living room PC")
        self.assertEqual(
            set(connected["peers"][0]), {"name", "fingerprint", "state", "session"}
        )
        session.start(ArraySource(_speech_track(), chunk_samples=800, realtime=True))
        counted = self.sink.wait(
            lambda m: (
                m.get("event") == "remote"
                and m["data"]["kind"] == "serving"
                and m["data"]["peers"]
                and (m["data"]["peers"][0]["session"] or {}).get("sentences", 0) >= 1
                and m["data"]["metrics"] is not None
            )
        )["data"]
        counted_session = counted["peers"][0]["session"]
        self.assertEqual(set(counted_session), {"started_at_ms", "sentences", "mode"})
        self.assertEqual(counted_session["mode"], "media")
        self.assertEqual(
            set(counted["metrics"]), {"final_busy", "rtf", "backlog", "gpu"}
        )
        self.assertTrue(ended.wait(WAIT))
        session.stop(5.0)
        # 結束後立刻送一次「沒有 session」
        self.sink.wait(
            lambda m: (
                m.get("event") == "remote"
                and m["data"]["kind"] == "serving"
                and m["data"]["peers"] == []
            )
        )
        events = self.serving()
        self.assertGreaterEqual(
            sum(1 for e in events if any(p["session"] for p in e["peers"])), 5
        )  # 有 session 時每（測試用的 0.1）秒一次
        self.assertTrue(texts, "the session produced no subtitles")
        dumped = json.dumps(events, ensure_ascii=False)
        for text in texts:
            if text:
                self.assertNotIn(text, dumped)  # 不把 A 的字幕內容給這台的畫面
        self.assertTrue(
            all(set(e) == {"kind", "peers", "max_clients", "metrics"} for e in events)
        )


class ClientSideTest(EngineCase):
    """這台引擎是 A：去和另一台（B）配對。"""

    def test_pair_with_a_compute_host(self) -> None:
        main_port = free_port_pair()
        b_id = load_or_create_identity(self.root / "b")
        b_trust = TrustStore(self.root / "b" / "trusted.json")
        b_updates: queue.Queue[pn.PairingUpdate] = queue.Queue()
        server = pn.PairingServer(
            identity=b_id,
            trust=b_trust,
            name="alian-server",
            host="127.0.0.1",
            port=pn.pairing_port(main_port),
            on_update=b_updates.put,
        )
        server.open()
        self.addCleanup(server.cancel)
        self.ok("remote.pair", {"host": "127.0.0.1", "port": main_port})
        shown = self.sink.remote_event(
            kind="pairing", role="client", state="show_digits"
        )
        self.assertRegex(shown["digits"], r"^\d{6}$")
        self.assertEqual(shown["peer_name"], "alian-server")
        while b_updates.get(timeout=WAIT).state != "enter_digits":
            pass
        server.submit_digits(shown["digits"])
        self.sink.remote_event(kind="pairing", role="client", state="confirm")
        self.ok("remote.pair_confirm", {"same": True})
        self.sink.remote_event(kind="pairing", role="client", state="done")
        servers = self.ok("remote.status")["servers"]
        self.assertEqual(len(servers), 1)
        self.assertEqual(servers[0]["spki"], b_id.spki.hex())
        # 清單用運算主機自己回報的名稱（和它那邊列出這台時一樣用電腦名稱），不是位址：
        # 位址會變（區網 ↔ Tailscale），也看不出是哪台
        self.assertEqual(servers[0]["name"], "alian-server")
        self.assertEqual(
            self.ok("remote.unpair", {"spki": b_id.spki.hex(), "role": "server"})[
                "servers"
            ],
            [],
        )

    def test_bad_requests(self) -> None:
        self.assertEqual(self.error("remote.pair", {"host": ""}), "invalid_params")
        self.assertEqual(
            self.error("remote.pair", {"host": "x", "port": 80}), "invalid_params"
        )
        self.assertEqual(
            self.error("remote.pair_confirm", {"same": True}), "remote_pairing_closed"
        )
        self.assertEqual(
            self.error("remote.pair_confirm", {"same": True, "digits": "1"}),
            "invalid_params",
        )
        self.assertEqual(self.error("remote.status", {"x": 1}), "invalid_params")

    def test_nobody_listening(self) -> None:
        self.ok("remote.pair", {"host": "127.0.0.1", "port": free_port_pair()})
        failed = self.sink.remote_event(kind="pairing", role="client", state="failed")
        self.assertIn(failed["code"], ("pairing_closed", "unreachable"))


if __name__ == "__main__":
    unittest.main()
