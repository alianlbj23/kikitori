"""統一記憶體的 NVIDIA GPU（DGX Spark／GB10 這類 SoC）與自行編譯的 CUDA 版 CTranslate2。

這類晶片沒有獨立的 VRAM，`nvidia-smi` 的 `memory.total` 是 `[N/A]`；CTranslate2 在
Linux aarch64 的 PyPI wheel 也沒有 CUDA，要使用者自己編。兩者原本都讓 kikitori 以為這台
電腦沒有顯示卡。
"""

import subprocess
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from kikitori.hardware import detection
from kikitori.hardware.nvidia import (
    UNIFIED_GPU_MEMORY_FRACTION,
    ctranslate2_has_cuda,
    find_cublas,
    parse_nvidia_smi_csv,
    query_nvidia_gpus,
    unified_gpu_memory_mb,
)
from kikitori.hardware.recommend import recommend
from kikitori.hardware.types import (
    CpuInfo,
    CublasInfo,
    GpuInfo,
    HardwareInfo,
    MemoryInfo,
    TranslationServerInfo,
)

GB10 = "NVIDIA GB10, [N/A], [N/A], 580.142, 12.1\n"
RAM_MB = 124_546
GIB = 1024**3


class ParseUnifiedMemoryTest(unittest.TestCase):
    def test_missing_vram_uses_the_share_of_system_memory(self) -> None:
        gpus, errors = parse_nvidia_smi_csv(GB10, unified_memory_mb=80_000)
        self.assertEqual(errors, [])
        (gpu,) = gpus
        self.assertEqual(gpu.name, "NVIDIA GB10")
        self.assertEqual(gpu.memory_total_mb, 80_000)
        self.assertIsNone(gpu.memory_used_mb)
        self.assertTrue(gpu.unified_memory)
        self.assertEqual(gpu.compute_capability_tuple, (12, 1))
        self.assertEqual(gpu.driver_major, 580)

    def test_missing_vram_is_still_an_error_when_system_memory_is_unknown(self) -> None:
        gpus, errors = parse_nvidia_smi_csv(GB10)
        self.assertEqual(gpus, [])
        self.assertIn("memory.total is missing", errors[0])

    def test_a_card_with_its_own_vram_is_not_unified(self) -> None:
        gpus, _ = parse_nvidia_smi_csv(
            "NVIDIA GeForce RTX 5070, 12227, 1073, 621.01, 12.0\n",
            unified_memory_mb=80_000,
        )
        self.assertEqual(gpus[0].memory_total_mb, 12227)
        self.assertFalse(gpus[0].unified_memory)

    def test_a_zero_or_negative_share_is_not_used(self) -> None:
        for value in (0, -1):
            with self.subTest(value):
                gpus, errors = parse_nvidia_smi_csv(GB10, unified_memory_mb=value)
                self.assertEqual(gpus, [])
                self.assertEqual(len(errors), 1)


class UnifiedShareTest(unittest.TestCase):
    def test_share_leaves_room_for_the_system_and_the_cpu_side(self) -> None:
        memory = MemoryInfo(total_bytes=RAM_MB * 1024 * 1024, available_bytes=None)
        self.assertEqual(
            unified_gpu_memory_mb(memory), int(RAM_MB * UNIFIED_GPU_MEMORY_FRACTION)
        )
        self.assertLess(UNIFIED_GPU_MEMORY_FRACTION, 1)

    def test_unknown_system_memory_gives_no_share(self) -> None:
        self.assertIsNone(
            unified_gpu_memory_mb(MemoryInfo(total_bytes=None, available_bytes=None))
        )


class QueryUnifiedMemoryTest(unittest.TestCase):
    def run_query(self, **kwargs: Any) -> Any:
        def runner(args: list[str], **_: Any) -> "subprocess.CompletedProcess[str]":
            return subprocess.CompletedProcess(args, 0, GB10, "")

        return query_nvidia_gpus(Path("nvidia-smi"), run=runner, **kwargs)

    def test_query_passes_the_share_through(self) -> None:
        gpus, errors = self.run_query(unified_memory_mb=64_000)
        self.assertEqual(errors, [])
        self.assertEqual(gpus[0].memory_total_mb, 64_000)

    def test_detection_gives_the_gpu_a_share_of_system_memory(self) -> None:
        memory = MemoryInfo(total_bytes=RAM_MB * 1024 * 1024, available_bytes=None)

        def runner(args: list[str], **_: Any) -> "subprocess.CompletedProcess[str]":
            return subprocess.CompletedProcess(args, 0, GB10, "")

        with (
            mock.patch.object(
                detection, "find_nvidia_smi", return_value=Path("nvidia-smi")
            ),
            # 換掉執行 nvidia-smi 的那一層；參數（逾時、可用的系統記憶體）照實傳下去
            mock.patch.object(
                detection,
                "query_nvidia_gpus",
                lambda exe, **kw: query_nvidia_gpus(exe, run=runner, **kw),
            ),
        ):
            gpus, errors = detection._detect_gpus("linux", 1.0, memory)
        self.assertEqual(errors, [])
        self.assertEqual(
            gpus[0].memory_total_mb, int(RAM_MB * UNIFIED_GPU_MEMORY_FRACTION)
        )
        self.assertTrue(gpus[0].unified_memory)


class RecommendUnifiedTest(unittest.TestCase):
    def test_gb10_with_a_cuda_build_gets_the_gpu_plan(self) -> None:
        info = HardwareInfo(
            os="linux",
            os_version="test",
            machine="aarch64",
            cpu=CpuInfo("Cortex-X925", 20, 20, "aarch64"),
            memory=MemoryInfo(RAM_MB * 1024 * 1024, None),
            gpus=(
                GpuInfo(
                    0,
                    "NVIDIA GB10",
                    80_954,
                    None,
                    "580.142",
                    "12.1",
                    unified_memory=True,
                ),
            ),
            apple_silicon=False,
            cublas=CublasInfo(True, True, (), "system"),
            translation_server=TranslationServerInfo(
                "http://localhost:11434/v1", True, True, ("qwen3.5:9b",)
            ),
        )
        rec = recommend(info)
        self.assertEqual(rec.fast_asr.device, "cuda")
        self.assertEqual(rec.final_asr.device, "cuda")
        self.assertEqual(rec.final_asr.model, "large-v3")
        self.assertEqual(rec.translation_final, "qwen3.5:9b")

    def test_gb10_with_the_cpu_only_wheel_stays_on_cpu(self) -> None:
        info = HardwareInfo(
            os="linux",
            os_version="test",
            machine="aarch64",
            cpu=CpuInfo("Cortex-X925", 20, 20, "aarch64"),
            memory=MemoryInfo(RAM_MB * 1024 * 1024, None),
            gpus=(
                GpuInfo(
                    0,
                    "NVIDIA GB10",
                    80_954,
                    None,
                    "580.142",
                    "12.1",
                    unified_memory=True,
                ),
            ),
            apple_silicon=False,
            cublas=CublasInfo(False, False),
            translation_server=TranslationServerInfo(
                "http://localhost:11434/v1", True, True, ("qwen3.5:9b",)
            ),
        )
        rec = recommend(info)
        self.assertEqual(rec.fast_asr.device, "cpu")
        self.assertIn("cuda_platform_unsupported", [m.code for m in rec.warnings])


class BuiltInCudaTest(unittest.TestCase):
    """Linux aarch64：PyPI 的 wheel 沒有 CUDA，自己編的有。"""

    def test_a_cuda_build_makes_the_platform_supported(self) -> None:
        info = find_cublas("linux", "aarch64", env={}, built_with_cuda=lambda: True)
        self.assertTrue(info.supported_platform)
        self.assertTrue(info.available)
        # cuBLAS 由 CTranslate2 連結的版本決定（系統載入器找得到），kikitori 不必預載
        self.assertEqual(info.library_dirs, ())
        self.assertEqual(info.source, "system")

    def test_the_cpu_only_wheel_stays_unsupported(self) -> None:
        info = find_cublas("linux", "aarch64", env={}, built_with_cuda=lambda: False)
        self.assertFalse(info.supported_platform)
        self.assertFalse(info.available)

    def test_x86_does_not_ask_the_build(self) -> None:
        # 官方 wheel 一律有 CUDA：照舊找 cuBLAS 12 的檔案，不載入 CTranslate2
        def never() -> bool:
            raise AssertionError("must not probe the build on x86-64")

        info = find_cublas(
            "linux", "x86_64", env={}, glob_dirs=lambda _: [], built_with_cuda=never
        )
        self.assertTrue(info.supported_platform)
        self.assertFalse(info.available)

    def test_macos_does_not_ask_the_build(self) -> None:
        def never() -> bool:
            raise AssertionError("must not probe the build on macOS")

        info = find_cublas("macos", "arm64", env={}, built_with_cuda=never)
        self.assertFalse(info.supported_platform)

    def test_probe_reports_a_build_with_cuda_types(self) -> None:
        self.assertTrue(ctranslate2_has_cuda(lambda device: {"float16", "int8"}))

    def test_probe_reports_a_build_without_cuda(self) -> None:
        def cpu_only(device: str) -> set[str]:
            raise ValueError(
                "This CTranslate2 package was not compiled with CUDA support"
            )

        with self.assertLogs("kikitori.hardware.nvidia", "INFO"):
            self.assertFalse(ctranslate2_has_cuda(cpu_only))

    def test_probe_reports_a_build_whose_cuda_cannot_start(self) -> None:
        def broken(device: str) -> set[str]:
            raise RuntimeError("CUDA failed with error unknown error")

        with self.assertLogs("kikitori.hardware.nvidia", "INFO"):
            self.assertFalse(ctranslate2_has_cuda(broken))

    def test_probe_reports_no_usable_types(self) -> None:
        self.assertFalse(ctranslate2_has_cuda(lambda device: set()))


if __name__ == "__main__":
    unittest.main()
