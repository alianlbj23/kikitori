"""遠端運算的訊息格式：嚴格驗證 JSON 控制訊息與二進位音訊訊框（docs/specs/remote-compute.md）。"""

import copy
import json
import unittest
from typing import Any

import numpy as np

from kikitori.config import Settings
from kikitori.engine.download_errors import DOWNLOAD_ERROR_CODES
from kikitori.hardware import (
    CpuInfo,
    CublasInfo,
    GpuInfo,
    HardwareInfo,
    MemoryInfo,
    TranslationServerInfo,
)
from kikitori.remote import capacity
from kikitori.remote import protocol as rp


def msg(**fields: object) -> str:
    return json.dumps(fields)


class AudioFrameTest(unittest.TestCase):
    def test_round_trip(self) -> None:
        audio = np.arange(-800, 800, dtype=np.int16)
        frame = rp.encode_audio(7, 48_000, audio)
        decoded = rp.decode_audio(frame)
        self.assertEqual((decoded.seq, decoded.start_sample), (7, 48_000))
        np.testing.assert_array_equal(decoded.audio, audio)
        self.assertEqual(decoded.audio.dtype, np.int16)

    def test_rejects_malformed_frames(self) -> None:
        good = rp.encode_audio(1, 0, np.zeros(160, dtype=np.int16))
        for bad in (
            b"",
            good[:5],  # 標頭不完整
            good + b"\x00",  # 奇數位元組
            rp.encode_audio(1, 0, np.zeros(0, dtype=np.int16)),  # 沒有音訊
            good[:12] + b"\x00\x00" * (rp.MAX_AUDIO_FRAME_SAMPLES + 1),  # 太長
        ):
            with self.subTest(size=len(bad)), self.assertRaises(rp.ProtocolViolation):
                rp.decode_audio(bad)
        with self.assertRaises(ValueError):
            rp.encode_audio(-1, 0, np.zeros(10, dtype=np.int16))
        with self.assertRaises(ValueError):
            rp.encode_audio(1, 0, np.zeros(10, dtype=np.float32))


class ClientMessageTest(unittest.TestCase):
    def test_hello(self) -> None:
        m = rp.parse_client(
            msg(type="hello", protocol_version=rp.PROTOCOL_VERSION, app_version="0.3.1")
        )
        self.assertIsInstance(m, rp.Hello)
        self.assertEqual(m.protocol_version, rp.PROTOCOL_VERSION)
        self.assertEqual(m.intent, "session")  # 省略＝session（舊版 A）

    def test_which_app_versions_understand_download_codes(self) -> None:
        # host.download_progress 的 code 從 0.5 起才有；舊版 A 拒絕不認得的欄位
        for version, expected in (
            ("0.5.0", True),
            ("0.5.1-beta.1", True),
            ("0.10.0", True),
            ("1.0.0", True),
            ("0.4.0", False),
            ("0.3.1", False),
            ("dev", False),
            ("", False),
        ):
            with self.subTest(version=version):
                self.assertEqual(rp.understands_download_codes(version), expected)

    def test_hello_intent(self) -> None:
        # compute-capacity 三：probe 只查能力（不佔 GPU）；session 省略不送，舊版 B 照樣接受
        self.assertNotIn("intent", json.loads(rp.client_hello("0.3.1")))
        probe = rp.parse_client(rp.client_hello("0.3.1", "probe"))
        assert isinstance(probe, rp.Hello)
        self.assertEqual(probe.intent, "probe")
        session = rp.parse_client(
            msg(type="hello", protocol_version=1, app_version="0.3.1", intent="session")
        )
        assert isinstance(session, rp.Hello)
        self.assertEqual(session.intent, "session")
        # compute-capacity 七：manage 改運算主機的模型（也不佔 GPU）
        manage = rp.parse_client(rp.client_hello("0.3.1", "manage"))
        assert isinstance(manage, rp.Hello)
        self.assertEqual(manage.intent, "manage")
        for intent in ("admin", 1, None, ["probe"]):
            with self.subTest(intent=intent), self.assertRaises(rp.ProtocolViolation):
                rp.parse_client(
                    msg(
                        type="hello",
                        protocol_version=1,
                        app_version="0.3.1",
                        intent=intent,
                    )
                )

    def test_session_start_takes_only_whitelisted_settings(self) -> None:
        patch = {
            "source_language": "ja",
            "target_language": "zh-TW",
            "translation": {
                "enabled": True,
                "session_info": "主播：テスト",
                "glossary": {"builtin": True},
            },
            "speakers": {"enabled": True, "count": 3},
            "media": {"pause_secs": 0.6},
        }
        m = rp.parse_client(msg(type="session.start", mode="media", settings=patch))
        self.assertIsInstance(m, rp.SessionStart)
        merged = rp.session_settings(Settings(), m)
        self.assertEqual(merged.target_language, "zh-TW")
        self.assertEqual(merged.translation.session_info, "主播：テスト")
        self.assertEqual(merged.speakers.count, 3)

    def test_session_start_refuses_what_would_reconfigure_the_server(self) -> None:
        # 翻譯伺服器網址、模型、金鑰環境變數、裝置、遠端設定：A 不能改 B 的這些（SSRF、任意模型）
        for patch in (
            {"translation": {"base_url": "http://169.254.169.254/"}},
            {"translation": {"api_key_env": "AWS_SECRET_ACCESS_KEY"}},
            {"translation": {"final_model": "evil:latest"}},
            {"asr": {"device": "cuda"}},
            {"asr": {"final_compute_type": "float32"}},
            {"asr": {"cuda_library_dirs": ["/tmp/evil"]}},
            {"compute": {"server_enabled": True}},
            {"ui": {}},
            {"media": {"device_id": "x"}},
        ):
            with self.subTest(patch=patch), self.assertRaises(rp.ProtocolViolation):
                rp.parse_client(msg(type="session.start", mode="media", settings=patch))

    def test_session_start_can_no_longer_pick_the_asr_models(self) -> None:
        # compute-capacity 七：A 不再指定這一場的模型（改成 host.set_models 直接改 B 的設定）
        for asr in ({"final_model": "large-v3"}, {"fast_model": "base"}, {}):
            with self.subTest(asr=asr), self.assertRaises(rp.ProtocolViolation):
                rp.parse_client(
                    msg(type="session.start", mode="media", settings={"asr": asr})
                )
        plain = json.loads(rp.client_session_start("media", Settings()))
        self.assertNotIn("asr", plain["settings"])

    def test_session_start_settings_are_validated_like_local_ones(self) -> None:
        m = rp.parse_client(
            msg(
                type="session.start",
                mode="media",
                settings={"target_language": "klingon"},
            )
        )
        with self.assertRaises(rp.ProtocolViolation):
            rp.session_settings(Settings(), m)

    def test_other_client_messages(self) -> None:
        self.assertIsInstance(rp.parse_client(msg(type="session.stop")), rp.SessionStop)
        t = rp.parse_client(msg(type="session.set_translation", enabled=False))
        self.assertIsInstance(t, rp.SetTranslation)
        self.assertFalse(t.enabled)
        p = rp.parse_client(msg(type="ping", nonce=12))
        self.assertEqual(p.nonce, 12)

    def test_rejects_malformed_client_messages(self) -> None:
        for raw in (
            "not json",
            "[]",
            "{}",
            msg(type="exec", cmd="rm -rf /"),
            msg(type="hello", protocol_version="1", app_version="x"),
            msg(type="hello", protocol_version=1, app_version="x", extra=1),
            msg(type="session.start", mode="karaoke", settings={}),
            msg(type="session.start", mode="media", settings=[]),
            msg(type="session.set_translation", enabled="yes"),
            msg(type="ping", nonce=-1),
            msg(type="hello", protocol_version=1, app_version="x" * 100),
            "x" * (rp.MAX_TEXT_BYTES + 1),
        ):
            with self.subTest(raw=raw[:60]), self.assertRaises(rp.ProtocolViolation):
                rp.parse_client(raw)


class ManageMessageTest(unittest.TestCase):
    """compute-capacity 七：A 改運算主機的模型、請它下載（`hello intent manage` 之後的一則請求）。"""

    def test_set_models_round_trip(self) -> None:
        text = rp.client_set_models(
            {"final_model": "large-v3"}, {"fast_model": "qwen3.5:4b"}
        )
        m = rp.parse_client(text)
        assert isinstance(m, rp.HostSetModels)
        self.assertEqual(m.asr, {"final_model": "large-v3"})
        self.assertEqual(m.translation, {"fast_model": "qwen3.5:4b"})
        only_asr = rp.parse_client(rp.client_set_models({"fast_model": "base"}, {}))
        assert isinstance(only_asr, rp.HostSetModels)
        self.assertEqual(
            (only_asr.asr, only_asr.translation), ({"fast_model": "base"}, {})
        )
        self.assertNotIn(
            "translation", json.loads(rp.client_set_models({"fast_model": "base"}, {}))
        )

    def test_set_models_rejects_bad_requests(self) -> None:
        for fields in (
            {},  # 什麼都沒改
            {"asr": {}},
            {"asr": {"device": "cuda"}},  # 只能改模型
            {"asr": {"final_model": "../evil"}},
            {"asr": {"final_model": "x" * 101}},
            {"asr": {"final_model": 5}},
            {"asr": "large-v3"},
            {"translation": {"base_url": "http://169.254.169.254/"}},
            {"translation": {"final_model": ""}},
            {"translation": {"final_model": " qwen"}},
            {"translation": {"final_model": "qwen\n"}},
            {"translation": {"final_model": "q" * 201}},
            {"translation": {"final_model": None}},
            # 與 A 的 Rust／TS 同一條規則（is_portable_model_name）：B 存進設定的名稱 A 一定收得下
            {"translation": {"final_model": "qwen..x"}},
            {"translation": {"final_model": "-qwen"}},
            {"translation": {"final_model": "qwen 9b"}},
            {"translation": {"final_model": "通訳モデル"}},
            {"asr": {"final_model": "base"}, "compute": {"server_enabled": True}},
        ):
            with self.subTest(fields=fields), self.assertRaises(rp.ProtocolViolation):
                rp.parse_client(msg(type="host.set_models", **fields))

    def test_set_models_accepts_ollama_style_names(self) -> None:
        for name in ("qwen3.5:9b", "hf.co/SakuraLLM/Sakura-GalTransl-7B-v3:IQ4_XS"):
            with self.subTest(name=name):
                m = rp.parse_client(
                    msg(type="host.set_models", translation={"final_model": name})
                )
                assert isinstance(m, rp.HostSetModels)
                self.assertEqual(m.translation, {"final_model": name})

    def test_download_request(self) -> None:
        m = rp.parse_client(rp.client_download("large-v3"))
        assert isinstance(m, rp.HostDownload)
        self.assertEqual(m.model, "large-v3")
        for fields in ({}, {"model": "../x"}, {"model": 1}, {"model": "a", "url": "x"}):
            with self.subTest(fields=fields), self.assertRaises(rp.ProtocolViolation):
                rp.parse_client(msg(type="host.download", **fields))

    def test_pull_translation_request(self) -> None:
        # host-translation-download：A 請 B 的 Ollama 下載翻譯模型（是否在內建清單由 B 判斷）
        for name in ("qwen3.5:9b", "hf.co/SakuraLLM/Sakura-GalTransl-7B-v3:IQ4_XS"):
            with self.subTest(name=name):
                m = rp.parse_client(rp.client_pull_translation(name))
                assert isinstance(m, rp.HostPullTranslation)
                self.assertEqual(m.model, name)
        for fields in (
            {},
            {"model": ""},
            {"model": "qwen..x"},
            {"model": " qwen"},
            {"model": "qwen 9b"},
            {"model": "q" * 201},
            {"model": 1},
            {"model": "qwen3.5:9b", "url": "http://169.254.169.254/"},
        ):
            with self.subTest(fields=fields), self.assertRaises(rp.ProtocolViolation):
                rp.parse_client(msg(type="host.pull_translation", **fields))

    def test_download_replies_carry_translation_model_names(self) -> None:
        # 翻譯模型的下載沿用 host.download_started／progress：model 可以是 Ollama 名稱
        name = "hf.co/SakuraLLM/Sakura-GalTransl-7B-v3:IQ4_XS"
        self.assertEqual(rp.parse_server(rp.host_download_started(name))["model"], name)
        progress = rp.parse_server(
            rp.host_download_progress(name, 5, 10, "downloading", None)
        )
        self.assertEqual((progress["model"], progress["state"]), (name, "downloading"))
        # 兩種規則都不收的值（`qwen..x` 這類符合辨識模型 id，照收）
        for bad in ("qwen 9b", "a/../b", "/x", ""):
            with self.subTest(bad=bad), self.assertRaises(rp.ProtocolViolation):
                rp.parse_server(msg(type="host.download_started", model=bad))

    def test_translation_server_errors_are_host_error_codes(self) -> None:
        for code in (
            "translation_server_unreachable",
            "translation_server_auth_failed",
            "pull_unsupported",
        ):
            with self.subTest(code=code):
                self.assertIn(code, rp.HOST_ERROR_CODES)
                self.assertEqual(
                    rp.parse_server(rp.host_error(code, "x"))["code"], code
                )

    def test_replies_round_trip(self) -> None:
        updated = rp.parse_server(rp.host_updated(HOST))
        self.assertEqual(updated["host"], HOST)
        # 不合格的 HostInfo 當 null（與 welcome 相同），回覆本身照收
        with self.assertLogs("kikitori.remote.protocol", "WARNING"):
            self.assertIsNone(rp.parse_server(rp.host_updated({"device": 1}))["host"])
        for code in rp.HOST_ERROR_CODES:
            with self.subTest(code=code):
                m = rp.parse_server(rp.host_error(code, "why"))
                self.assertEqual((m["code"], m["detail"]), (code, "why"))
        self.assertEqual(
            rp.parse_server(rp.host_download_started("base"))["model"], "base"
        )
        progress = rp.parse_server(
            rp.host_download_progress("base", 10, 100, "downloading", None)
        )
        self.assertEqual(
            (progress["downloaded_bytes"], progress["total_bytes"], progress["state"]),
            (10, 100, "downloading"),
        )
        failed = rp.parse_server(
            rp.host_download_progress("base", 0, 100, "error", "e" * 5000)
        )
        self.assertEqual(len(failed["error"]), rp.MAX_DETAIL_CHARS)
        # 沒有代碼時不帶 code 欄位（舊版 A 拒絕不認得的欄位）
        self.assertNotIn("code", failed)
        # 0.5 起失敗附上下載錯誤代碼，A 的介面才說得出下一步
        coded = rp.parse_server(
            rp.host_download_progress("base", 0, 100, "error", "x", "disk_full")
        )
        self.assertEqual(coded["code"], "disk_full")
        # 與引擎的代碼相同（protocol 不匯入 engine，所以各自列一份）
        self.assertEqual(rp.DOWNLOAD_ERROR_CODES, DOWNLOAD_ERROR_CODES)

    def test_tls_download_code_is_recognized_and_round_trips(self) -> None:
        self.assertIn("tls", rp.DOWNLOAD_ERROR_CODES)
        message = rp.parse_server(
            rp.host_download_progress("base", 0, 100, "error", "TLS failed", "tls")
        )
        self.assertEqual((message["code"], message["error"]), ("tls", "TLS failed"))

    def test_bad_replies_are_violations(self) -> None:
        good = json.loads(rp.host_download_progress("base", 1, 2, "downloading", None))
        for raw in (
            msg(type="host.error", code="rm_rf", detail="x"),
            msg(type="host.error", code="unknown_model", detail=1),
            msg(type="host.error", code="unknown_model", detail="x" * 501),
            msg(type="host.download_started", model="../x"),
            msg(type="host.download_started", model="base", extra=1),
            json.dumps(dict(good, state="paused")),
            json.dumps(dict(good, downloaded_bytes=-1)),
            json.dumps(dict(good, total_bytes=True)),
            json.dumps(dict(good, error=5)),
            json.dumps(dict(good, state="error", error="x", code=3)),
            json.dumps(dict(good, state="error", error="x", code="Bad Code!")),
            json.dumps(dict(good, model="../x")),
            json.dumps(dict(good, extra=1)),
            msg(type="host.updated"),
        ):
            with self.subTest(raw=raw[:60]), self.assertRaises(rp.ProtocolViolation):
                rp.parse_server(raw)


class ServerMessageTest(unittest.TestCase):
    def test_round_trip_of_server_messages(self) -> None:
        cases = [
            rp.welcome("0.3.1", {"fast": "small", "final": "large-v3"}),
            rp.busy("another computer is connected"),
            rp.status(
                "loading", None, None, {"step": "asr_fast", "done": 1, "total": 2}
            ),
            rp.event(
                "subtitle", {"utterance_id": 1, "original": "a", "is_final": True}
            ),
            rp.ack(16000),
            rp.pong(12),
        ]
        for text in cases:
            with self.subTest(text=text[:40]):
                m = rp.parse_server(text)
                self.assertEqual(json.loads(text)["type"], m["type"])

    def test_rejects_unknown_or_malformed_server_messages(self) -> None:
        for raw in (
            "[]",
            msg(type="shell"),
            msg(type="ack", sample=-5),
            msg(type="event", name="x", data=1),
        ):
            with self.subTest(raw=raw), self.assertRaises(rp.ProtocolViolation):
                rp.parse_server(raw)

    def test_status_from_the_server_is_validated(self) -> None:
        # B 的回傳是不可信輸入：code 只收白名單、detail 有長度上限、data 只收載入進度
        ok = (
            msg(type="status", state="running", detail=None, code=None, data=None),
            msg(type="status", state="error", detail="x", code="model_not_downloaded"),
            msg(
                type="status",
                state="loading",
                data={"step": "asr_final", "done": 2, "total": 3},
            ),
        )
        for raw in ok:
            with self.subTest(ok=raw):
                rp.parse_server(raw)
        bad = (
            msg(type="status", state="error", code="run_shell"),
            msg(type="status", state="error", detail="x" * (rp.MAX_DETAIL_CHARS + 1)),
            msg(type="status", state="error", detail=5),
            msg(
                type="status",
                state="loading",
                data={"step": "a", "done": 3, "total": 2},
            ),
            msg(type="status", state="loading", data={"step": "a", "done": 1}),
            msg(type="status", state="loading", data={"url": "http://x"}),
            msg(type="status", state="idle", extra=1),
        )
        for raw in bad:
            with self.subTest(bad=raw), self.assertRaises(rp.ProtocolViolation):
                rp.parse_server(raw)

    def test_resume_messages(self) -> None:
        # T12：斷線續接
        parsed = rp.parse_client(rp.client_session_resume(3, 17))
        self.assertEqual(parsed, rp.SessionResume(3, 17))
        for text in (
            rp.session_started(3),
            rp.resumed(3, 160000, "running"),
            rp.resume_failed("too late"),
        ):
            with self.subTest(text=text):
                rp.parse_server(text)
        for raw in (
            msg(type="session.resume", session_id=0, last_final_id=0),
            msg(type="session.resume", session_id=1),
            msg(type="session.resume", session_id=1, last_final_id=-1, x=1),
        ):
            with self.subTest(bad=raw), self.assertRaises(rp.ProtocolViolation):
                rp.parse_client(raw)
        for raw in (
            msg(type="resumed", session_id=1, sample=-1, state="running"),
            msg(type="resumed", session_id=1, sample=5, state="sleeping"),
            msg(type="session.started"),
        ):
            with self.subTest(bad=raw), self.assertRaises(rp.ProtocolViolation):
                rp.parse_server(raw)

    def test_odd_json_values_are_protocol_violations(self) -> None:
        # 審查第 4、5 點：不可雜湊的值（list／dict）做成員判斷會丟 TypeError、深層巢狀會丟
        # RecursionError——都必須變成 ProtocolViolation（連線層據此關閉），不能變成未處理例外
        for raw in (
            msg(type="status", state=[1]),
            msg(type="status", state="error", code={"a": 1}),
            msg(type="event", name=["subtitle"], data={}),
            msg(type="resumed", session_id=1, sample=0, state={"x": 1}),
            "[" * 100_000 + "]" * 100_000,
        ):
            with self.subTest(raw=raw[:40]), self.assertRaises(rp.ProtocolViolation):
                rp.parse_server(raw)
        for raw in (
            msg(type="session.start", mode=["media"], settings={}),
            '{"type": "ping", "nonce": ' + "[" * 100_000 + "]" * 100_000 + "}",
        ):
            with self.subTest(raw=raw[:40]), self.assertRaises(rp.ProtocolViolation):
                rp.parse_client(raw)

    def test_long_details_are_truncated_when_sent(self) -> None:
        text = rp.status("error", "e" * 5000, "load_error")
        self.assertEqual(len(rp.parse_server(text)["detail"]), rp.MAX_DETAIL_CHARS)


class PortableModelNameTest(unittest.TestCase):
    """翻譯模型名稱的共同規則（A 的 Rust `validate_translation_model`、TS `isTranslationModelName`）。"""

    def test_accepted(self) -> None:
        for name in (
            "a",
            "qwen3.5:9b",
            "hf.co/SakuraLLM/Sakura-GalTransl-7B-v3:IQ4_XS",
            "gemma3_12b-it.q4",
            "9" + "x" * 199,
        ):
            with self.subTest(name=name):
                self.assertTrue(rp.is_portable_model_name(name))

    def test_rejected(self) -> None:
        for name in (
            "",
            "x" * 201,
            " qwen",
            "qwen ",
            "qwen 9b",
            "-qwen",
            ".qwen",
            "/qwen",
            ":qwen",
            "qwen..9b",
            "hf.co/../etc",
            "qwen\n",
            "qwen\x00",
            "qwen@latest",
            "C:\\models\\qwen",
            "通訳",
            "ｑwen",
            "qwen" + chr(0x202E),
            None,
            5,
            ["qwen"],
        ):
            with self.subTest(name=repr(name)[:40]):
                self.assertFalse(rp.is_portable_model_name(name))


HOST: dict[str, Any] = {
    "gpu": {"name": "NVIDIA GeForce GTX 1080 Ti", "vram_total_mb": 11264},
    "device": "cuda",
    "compute_type": "int8_float16",
    "current": {
        "fast": "large-v3-turbo",
        "final": "large-v3",
        "translation": {"fast": "qwen3.5:4b", "final": "qwen3.5:9b"},
    },
    "recommended": {"fast": "large-v3-turbo", "final": "large-v3"},
    "models": [
        {
            "id": "large-v3",
            "downloaded": True,
            "need_mb": 2140,
            "fit": "ok",
            "fit_as_fast": "tight",
            "speed": {
                "measured": True,
                "device": "cuda",
                "compute_type": "int8_float16",
                "speed_fit": "ok",
                "rtf": 0.12,
                "final_busy": 0.31,
                "sessions": 4,
                "measured_at": "2026-12-02T08:00:00+00:00",
                "estimated_cpu_latency_ms": None,
            },
        },
        {
            "id": "small",
            "downloaded": False,
            "need_mb": 650,
            "fit": None,
            "fit_as_fast": None,
            "speed": None,
        },
    ],
    "translation_model": "qwen3.5:9b",
    "translation_models": ["qwen3.5:4b", "qwen3.5:9b", "hf.co/x/y:Q4_K_M"],
    "translation_catalog": {
        "pull": "ok",
        "models": [
            {
                "name": "qwen3.5:9b",
                "label": "Qwen3.5 9B",
                "approx_gb": 6.6,
                "license": "Apache-2.0",
                "commercial_use": True,
                "excluded_regions": [],
                "recommended_for": ["final"],
                "fit": "ok",
            },
            {
                "name": "hy-mt1.5-7b:latest",
                "label": "Hy-MT1.5 7B",
                "approx_gb": None,
                "license": "Tencent HY Community License",
                "commercial_use": True,
                "excluded_regions": ["EU", "UK", "KR"],
                "recommended_for": [],
                "fit": None,
            },
        ],
    },
}

CATALOG_ENTRY: dict[str, Any] = HOST["translation_catalog"]["models"][0]


def with_host(**changes: Any) -> dict[str, Any]:
    host = copy.deepcopy(HOST)
    host.update(changes)
    return host


class HostInfoTest(unittest.TestCase):
    """compute-capacity 三：A 逐欄驗證 `welcome.host`，不合格整個當 null、連線照常。"""

    def parse(self, host: object) -> object:
        # 自己組 JSON：惡意的 B 不會經過 `welcome()`
        welcome = json.loads(rp.welcome("0.3.1", {"fast": "a", "final": "b"}))
        welcome["host"] = host
        return rp.parse_server(json.dumps(welcome))["host"]

    def test_a_good_host_info_round_trips(self) -> None:
        self.assertEqual(self.parse(HOST), HOST)
        cpu = with_host(gpu=None, recommended=None, device="cpu")
        self.assertEqual(self.parse(cpu), cpu)
        # 舊版 B 沒有 host：null
        self.assertIsNone(rp.parse_server(rp.welcome("0.3.1", {}))["host"])
        # compute-capacity 七之前的 B：沒有翻譯模型的欄位，補成 null
        old = copy.deepcopy(HOST)
        del old["translation_models"]
        del old["translation_catalog"]
        del old["current"]["translation"]
        parsed = self.parse(old)
        assert isinstance(parsed, dict)
        self.assertIsNone(parsed["translation_models"])
        self.assertIsNone(parsed["translation_catalog"])
        self.assertIsNone(parsed["current"]["translation"])
        # 翻譯伺服器連不上：清單是 null
        unreachable = with_host(translation_models=None)
        self.assertEqual(self.parse(unreachable), unreachable)
        # 還沒有 fit_as_fast 的 B：每個模型的 fit_as_fast 補成 null
        no_fast = copy.deepcopy(HOST)
        for model in no_fast["models"]:
            del model["fit_as_fast"]
        parsed = self.parse(no_fast)
        assert isinstance(parsed, dict)
        self.assertEqual([m["fit_as_fast"] for m in parsed["models"]], [None, None])
        self.assertEqual(parsed["models"][0]["fit"], "ok")

    def test_speed_without_measurement_and_from_older_hosts(self) -> None:
        # hardware.md「速度校正」：沒量過時 measured false、speed_fit null；舊版 B 沒有 speed
        unmeasured = {
            "measured": False,
            "device": "cpu",
            "compute_type": "int8",
            "speed_fit": None,
            "rtf": None,
            "final_busy": None,
            "sessions": 0,
            "measured_at": None,
            "estimated_cpu_latency_ms": 1360,
        }
        host = copy.deepcopy(HOST)
        host["models"][1]["speed"] = unmeasured
        self.assertEqual(self.parse(host), host)
        old = copy.deepcopy(HOST)
        for model in old["models"]:
            del model["speed"]
        parsed = self.parse(old)
        assert isinstance(parsed, dict)
        self.assertEqual([m["speed"] for m in parsed["models"]], [None, None])

    def test_a_bad_speed_is_dropped_alone(self) -> None:
        # 速度只是參考：不合格時只丟那個模型的 speed，辨識模型與記憶體的 fit 照常顯示
        good = HOST["models"][0]["speed"]
        for change in (
            {"measured": "yes"},
            {"device": "tpu"},
            {"compute_type": "<b>"},
            {"speed_fit": "great"},
            {"rtf": -1},
            {"rtf": 1001},
            {"rtf": "fast"},
            {"final_busy": 1.5},
            {"sessions": -1},
            {"sessions": True},
            {"measured_at": "x" * 65},
            {"estimated_cpu_latency_ms": -3},
            # 沒有實測卻宣稱順暢：不可信
            {"measured": False},
        ):
            with self.subTest(change=change):
                host = copy.deepcopy(HOST)
                host["models"][0]["speed"] = {**good, **change}
                with self.assertLogs("kikitori.remote.protocol", "WARNING"):
                    parsed = self.parse(host)
                assert isinstance(parsed, dict)
                self.assertIsNone(parsed["models"][0]["speed"])
                self.assertEqual(parsed["models"][0]["fit"], "ok")
        host = copy.deepcopy(HOST)
        host["models"][0]["speed"] = "fast"
        with self.assertLogs("kikitori.remote.protocol", "WARNING"):
            parsed = self.parse(host)
        assert isinstance(parsed, dict)
        self.assertIsNone(parsed["models"][0]["speed"])

    def test_bad_translation_fields_are_dropped_alone(self) -> None:
        # 翻譯欄位不標示任何辨識模型：只丟那一欄，辨識的部分照常顯示（與 A 的 TS 相同）
        for changes, field in (
            ({"translation_model": "x" * 201}, "translation_model"),
            ({"translation_model": "qwen\x00"}, "translation_model"),
            ({"translation_model": "qwen..9b"}, "translation_model"),
            ({"translation_model": "通訳モデル"}, "translation_model"),
            ({"translation_model": ""}, "translation_model"),
            ({"translation_model": 5}, "translation_model"),
            ({"translation_models": "qwen3.5:9b"}, "translation_models"),
            (
                {"translation_models": ["q"] * (rp.MAX_HOST_TRANSLATION_MODELS + 1)},
                "translation_models",
            ),
        ):
            with (
                self.subTest(changes=str(changes)[:60]),
                self.assertLogs("kikitori.remote.protocol", "WARNING"),
            ):
                parsed = self.parse(with_host(**changes))
                assert isinstance(parsed, dict)
                self.assertIsNone(parsed[field])
                self.assertEqual(parsed["models"], HOST["models"])
                self.assertEqual(parsed["gpu"], HOST["gpu"])
        for translation in (
            "q",
            {"fast": "q\n", "final": "q"},
            {"fast": "q"},
            {"fast": "qwen..9b", "final": "qwen3.5:9b"},
            {"fast": "qwen3.5:9b", "final": " qwen"},
            {"fast": 5, "final": "q"},
        ):
            current = dict(HOST["current"], translation=translation)
            with (
                self.subTest(translation=translation),
                self.assertLogs("kikitori.remote.protocol", "WARNING"),
            ):
                parsed = self.parse(with_host(current=current))
                assert isinstance(parsed, dict)
                self.assertIsNone(parsed["current"]["translation"])
                self.assertEqual(parsed["current"]["final"], "large-v3")
        # B 沒設翻譯模型（空字串）照收
        empty = dict(HOST["current"], translation={"fast": "", "final": ""})
        parsed = self.parse(with_host(current=empty))
        assert isinstance(parsed, dict)
        self.assertEqual(parsed["current"]["translation"], {"fast": "", "final": ""})

    def test_odd_installed_translation_models_are_skipped(self) -> None:
        listed = ["qwen3.5:4b", "", 5, "q" * 201, "qwen" + chr(0x202E), "a..b", "ok:1"]
        with self.assertLogs("kikitori.remote.protocol", "WARNING"):
            parsed = self.parse(with_host(translation_models=listed))
        assert isinstance(parsed, dict)
        self.assertEqual(parsed["translation_models"], ["qwen3.5:4b", "ok:1"])

    def test_every_pull_state_round_trips(self) -> None:
        self.assertEqual(rp.TRANSLATION_PULL_STATES, capacity.PULL_STATES)
        for pull in rp.TRANSLATION_PULL_STATES:
            with self.subTest(pull=pull):
                catalog = {"pull": pull, "models": []}
                parsed = self.parse(with_host(translation_catalog=catalog))
                assert isinstance(parsed, dict)
                self.assertEqual(parsed["translation_catalog"], catalog)

    def test_a_bad_catalog_is_dropped_alone(self) -> None:
        # 下載清單只是翻譯的附加功能：整體不合格時只丟這一欄，辨識的部分照常顯示
        models = HOST["translation_catalog"]["models"]
        for catalog in (
            "qwen3.5:9b",
            {"pull": "maybe", "models": models},
            {"pull": None, "models": models},
            {"models": models},
            {"pull": "ok", "models": "qwen3.5:9b"},
            {"pull": "ok"},
            {
                "pull": "ok",
                "models": [CATALOG_ENTRY] * (rp.MAX_HOST_TRANSLATION_MODELS + 1),
            },
        ):
            with (
                self.subTest(catalog=str(catalog)[:60]),
                self.assertLogs("kikitori.remote.protocol", "WARNING"),
            ):
                parsed = self.parse(with_host(translation_catalog=catalog))
                assert isinstance(parsed, dict)
                self.assertIsNone(parsed["translation_catalog"])
                self.assertEqual(parsed["models"], HOST["models"])
                self.assertEqual(
                    parsed["translation_models"], HOST["translation_models"]
                )

    def test_odd_catalog_entries_are_skipped(self) -> None:
        for change in (
            {"name": "qwen 9b"},
            {"name": "qwen..x"},
            {"name": None},
            {"label": ""},
            {"label": "x" * 65},
            {"label": "Qwen" + chr(0x202E)},
            {"label": 5},
            {"approx_gb": -1},
            {"approx_gb": 1025},
            {"approx_gb": True},
            {"approx_gb": "6.6"},
            {"approx_gb": float("nan")},
            {"license": ""},
            {"license": "x" * 65},
            {"license": "MIT\n"},
            {"commercial_use": "yes"},
            {"commercial_use": None},
            {"excluded_regions": "EU"},
            {"excluded_regions": ["EU", "<b>"]},
            {"excluded_regions": ["EU"] * 9},
            {"recommended_for": ["fast", "slow"]},
            {"recommended_for": ["fast", "fast"]},
            {"recommended_for": "fast"},
            {"fit": "great"},
        ):
            with self.subTest(change=change):
                bad = {**CATALOG_ENTRY, **change}
                second = HOST["translation_catalog"]["models"][1]
                catalog = {"pull": "ok", "models": [bad, second]}
                with self.assertLogs("kikitori.remote.protocol", "WARNING"):
                    parsed = self.parse(with_host(translation_catalog=catalog))
                assert isinstance(parsed, dict)
                self.assertEqual(
                    parsed["translation_catalog"], {"pull": "ok", "models": [second]}
                )
        for entry in ("qwen3.5:9b", None, []):
            with (
                self.subTest(entry=entry),
                self.assertLogs("kikitori.remote.protocol", "WARNING"),
            ):
                catalog = {"pull": "ok", "models": [entry, CATALOG_ENTRY]}
                parsed = self.parse(with_host(translation_catalog=catalog))
                assert isinstance(parsed, dict)
                self.assertEqual(
                    parsed["translation_catalog"]["models"], [CATALOG_ENTRY]
                )
        # 同一個名稱出現兩次：只留第一筆（A 的列表以名稱當鍵）
        twice = {"pull": "ok", "models": [CATALOG_ENTRY, CATALOG_ENTRY]}
        with self.assertLogs("kikitori.remote.protocol", "WARNING"):
            parsed = self.parse(with_host(translation_catalog=twice))
        assert isinstance(parsed, dict)
        self.assertEqual(parsed["translation_catalog"]["models"], [CATALOG_ENTRY])

    def test_unknown_catalog_fields_are_dropped(self) -> None:
        entry = {**CATALOG_ENTRY, "url": "http://evil/"}
        parsed = self.parse(
            with_host(translation_catalog={"pull": "ok", "models": [entry], "x": 1})
        )
        assert isinstance(parsed, dict)
        self.assertEqual(
            parsed["translation_catalog"], {"pull": "ok", "models": [CATALOG_ENTRY]}
        )

    def test_what_the_host_builds_parses(self) -> None:
        # B 的 capacity 組出來的 HostInfo，A 原樣收得下（兩邊的上限與格式一致）
        gib = 1024**3
        info = HardwareInfo(
            os="linux",
            os_version="Ubuntu 24.04",
            machine="aarch64",
            cpu=CpuInfo("Fake CPU", 20, 20, "aarch64"),
            memory=MemoryInfo(128 * gib, 100 * gib),
            gpus=(GpuInfo(0, "NVIDIA GB10", 131072, 500, "580.95", "12.1"),),
            apple_silicon=False,
            cublas=CublasInfo(True, True, ("/usr/local/cuda",)),
            translation_server=TranslationServerInfo(
                "http://127.0.0.1:11434/v1", True, True, ("qwen3.5:4b",)
            ),
        )
        built = capacity.build_host_info(Settings(), info, ["large-v3"], pull="ok")
        parsed = rp.parse_host_info(json.loads(json.dumps(built)))
        assert isinstance(parsed, dict)
        self.assertEqual(parsed["translation_catalog"], built["translation_catalog"])
        self.assertEqual(len(built["translation_catalog"]["models"]), 6)

    def test_unknown_fields_are_dropped(self) -> None:
        extra = with_host(script="<img onerror=x>")
        extra["models"][0]["exec"] = "rm -rf /"
        parsed = self.parse(extra)
        assert isinstance(parsed, dict)
        self.assertNotIn("script", parsed)
        self.assertNotIn("exec", parsed["models"][0])

    def test_malicious_values_make_the_whole_host_null(self) -> None:
        many = [
            {"id": f"m{i}", "downloaded": True, "need_mb": 1, "fit": "ok"}
            for i in range(rp.MAX_HOST_MODELS + 1)
        ]
        model = HOST["models"][0]
        bad = (
            [],
            "host",
            with_host(gpu={"name": "x" * 65, "vram_total_mb": 1}),
            with_host(gpu={"name": "", "vram_total_mb": 1}),
            with_host(gpu={"name": "GPU", "vram_total_mb": -1}),
            with_host(gpu={"name": "GPU", "vram_total_mb": 1_048_577}),
            with_host(gpu={"name": "GPU", "vram_total_mb": True}),
            with_host(gpu={"name": "GPU", "vram_total_mb": 1.5}),
            with_host(gpu={"name": "GPU"}),
            with_host(gpu={"name": "GPU\u202e", "vram_total_mb": 1}),
            with_host(device="tpu"),
            with_host(compute_type="<script>"),
            with_host(compute_type=None),
            with_host(current={"fast": "base"}),
            with_host(current={"fast": "../../etc", "final": "base"}),
            with_host(recommended={"fast": 1, "final": "base"}),
            with_host(models=many),
            with_host(models={"id": "base"}),
            with_host(models=[dict(model, id="../x")]),
            with_host(models=[dict(model, id="large-v3\n")]),
            with_host(compute_type="int8\n"),
            with_host(models=[dict(model, fit="great")]),
            with_host(models=[dict(model, fit_as_fast="great")]),
            with_host(models=[dict(model, fit_as_fast=1)]),
            with_host(models=[dict(model, need_mb=True)]),
            with_host(models=[dict(model, need_mb=-5)]),
            with_host(models=[dict(model, downloaded="yes")]),
            with_host(models=[model, model]),  # 重複的 id
            with_host(models=["large-v3"]),
            {k: v for k, v in HOST.items() if k != "device"},
        )
        for host in bad:
            with (
                self.subTest(host=str(host)[:80]),
                self.assertLogs("kikitori.remote.protocol", "WARNING"),
            ):
                self.assertIsNone(self.parse(host))

    def test_a_bad_host_does_not_break_the_welcome(self) -> None:
        with self.assertLogs("kikitori.remote.protocol", "WARNING"):
            m = rp.parse_server(
                json.dumps(
                    {
                        "type": "welcome",
                        "protocol_version": rp.PROTOCOL_VERSION,
                        "app_version": "0.3.1",
                        "models": {},
                        "host": {"device": float("nan")},
                    }
                )
            )
        self.assertEqual(m["type"], "welcome")
        self.assertIsNone(m["host"])


class ServingTest(unittest.TestCase):
    """「一對多」：A 驗證 `welcome.serving`，不合格或沒有時當 null、連線照常。"""

    def parse(self, serving: object) -> Any:
        welcome = json.loads(rp.welcome("0.5.0", {"fast": "a", "final": "b"}))
        welcome["serving"] = serving
        return rp.parse_server(json.dumps(welcome))["serving"]

    def test_valid_counts_are_kept(self) -> None:
        for serving in (
            {"computers": 0, "others": 0, "max": 1},
            {"computers": 3, "others": 2, "max": 4},
            {"computers": 8, "others": 8, "max": 8},
            # 上限剛被調低：已連上的不斷開，台數暫時超過上限
            {"computers": 3, "others": 2, "max": 1},
        ):
            with self.subTest(serving=serving):
                self.assertEqual(self.parse(serving), serving)
        # 只留認得的欄位
        self.assertEqual(
            self.parse({"computers": 1, "others": 0, "max": 4, "names": ["x"]}),
            {"computers": 1, "others": 0, "max": 4},
        )

    def test_missing_is_null(self) -> None:
        # v0.5 的 B 不送
        welcome = json.loads(rp.welcome("0.5.0", {}))
        del welcome["serving"]
        self.assertIsNone(rp.parse_server(json.dumps(welcome))["serving"])
        self.assertIsNone(self.parse(None))

    def test_invalid_is_null(self) -> None:
        for serving in (
            "2",
            [2, 1, 4],
            {"computers": 2, "others": 3, "max": 4},
            {"computers": 9, "others": 0, "max": 8},
            {"computers": 1, "others": 0, "max": 0},
            {"computers": 1, "others": 0, "max": 9},
            {"computers": -1, "others": 0, "max": 4},
            {"computers": True, "others": 0, "max": 4},
            {"computers": 1.0, "others": 0, "max": 4},
            {"computers": 1, "others": 0},
        ):
            with (
                self.subTest(serving=serving),
                self.assertLogs("kikitori.remote.protocol", "WARNING"),
            ):
                self.assertIsNone(self.parse(serving))


if __name__ == "__main__":
    unittest.main()
