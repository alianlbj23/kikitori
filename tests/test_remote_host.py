"""無介面的運算主機（`kikitori` 選單 →「運算主機」）：選監聽位址、配對、移除、提供運算、準備模型、
選擇模型、目前負荷。

配對與提供運算用真的連線（127.0.0.1）；準備模型與選擇模型用假的引擎驅動（記錄送了哪些請求）
與假的能力（`HostInfo`），不下載任何東西、不跑 nvidia-smi。
"""

import errno
import os
import queue
import socket
import sys
import tempfile
import threading
import time
import unittest
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest import mock

from kikitori import storage
from kikitori.config import SettingsStore, default_settings_path
from kikitori.config import secrets as secrets_module
from kikitori.config import store as settings_store
from kikitori.hardware.types import TranslationServerInfo
from kikitori.remote import host as h
from kikitori.remote import pair_net as pn
from kikitori.remote.client import HostDownload, set_host_models
from kikitori.remote.identity import IdentityError, load_or_create_identity
from kikitori.remote.manage import (
    DOWNLOAD_FAILED_DETAIL,
    SETTINGS_INVALID_DETAIL,
    HostManageError,
)
from kikitori.remote.pairing import TrustStore

WAIT = 20.0


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def pairable(port: int) -> bool:
    """`port` 的「主埠＋1」（配對埠）目前能不能綁定。"""
    if port >= 65534:
        return False
    try:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", port + 1))
    except OSError:
        return False
    return True


def free_port_pair() -> int:
    """回傳一個主埠，它與「主埠＋1」（配對埠）目前都沒人用（同 test_engine_remote_methods）。"""
    for _ in range(50):
        port = free_port()
        if pairable(port):
            return port
    raise RuntimeError("no free port pair")


class Script:
    """依序回答選單的 input；答案可以是字串或「等某件事再回答」的函式。輸入用完視同 EOF。"""

    def __init__(self, *answers: str | Callable[[], str]) -> None:
        self.answers = list(answers)
        self.prompts: list[str] = []

    def __call__(self, prompt: str) -> str:
        self.prompts.append(prompt)
        if not self.answers:
            raise EOFError
        answer = self.answers.pop(0)
        return answer() if callable(answer) else answer


class HostCase(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        env = mock.patch.dict(os.environ, {"KIKITORI_CONFIG_DIR": str(self.root / "b")})
        env.start()
        self.addCleanup(env.stop)
        self.store = SettingsStore(default_settings_path())
        self.store.load()
        self.identity = load_or_create_identity(self.root / "b" / "compute")
        self.trust = TrustStore(self.root / "b" / "compute" / "trusted.json")
        self.host = h.ComputeHost(self.store, self.identity, self.trust, "0.3.1")
        self.addCleanup(self.host.stop_server)
        self.lines: list[str] = []
        self.window_open = threading.Event()

    def out(self, line: str) -> None:
        self.lines.append(line)
        if "已開放配對" in line:
            self.window_open.set()

    def said(self, text: str) -> bool:
        return any(text in line for line in self.lines)

    def listen_on_loopback(self) -> int:
        # 配對埠是「主埠＋1」，也要是空的（見 LoopbackPortTest）
        port = free_port_pair()
        # 監聽埠是 listen_port；port（這台連別台用的）留預設，確定主機不會用錯
        self.store.update(
            {"compute": {"listen_host": "127.0.0.1", "listen_port": port}}
        )
        return port


class LoopbackPortTest(HostCase):
    def test_the_pairing_port_next_to_the_main_port_is_free_too(self) -> None:
        # Windows 依序配發臨時埠：「主埠＋1」（配對埠）常常剛被別的連線用掉，配對窗口就開不起來
        # （2026-12-05 Windows CI：PairTest 兩個測試都因此失敗）
        with socket.socket() as taken:
            taken.bind(("127.0.0.1", 0))
            taken.listen()
            blocked = int(taken.getsockname()[1]) - 1
            good = free_port_pair()
            this_module = sys.modules[__name__]
            with mock.patch.object(
                this_module, "free_port", side_effect=[blocked, good]
            ):
                port = self.listen_on_loopback()
        self.assertEqual(port, good)
        self.assertEqual(self.store.get().compute.listen_port, good)


class ListenHostTest(HostCase):
    def test_pick_one_of_this_computers_addresses(self) -> None:
        with mock.patch.object(
            h, "local_addresses", return_value=["192.168.8.236", "100.88.94.10"]
        ):
            self.assertTrue(h.choose_listen_host(self.host, Script("2"), self.out))
        self.assertEqual(self.store.get().compute.listen_host, "100.88.94.10")

    def test_a_public_address_is_refused(self) -> None:
        # 0.0.0.0 也不行（ipaddress 把它算成 private；綁所有介面違反威脅模型）
        for typed in ("8.8.8.8", "0.0.0.0"):
            with self.subTest(typed=typed):
                with mock.patch.object(h, "local_addresses", return_value=[]):
                    self.assertFalse(
                        h.choose_listen_host(self.host, Script(typed), self.out)
                    )
                self.assertEqual(self.store.get().compute.listen_host, "")
                self.assertTrue(self.said("私有網段"))

    def test_blank_cancels(self) -> None:
        with mock.patch.object(h, "local_addresses", return_value=["10.0.0.2"]):
            self.assertFalse(h.choose_listen_host(self.host, Script(""), self.out))

    def test_only_the_addresses_other_computers_can_reach_are_offered(self) -> None:
        # 實際有路由的位址（區網、Tailscale）找得到時只列它們：虛擬網卡（VirtualBox、WSL）與
        # fe80:: 鏈路本地位址（不能直接監聽）會讓不懂網路的人不知道選哪個
        named = [
            "192.168.8.155",
            "fe80::4cca:5a38:fcc2:9bd5",
            "192.168.56.1",
            "172.21.144.1",
            "100.101.150.6",
            "fd7a:115c:a1e0::2b01:9607",
            "8.8.8.8",
            "127.0.0.1",
        ]
        self.assertEqual(
            h.reachable_addresses(["192.168.8.155", "100.101.150.6"], named),
            ["192.168.8.155", "100.101.150.6"],
        )
        # 沒有任何路由（例如只有區網、沒有預設閘道）：列出全部私有位址，但不含 fe80::
        self.assertEqual(
            h.reachable_addresses([], named),
            [
                "192.168.8.155",
                "192.168.56.1",
                "172.21.144.1",
                "100.101.150.6",
                "fd7a:115c:a1e0::2b01:9607",
            ],
        )
        # 探測到的若是公用位址（沒有私有網段）也不算
        self.assertEqual(h.reachable_addresses(["8.8.8.8"], ["10.0.0.2"]), ["10.0.0.2"])

    def test_routed_addresses_skip_name_resolution(self) -> None:
        # macOS 的主機名稱是 xxx.local，getaddrinfo 走 mDNS，解析不到要等約 35 秒（CI 的
        # macOS python job 因此 28 分鐘）；探測已找到可用位址時名稱解析的結果本來就用不到
        def resolve() -> list[str]:
            raise AssertionError("must not resolve the host name")

        probes = {"192.0.2.1": "192.168.8.155", "100.100.100.100": "100.101.150.6"}
        self.assertEqual(
            h.local_addresses(probe=probes.get, resolve=resolve),
            ["192.168.8.155", "100.101.150.6"],
        )

    def test_name_resolution_is_the_fallback_and_has_a_time_limit(self) -> None:
        def no_route(_target: str) -> str | None:
            return None

        self.assertEqual(
            h.local_addresses(
                probe=no_route, resolve=lambda: ["10.0.0.2", "127.0.0.1"]
            ),
            ["10.0.0.2"],
        )
        # 公用位址不算「找到」：照樣退回名稱解析
        self.assertEqual(
            h.local_addresses(probe=lambda _t: "8.8.8.8", resolve=lambda: ["10.0.0.3"]),
            ["10.0.0.3"],
        )

        def broken() -> list[str]:
            raise OSError("nodename nor servname provided")

        with self.assertLogs(h.logger, "INFO"):
            self.assertEqual(h.local_addresses(probe=no_route, resolve=broken), [])

        release = threading.Event()

        def hangs() -> list[str]:
            release.wait(10)
            return ["10.0.0.4"]

        try:
            with self.assertLogs(h.logger, "INFO") as logs:
                start = time.monotonic()
                found = h.local_addresses(probe=no_route, resolve=hangs, timeout=0.2)
                elapsed = time.monotonic() - start
        finally:
            release.set()
        self.assertEqual(found, [])
        self.assertLess(elapsed, 2.0)
        self.assertIn("timed out", " ".join(logs.output))

    def test_local_addresses_never_offer_loopback_or_public(self) -> None:
        for address in h.local_addresses():
            with self.subTest(address=address):
                self.assertFalse(address.startswith("127."))
                self.assertTrue(h.is_allowed_source(address))


class OpenHostTest(HostCase):
    def test_changing_a_setting_keeps_the_rest_of_the_file(self) -> None:
        # 2026-11-20 實機：open_host() 沒有 load()，選監聽位址時把整份設定（ASR 模型等）蓋成預設值
        existing = SettingsStore(default_settings_path())
        existing.load()
        existing.update(
            {"asr": {"fast_model": "large-v3-turbo", "final_model": "large-v3"}}
        )
        host = h.open_host()
        with mock.patch.object(h, "local_addresses", return_value=["10.0.0.2"]):
            self.assertTrue(h.choose_listen_host(host, Script("1"), self.out))
        reread = SettingsStore(default_settings_path())
        reread.load()
        settings = reread.get()
        self.assertEqual(settings.compute.listen_host, "10.0.0.2")
        self.assertEqual(
            (settings.asr.fast_model, settings.asr.final_model),
            ("large-v3-turbo", "large-v3"),
        )
        self.assertEqual(host.settings.asr.final_model, "large-v3")

    def test_models_are_read_from_the_chosen_folder(self) -> None:
        # docs/specs/model-storage-location.md：主機照自己設定檔裡的位置找模型
        self.addCleanup(storage.configure, "")
        chosen = self.root / "big disk"
        self.store.update({"storage": {"data_dir": str(chosen)}})
        h.open_host()
        self.assertEqual(storage.data_root(), chosen / "kikitori")


class PeersTest(HostCase):
    def test_remove_a_peer(self) -> None:
        a = load_or_create_identity(self.root / "a")
        self.trust.add(a.cert_path.read_bytes(), "Living room PC")
        with mock.patch.object(self.host, "trust_changed") as changed:
            h.manage_peers(self.host, Script("1"), self.out)
        self.assertFalse(self.trust.is_trusted(a.spki))
        changed.assert_called_once()
        self.assertTrue(self.said("Living room PC"))

    def test_fingerprint_groups(self) -> None:
        text = h.fingerprint(bytes(range(32)))
        self.assertEqual(text, "0001 0203 0405 0607 0809 0a0b 0c0d 0e0f")


class PairTest(HostCase):
    def test_pair_by_typing_the_digits_shown_on_the_other_computer(self) -> None:
        port = self.listen_on_loopback()
        a_id = load_or_create_identity(self.root / "a")
        a_trust = TrustStore(self.root / "a" / "servers.json")
        a_updates: queue.Queue[pn.PairingUpdate] = queue.Queue()
        client: list[pn.PairingClient] = []

        def start_a() -> None:
            # B 開好配對埠之後，A 才去連（模擬使用者在另一台電腦按「配對」）
            # 不能先試連配對埠：那一條連線本身就會佔用配對窗口
            self.assertTrue(self.window_open.wait(WAIT))
            c = pn.PairingClient(
                identity=a_id,
                trust=a_trust,
                name="Living room PC",
                host="127.0.0.1",
                port=pn.pairing_port(port),
                on_update=a_updates.put,
            )
            client.append(c)
            c.start()

        def digits_on_a() -> str:
            while True:
                update = a_updates.get(timeout=WAIT)
                if update.state == "show_digits":
                    assert update.digits is not None
                    return update.digits

        threading.Thread(target=start_a, daemon=True).start()
        with mock.patch.object(self.host, "trust_changed") as changed:
            self.assertTrue(h.pair(self.host, Script(digits_on_a), self.out))
        changed.assert_called_once()
        self.assertTrue(self.trust.is_trusted(a_id.spki))
        # A 的使用者確認後，A 也信任 B
        while a_updates.get(timeout=WAIT).state != "confirm":
            pass
        client[0].confirm(True)
        while (update := a_updates.get(timeout=WAIT)).state not in pn.TERMINAL_STATES:
            pass
        self.assertEqual(update.state, "done")
        self.assertTrue(a_trust.is_trusted(self.identity.spki))
        self.assertTrue(client[0].join(WAIT))

    def test_blank_digits_cancel(self) -> None:
        port = self.listen_on_loopback()
        a_id = load_or_create_identity(self.root / "a")
        a_updates: queue.Queue[pn.PairingUpdate] = queue.Queue()

        def start_a() -> None:
            # 不能先試連配對埠：那一條連線本身就會佔用配對窗口
            self.assertTrue(self.window_open.wait(WAIT))
            pn.PairingClient(
                identity=a_id,
                trust=TrustStore(self.root / "a" / "servers.json"),
                name="A",
                host="127.0.0.1",
                port=pn.pairing_port(port),
                on_update=a_updates.put,
            ).start()

        threading.Thread(target=start_a, daemon=True).start()
        self.assertFalse(h.pair(self.host, Script(""), self.out))
        self.assertEqual(self.trust.peers(), [])
        self.assertTrue(self.said("取消"))


class EnterDigitsTest(HostCase):
    def test_a_pairing_that_already_ended_stops_asking(self) -> None:
        # 2026-11-20 實機：配對在等輸入時逾時結束，終端機卻還卡在「請輸入 6 位數」；之後打的
        # 任何字（例如執行中的指令 p）都被當成數字，一直重問一個已經結束的配對
        ended = mock.Mock()
        ended.join.return_value = True  # 配對埠已關閉
        script = Script("p")
        update = pn.PairingUpdate("enter_digits", peer_name="A")
        self.assertTrue(h._enter_digits(ended, update, script, self.out))
        self.assertEqual(len(script.prompts), 1)
        ended.submit_digits.assert_not_called()

    def test_wrong_format_asks_again_while_still_pairing(self) -> None:
        waiting = mock.Mock()
        waiting.join.return_value = False
        script = Script("12", "123456")
        update = pn.PairingUpdate("enter_digits", peer_name="A")
        waiting.submit_digits.side_effect = [ValueError("6 digits"), None]
        self.assertTrue(h._enter_digits(waiting, update, script, self.out))
        self.assertEqual(waiting.submit_digits.call_count, 2)


class ServeTest(HostCase):
    def test_serve_lists_and_stops(self) -> None:
        port = self.listen_on_loopback()
        h.serve(self.host, Script("l", "d", "q"), self.out)
        self.assertTrue(self.said(f"127.0.0.1:{port}"))
        self.assertTrue(self.said("目前沒有電腦連線"))
        self.assertTrue(self.said("已停止提供運算"))
        self.assertIsNone(self.host.server)
        # 埠已經放開
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", port))

    def test_port_in_use(self) -> None:
        port = self.listen_on_loopback()
        with socket.socket() as busy:
            busy.bind(("127.0.0.1", port))
            busy.listen()
            h.serve(self.host, Script("q"), self.out)
        self.assertTrue(self.said("無法開始監聽"))


class ManyComputersMenuTest(HostCase):
    """「一對多」：列出全部電腦、選一台或全部斷開。"""

    def setUp(self) -> None:
        super().setUp()
        self.a = load_or_create_identity(self.root / "a")
        self.c = load_or_create_identity(self.root / "c")
        self.trust.add(self.a.cert_path.read_bytes(), "Living room PC")
        self.trust.add(self.c.cert_path.read_bytes(), "Kitchen laptop")
        self.kicked: list[bytes | None] = []
        peers = [
            SimpleNamespace(spki=self.a.spki, state="connected", session=None),
            SimpleNamespace(spki=self.c.spki, state="waiting_resume", session=None),
        ]

        def disconnect(spki: bytes | None = None) -> bool:
            self.kicked.append(spki)
            return True

        self.host.server = SimpleNamespace(  # type: ignore[assignment]
            peers=lambda: peers, disconnect=disconnect, stop=lambda: None
        )

    def test_list_marks_every_computer_in_use(self) -> None:
        h.list_peers(self.host, self.out)
        self.assertTrue(self.said("Living room PC"))
        self.assertTrue(
            any("Living room PC" in x and "連線中" in x for x in self.lines)
        )
        self.assertTrue(
            any("Kitchen laptop" in x and "等待重新連線" in x for x in self.lines)
        )

    def test_disconnect_one(self) -> None:
        self.assertTrue(h.disconnect_from_menu(self.host, Script("2"), self.out))
        self.assertEqual(self.kicked, [self.c.spki])
        self.assertTrue(self.said("已斷開「Kitchen laptop」"))

    def test_disconnect_all(self) -> None:
        self.assertTrue(h.disconnect_from_menu(self.host, Script("a"), self.out))
        self.assertEqual(self.kicked, [None])
        self.assertTrue(self.said("已斷開所有電腦"))

    def test_cancel_and_invalid(self) -> None:
        self.assertFalse(h.disconnect_from_menu(self.host, Script(""), self.out))
        self.assertFalse(h.disconnect_from_menu(self.host, Script("9"), self.out))
        self.assertTrue(self.said("無效的選項"))
        self.assertEqual(self.kicked, [])


class FakeDriver:
    """記錄送出的請求；`models.list` 的內容由測試決定。"""

    def __init__(self, models: dict[str, Any], *, speakers: bool = False) -> None:
        self.models = models
        self.speakers = speakers
        self.requests: list[tuple[str, Any]] = []
        self.closed = False

    def __call__(self, out: Any) -> "FakeDriver":
        return self

    def request(self, method: str, params: Any = None) -> Any:
        self.requests.append((method, params))
        if method == "settings.apply_recommendation":
            return {
                "settings": {
                    "asr": {"fast_model": "small", "final_model": "large-v3-turbo"},
                    "speakers": {"enabled": self.speakers},
                    "translation": {
                        "enabled": True,
                        "fast_model": "qwen3.5:4b",
                        "final_model": "qwen3.5:9b",
                    },
                }
            }
        if method == "models.list":
            return self.models
        raise AssertionError(method)

    def download(self, method: str, params: Any, model: str) -> bool:
        self.requests.append((method, params))
        return True

    def close(self) -> None:
        self.closed = True


class PrepareModelsTest(HostCase):
    def models(self, **overrides: Any) -> dict[str, Any]:
        base: dict[str, Any] = {
            "asr": [
                {"id": "small", "downloaded": True},
                {"id": "large-v3-turbo", "downloaded": False},
            ],
            "gpu_runtime": {"id": "gpu-runtime", "supported": True, "installed": False},
            "speaker_model": {"id": "speaker-embedding", "installed": False},
            "translation": {"installed": ["qwen3.5:4b"]},
        }
        base.update(overrides)
        return base

    def test_downloads_only_what_is_missing(self) -> None:
        driver = FakeDriver(self.models(), speakers=True)
        ok = h.prepare_models(self.host, Script("y"), self.out, driver)
        self.assertTrue(ok)
        sent = driver.requests
        self.assertIn(
            ("models.download", {"model": "gpu-runtime", "accept_license": True}), sent
        )
        self.assertIn(("models.download", {"model": "large-v3-turbo"}), sent)
        self.assertNotIn(("models.download", {"model": "small"}), sent)
        self.assertIn(("models.download", {"model": "speaker-embedding"}), sent)
        self.assertIn(("models.pull_translation", {"model": "qwen3.5:9b"}), sent)
        self.assertNotIn(("models.pull_translation", {"model": "qwen3.5:4b"}), sent)
        self.assertTrue(driver.closed)

    def test_the_speaker_model_is_prepared_for_the_other_computers(self) -> None:
        # 說話者標籤是 A 的設定（隨 session 送來），這台自己沒開也要準備好模型
        driver = FakeDriver(self.models(), speakers=False)
        h.prepare_models(self.host, Script("y"), self.out, driver)
        self.assertIn(
            ("models.download", {"model": "speaker-embedding"}), driver.requests
        )
        installed = FakeDriver(
            self.models(speaker_model={"id": "speaker-embedding", "installed": True})
        )
        h.prepare_models(self.host, Script("y"), self.out, installed)
        self.assertNotIn(
            ("models.download", {"model": "speaker-embedding"}), installed.requests
        )

    def test_declining_the_nvidia_license_skips_the_gpu_runtime(self) -> None:
        driver = FakeDriver(self.models())
        ok = h.prepare_models(self.host, Script("n"), self.out, driver)
        self.assertFalse(ok)
        self.assertFalse(
            any(p and p.get("model") == "gpu-runtime" for _, p in driver.requests)
        )
        self.assertTrue(self.said("CPU"))

    def test_ollama_not_running(self) -> None:
        driver = FakeDriver(
            self.models(
                gpu_runtime={"supported": False},
                translation={"installed": None},
            )
        )
        self.assertFalse(h.prepare_models(self.host, Script(), self.out, driver))
        self.assertTrue(self.said("Ollama"))

    def test_engine_errors_are_reported(self) -> None:
        driver = FakeDriver(self.models())
        driver.request = mock.Mock(side_effect=RuntimeError("models.list: boom"))  # type: ignore[method-assign]
        self.assertFalse(h.prepare_models(self.host, Script(), self.out, driver))
        self.assertTrue(self.said("boom"))
        self.assertTrue(driver.closed)


class EngineDriverTest(HostCase):
    def test_the_engine_starts_from_the_saved_settings(self) -> None:
        # 回歸：driver 的引擎沒先讀設定檔，「準備模型」的 settings.apply_recommendation
        # 以預設值為底存檔，把 compute（監聽位址、提供運算）等全部蓋掉
        self.store.update(
            {
                "compute": {"listen_host": "127.0.0.1", "server_enabled": True},
                "speakers": {"enabled": True},
            }
        )
        driver = h._EngineDriver(self.out)
        try:
            settings = driver.request("settings.get")["settings"]
        finally:
            driver.close()
        self.assertEqual(settings["compute"]["listen_host"], "127.0.0.1")
        self.assertTrue(settings["compute"]["server_enabled"])
        self.assertTrue(settings["speakers"]["enabled"])


class FakeCapacity:
    """B 的能力：固定的模型清單（large-v3 未下載、medium 超出負荷）。"""

    def __init__(self) -> None:
        self.invalidated = 0
        self.info: dict[str, Any] = {
            "gpu": {"name": "NVIDIA GeForce GTX 1080 Ti", "vram_total_mb": 11264},
            "device": "cuda",
            "compute_type": "int8_float16",
            "current": {"fast": "base", "final": "small"},
            "recommended": {"fast": "base", "final": "large-v3"},
            "models": [
                {"id": "base", "downloaded": True, "need_mb": 450, "fit": "ok"},
                {"id": "small", "downloaded": True, "need_mb": 650, "fit": "ok"},
                {"id": "medium", "downloaded": True, "need_mb": 9000, "fit": "over"},
                {
                    "id": "large-v3",
                    "downloaded": False,
                    "need_mb": 2140,
                    "fit": "tight",
                },
            ],
            "translation_model": "qwen3.5:4b",
        }

    def host_info(self, *, detect: bool = True) -> dict[str, Any]:
        return self.info

    def downloaded_models(self) -> frozenset[str]:
        return frozenset(m["id"] for m in self.info["models"] if m["downloaded"])

    def invalidate(self) -> None:
        self.invalidated += 1


class ChooseModelTest(HostCase):
    """compute-capacity 六：選單「選擇模型」只換完整辨識模型（即時模型不變）。"""

    def setUp(self) -> None:
        super().setUp()
        self.capacity = FakeCapacity()
        self.host.capacity = self.capacity
        self.driver = FakeDriver({})

    def choose(self, *answers: str) -> bool:
        return h.choose_model(self.host, Script(*answers), self.out, self.driver)

    def asr(self) -> tuple[str, str]:
        asr = self.store.get().asr
        return asr.fast_model, asr.final_model

    def test_the_list_shows_need_fit_download_recommended_and_current(self) -> None:
        self.choose("")
        listing = "\n".join(self.lines)
        self.assertIn("GTX 1080 Ti", listing)
        line = next(x for x in self.lines if "large-v3" in x and ")" in x)
        for text in ("2.1 GB", "可能吃緊", "未下載", "建議"):
            self.assertIn(text, line)
        small = next(
            x for x in self.lines if " small " in x or x.rstrip().endswith("small")
        )
        self.assertIn("目前", small)
        self.assertIn("超出負荷", next(x for x in self.lines if "medium" in x))

    def test_speed_is_only_called_smooth_after_a_measurement(self) -> None:
        # hardware.md「速度校正」：fit 只看記憶體；沒有實測不說「順暢」
        models = self.capacity.info["models"]
        models[0]["speed"] = {
            "measured": True,
            "speed_fit": "ok",
            "sessions": 3,
            "estimated_cpu_latency_ms": None,
        }
        models[1]["speed"] = {
            "measured": False,
            "speed_fit": None,
            "sessions": 0,
            "estimated_cpu_latency_ms": 1360,
        }
        self.choose("")
        base = next(x for x in self.lines if " base " in x)
        self.assertIn("記憶體夠用", base)
        self.assertIn("實測順暢（3 場）", base)
        small = next(x for x in self.lines if " small " in x)
        self.assertIn("速度尚未實測", small)
        self.assertIn("估計每句約 1.4 秒", small)
        self.assertNotIn("順暢", small)

    def test_pick_a_downloaded_model(self) -> None:
        before_fast = self.asr()[0]
        self.assertTrue(self.choose("1"))
        self.assertEqual(self.asr(), (before_fast, "base"))
        self.assertEqual(self.driver.requests, [])  # 不必下載

    def test_a_missing_model_is_downloaded_first_when_asked(self) -> None:
        self.assertTrue(self.choose("4", "y"))
        self.assertEqual(
            self.driver.requests, [("models.download", {"model": "large-v3"})]
        )
        self.assertEqual(self.asr()[1], "large-v3")
        self.assertTrue(self.driver.closed)

    def test_declining_the_download_changes_nothing(self) -> None:
        before = self.asr()
        self.assertFalse(self.choose("4", "n"))
        self.assertEqual(self.asr(), before)
        self.assertEqual(self.driver.requests, [])

    def test_a_failed_download_changes_nothing(self) -> None:
        self.driver.download = mock.Mock(return_value=False)  # type: ignore[method-assign]
        before = self.asr()
        self.assertFalse(self.choose("4", "y"))
        self.assertEqual(self.asr(), before)
        self.assertTrue(self.said("下載失敗"))

    def test_an_overloading_model_asks_again(self) -> None:
        before = self.asr()
        self.assertFalse(self.choose("3", "n"))
        self.assertEqual(self.asr(), before)
        self.assertTrue(self.choose("3", "y"))
        self.assertEqual(self.asr()[1], "medium")

    def test_bad_choices(self) -> None:
        before = self.asr()
        self.assertFalse(self.choose("99"))
        self.assertTrue(self.said("無效的選項"))
        self.assertFalse(self.choose(""))
        self.assertFalse(self.choose("abc"))
        self.assertEqual(self.asr(), before)

    def test_unknown_capacity_still_lists_the_models(self) -> None:
        # 偵測失敗：沒有顯示卡資訊、不知道跑不跑得動，但照樣能選
        self.capacity.info.update(gpu=None, recommended=None, device="cpu")
        for model in self.capacity.info["models"]:
            model["fit"] = None
        self.assertTrue(self.choose("2"))
        self.assertTrue(self.said("不確定"))
        self.assertEqual(self.asr()[1], "small")

    def test_the_menu_entry_comes_after_prepare_models(self) -> None:
        with mock.patch.object(h, "choose_model") as chosen:
            self.assertEqual(
                h.host_menu(Script("5", "0"), self.out, lambda: self.host), 0
            )
        self.assertTrue(chosen.called)
        menu = h.MENU.splitlines()
        prepare = next(i for i, line in enumerate(menu) if "準備模型" in line)
        self.assertIn("5) 選擇模型", menu[prepare + 1])


class FakeAsrDownload:
    """無介面主機的 ASR 下載（`download_asr`）：測試控制何時回報、何時結束。"""

    def __init__(self) -> None:
        self.started: queue.Queue[str] = queue.Queue()
        self.release = threading.Event()
        self.fail: Exception | None = None
        self.cancelled = threading.Event()

    def __call__(
        self, model: str, on_bytes: Callable[[int, int], None], cancel: threading.Event
    ) -> None:
        self.started.put(model)
        on_bytes(50, 100)
        self.release.wait(WAIT)
        if cancel.is_set():
            self.cancelled.set()
            raise RuntimeError("download cancelled")
        if self.fail is not None:
            raise self.fail
        on_bytes(100, 100)


class Progress:
    """`ProgressFn`：記下回報，等結束。"""

    def __init__(self) -> None:
        self.reports: list[tuple[int, int, str, str | None]] = []
        self.codes: list[str | None] = []
        self.done = threading.Event()

    def __call__(
        self,
        downloaded: int,
        total: int,
        state: str,
        error: str | None,
        code: str | None = None,
    ) -> None:
        self.reports.append((downloaded, total, state, error))
        self.codes.append(code)
        if state != "downloading":
            self.done.set()


class FakeTranslation:
    """無介面主機的翻譯伺服器（`translation`）：狀態可設定，下載由測試控制何時結束。"""

    def __init__(self) -> None:
        self.state = SimpleNamespace(
            reachable=True, is_ollama=True, auth_failed=False, error=None
        )
        self.started: queue.Queue[str] = queue.Queue()
        self.release = threading.Event()
        self.fail: Exception | None = None

    def server_state(self, settings: Any) -> Any:
        return self.state

    def pull(
        self,
        settings: Any,
        model: str,
        progress: Callable[[int, int], None],
        cancel: threading.Event,
    ) -> None:
        self.started.put(model)
        progress(50, 100)
        self.release.wait(WAIT)
        if cancel.is_set():
            raise RuntimeError("pull cancelled")
        if self.fail is not None:
            raise self.fail
        progress(100, 100)


class HeadlessManagerTest(HostCase):
    """compute-capacity 七：別台改無介面主機的模型、請它下載（終端機印出來）。"""

    def setUp(self) -> None:
        super().setUp()
        self.download_asr = FakeAsrDownload()
        self.addCleanup(self.download_asr.release.set)
        self.capacity = FakeCapacity()
        self.translation = FakeTranslation()
        self.addCleanup(self.translation.release.set)
        self.host = h.ComputeHost(
            self.store,
            self.identity,
            self.trust,
            "0.3.1",
            capacity=self.capacity,
            download_asr=self.download_asr,
            translation=self.translation,
        )
        self.addCleanup(self.host.stop_server)
        self.manager = self.host.manager(self.out)

    def test_set_models_saves_and_tells_the_terminal(self) -> None:
        self.manager.set_models(
            "Living room PC", {"final_model": "large-v3"}, {"fast_model": "qwen3.5:9b"}
        )
        saved = SettingsStore(default_settings_path())
        saved.load()
        self.assertEqual(saved.get().asr.final_model, "large-v3")
        self.assertEqual(saved.get().translation.fast_model, "qwen3.5:9b")
        self.assertTrue(self.said("「Living room PC」把辨識模型改成"))
        self.assertTrue(self.said("完整 large-v3"))
        self.assertTrue(self.said("翻譯模型改成"))

    def test_set_models_keeps_what_the_gui_saved_meanwhile(self) -> None:
        # GUI 與無介面主機共用設定檔：套用前先重讀，不能用舊內容蓋掉 GUI 剛改的
        other = SettingsStore(default_settings_path())
        other.load()
        other.update({"target_language": "en"})
        self.manager.set_models("A", {"final_model": "base"}, {})
        self.store.load()
        self.assertEqual(self.store.get().target_language, "en")

    def test_invalid_settings_are_a_settings_error(self) -> None:
        with self.assertRaises(HostManageError) as ctx:
            self.manager.set_models("A", {"final_model": "x" * 300}, {})
        self.assertEqual(ctx.exception.code, "settings_error")

    def test_a_damaged_settings_file_is_not_overwritten(self) -> None:
        # 設定檔壞掉時 store 以預設值運作：把「預設值＋A 的修改」寫回去等於丟掉使用者的設定
        path = default_settings_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('{"schema_version": 1, "mode": "karaoke"}', encoding="utf-8")
        with (
            self.assertLogs("kikitori.remote.host", "WARNING"),
            self.assertRaises(HostManageError) as ctx,
        ):
            self.manager.set_models("A", {"final_model": "base"}, {})
        self.assertEqual(ctx.exception.code, "settings_error")
        self.assertEqual(ctx.exception.detail, SETTINGS_INVALID_DETAIL)
        self.assertIn("karaoke", path.read_text(encoding="utf-8"))
        self.assertFalse(path.with_name(path.name + ".invalid").exists())
        self.assertFalse(self.said("把辨識模型改成"))

    def test_a_save_failure_does_not_reveal_paths(self) -> None:
        secret = str(self.root / "b" / "settings.json")
        with (
            mock.patch.object(
                self.store,
                "update",
                side_effect=PermissionError(13, "Access is denied", secret),
            ),
            self.assertLogs("kikitori.remote.host", "ERROR") as logs,
            self.assertRaises(HostManageError) as ctx,
        ):
            self.manager.set_models("A", {"final_model": "base"}, {})
        self.assertEqual(ctx.exception.code, "settings_error")
        self.assertNotIn(str(self.root), ctx.exception.detail)
        self.assertNotIn("denied", ctx.exception.detail)
        # 完整的例外（含路徑）留在這台的 log
        self.assertTrue(any("Access is denied" in line for line in logs.output))

    def test_two_computers_changing_models_at_once_lose_nothing(self) -> None:
        # 「重讀設定＋寫入」要原子：否則一台重讀到一半、另一台寫入，前者會用舊內容蓋掉後者
        real = settings_store.load_settings
        first_read = threading.Event()
        let_go = threading.Event()

        def slow_load(path: Path) -> Any:
            loaded = real(path)
            if threading.current_thread().name == "slow-asker":
                first_read.set()
                let_go.wait(0.5)
            return loaded

        with mock.patch.object(settings_store, "load_settings", side_effect=slow_load):
            slow = threading.Thread(
                target=self.manager.set_models,
                args=("A", {"final_model": "base"}, {}),
                name="slow-asker",
            )
            slow.start()
            self.assertTrue(first_read.wait(WAIT))
            quick = threading.Thread(
                target=self.manager.set_models,
                args=("C", {"fast_model": "tiny"}, {}),
            )
            quick.start()
            quick.join(0.3)  # 沒有鎖時它在這段時間內寫完，接著被 slow 的舊內容蓋掉
            let_go.set()
            slow.join(WAIT)
            quick.join(WAIT)
        saved = SettingsStore(default_settings_path())
        saved.load()
        self.assertEqual(
            (saved.get().asr.fast_model, saved.get().asr.final_model), ("tiny", "base")
        )

    def test_a_download_thread_that_cannot_start_is_unregistered(self) -> None:
        with (
            mock.patch.object(
                threading.Thread,
                "start",
                side_effect=RuntimeError("can't start new thread"),
            ),
            self.assertLogs("kikitori.remote.host", "ERROR"),
            self.assertRaises(HostManageError) as ctx,
        ):
            self.manager.start_download("A", "medium", Progress())
        self.assertEqual(ctx.exception.code, "settings_error")
        self.assertNotIn("thread", ctx.exception.detail)
        # 登記已撤銷：再要求一次照常開始（不是 download_in_progress）
        progress = Progress()
        self.manager.start_download("A", "medium", progress)
        self.download_asr.release.set()
        self.assertTrue(progress.done.wait(WAIT))
        self.assertEqual(progress.reports[-1][2], "done")

    def test_download_prints_progress_and_reports_to_the_asker(self) -> None:
        progress = Progress()
        self.manager.start_download("Living room PC", "large-v3", progress)
        self.assertEqual(self.download_asr.started.get(timeout=WAIT), "large-v3")
        # 同一個模型已在下載
        with self.assertRaises(HostManageError) as ctx:
            self.manager.start_download("A", "large-v3", Progress())
        self.assertEqual(ctx.exception.code, "download_in_progress")
        self.download_asr.release.set()
        self.assertTrue(progress.done.wait(WAIT))
        self.assertEqual(progress.reports[-1], (100, 100, "done", None))
        self.assertTrue(self.said("「Living room PC」要這台下載辨識模型 large-v3"))
        self.assertTrue(self.said("large-v3：50%"))
        self.assertTrue(self.said("large-v3：完成"))
        # 結束後可以再下載
        self.manager.start_download("A", "large-v3", Progress())

    def test_a_failed_download(self) -> None:
        self.download_asr.fail = OSError(
            errno.ENOSPC, r"disk full: C:\Users\b\.cache\kikitori"
        )
        progress = Progress()
        with self.assertLogs("kikitori.remote.host", "ERROR"):
            self.manager.start_download("A", "medium", progress)
            self.download_asr.release.set()
            self.assertTrue(progress.done.wait(WAIT))
        state, error = progress.reports[-1][2:]
        self.assertEqual(state, "error")
        # 回給那台的只有通用字句：例外原文可能含這台的檔案路徑；代碼讓那台說得出下一步
        self.assertEqual(error, DOWNLOAD_FAILED_DETAIL)
        self.assertEqual(progress.codes[-1], "disk_full")
        self.assertTrue(self.said("medium：下載失敗"))

    def test_the_error_reaches_the_asker_even_if_the_terminal_fails(self) -> None:
        def out(line: str) -> None:
            if "下載失敗" in line:
                raise OSError("the terminal is gone")
            self.out(line)

        self.download_asr.fail = OSError("disk full")
        manager = self.host.manager(out)
        progress = Progress()
        with self.assertLogs("kikitori.remote.host", "ERROR"):
            manager.start_download("A", "medium", progress)
            self.download_asr.release.set()
            self.assertTrue(progress.done.wait(WAIT))
        self.assertEqual(progress.reports[-1][2], "error")
        # 結束後登記已清掉
        manager.start_download("A", "medium", Progress())

    def test_stopping_the_host_cancels_its_downloads(self) -> None:
        progress = Progress()
        self.manager.start_download("A", "medium", progress)
        self.download_asr.started.get(timeout=WAIT)
        self.host.stop_server()
        self.download_asr.release.set()
        self.assertTrue(progress.done.wait(WAIT))
        self.assertTrue(self.download_asr.cancelled.is_set())
        self.assertEqual(progress.reports[-1][2], "error")

    def test_a_translation_pull_prints_progress_and_reports_to_the_asker(self) -> None:
        # host-translation-download：這台的 Ollama 下載，終端機印出誰要求的與進度
        progress = Progress()
        self.manager.start_translation_pull("Living room PC", "qwen3.5:9b", progress)
        self.assertEqual(self.translation.started.get(timeout=WAIT), "qwen3.5:9b")
        with self.assertRaises(HostManageError) as ctx:
            self.manager.start_translation_pull("A", "qwen3.5:9b", Progress())
        self.assertEqual(ctx.exception.code, "download_in_progress")
        self.translation.release.set()
        self.assertTrue(progress.done.wait(WAIT))
        self.assertEqual(progress.reports[-1], (100, 100, "done", None))
        self.assertTrue(self.said("「Living room PC」要這台下載翻譯模型 qwen3.5:9b"))
        self.assertTrue(self.said("qwen3.5:9b：50%"))
        self.assertTrue(self.said("qwen3.5:9b：完成"))
        # 能力快取已清：那台下一次讀 HostInfo 就看得到新模型
        self.assertGreaterEqual(self.capacity.invalidated, 1)
        self.manager.start_translation_pull("A", "qwen3.5:9b", Progress())

    def test_translation_server_problems_are_refused_before_starting(self) -> None:
        for state, code in (
            (
                {"reachable": False, "is_ollama": False},
                "translation_server_unreachable",
            ),
            (
                {"is_ollama": False, "auth_failed": True},
                "translation_server_auth_failed",
            ),
            ({"is_ollama": False}, "pull_unsupported"),
        ):
            with self.subTest(code=code):
                self.translation.state = SimpleNamespace(
                    **{
                        "reachable": True,
                        "is_ollama": True,
                        "auth_failed": False,
                        "error": "http://user:secret@10.0.0.5 said no",
                        **state,
                    }
                )
                with self.assertRaises(HostManageError) as ctx:
                    self.manager.start_translation_pull("A", "qwen3.5:9b", Progress())
                self.assertEqual(ctx.exception.code, code)
                self.assertNotIn("secret", ctx.exception.detail)
        self.assertTrue(self.translation.started.empty())

    def test_a_failed_translation_pull(self) -> None:
        self.translation.fail = OSError(errno.ENOSPC, "no space left on device")
        progress = Progress()
        with self.assertLogs("kikitori.remote.host", "ERROR"):
            self.manager.start_translation_pull("A", "qwen3.5:9b", progress)
            self.translation.release.set()
            self.assertTrue(progress.done.wait(WAIT))
        self.assertEqual(progress.reports[-1][2:], ("error", DOWNLOAD_FAILED_DETAIL))
        self.assertEqual(progress.codes[-1], "disk_full")
        self.assertTrue(self.said("qwen3.5:9b：下載失敗"))
        self.assertGreaterEqual(self.capacity.invalidated, 1)

    def test_the_pull_state_comes_from_the_translation_server(self) -> None:
        # HostInfo 的 translation_catalog.pull 與真的要求下載時的檢查一致
        self.assertEqual(self.host.pull_state(self.store.get(), None), "ok")
        self.translation.state = SimpleNamespace(
            reachable=True, is_ollama=False, auth_failed=False, error="404"
        )
        self.assertEqual(self.host.pull_state(self.store.get(), None), "not_ollama")

    def test_a_paired_computer_pulls_a_translation_model_while_serving(self) -> None:
        # 端到端：A 用 HostDownload(kind="translation") 請無介面主機的 Ollama 下載
        port = self.listen_on_loopback()
        a_id = load_or_create_identity(self.root / "a")
        self.trust.add(a_id.cert_path.read_bytes(), "Living room PC")
        servers = TrustStore(self.root / "a" / "servers.json")
        servers.add(self.identity.cert_path.read_bytes(), "127.0.0.1")
        self.host.start_server(self.out)
        download = HostDownload(
            identity=a_id,
            servers=servers,
            host="127.0.0.1",
            port=port,
            app_version="0.9.0",
            model="qwen3.5:9b",
            kind="translation",
        )
        self.addCleanup(download.cancel)
        download.start()
        self.translation.release.set()
        seen: list[dict[str, Any]] = []
        download.follow(seen.append)
        self.assertEqual(
            (seen[-1]["model"], seen[-1]["state"]), ("qwen3.5:9b", "done"), seen
        )
        self.assertTrue(self.said("「Living room PC」要這台下載翻譯模型 qwen3.5:9b"))

    def test_a_paired_computer_changes_the_model_while_serving(self) -> None:
        # 端到端：真的連線，A 用 set_host_models 改無介面主機的完整辨識模型
        port = self.listen_on_loopback()
        a_id = load_or_create_identity(self.root / "a")
        self.trust.add(a_id.cert_path.read_bytes(), "Living room PC")
        servers = TrustStore(self.root / "a" / "servers.json")
        servers.add(self.identity.cert_path.read_bytes(), "127.0.0.1")
        self.host.start_server(self.out)
        host_info = set_host_models(
            identity=a_id,
            servers=servers,
            host="127.0.0.1",
            port=port,
            app_version="0.3.1",
            asr={"final_model": "medium"},  # FakeCapacity 說它超出負荷：照樣套用
            translation={},
        )
        self.assertIsNotNone(host_info)
        self.store.load()
        self.assertEqual(self.store.get().asr.final_model, "medium")
        self.assertTrue(self.said("「Living room PC」把辨識模型改成"))


class LoadLineTest(HostCase):
    """compute-capacity 六：提供運算中按 s 顯示目前負荷一行。"""

    def server(self, load: dict[str, Any] | None, peers: int = 1) -> SimpleNamespace:
        return SimpleNamespace(
            peers=lambda: [
                SimpleNamespace(spki=bytes([i]), state="connected", session=None)
                for i in range(peers)
            ],
            current_load=lambda: load,
            stop=lambda: None,  # HostCase 收尾時呼叫 stop_server
        )

    @staticmethod
    def load(final_busy: float | None, backlog: int) -> dict[str, Any]:
        return {"final_busy": final_busy, "rtf": None, "backlog": backlog, "gpu": None}

    def test_nobody_is_using_this_computer(self) -> None:
        self.assertIn("目前沒有電腦在用這台", h.load_line(self.host))
        self.host.server = self.server(None, peers=0)
        self.assertIn("目前沒有電腦在用這台", h.load_line(self.host))

    def test_still_loading(self) -> None:
        self.host.server = self.server(None)
        self.assertIn("載入", h.load_line(self.host))

    def test_busy_and_vram(self) -> None:
        # 「一對多」：整台的負荷與台數
        self.host.server = self.server(self.load(0.45, 1), peers=2)
        self.host.vram = lambda: (6246, 11264)
        line = h.load_line(self.host)
        self.assertIn("正在替 2 台電腦處理（最多 4 台）", line)
        self.assertIn("45%", line)
        self.assertIn("待處理最多 1 句", line)
        self.assertIn("6.1／11.0 GB", line)

    def test_no_data_yet_and_no_gpu(self) -> None:
        self.host.server = self.server(self.load(None, 0))
        self.host.vram = lambda: None
        line = h.load_line(self.host)
        self.assertIn("還沒有資料", line)
        self.assertNotIn("GB", line)

    def test_s_while_serving(self) -> None:
        self.listen_on_loopback()
        h.serve(self.host, Script("s", "q"), self.out)
        self.assertTrue(self.said("目前沒有電腦在用這台"))
        self.assertIn("s＝", h.SERVING_HELP)


class MenuTest(HostCase):
    def test_menu_shows_the_fingerprint_and_returns(self) -> None:
        code = h.host_menu(Script("0"), self.out, lambda: self.host)
        self.assertEqual(code, 0)
        self.assertTrue(self.said(h.fingerprint(self.identity.spki)))

    def test_unreadable_identity_is_reported(self) -> None:
        def broken() -> h.ComputeHost:
            raise IdentityError("damaged key")

        self.assertEqual(h.host_menu(Script(), self.out, broken), 1)
        self.assertTrue(self.said("damaged key"))

    def test_a_damaged_identity_can_be_reset_from_the_menu(self) -> None:
        tries: list[int] = []

        def damaged_once() -> h.ComputeHost:
            tries.append(1)
            if len(tries) == 1:
                raise IdentityError("damaged key")
            return self.host

        self.assertEqual(h.host_menu(Script("y", "0"), self.out, damaged_once), 0)
        self.assertEqual(len(tries), 2)
        self.assertTrue(self.said("重新配對"))

    def test_reset_keeps_the_identity_when_the_lists_cannot_be_cleared(self) -> None:
        # 先清配對清單再換身分：清不掉時身分不變，可以重試
        before = self.host.identity.spki
        with mock.patch.object(
            TrustStore, "clear", side_effect=PermissionError("locked")
        ):
            h.host_menu(Script("8", "y", "0"), self.out, lambda: self.host)
        self.assertEqual(self.host.identity.spki, before)
        self.assertEqual(
            load_or_create_identity(self.root / "b" / "compute").spki, before
        )
        self.assertTrue(self.said("locked"))

    def test_reset_identity_forgets_every_pairing(self) -> None:
        other = load_or_create_identity(self.root / "a")
        self.trust.add(other.cert_path.read_bytes(), "Living room PC")
        before = self.host.identity.spki
        # 不確定就不重建
        h.host_menu(Script("8", "n", "0"), self.out, lambda: self.host)
        self.assertEqual(self.host.identity.spki, before)
        self.assertEqual(len(self.trust.peers()), 1)
        h.host_menu(Script("8", "y", "0"), self.out, lambda: self.host)
        self.assertNotEqual(self.host.identity.spki, before)
        self.assertEqual(self.trust.peers(), [])
        self.assertTrue(self.said(h.fingerprint(self.host.identity.spki)))


if __name__ == "__main__":
    unittest.main()


def fake_key(*parts: str) -> str:
    """組出假金鑰（原始碼裡只有片段，金鑰掃描才不會誤判）。"""
    return "-".join(parts)


class FakeProbe:
    """服務的 `GET /models`：記錄問了哪個網址，回設定好的結果。"""

    def __init__(self, info: TranslationServerInfo | None = None) -> None:
        self.info = info
        self.asked: list[tuple[str, str]] = []

    def __call__(self, base_url: str, api_key_env: str) -> TranslationServerInfo:
        self.asked.append((base_url, api_key_env))
        if self.info is not None:
            return self.info
        return TranslationServerInfo(
            base_url, False, True, models=("deepseek-flash", "deepseek-v4-pro")
        )


class TranslationServiceMenuTest(HostCase):
    """docs/specs/translation-api-key.md 四：主機選單「設定翻譯服務」。"""

    KEY = fake_key("sk", "host", "0123456789abcdef")

    def setUp(self) -> None:
        super().setUp()
        self.secrets = secrets_module.SecretStore(self.root / "b" / "secrets.json")
        patcher = mock.patch.object(secrets_module, "STORE", self.secrets)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.probe = FakeProbe()
        self.typed_keys: list[str] = []

    def getpass(self, prompt: str) -> str:
        self.typed_keys.append(prompt)
        return self.KEY

    def no_getpass(self, prompt: str) -> str:
        raise AssertionError(f"asked for a key: {prompt}")

    def configure(self, *answers: str, getpass: h.InputFn | None = None) -> bool:
        return h.configure_translation(
            self.host,
            Script(*answers),
            self.out,
            getpass_fn=getpass or self.getpass,
            probe=self.probe,
        )

    def translation(self) -> tuple[str, str, str]:
        t = self.host.settings.translation
        return t.base_url, t.fast_model, t.final_model

    def assert_key_never_shown(self) -> None:
        self.assertFalse(any(self.KEY in line for line in self.lines))

    def test_deepseek_saves_the_key_privately_and_the_chosen_models(self) -> None:
        self.assertTrue(self.configure("2", "1", "2"))
        self.assertEqual(
            self.translation(),
            ("https://api.deepseek.com", "deepseek-flash", "deepseek-v4-pro"),
        )
        self.assertEqual(self.secrets.file_key(), self.KEY)
        self.assertEqual(len(self.typed_keys), 1)
        self.assertEqual(self.probe.asked[0][0], "https://api.deepseek.com")
        self.assertTrue(self.said("下一場字幕"))
        self.assert_key_never_shown()

    def test_the_final_model_defaults_to_the_fast_one(self) -> None:
        self.assertTrue(self.configure("2", "2", ""))
        self.assertEqual(self.translation()[1:], ("deepseek-v4-pro", "deepseek-v4-pro"))

    def test_a_blank_key_keeps_the_stored_one(self) -> None:
        self.secrets.save_file_key(self.KEY)
        self.assertTrue(self.configure("2", "1", "1", getpass=lambda _p: ""))
        self.assertEqual(self.secrets.file_key(), self.KEY)
        self.assertTrue(self.said(self.KEY[-4:]))
        self.assert_key_never_shown()

    def test_a_bad_key_changes_nothing(self) -> None:
        before = self.translation()
        self.assertFalse(self.configure("2", getpass=lambda _p: "two words"))
        self.assertEqual(self.translation(), before)
        self.assertIsNone(self.secrets.file_key())
        self.assertEqual(self.probe.asked, [])

    def test_ollama_on_this_computer_needs_no_key(self) -> None:
        self.store.update({"translation": {"base_url": "https://api.deepseek.com"}})
        self.probe.info = TranslationServerInfo(
            "http://localhost:11434/v1", True, True, models=("qwen3.5:4b", "qwen3.5:9b")
        )
        self.assertTrue(self.configure("1", "", "2", getpass=self.no_getpass))
        self.assertEqual(
            self.translation(),
            ("http://localhost:11434/v1", "qwen3.5:4b", "qwen3.5:9b"),
        )

    def test_two_models_on_this_computers_ollama_are_said_to_cost_more(self) -> None:
        self.probe.info = TranslationServerInfo(
            "http://localhost:11434/v1", True, True, models=("qwen3.5:4b", "qwen3.5:9b")
        )
        self.assertTrue(self.configure("1", "1", "2", getpass=self.no_getpass))
        self.assertTrue(self.said("消耗會比較大"))
        self.assertTrue(self.said("qwen3.5:4b"))

    def test_one_model_on_ollama_is_not_warned(self) -> None:
        self.probe.info = TranslationServerInfo(
            "http://localhost:11434/v1", True, True, models=("qwen3.5:4b", "qwen3.5:9b")
        )
        self.assertTrue(self.configure("1", "2", "2", getpass=self.no_getpass))
        self.assertFalse(self.said("消耗會比較大"))

    def test_two_models_on_a_cloud_service_are_not_warned(self) -> None:
        self.assertTrue(self.configure("2", "1", "2"))
        self.assertFalse(self.said("消耗會比較大"))

    def test_a_plain_http_service_is_told_the_key_is_not_sent(self) -> None:
        self.probe.info = TranslationServerInfo(
            "http://192.168.1.5:8000/v1", False, True, models=("m",)
        )
        self.assertTrue(
            self.configure(
                "3", "http://192.168.1.5:8000/v1", "1", "1", getpass=self.no_getpass
            )
        )
        self.assertEqual(self.translation()[0], "http://192.168.1.5:8000/v1")
        self.assertTrue(self.said("https"))

    def test_an_invalid_address_changes_nothing(self) -> None:
        before = self.translation()
        self.assertFalse(
            self.configure("3", "ftp://example.com/v1", getpass=self.no_getpass)
        )
        self.assertEqual(self.translation(), before)
        self.assertTrue(self.said("無法儲存"))

    def test_a_rejected_key_is_reported_and_the_models_stay(self) -> None:
        self.probe.info = TranslationServerInfo(
            "https://api.deepseek.com", False, True, error="HTTP 401 from /models"
        )
        _, fast, final = self.translation()
        self.assertTrue(self.configure("2"))
        self.assertEqual(self.translation(), ("https://api.deepseek.com", fast, final))
        self.assertTrue(self.said("拒絕"))
        self.assert_key_never_shown()

    def test_an_unreachable_service_is_reported(self) -> None:
        self.probe.info = TranslationServerInfo(
            "https://api.deepseek.com", False, False, error="cannot connect"
        )
        self.assertTrue(self.configure("2"))
        self.assertTrue(self.said("cannot connect"))

    def test_the_stored_key_can_be_deleted(self) -> None:
        self.secrets.save_file_key(self.KEY)
        self.assertFalse(self.configure("4", "n", getpass=self.no_getpass))
        self.assertEqual(self.secrets.file_key(), self.KEY)
        self.assertTrue(self.configure("4", "y", getpass=self.no_getpass))
        self.assertIsNone(self.secrets.file_key())

    def test_blank_returns_without_changes(self) -> None:
        before = self.translation()
        self.assertFalse(self.configure("", getpass=self.no_getpass))
        self.assertEqual(self.translation(), before)

    def test_the_menu_entry_comes_after_choose_model(self) -> None:
        with mock.patch.object(h, "configure_translation") as configured:
            self.assertEqual(
                h.host_menu(Script("6", "0"), self.out, lambda: self.host), 0
            )
        self.assertTrue(configured.called)
        self.assertIn("6) 設定翻譯服務", h.MENU)
        self.assertIn("0) 返回", h.MENU)
