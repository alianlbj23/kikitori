"""pipeline.factory 的測試：設定 → 元件參數的對應。不載入真模型、不連網。

`load_transcriber` 以 mock 取代，只檢查傳給 asr 的參數。
"""

import dataclasses
import tempfile
import threading
import time
import unittest
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from unittest import mock

from kikitori.config import Settings
from kikitori.languages import WHISPER_CODES
from kikitori.pipeline import factory
from kikitori.pipeline.types import PipelineComponents
from kikitori.translate import (
    ContextFallbackTranslator,
    OpenAICompatibleTranslator,
    Term,
    TranslationError,
    TranslationRequest,
    TranslationTimeoutError,
    TranslatorConfig,
)


class FactoryTest(unittest.TestCase):
    def test_asr_languages_media_with_explicit_source(self) -> None:
        # 指定收聽語言：直接告訴 Whisper，不做語言偵測
        s = Settings().merged({"source_language": "ko"})
        self.assertEqual(factory.asr_languages(s, "media"), ("ko", ("ko",)))
        s = Settings().merged({"source_language": "zh-CN"})
        self.assertEqual(factory.asr_languages(s, "media"), ("zh", ("zh",)))

    def test_asr_languages_media_auto_is_limited_to_the_catalog(self) -> None:
        s = Settings().merged({"source_language": "auto"})
        self.assertEqual(factory.asr_languages(s, "media"), (None, WHISPER_CODES))

    def test_asr_languages_interpret_is_target_and_partner(self) -> None:
        s = Settings().merged({"partner_language": "en"})
        self.assertEqual(factory.asr_languages(s, "interpret"), (None, ("zh", "en")))
        s = Settings().merged({"target_language": "ko", "partner_language": "zh-CN"})
        self.assertEqual(factory.asr_languages(s, "interpret"), (None, ("ko", "zh")))
        # 收聽語言只影響影片翻譯
        s = Settings().merged({"source_language": "fr"})
        self.assertEqual(factory.asr_languages(s, "interpret"), (None, ("zh", "ja")))

    def test_asr_languages_names_forced_and_candidate_languages(self) -> None:
        media = factory.asr_languages(Settings(), "media")
        self.assertEqual(
            (media.forced_language, media.candidate_languages), ("ja", ("ja",))
        )
        interpret = factory.asr_languages(Settings(), "interpret")
        self.assertIsNone(interpret.forced_language)
        self.assertEqual(interpret.candidate_languages, ("zh", "ja"))

    def test_pipeline_config_per_mode(self) -> None:
        s = Settings().merged(
            {"partner_language": "en", "pipeline": {"partial_interval_ms": 900}}
        )
        media = factory.pipeline_config(s, "media")
        interpret = factory.pipeline_config(s, "interpret")
        self.assertEqual((media.pause_secs, media.max_secs), (0.6, 10.0))
        self.assertEqual((interpret.pause_secs, interpret.max_secs), (0.5, 8.0))
        self.assertEqual(interpret.partner_language, "en")
        self.assertEqual(media.partial_interval_ms, 900)
        self.assertEqual(media.source_language, "ja")
        self.assertTrue(media.translation_enabled)
        off = factory.pipeline_config(
            Settings().merged(
                {"source_language": "auto", "translation": {"enabled": False}}
            ),
            "media",
        )
        self.assertEqual(off.source_language, "auto")
        self.assertFalse(off.translation_enabled)

    def test_pipeline_config_translation_switches(self) -> None:
        on = {"multi_turn": True, "partial_prefill": True}
        local = factory.pipeline_config(Settings().merged({"translation": on}), "media")
        self.assertTrue(local.multi_turn_translation)
        self.assertTrue(local.partial_prefill)
        # prefill 靠 Ollama renderer 的行為：遠端（OpenAI 等）不支援，一律不送
        remote = factory.pipeline_config(
            Settings().merged(
                {"translation": {**on, "base_url": "https://api.example.com/v1"}}
            ),
            "media",
        )
        self.assertTrue(remote.multi_turn_translation)
        self.assertFalse(remote.partial_prefill)

    def test_create_transcriber_passes_forced_language(self) -> None:
        with mock.patch("kikitori.asr.load_transcriber") as load:
            factory.create_transcriber(
                "base",
                device="cpu",
                role="final",
                candidate_languages=("ko",),
                forced_language="ko",
            )
        options = load.call_args.kwargs["options"]
        self.assertEqual(
            (options.forced_language, options.candidate_languages), ("ko", ("ko",))
        )
        with mock.patch("kikitori.asr.load_transcriber") as load:
            factory.create_transcriber(
                "base", device="cpu", role="fast", candidate_languages=None
            )
        self.assertIsNone(load.call_args.kwargs["options"].forced_language)

    def test_create_transcriber_passes_settings_to_asr(self) -> None:
        cuda_dir = str(Path(tempfile.gettempdir()).resolve())
        with mock.patch("kikitori.asr.load_transcriber") as load:
            factory.create_transcriber(
                "small",
                device="cuda",
                role="fast",
                candidate_languages=("zh", "ja"),
                compute_type="int8_float16",
                cuda_library_dirs=(cuda_dir,),
            )
        (spec,), kwargs = load.call_args
        self.assertEqual(spec.id, "small")
        self.assertEqual(kwargs["device"], "cuda")
        self.assertEqual(kwargs["compute_type"], "int8_float16")
        self.assertEqual(kwargs["cuda_library_dirs"], [Path(cuda_dir)])
        self.assertFalse(kwargs["download"])
        self.assertTrue(kwargs["derived_cache"])  # int8 系列用預先量化的衍生檔
        self.assertEqual(kwargs["options"].beam_size, 1)  # 即時路徑 greedy
        self.assertEqual(kwargs["options"].candidate_languages, ("zh", "ja"))

    def test_create_transcriber_cpu_threads_default_and_explicit(self) -> None:
        with mock.patch("kikitori.asr.load_transcriber") as load:
            factory.create_transcriber(
                "base", device="cpu", role="fast", candidate_languages=None
            )
            self.assertEqual(load.call_args.kwargs["cpu_threads"], 0)
            factory.create_transcriber(
                "base",
                device="cpu",
                role="fast",
                candidate_languages=None,
                cpu_threads=3,
            )
            self.assertEqual(load.call_args.kwargs["cpu_threads"], 3)

    def test_final_role_uses_beam_search(self) -> None:
        with mock.patch("kikitori.asr.load_transcriber") as load:
            factory.create_transcriber(
                "base", device="cpu", role="final", candidate_languages=None
            )
        self.assertGreater(load.call_args.kwargs["options"].beam_size, 1)

    def test_unknown_model(self) -> None:
        with self.assertRaises(factory.UnknownModelError):
            factory.create_transcriber(
                "huge-v9", device="cpu", role="fast", candidate_languages=None
            )
        with self.assertRaises(factory.UnknownModelError):
            factory.no_speech_reliable("huge-v9")

    def test_no_speech_reliability_from_registry(self) -> None:
        self.assertFalse(factory.no_speech_reliable("large-v3-turbo"))
        self.assertTrue(factory.no_speech_reliable("small"))

    def test_translators(self) -> None:
        fast, final = factory.create_translators(Settings())
        # 兩條路徑都包上前文保險（譯文像是翻出前文時改不帶前文重翻）
        self.assertIsInstance(fast, ContextFallbackTranslator)
        self.assertIsInstance(final, ContextFallbackTranslator)
        fast_inner, final_inner = fast.inner, final.inner
        assert isinstance(fast_inner, OpenAICompatibleTranslator)
        assert isinstance(final_inner, OpenAICompatibleTranslator)
        self.assertEqual(fast_inner.config.max_retries, 0)
        self.assertLess(fast_inner.config.read_timeout, final_inner.config.read_timeout)
        self.assertEqual(final_inner.config.model, Settings().translation.final_model)

    def test_local_translators_ask_ollama_to_keep_the_model(self) -> None:
        # T1：本機服務的每個請求都帶 keep_alive，長時間沒對白也不會被卸載
        fast, final = factory.create_translators(Settings())
        for translator in (fast, final):
            inner = translator.inner
            assert isinstance(inner, OpenAICompatibleTranslator)
            self.assertEqual(inner.config.keep_alive, factory.LOCAL_KEEP_ALIVE)

    def test_local_translators_use_ollama_native_api_with_a_fixed_context(
        self,
    ) -> None:
        # OpenAI 相容端點不能設 context 長度：Ollama 在大記憶體主機（GB10）預設 256k，
        # qwen3.5:4b 一載入就佔 14 GB（4k 只要 3 GB）。兩條路徑帶同一個值，Ollama 才不會
        # 因為參數不同而重新載入同一個模型。
        for translator in factory.create_translators(Settings()):
            inner = translator.inner
            assert isinstance(inner, OpenAICompatibleTranslator)
            self.assertEqual(inner.config.api, "ollama")
            self.assertEqual(inner.config.num_ctx, factory.OLLAMA_NUM_CTX)
        self.assertGreaterEqual(factory.OLLAMA_NUM_CTX, 4096)
        self.assertLessEqual(factory.OLLAMA_NUM_CTX, 16384)

    def test_remote_translators_use_the_openai_api(self) -> None:
        settings = Settings().merged(
            {"translation": {"base_url": "https://api.example.com/v1"}}
        )
        for translator in factory.create_translators(settings):
            inner = translator.inner
            assert isinstance(inner, OpenAICompatibleTranslator)
            self.assertEqual(inner.config.api, "openai")
            self.assertIsNone(inner.config.num_ctx)

    def test_remote_translators_do_not_send_keep_alive(self) -> None:
        # 遠端（可能是 OpenAI 等嚴格驗證欄位的付費 API）不送 Ollama 的擴充欄位
        settings = Settings().merged(
            {"translation": {"base_url": "https://api.example.com/v1"}}
        )
        for translator in factory.create_translators(settings):
            inner = translator.inner
            assert isinstance(inner, OpenAICompatibleTranslator)
            self.assertIsNone(inner.config.keep_alive)

    def test_translators_share_the_glossary_from_settings(self) -> None:
        settings = Settings().merged(
            {
                "translation": {
                    "glossary": {
                        "builtin": False,
                        "entries": [{"source": "ぺこら", "target": "佩克拉"}],
                    }
                }
            }
        )
        fast, final = factory.create_translators(settings)
        assert isinstance(fast.inner, OpenAICompatibleTranslator)
        assert isinstance(final.inner, OpenAICompatibleTranslator)
        glossary = fast.inner.glossary
        self.assertIs(final.inner.glossary, glossary)
        assert glossary is not None
        self.assertFalse(glossary.builtin)
        self.assertEqual(
            glossary.lookup("ぺこらのスパチャ", "ja", "zh-TW"),
            (Term("ぺこら", "佩克拉"),),
        )
        default_fast, _ = factory.create_translators(Settings())
        assert isinstance(default_fast.inner, OpenAICompatibleTranslator)
        assert default_fast.inner.glossary is not None
        self.assertTrue(default_fast.inner.glossary.builtin)

    def test_transcript_filter_uses_asr_rules(self) -> None:
        from kikitori.asr.types import Transcript

        reject = factory.create_transcript_filter(0.6)
        self.assertIsNone(reject(Transcript("今日はいい天気", "ja", 1.0, 0.05, -0.3)))
        self.assertIsNotNone(
            reject(Transcript("ご視聴ありがとうございました", "ja", 1.0, 0.0, -0.3))
        )


class BuildComponentsAsrTest(unittest.TestCase):
    """設定 → 兩條路徑各自的 `load_transcriber` 參數（含 GPU 執行環境目錄）。"""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        root = Path(self._tmp.name).resolve()
        self.configured = root / "cuda-configured"
        self.runtime = root / "gpu-runtime" / "cublas-12.8.4.1"
        patches = [
            mock.patch("kikitori.asr.load_transcriber"),
            mock.patch("kikitori.vad.SileroVad"),
            mock.patch("kikitori.hardware.installed_runtime_dir"),
            mock.patch("kikitori.hardware.auto_cpu_threads", return_value=4),
            # 載入前的「有沒有下載」檢查會讀使用者的模型快取；這裡只看傳給 asr 的參數
            mock.patch.object(factory, "_require_downloaded"),
        ]
        (
            self.load,
            _,
            self.runtime_dir,
            self.auto_threads,
            self.require_downloaded,
        ) = [p.start() for p in patches]
        for p in patches:
            self.addCleanup(p.stop)
        self.runtime_dir.return_value = self.runtime

    def _calls(self, settings: Settings) -> dict[str, dict[str, object]]:
        factory.build_components(settings, "media")
        self.assertEqual(self.load.call_count, 2)
        by_role: dict[str, dict[str, object]] = {}
        for call in self.load.call_args_list:
            role = "fast" if call.kwargs["options"].beam_size == 1 else "final"
            by_role[role] = {"model": call.args[0].id, **call.kwargs}
        return by_role

    def test_per_path_parameters_and_cuda_dirs(self) -> None:
        settings = Settings().merged(
            {
                "asr": {
                    "fast_model": "small",
                    "final_model": "large-v3-turbo",
                    "device": "cuda",
                    "fast_compute_type": "int8_float16",
                    "final_compute_type": "float16",
                    "fast_cpu_threads": 2,
                    "final_cpu_threads": 6,
                    "cuda_library_dirs": [str(self.configured)],
                }
            }
        )
        calls = self._calls(settings)
        fast, final = calls["fast"], calls["final"]
        self.assertEqual(
            (fast["model"], fast["device"], fast["compute_type"], fast["cpu_threads"]),
            ("small", "cuda", "int8_float16", 2),
        )
        self.assertEqual(
            (
                final["model"],
                final["device"],
                final["compute_type"],
                final["cpu_threads"],
            ),
            ("large-v3-turbo", "cuda", "float16", 6),
        )
        # 設定的目錄優先，再加上已安裝的 GPU 執行環境
        expected = [self.configured, self.runtime]
        self.assertEqual(fast["cuda_library_dirs"], expected)
        self.assertEqual(final["cuda_library_dirs"], expected)
        self.auto_threads.assert_not_called()

    def test_same_model_and_precision_loads_once_with_two_workers(self) -> None:
        # th／ar／hi 的推薦讓即時與完整都用 large-v3：權重只載入一份，CTranslate2 的兩個
        # worker 共用，VRAM 只算一個模型。
        settings = Settings().merged(
            {
                "source_language": "th",
                "asr": {
                    "fast_model": "large-v3",
                    "final_model": "large-v3",
                    "device": "cuda",
                    "fast_compute_type": "int8_float16",
                    "final_compute_type": "int8_float16",
                },
            }
        )
        components = factory.build_components(settings, "media")
        self.load.assert_called_once()
        call = self.load.call_args
        self.assertEqual(call.args[0].id, "large-v3")
        self.assertEqual(call.kwargs["workers"], 2)
        self.assertEqual(call.kwargs["options"].beam_size, 1)
        shared = self.load.return_value
        self.assertIs(components.fast_transcriber, shared)
        shared.with_options.assert_called_once()
        final_options = shared.with_options.call_args.args[0]
        self.assertGreater(final_options.beam_size, 1)
        self.assertEqual(final_options.forced_language, "th")
        self.assertIs(components.final_transcriber, shared.with_options.return_value)

    def test_default_precision_counts_as_the_device_default(self) -> None:
        # 與 hardware 的 VRAM 計算一致：null 精度在固定裝置上就是該裝置的預設精度
        # （CUDA float16），和明寫的 float16 是同一份權重。
        settings = Settings().merged(
            {
                "asr": {
                    "fast_model": "large-v3",
                    "final_model": "large-v3",
                    "device": "cuda",
                    "fast_compute_type": None,
                    "final_compute_type": "float16",
                }
            }
        )
        factory.build_components(settings, "media")
        self.load.assert_called_once()
        self.assertEqual(self.load.call_args.kwargs["workers"], 2)

    def test_different_precision_or_threads_loads_two_models(self) -> None:
        for asr in (
            {"fast_compute_type": "float16", "final_compute_type": "int8_float16"},
            {"device": "cpu", "fast_cpu_threads": 2, "final_cpu_threads": 4},
        ):
            with self.subTest(asr=asr):
                self.load.reset_mock()
                settings = Settings().merged(
                    {"asr": {"fast_model": "small", "final_model": "small", **asr}}
                )
                calls = self._calls(settings)
                self.assertEqual(calls["fast"]["workers"], 1)
                self.assertEqual(calls["final"]["workers"], 1)

    def test_auto_threads_and_no_runtime(self) -> None:
        self.runtime_dir.return_value = None
        calls = self._calls(Settings())
        for role in ("fast", "final"):
            self.assertEqual(calls[role]["device"], "auto")
            self.assertIsNone(calls[role]["compute_type"])
            self.assertEqual(calls[role]["cpu_threads"], 4)
            self.assertEqual(calls[role]["cuda_library_dirs"], [])

    def test_cuda_device_with_auto_threads_uses_ctranslate2_default(self) -> None:
        settings = Settings().merged({"asr": {"device": "cuda"}})
        calls = self._calls(settings)
        self.assertEqual(calls["fast"]["cpu_threads"], 0)
        self.assertEqual(calls["final"]["cpu_threads"], 0)
        self.auto_threads.assert_not_called()

    def test_runtime_dir_not_duplicated(self) -> None:
        settings = Settings().merged(
            {"asr": {"cuda_library_dirs": [str(self.runtime)]}}
        )
        calls = self._calls(settings)
        self.assertEqual(calls["fast"]["cuda_library_dirs"], [self.runtime])

    def test_media_source_language_is_forced_on_both_paths(self) -> None:
        calls = self._calls(Settings().merged({"source_language": "es"}))
        for role in ("fast", "final"):
            options = calls[role]["options"]
            self.assertEqual(options.forced_language, "es")  # type: ignore[attr-defined]
            self.assertEqual(options.candidate_languages, ("es",))  # type: ignore[attr-defined]

    def test_media_auto_detects_within_catalog(self) -> None:
        calls = self._calls(Settings().merged({"source_language": "auto"}))
        for role in ("fast", "final"):
            options = calls[role]["options"]
            self.assertIsNone(options.forced_language)  # type: ignore[attr-defined]
            self.assertEqual(options.candidate_languages, WHISPER_CODES)  # type: ignore[attr-defined]

    def test_runtime_check_failure_is_logged_not_fatal(self) -> None:
        self.runtime_dir.side_effect = OSError("disk unplugged")
        with self.assertLogs("kikitori.pipeline.factory", "WARNING"):
            calls = self._calls(Settings())
        self.assertEqual(calls["fast"]["cuda_library_dirs"], [])

    def test_fast_transcriber_is_closed_when_the_final_one_fails(self) -> None:
        # 即時模型先載入成功、完整模型失敗（例如未下載）：即時模型要放回模型池，
        # 否則這個 CTranslate2 物件被丟掉，GPU 上漏約 8 MiB（memory_soak #2）
        fast = mock.Mock()
        self.load.side_effect = [fast, FileNotFoundError("not downloaded")]
        settings = Settings().merged(
            {"asr": {"fast_model": "base", "final_model": "large-v3-turbo"}}
        )
        with self.assertRaises(FileNotFoundError):
            factory.build_components(settings, "media")
        fast.close.assert_called_once_with()

    # --- 兩個模型並行載入（v0.2.x：按「開始」到聆聽 10–13 秒） ---------------------

    @staticmethod
    def _cuda_pair() -> Settings:
        return Settings().merged(
            {
                "asr": {
                    "fast_model": "large-v3-turbo",
                    "final_model": "large-v3",
                    "device": "cuda",
                    "fast_compute_type": "int8_float16",
                    "final_compute_type": "int8_float16",
                }
            }
        )

    @staticmethod
    def _role(kwargs: dict[str, Any]) -> str:
        return "fast" if kwargs["options"].beam_size == 1 else "final"

    def test_cuda_loads_both_models_at_the_same_time(self) -> None:
        # 依序載入時第一個呼叫會在 barrier 等到逾時（BrokenBarrierError）
        barrier = threading.Barrier(2, timeout=5)

        def load(*args: Any, **kwargs: Any) -> mock.Mock:
            barrier.wait()
            return mock.Mock(role=self._role(kwargs))

        self.load.side_effect = load
        components = factory.build_components(self._cuda_pair(), "media")
        self.assertEqual(self.load.call_count, 2)
        self.assertEqual(components.fast_transcriber.role, "fast")  # type: ignore[attr-defined]
        self.assertEqual(components.final_transcriber.role, "final")  # type: ignore[attr-defined]

    def test_cpu_loads_both_models_at_the_same_time(self) -> None:
        barrier = threading.Barrier(2, timeout=5)

        def load(*args: Any, **kwargs: Any) -> mock.Mock:
            barrier.wait()
            return mock.Mock()

        self.load.side_effect = load
        settings = Settings().merged(
            {"asr": {"fast_model": "base", "final_model": "small", "device": "cpu"}}
        )
        factory.build_components(settings, "media")
        self.assertEqual(self.load.call_count, 2)

    def test_auto_device_loads_one_after_the_other(self) -> None:
        # "auto" 時 CUDA 失敗會改用 CPU，並讓同一行程之後的載入直接用 CPU；並行的話兩個
        # 載入會同時第一次碰 CUDA，第二個看不到第一個的失敗紀錄。
        lock = threading.Lock()
        active = peak = 0

        def load(*args: Any, **kwargs: Any) -> mock.Mock:
            nonlocal active, peak
            with lock:
                active += 1
                peak = max(peak, active)
            time.sleep(0.05)
            with lock:
                active -= 1
            return mock.Mock()

        self.load.side_effect = load
        settings = Settings().merged(
            {"asr": {"fast_model": "base", "final_model": "small"}}
        )
        factory.build_components(settings, "media")
        self.assertEqual(self.load.call_count, 2)
        self.assertEqual(peak, 1)

    def test_mps_loads_one_after_the_other_with_auto_threads(self) -> None:
        # R1：MPS 失敗時退回 CPU，並讓同一行程之後的載入直接用 CPU（同 auto 的理由依序載入）；
        # 退回 CPU 時要有合理的執行緒數，所以不像 CUDA 那樣用 0
        lock = threading.Lock()
        active = peak = 0

        def load(*args: Any, **kwargs: Any) -> mock.Mock:
            nonlocal active, peak
            with lock:
                active += 1
                peak = max(peak, active)
            time.sleep(0.05)
            with lock:
                active -= 1
            return mock.Mock()

        self.load.side_effect = load
        settings = Settings().merged(
            {"asr": {"fast_model": "base", "final_model": "small", "device": "mps"}}
        )
        factory.build_components(settings, "media")
        self.assertEqual(peak, 1)
        for call in self.load.call_args_list:
            self.assertEqual(call.kwargs["device"], "mps")
            self.assertEqual(call.kwargs["cpu_threads"], 4)

    def test_mps_default_precision_is_float16(self) -> None:
        settings = Settings().merged(
            {
                "asr": {
                    "fast_model": "small",
                    "final_model": "small",
                    "device": "mps",
                    "fast_compute_type": None,
                    "final_compute_type": "float16",
                }
            }
        )
        factory.build_components(settings, "media")
        self.load.assert_called_once()
        self.assertEqual(self.load.call_args.kwargs["workers"], 2)

    def test_failed_load_waits_for_the_other_and_returns_it_to_the_pool(self) -> None:
        # 完整模型先失敗時即時模型還在載入（CTranslate2 的建構不能中斷）：要等它載完、
        # close() 放回模型池，才丟出錯誤；否則載入執行緒結束後模型還留在 GPU 上。
        fast = mock.Mock()
        final_failed = threading.Event()

        def load(*args: Any, **kwargs: Any) -> mock.Mock:
            if self._role(kwargs) == "fast":
                final_failed.wait(5)
                time.sleep(0.05)
                return fast
            final_failed.set()
            raise RuntimeError("CUDA failed: out of memory")

        self.load.side_effect = load
        with self.assertRaisesRegex(RuntimeError, "out of memory"):
            factory.build_components(self._cuda_pair(), "media")
        fast.close.assert_called_once_with()

    def test_when_both_fail_the_fast_path_error_is_raised(self) -> None:
        def load(*args: Any, **kwargs: Any) -> mock.Mock:
            if self._role(kwargs) == "fast":
                raise FileNotFoundError("fast missing")
            raise RuntimeError("final broken")

        self.load.side_effect = load
        with (
            self.assertRaisesRegex(FileNotFoundError, "fast missing"),
            self.assertLogs("kikitori.pipeline.factory", "ERROR") as logs,
        ):
            factory.build_components(self._cuda_pair(), "media")
        # 只能丟出一個；另一個失敗也要記下來，不能消失
        self.assertIn("final broken", logs.output[0])

    def test_missing_model_fails_before_loading_anything(self) -> None:
        # 並行之後，即時模型沒下載也不能先花數秒載入完整模型才回報
        self.require_downloaded.side_effect = [
            None,
            FileNotFoundError("ASR model large-v3 is not downloaded"),
        ]
        with self.assertRaisesRegex(FileNotFoundError, "large-v3"):
            factory.build_components(self._cuda_pair(), "media")
        self.load.assert_not_called()

    def test_progress_is_reported_on_the_calling_thread_as_each_model_finishes(
        self,
    ) -> None:
        # 即時模型等到「完整模型完成」已經回報才返回：證明回報不是等兩個都載完才一起送，
        # 而且回呼在呼叫端的執行緒上（引擎的回呼會寫 stdout，不該在載入執行緒上丟例外）。
        reported: list[tuple[str, threading.Thread]] = []
        final_reported = threading.Event()

        def on_loaded(step: str) -> None:
            reported.append((step, threading.current_thread()))
            if step == "asr_final":
                final_reported.set()

        def load(*args: Any, **kwargs: Any) -> mock.Mock:
            if self._role(kwargs) == "fast":
                self.assertTrue(final_reported.wait(5))
            return mock.Mock()

        self.load.side_effect = load
        factory.build_components(self._cuda_pair(), "media", on_loaded=on_loaded)
        self.assertEqual([step for step, _ in reported], ["asr_final", "asr_fast"])
        caller = threading.current_thread()
        self.assertTrue(all(thread is caller for _, thread in reported))

    def test_shared_model_reports_both_paths(self) -> None:
        settings = Settings().merged(
            {"asr": {"fast_model": "large-v3", "final_model": "large-v3"}}
        )
        reported: list[str] = []
        factory.build_components(settings, "media", on_loaded=reported.append)
        self.assertEqual(reported, ["asr_fast", "asr_final"])

    def test_progress_failure_still_returns_both_models_to_the_pool(self) -> None:
        loaded: list[mock.Mock] = []

        def load(*args: Any, **kwargs: Any) -> mock.Mock:
            transcriber = mock.Mock()
            loaded.append(transcriber)
            return transcriber

        def on_loaded(step: str) -> None:
            raise OSError("protocol output closed")

        self.load.side_effect = load
        with self.assertRaisesRegex(OSError, "output closed"):
            factory.build_components(self._cuda_pair(), "media", on_loaded=on_loaded)
        self.assertEqual(len(loaded), 2)
        for transcriber in loaded:
            transcriber.close.assert_called_once_with()

    def test_thread_start_failure_still_returns_the_started_model(self) -> None:
        # 第二條載入執行緒開不起來（例如執行緒數用完）：第一個模型照樣載完並放回模型池
        loaded: list[mock.Mock] = []

        def load(*args: Any, **kwargs: Any) -> mock.Mock:
            transcriber = mock.Mock()
            loaded.append(transcriber)
            return transcriber

        real_thread = threading.Thread
        starts = 0

        class FlakyThread(real_thread):  # type: ignore[valid-type,misc]
            def start(self) -> None:
                nonlocal starts
                starts += 1
                if starts == 2:
                    raise RuntimeError("can't start new thread")
                super().start()

        self.load.side_effect = load
        with (
            mock.patch.object(factory.threading, "Thread", FlakyThread),
            self.assertRaisesRegex(RuntimeError, "can't start new thread"),
        ):
            factory.build_components(self._cuda_pair(), "media")
        self.assertEqual(len(loaded), 1)
        loaded[0].close.assert_called_once_with()


class SharedAsrTest(unittest.TestCase):
    """運算主機一對多（ADR 0008）：載入一組共用模型、每場用 `with_options()` 換語言。"""

    def setUp(self) -> None:
        patches = [
            mock.patch("kikitori.asr.load_transcriber"),
            mock.patch("kikitori.vad.SileroVad"),
            mock.patch("kikitori.hardware.installed_runtime_dir", return_value=None),
            mock.patch("kikitori.hardware.auto_cpu_threads", return_value=4),
            mock.patch.object(factory, "_require_downloaded"),
        ]
        self.load, *_ = [p.start() for p in patches]
        for p in patches:
            self.addCleanup(p.stop)
        self.load.side_effect = lambda *a, **k: mock.MagicMock(name="holder")
        self.settings = Settings().merged(
            {
                "asr": {
                    "fast_model": "small",
                    "final_model": "large-v3-turbo",
                    "device": "cuda",
                },
                # 遠端翻譯服務：不預熱、不保溫，這裡只看 ASR
                "translation": {"base_url": "https://api.example.com/v1"},
            }
        )

    def test_load_shared_loads_each_model_once_without_language_limits(self) -> None:
        events: list[tuple[str, int, int]] = []
        shared = factory.load_shared_asr(
            self.settings, "media", progress=lambda *e: events.append(e)
        )
        self.assertEqual(self.load.call_count, 2)
        for call in self.load.call_args_list:
            # 持有者不限制語言：每場的語言由 with_options 決定
            self.assertIsNone(call.kwargs["options"].candidate_languages)
            self.assertIsNone(call.kwargs["options"].forced_language)
        self.assertEqual(shared.models, ("small", "large-v3-turbo"))
        self.assertEqual(sorted(e[0] for e in events), ["asr_fast", "asr_final"])

    def test_sessions_share_the_holders_with_their_own_languages(self) -> None:
        shared = factory.load_shared_asr(self.settings, "media")
        ja = Settings().merged({"source_language": "ja"})
        ko = Settings().merged({"source_language": "ko"})
        first = factory.build_shared_session_components(shared, ja, "media")
        second = factory.build_shared_session_components(shared, ko, "media")
        # 不再載入任何模型
        self.assertEqual(self.load.call_count, 2)
        fast_calls = shared.fast.with_options.call_args_list
        final_calls = shared.final.with_options.call_args_list
        self.assertEqual([c.args[0].forced_language for c in fast_calls], ["ja", "ko"])
        self.assertEqual([c.args[0].beam_size for c in fast_calls], [1, 1])
        self.assertEqual([c.args[0].forced_language for c in final_calls], ["ja", "ko"])
        self.assertTrue(all(c.args[0].beam_size > 1 for c in final_calls))
        self.assertIs(first.fast_transcriber, shared.fast.with_options.return_value)
        self.assertIsNot(first.voice_model, None)
        self.assertIsNot(first.fast_translator, second.fast_translator)

    def test_close_closes_both_holders(self) -> None:
        shared = factory.load_shared_asr(self.settings, "media")
        shared.close()
        shared.fast.close.assert_called_once()
        shared.final.close.assert_called_once()

    def test_a_failed_session_build_closes_its_copies(self) -> None:
        shared = factory.load_shared_asr(self.settings, "media")
        shared.final.with_options.side_effect = ValueError("unsupported language")
        with self.assertRaises(ValueError):
            factory.build_shared_session_components(shared, Settings(), "media")
        shared.fast.with_options.return_value.close.assert_called_once()
        shared.fast.close.assert_not_called()

    def test_build_session_rejects_something_else(self) -> None:
        with self.assertRaises(TypeError):
            factory.build_shared_session_components(
                mock.MagicMock(), Settings(), "media"
            )

    def test_warm_up_happens_once_when_loading(self) -> None:
        local = self.settings.merged(
            {"translation": {"base_url": "http://127.0.0.1:11434/v1"}}
        )
        events: list[tuple[str, int, int]] = []
        with (
            mock.patch.object(factory, "warm_up_translation") as warm,
            mock.patch.object(factory, "attach_keep_warm", side_effect=lambda c, *a: c),
        ):
            shared = factory.load_shared_asr(
                local, "media", progress=lambda *e: events.append(e)
            )
            factory.build_shared_session_components(shared, local, "media")
            factory.build_shared_session_components(shared, local, "media")
        warm.assert_called_once_with(local, "media")
        self.assertEqual(events[-1], ("translation", 3, 3))

    def test_stopped_while_loading_skips_the_warm_up(self) -> None:
        local = self.settings.merged(
            {"translation": {"base_url": "http://127.0.0.1:11434/v1"}}
        )
        cancelled = threading.Event()
        cancelled.set()
        with mock.patch.object(factory, "warm_up_translation") as warm:
            factory.load_shared_asr(local, "media", cancelled=cancelled)
        warm.assert_not_called()


class RequireDownloadedTest(unittest.TestCase):
    """並行載入前的快速檢查：錯誤與 `load_transcriber(download=False)` 相同。"""

    def test_unknown_and_missing_models(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(factory.UnknownModelError):
                factory._require_downloaded("no-such-model", Path(tmp))
            with self.assertRaisesRegex(FileNotFoundError, "small is not downloaded"):
                factory._require_downloaded("small", Path(tmp))

    def test_downloaded_model_passes(self) -> None:
        with (
            tempfile.TemporaryDirectory() as tmp,
            mock.patch("kikitori.asr.is_downloaded", return_value=True) as check,
        ):
            factory._require_downloaded("small", Path(tmp))
        self.assertEqual(check.call_args.args[0].id, "small")
        self.assertEqual(check.call_args.args[1], Path(tmp))


class ModelManagementTest(unittest.TestCase):
    """F7：`delete_asr_model()` 與 `asr_model_catalog()` 的 disk_bytes（暫存的模型快取）。"""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.cache = Path(self._tmp.name) / "models"
        self.cache.mkdir()
        from kikitori.asr import get_model

        self.spec = get_model("tiny")

    def install(self) -> Path:
        import json

        from kikitori.asr import model_dir
        from kikitori.asr.download import MARKER_NAME

        directory = model_dir(self.spec, self.cache)
        directory.mkdir(parents=True)
        for file in self.spec.files:
            # 只看大小（is_downloaded 不重算雜湊）：稀疏地寫到正確長度
            with (directory / file.name).open("wb") as fh:
                fh.truncate(file.size)
        marker = {
            "id": self.spec.id,
            "repo_id": self.spec.repo_id,
            "revision": self.spec.revision,
            "files": {f.name: f.sha256 for f in self.spec.files},
        }
        (directory / MARKER_NAME).write_text(json.dumps(marker), encoding="utf-8")
        return directory

    def test_catalog_reports_disk_bytes(self) -> None:
        with mock.patch("kikitori.asr.default_cache_dir", return_value=self.cache):
            before = {m.id: m for m in factory.asr_model_catalog()}
            self.assertIsNone(before["tiny"].disk_bytes)
            self.assertFalse(before["tiny"].downloaded)
            self.install()
            after = {m.id: m for m in factory.asr_model_catalog()}
        self.assertTrue(after["tiny"].downloaded)
        self.assertGreaterEqual(after["tiny"].disk_bytes, self.spec.total_bytes)

    def test_delete_evicts_pooled_objects_then_deletes(self) -> None:
        import os

        from kikitori.asr import ModelPool, model_dir
        from kikitori.asr.whisper import ModelKey

        directory = self.install()
        pool = ModelPool()
        path = os.path.normcase(os.path.realpath(directory))
        key = ModelKey(path, "cpu", 0, "int8", 4, 1)
        pool.release(key, mock.Mock())
        with mock.patch("kikitori.asr.MODEL_POOL", pool):
            freed = factory.delete_asr_model("tiny", self.cache)
        self.assertGreaterEqual(freed, self.spec.total_bytes)
        self.assertEqual(pool.idle_count(), 0)
        self.assertFalse(model_dir(self.spec, self.cache).exists())

    def test_delete_evicts_objects_returned_while_deleting(self) -> None:
        """刪除途中結束的 session 把模型放回池中：刪除後再清一次，不留指向已刪檔案的物件。"""
        import os

        from kikitori.asr import ModelPool, delete_model
        from kikitori.asr.whisper import ModelKey

        directory = self.install()
        pool = ModelPool()
        key = ModelKey(
            os.path.normcase(os.path.realpath(directory)), "cpu", 0, "int8", 4, 1
        )

        def delete_while_released(*args: Any) -> int:
            pool.release(key, mock.Mock())
            result: int = delete_model(*args)
            return result

        with (
            mock.patch("kikitori.asr.MODEL_POOL", pool),
            mock.patch("kikitori.asr.delete_model", delete_while_released),
        ):
            factory.delete_asr_model("tiny", self.cache)
        self.assertEqual(pool.idle_count(), 0)

    def test_delete_removes_derived_files_after_stopping_their_job(self) -> None:
        from kikitori.asr import model_disk_bytes

        directory = self.install()
        derived = directory.parent / "derived" / "key"
        derived.mkdir(parents=True)
        (derived / "model.bin").write_bytes(b"x" * 1000)
        self.assertGreaterEqual(
            model_disk_bytes(self.spec, self.cache) or 0, self.spec.total_bytes + 1000
        )
        worker = mock.Mock()
        worker.cancel_model.return_value = True
        with mock.patch("kikitori.asr.derived.DERIVED_CACHE", worker):
            freed = factory.delete_asr_model("tiny", self.cache)
        worker.cancel_model.assert_called_once_with("tiny")
        self.assertGreaterEqual(freed, self.spec.total_bytes + 1000)
        self.assertFalse((self.cache / "tiny").exists())

    def test_delete_refuses_while_prequantization_cannot_stop(self) -> None:
        directory = self.install()
        worker = mock.Mock()
        worker.cancel_model.return_value = False
        with (
            mock.patch("kikitori.asr.derived.DERIVED_CACHE", worker),
            self.assertRaisesRegex(OSError, "pre-quantized"),
        ):
            factory.delete_asr_model("tiny", self.cache)
        self.assertTrue(directory.exists())

    def test_delete_errors(self) -> None:
        with self.assertRaises(factory.UnknownModelError):
            factory.delete_asr_model("whisper-9000", self.cache)
        with self.assertRaises(FileNotFoundError):
            factory.delete_asr_model("tiny", self.cache)

    def test_release_clears_the_pool(self) -> None:
        from kikitori.asr import ModelPool
        from kikitori.asr.whisper import ModelKey

        pool = ModelPool()
        pool.release(ModelKey("x", "cpu", 0, "int8", 1, 1), mock.Mock())
        worker = mock.Mock()
        with (
            mock.patch("kikitori.asr.MODEL_POOL", pool),
            mock.patch("kikitori.asr.derived.DERIVED_CACHE", worker),
        ):
            factory.release_asr_models()
        self.assertEqual(pool.idle_count(), 0)
        worker.shutdown.assert_called_once_with()


class _RecordingTranslator:
    def __init__(self, config: TranslatorConfig, log: list, fail: bool) -> None:
        self.config = config
        self._log = log
        self._fail = fail

    def translate(self, request: TranslationRequest) -> str:
        self._log.append((self.config.model, request))
        if self._fail:
            raise TranslationTimeoutError("no response within 60.0s")
        return "好"

    def stream(self, request: TranslationRequest) -> Iterator[str]:
        raise AssertionError("warm-up must not stream")


class WarmUpTranslationTest(unittest.TestCase):
    """session 載入時先讓本機翻譯伺服器載入模型（Ollama 閒置 5 分鐘就會卸載模型，
    冷啟動要 4–10 秒：沒有預熱時第一句的即時翻譯逾時、前幾句的完整字幕晚 8–16 秒）。"""

    def _warm(self, settings: Settings, mode: str, fail: bool = False) -> list:
        self.configs: list[TranslatorConfig] = []
        log: list = []

        def make(config: TranslatorConfig) -> _RecordingTranslator:
            self.configs.append(config)
            return _RecordingTranslator(config, log, fail)

        factory.warm_up_translation(settings, mode, make_translator=make)
        return log

    def test_media_warms_the_shared_model_once(self) -> None:
        log = self._warm(Settings(), "media")
        self.assertEqual(len(log), 1)
        model, request = log[0]
        self.assertEqual(model, Settings().translation.final_model)
        self.assertEqual(
            (request.source_language, request.target_language), ("ja", "zh-TW")
        )
        self.assertTrue(request.text.strip())
        self.assertEqual(self.configs[0].max_retries, 0)
        self.assertEqual(self.configs[0].read_timeout, factory.WARM_UP_READ_TIMEOUT)

    def test_interpret_uses_partner_language_and_both_models(self) -> None:
        settings = Settings().merged(
            {
                "partner_language": "en",
                "translation": {
                    "fast_model": "qwen3.5:4b",
                    "final_model": "qwen3.5:9b",
                },
            }
        )
        log = self._warm(settings, "interpret")
        self.assertEqual([m for m, _ in log], ["qwen3.5:9b", "qwen3.5:4b"])
        self.assertEqual(log[0][1].source_language, "en")
        self.assertEqual(log[0][1].target_language, "zh-TW")

    def test_media_uses_the_source_language_direction(self) -> None:
        settings = Settings().merged({"source_language": "ko", "target_language": "es"})
        ((_, request),) = self._warm(settings, "media")
        self.assertEqual(
            (request.source_language, request.target_language), ("ko", "es")
        )
        self.assertTrue(request.text.strip())

    def test_media_auto_picks_a_source_different_from_the_target(self) -> None:
        settings = Settings().merged(
            {
                "source_language": "auto",
                "target_language": "ja",
                "partner_language": "en",
            }
        )
        ((_, request),) = self._warm(settings, "media")
        self.assertNotEqual(request.source_language, "ja")
        self.assertEqual(request.target_language, "ja")

    def test_auto_source_respects_direction_limited_models(self) -> None:
        settings = Settings().merged(
            {
                "source_language": "auto",
                "translation": {
                    "fast_model": "hf.co/SakuraLLM/Sakura-GalTransl-7B-v3:IQ4_XS",
                    "final_model": "hf.co/SakuraLLM/Sakura-GalTransl-7B-v3:IQ4_XS",
                },
            }
        )
        ((_, request),) = self._warm(settings, "media")
        self.assertEqual(
            (request.source_language, request.target_language), ("ja", "zh-TW")
        )

    def test_unsupported_direction_is_not_warmed(self) -> None:
        # Sakura 只做日 → 中：不論哪個分支，模型不支援的方向都不送預熱（送了只會被拒絕）
        sakura = "hf.co/SakuraLLM/Sakura-GalTransl-7B-v3:IQ4_XS"
        models = {"fast_model": sakura, "final_model": sakura}
        media_en = Settings().merged({"source_language": "en", "translation": models})
        self.assertIsNone(factory.warm_up_request(media_en, "media"))
        self.assertEqual(self._warm(media_en, "media"), [])
        interpret_en = Settings().merged(
            {"partner_language": "en", "translation": models}
        )
        self.assertIsNone(factory.warm_up_request(interpret_en, "interpret"))
        # 支援的方向照常預熱
        interpret_ja = Settings().merged({"translation": models})
        request = factory.warm_up_request(interpret_ja, "interpret")
        assert request is not None
        self.assertEqual(
            (request.source_language, request.target_language), ("ja", "zh-TW")
        )

    def test_every_language_has_warm_up_text(self) -> None:
        for code in WHISPER_CODES:
            with self.subTest(code=code):
                self.assertTrue(factory.warm_up_text(code).strip())
        # 清單外的語言退回英文，不丟例外
        self.assertEqual(factory.warm_up_text("nn"), factory.warm_up_text("en"))

    def test_same_language_media_needs_no_warm_up(self) -> None:
        # 聽中文、看中文字幕只做字形轉換，不會用到翻譯模型
        settings = Settings().merged(
            {"source_language": "zh-CN", "target_language": "zh-TW"}
        )
        self.assertEqual(self._warm(settings, "media"), [])

    def test_translation_disabled_is_never_warmed(self) -> None:
        settings = Settings().merged({"translation": {"enabled": False}})
        for mode in ("media", "interpret"):
            with self.subTest(mode=mode):
                self.assertEqual(self._warm(settings, mode), [])

    def test_remote_server_is_not_warmed(self) -> None:
        settings = Settings().merged(
            {"translation": {"base_url": "https://api.example.com/v1"}}
        )
        self.assertEqual(self._warm(settings, "media"), [])

    def test_failure_is_a_warning_and_stops(self) -> None:
        settings = Settings().merged(
            {"translation": {"fast_model": "a", "final_model": "b"}}
        )
        with self.assertLogs("kikitori.pipeline.factory", "WARNING") as logs:
            log = self._warm(settings, "media", fail=True)
        self.assertEqual(len(log), 1)
        self.assertIn("no response", logs.output[0])

    def test_warm_up_runs_after_asr_is_loaded(self) -> None:
        # 不能與 ASR 同時載入：兩個行程同時在 GPU 上配置記憶體時，Ollama 估算的可用顯示
        # 記憶體會過時（端到端驗收時 llama-server 以 CUDA 錯誤當掉）。依序載入時它看到的
        # 是 ASR 載入後真正剩下的記憶體，不夠時會自己把部分層放到 CPU。
        components = object()
        order: list[str] = []
        with (
            mock.patch.object(
                factory,
                "build_components",
                side_effect=lambda *a, **k: order.append("asr") or components,
            ) as build,
            mock.patch.object(
                factory,
                "warm_up_translation",
                side_effect=lambda *a: order.append("translation"),
            ) as warm,
            mock.patch.object(
                factory,
                "attach_keep_warm",
                side_effect=lambda c, *a: order.append("keep_warm") or c,
            ) as attach,
        ):
            result = factory.build_session_components(Settings(), "interpret")
        self.assertIs(result, components)
        self.assertEqual(order, ["asr", "translation", "keep_warm"])
        build.assert_called_once_with(Settings(), "interpret", on_loaded=mock.ANY)
        warm.assert_called_once_with(Settings(), "interpret")
        attach.assert_called_once_with(components, Settings(), "interpret")

    @staticmethod
    def _fake_build(components: object, during: Any = None) -> Any:
        """假的 build_components：依完成順序回報兩個 ASR（完整路徑較快先完成）。"""

        def build(settings: Settings, mode: str, *, on_loaded: Any) -> object:
            if during is not None:
                during()
            on_loaded("asr_final")
            on_loaded("asr_fast")
            return components

        return build

    def test_progress_counts_both_asr_models_and_the_warm_up(self) -> None:
        components = object()
        events: list[tuple[str, int, int]] = []
        with (
            mock.patch.object(
                factory, "build_components", side_effect=self._fake_build(components)
            ),
            mock.patch.object(factory, "warm_up_translation") as warm,
            mock.patch.object(factory, "attach_keep_warm", side_effect=lambda c, *a: c),
        ):
            factory.build_session_components(
                Settings(), "media", progress=lambda *e: events.append(e)
            )
        warm.assert_called_once()
        self.assertEqual(
            events,
            [("asr_final", 1, 3), ("asr_fast", 2, 3), ("translation", 3, 3)],
        )

    def test_progress_without_a_warm_up_has_two_steps(self) -> None:
        for settings in (
            Settings().merged({"translation": {"enabled": False}}),
            Settings().merged(
                {"translation": {"base_url": "https://api.example.com/v1"}}
            ),
        ):
            with self.subTest(translation=settings.translation):
                events: list[tuple[str, int, int]] = []
                with (
                    mock.patch.object(
                        factory,
                        "build_components",
                        side_effect=self._fake_build(object()),
                    ),
                    mock.patch.object(factory, "ping_translation_models") as ping,
                    mock.patch.object(
                        factory, "attach_keep_warm", side_effect=lambda c, *a: c
                    ),
                ):
                    factory.build_session_components(
                        settings, "media", progress=lambda *e, log=events: log.append(e)
                    )
                ping.assert_not_called()
                self.assertEqual(events, [("asr_final", 1, 2), ("asr_fast", 2, 2)])

    def test_stopped_while_loading_asr_skips_the_warm_up(self) -> None:
        # 預熱最久要等 60 秒、還會讓 Ollama 為已停止的 session 佔用顯示記憶體
        components = object()
        cancelled = threading.Event()
        events: list[tuple[str, int, int]] = []
        with (
            mock.patch.object(
                factory,
                "build_components",
                side_effect=self._fake_build(components, during=cancelled.set),
            ),
            mock.patch.object(factory, "warm_up_translation") as warm,
            mock.patch.object(factory, "attach_keep_warm", side_effect=lambda c, *a: c),
        ):
            result = factory.build_session_components(
                Settings(),
                "media",
                progress=lambda *e: events.append(e),
                cancelled=cancelled,
            )
        self.assertIs(result, components)
        warm.assert_not_called()
        self.assertEqual(events, [("asr_final", 1, 3), ("asr_fast", 2, 3)])

    def test_progress_failure_after_loading_releases_the_components(self) -> None:
        components = object()

        def progress(step: str, done: int, total: int) -> None:
            if step == "translation":
                raise OSError("protocol output closed")

        with (
            mock.patch.object(
                factory, "build_components", side_effect=self._fake_build(components)
            ),
            mock.patch.object(factory, "warm_up_translation"),
            mock.patch.object(factory, "release_components") as release,
            self.assertRaisesRegex(OSError, "output closed"),
        ):
            factory.build_session_components(Settings(), "media", progress=progress)
        release.assert_called_once_with(components)

    def test_build_errors_propagate_without_warming(self) -> None:
        with (
            mock.patch.object(
                factory, "build_components", side_effect=FileNotFoundError("x")
            ),
            mock.patch.object(factory, "warm_up_translation") as warm,
            self.assertRaises(FileNotFoundError),
        ):
            factory.build_session_components(Settings(), "media")
        warm.assert_not_called()

    def test_engine_uses_the_warming_builder(self) -> None:
        from kikitori.engine.services import default_services

        with (
            tempfile.TemporaryDirectory() as tmp,
            mock.patch.dict("os.environ", {"KIKITORI_CONFIG_DIR": tmp}),
        ):
            services = default_services()
        self.assertIs(services.build_components, factory.build_session_components)


def _components() -> PipelineComponents:
    """attach_keep_warm 只換翻譯器與 keep_warm；其他元件不必是真的。"""
    return PipelineComponents(
        voice_model=mock.Mock(),
        fast_transcriber=mock.Mock(),
        final_transcriber=mock.Mock(),
        fast_translator=_RecordingTranslator(TranslatorConfig(model="fast"), [], False),
        final_translator=_RecordingTranslator(
            TranslatorConfig(model="final"), [], False
        ),
        transcript_filter=lambda t: None,
    )


class KeepWarmTest(unittest.TestCase):
    """長時間 session 中翻譯請求停了一陣子（例如影片沒有對白）時，定期對本機翻譯伺服器
    送一次預熱請求：Ollama 閒置 5 分鐘就卸載模型，OpenAI 相容端點又不能設 keep_alive。"""

    def test_local_server_gets_a_keep_warm_task_and_tracked_translators(self) -> None:
        components = _components()
        result = factory.attach_keep_warm(components, Settings(), "media")
        keep = result.keep_warm
        self.assertIsNotNone(keep)
        self.assertEqual(keep.interval, 240.0)
        self.assertFalse(keep.is_running)  # pipeline.start() 才啟動
        # 先閒置一段明顯的時間：只差幾微秒時，CI 的排程抖動會讓翻譯後的閒置反而比較長
        time.sleep(0.05)
        before = keep.idle_for()
        request = TranslationRequest("はい。", "ja", "zh-TW")
        self.assertEqual(result.final_translator.translate(request), "好")
        self.assertLessEqual(keep.idle_for(), before)
        # 其他元件原樣保留
        self.assertIs(result.voice_model, components.voice_model)

    def test_ping_uses_the_warm_up_request_and_raises_on_failure(self) -> None:
        log: list = []
        configs: list[TranslatorConfig] = []

        def make(config: TranslatorConfig) -> _RecordingTranslator:
            configs.append(config)
            return _RecordingTranslator(config, log, fail=False)

        settings = Settings().merged(
            {"translation": {"fast_model": "a", "final_model": "b"}}
        )
        factory.ping_translation_models(settings, "media", make_translator=make)
        self.assertEqual([m for m, _ in log], ["b", "a"])
        self.assertTrue(
            all(c.read_timeout == factory.WARM_UP_READ_TIMEOUT for c in configs)
        )
        self.assertTrue(all(c.max_retries == 0 for c in configs))
        # 預熱就把保留時間設好：之後即使沒有對白，模型也留在顯示記憶體
        self.assertTrue(all(c.keep_alive == factory.LOCAL_KEEP_ALIVE for c in configs))
        # 預熱以翻譯時同樣的 context 長度載入模型：不同的話第一句翻譯會讓 Ollama 重新載入
        self.assertTrue(all(c.api == "ollama" for c in configs))
        self.assertTrue(all(c.num_ctx == factory.OLLAMA_NUM_CTX for c in configs))

        def failing(config: TranslatorConfig) -> _RecordingTranslator:
            return _RecordingTranslator(config, log, fail=True)

        with self.assertRaisesRegex(factory.WarmUpError, "b: no response") as caught:
            factory.ping_translation_models(settings, "media", make_translator=failing)
        # 保溫的背景工作以 TranslationError 判斷是「伺服器的問題」（限流的 warning）。
        self.assertIsInstance(caught.exception, TranslationError)
        self.assertIsInstance(caught.exception.__cause__, TranslationTimeoutError)

    def test_keep_warm_pings_through_the_factory(self) -> None:
        log: list = []
        result = factory.attach_keep_warm(
            _components(),
            Settings(),
            "media",
            make_translator=lambda c: _RecordingTranslator(c, log, fail=False),
        )
        assert result.keep_warm is not None
        result.keep_warm.ping_now()
        self.assertEqual(len(log), 1)
        self.assertEqual(log[0][0], Settings().translation.final_model)

    def test_remote_server_is_never_pinged(self) -> None:
        components = _components()
        settings = Settings().merged(
            {"translation": {"base_url": "https://api.example.com/v1"}}
        )
        self.assertIs(
            factory.attach_keep_warm(components, settings, "media"), components
        )

    def test_translation_disabled_gets_a_dormant_keep_warm(self) -> None:
        # 只顯示原文：保溫「不動作」（不建立執行緒、不送請求），執行中開啟翻譯時
        # （session.set_translation）才由 pipeline 啟用並先預熱一次
        settings = Settings().merged({"translation": {"enabled": False}})
        result = factory.attach_keep_warm(_components(), settings, "media")
        keep = result.keep_warm
        assert isinstance(keep, factory.KeepWarm)
        self.assertFalse(keep.active)
        keep.start()
        self.addCleanup(keep.stop, 1.0)
        self.assertFalse(keep.is_running)

    def test_dormant_keep_warm_warms_up_when_translation_is_turned_on(self) -> None:
        log: list = []
        pinged = threading.Event()

        def make(config: TranslatorConfig) -> _RecordingTranslator:
            pinged.set()
            return _RecordingTranslator(config, log, fail=False)

        settings = Settings().merged({"translation": {"enabled": False}})
        result = factory.attach_keep_warm(
            _components(), settings, "media", make_translator=make
        )
        keep = result.keep_warm
        assert isinstance(keep, factory.KeepWarm)
        keep.start()
        self.addCleanup(keep.stop, 1.0)
        keep.set_active(True)
        self.assertTrue(pinged.wait(5.0))
        keep.stop(1.0)
        # 預熱請求與開啟翻譯後的 session 方向相同
        self.assertEqual(log[0][1].target_language, "zh-TW")

    def test_same_language_media_never_needs_a_keep_warm(self) -> None:
        components = _components()
        settings = Settings().merged(
            {"source_language": "zh-CN", "translation": {"enabled": False}}
        )
        self.assertIs(
            factory.attach_keep_warm(components, settings, "media"), components
        )

    def test_translation_needed(self) -> None:
        # session.start 依它決定要不要檢查翻譯伺服器上的模型
        base = Settings()
        self.assertTrue(factory.translation_needed(base, "media"))
        self.assertTrue(factory.translation_needed(base, "interpret"))
        off = base.merged({"translation": {"enabled": False}})
        self.assertFalse(factory.translation_needed(off, "media"))
        self.assertFalse(factory.translation_needed(off, "interpret"))
        same = base.merged({"source_language": "zh-CN"})
        self.assertFalse(factory.translation_needed(same, "media"))
        self.assertTrue(factory.translation_needed(same, "interpret"))
        auto = base.merged({"source_language": "auto"})
        self.assertTrue(factory.translation_needed(auto, "media"))

    def test_translation_disabled_session_never_calls_the_translator(self) -> None:
        # 只顯示原文：預熱、保溫、pipeline 都不呼叫翻譯器（以計數的假翻譯器確認）
        calls: list = []
        settings = Settings().merged({"translation": {"enabled": False}})

        def make(config: TranslatorConfig) -> _RecordingTranslator:
            return _RecordingTranslator(config, calls, fail=False)

        factory.warm_up_translation(settings, "media", make_translator=make)
        components = factory.attach_keep_warm(
            _components(), settings, "media", make_translator=make
        )
        keep = components.keep_warm
        assert isinstance(keep, factory.KeepWarm)
        keep.start()
        keep.tick()
        keep.stop(1.0)
        self.assertEqual(calls, [])

    def test_zero_disables_the_periodic_keep_warm(self) -> None:
        # 0 只關掉「定期」保溫：翻譯器不必回報活動，也沒有會定期送請求的 KeepWarm
        components = _components()
        settings = Settings().merged({"translation": {"keep_warm_secs": 0}})
        result = factory.attach_keep_warm(components, settings, "media")
        self.assertNotIsInstance(result.keep_warm, factory.KeepWarm)
        self.assertIs(result.fast_translator, components.fast_translator)
        self.assertIs(result.final_translator, components.final_translator)

    def test_zero_still_warms_up_once_when_translation_is_turned_on(self) -> None:
        # session 以「只顯示原文」開始時沒有預熱；執行中開啟翻譯仍要在背景預熱一次，
        # 否則第一句的即時翻譯會因模型冷啟動而逾時
        log: list = []
        pinged = threading.Event()

        def make(config: TranslatorConfig) -> _RecordingTranslator:
            pinged.set()
            return _RecordingTranslator(config, log, fail=False)

        settings = Settings().merged(
            {"translation": {"enabled": False, "keep_warm_secs": 0}}
        )
        result = factory.attach_keep_warm(
            _components(), settings, "media", make_translator=make
        )
        task = result.keep_warm
        assert task is not None
        task.start()
        self.addCleanup(task.stop, 1.0)
        self.assertFalse(pinged.is_set())
        task.set_active(True)  # type: ignore[attr-defined]
        self.assertTrue(pinged.wait(5.0))
        task.stop(1.0)
        self.assertEqual(log[0][1].target_language, "zh-TW")


class AttachVoiceLabelerTest(unittest.TestCase):
    """說話者標籤（docs/specs/speaker-labels.md）：只有影片翻譯模式、設定開啟時才載入。"""

    ON = Settings().merged({"speakers": {"enabled": True, "count": 3}})

    def test_loads_with_the_configured_count(self) -> None:
        labeler = object()
        load = mock.Mock(return_value=labeler)
        result = factory.attach_voice_labeler(
            _components(), self.ON, "media", load=load
        )
        load.assert_called_once_with(3)
        self.assertIs(result.voice_labeler, labeler)
        auto = self.ON.merged({"speakers": {"count": None}})
        factory.attach_voice_labeler(_components(), auto, "media", load=load)
        self.assertEqual(load.call_args, mock.call(None))

    def test_off_or_interpret_mode_does_not_load(self) -> None:
        load = mock.Mock()
        for settings, mode in ((Settings(), "media"), (self.ON, "interpret")):
            with self.subTest(mode=mode):
                components = _components()
                result = factory.attach_voice_labeler(
                    components, settings, mode, load=load
                )
                self.assertIs(result, components)
        load.assert_not_called()

    def test_missing_or_broken_model_only_warns(self) -> None:
        for error in (FileNotFoundError("not installed"), ValueError("bad model")):
            with self.subTest(error=type(error).__name__):
                components = _components()
                with self.assertLogs("kikitori.pipeline.factory", "WARNING") as logs:
                    result = factory.attach_voice_labeler(
                        components, self.ON, "media", load=mock.Mock(side_effect=error)
                    )
                self.assertIs(result, components)
                self.assertIsNone(result.voice_labeler)
                self.assertIn(str(error), " ".join(logs.output))

    def test_session_builder_attaches_the_labeler(self) -> None:
        components = _components()
        with (
            mock.patch.object(
                factory, "build_components", side_effect=lambda *a, **k: components
            ),
            mock.patch.object(factory, "warm_up_translation"),
            mock.patch.object(
                factory,
                "attach_voice_labeler",
                side_effect=lambda c, *a: dataclasses.replace(c, voice_labeler="L"),
            ) as attach,
            mock.patch.object(factory, "attach_keep_warm", side_effect=lambda c, *a: c),
        ):
            result = factory.build_session_components(self.ON, "media")
        attach.assert_called_once_with(components, self.ON, "media")
        self.assertEqual(result.voice_labeler, "L")


if __name__ == "__main__":
    unittest.main()
