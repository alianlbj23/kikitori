"""NVIDIA GPU 偵測（`nvidia-smi`）與 cuBLAS 12 搜尋。

位於 hardware 模組的偵測層。`nvidia-smi` 隨 NVIDIA 驅動安裝，是不需要 CUDA Toolkit
就能查 VRAM 與 compute capability 的方式；它是外部程式，所以有 timeout、輸出逐欄
驗證。session 執行中的負荷圖也用它定期取樣 VRAM 與使用率（`sample_gpu_usage`）。cuBLAS 只檢查檔案存在（不載入），因為 CTranslate2 只在建立 CUDA 模型時才以
檔名載入它，而 `asr.load_transcriber(cuda_library_dirs=...)` 會先用完整路徑預載。
"""

import glob
import logging
import os
import shutil
import subprocess
import sys
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path, PurePath, PurePosixPath, PureWindowsPath

from kikitori.hardware.types import (
    CublasInfo,
    CublasSource,
    GpuInfo,
    MemoryInfo,
    OsName,
)

logger = logging.getLogger(__name__)

NVIDIA_SMI_TIMEOUT_SECS = 5.0
GPU_QUERY_FIELDS = (
    "name",
    "memory.total",
    "memory.used",
    "driver_version",
    "compute_cap",
)
MAX_GPUS = 64
MAX_GPU_NAME_CHARS = 200
MAX_VRAM_MB = 10_000_000
GPU_USAGE_FIELDS = ("name", "memory.used", "memory.total", "utilization.gpu")
GPU_USAGE_TIMEOUT_SECS = 2.0
"""取樣的逾時比偵測短：它在 metrics 執行緒上定期執行，卡住時寧可這一次沒有資料。"""
MAX_USAGE_VRAM_MB = 1_048_576
"""取樣值的上限（1 TiB）：與遠端協定 A 端的驗證範圍一致，超出就不是合理的讀數。"""
_NA_VALUES = frozenset(
    {"[N/A]", "N/A", "[Not Supported]", "[Insufficient Permissions]"}
)

UNIFIED_GPU_MEMORY_FRACTION = 0.65
"""統一記憶體的 NVIDIA 晶片（DGX Spark／GB10）：系統記憶體中算給 GPU 的比例。

GPU 與 CPU 共用同一塊記憶體，`nvidia-smi` 不回報 VRAM。剩下的留給作業系統、CPU 端的
程式與檔案快取；比例與 Apple Silicon 的 `recommend.APPLE_GPU_MEMORY_FRACTION` 相同
（同樣是估計值，沒有在多台機器上量過）。
"""
_MIB = 1024 * 1024

WINDOWS_CUBLAS_FILES = ("cublas64_12.dll", "cublasLt64_12.dll")
LINUX_CUBLAS_FILES = ("libcublas.so.12", "libcublasLt.so.12")

Runner = Callable[..., "subprocess.CompletedProcess[str]"]


class NvidiaSmiError(RuntimeError):
    """`nvidia-smi` 執行失敗、逾時或輸出不合法。"""


@dataclass(frozen=True)
class GpuUsage:
    """某一刻一張 GPU 的使用量（`sample_gpu_usage`），給 `metrics` 事件的 `gpu` 欄位。

    Attributes:
        name: 型號，例如 "NVIDIA GeForce GTX 1080 Ti"。
        vram_used_mb: 已用 VRAM（MiB），含其他程式（例如 Ollama 的翻譯模型）。
        vram_total_mb: VRAM 總量（MiB），> 0。
        util_pct: GPU 使用率（%），[0, 100]。
    """

    name: str
    vram_used_mb: int
    vram_total_mb: int
    util_pct: int


def cublas_platform_supported(name: OsName, machine: str) -> bool:
    """CTranslate2 4.8.5 的 PyPI wheel 只有 Windows／Linux x86-64 支援 CUDA。

    Linux aarch64 的 wheel 只有 CPU（官方安裝文件：Jetson 需自行編譯），macOS 沒有 CUDA。
    自行編譯的情況由 `find_cublas()` 另外判斷。
    """
    arch = machine.lower()
    return name in ("windows", "linux") and arch in ("amd64", "x86_64")


def unified_gpu_memory_mb(memory: MemoryInfo) -> int | None:
    """統一記憶體的 GPU 可以用多少記憶體（MiB）；系統記憶體未知時回傳 None。"""
    if not memory.total_bytes:
        return None
    return int(memory.total_bytes / _MIB * UNIFIED_GPU_MEMORY_FRACTION)


def _supported_cuda_types(device: str) -> Collection[str]:
    # 用到才載入：x86-64 與 macOS 不走這裡，偵測硬體不該為此載入 CTranslate2
    import ctranslate2

    return ctranslate2.get_supported_compute_types(device)


def ctranslate2_has_cuda(
    supported_types: Callable[[str], Collection[str]] = _supported_cuda_types,
) -> bool:
    """安裝的 CTranslate2 是否以 CUDA 編譯、而且現在找得到可用的 CUDA 裝置。

    給官方 wheel 沒有 CUDA 的平台（Linux aarch64）：使用者自行編譯後才會是 True。
    """
    try:
        return bool(supported_types("cuda"))
    except (ValueError, RuntimeError, OSError, ImportError) as exc:
        # 沒有以 CUDA 編譯時丟 ValueError；驅動或函式庫有問題時是 RuntimeError／OSError
        logger.info("CTranslate2 cannot use CUDA here: %s", exc)
        return False


def cublas_file_names(name: OsName) -> tuple[str, ...]:
    """CTranslate2 需要的 cuBLAS 12 檔名；不支援的平台回傳空 tuple。"""
    if name == "windows":
        return WINDOWS_CUBLAS_FILES
    if name == "linux":
        return LINUX_CUBLAS_FILES
    return ()


# --- nvidia-smi --------------------------------------------------------------


def find_nvidia_smi(
    name: OsName,
    env: Mapping[str, str] | None = None,
    which: Callable[[str], str | None] = shutil.which,
    is_file: Callable[[Path], bool] = Path.is_file,
) -> Path | None:
    """找 `nvidia-smi`：先找 PATH，再找驅動的預設安裝位置。"""
    env = os.environ if env is None else env
    found = which("nvidia-smi")
    if found:
        return Path(found)
    candidates: list[Path] = []
    if name == "windows":
        for var, rel in (
            ("SystemRoot", ("System32", "nvidia-smi.exe")),
            ("ProgramFiles", ("NVIDIA Corporation", "NVSMI", "nvidia-smi.exe")),
        ):
            base = env.get(var, "").strip()
            if base and PureWindowsPath(base).is_absolute():
                candidates.append(Path(base, *rel))
    elif name == "linux":
        candidates.append(Path("/usr/bin/nvidia-smi"))
    return next((p for p in candidates if is_file(p)), None)


def _optional_int(value: str, field: str) -> int | None:
    if value in _NA_VALUES:
        return None
    if not value.isdigit():
        raise ValueError(f"{field} is not an integer: {value!r}")
    number = int(value)
    if number > MAX_VRAM_MB:
        raise ValueError(f"{field} out of range: {number}")
    return number


def _optional_text(value: str, pattern_ok: Callable[[str], bool]) -> str | None:
    if value in _NA_VALUES or not value:
        return None
    return value if pattern_ok(value) else None


def _is_version(value: str) -> bool:
    parts = value.split(".")
    return 1 <= len(parts) <= 4 and all(p.isdigit() and len(p) <= 6 for p in parts)


def _is_compute_cap(value: str) -> bool:
    major, sep, minor = value.partition(".")
    return bool(sep) and major.isdigit() and minor.isdigit() and len(value) <= 6


def parse_nvidia_smi_csv(
    text: str, with_compute_cap: bool = True, unified_memory_mb: int | None = None
) -> tuple[list[GpuInfo], list[str]]:
    """解析 `--format=csv,noheader,nounits` 的輸出。

    每行一張 GPU；格式不對的行跳過並回報原因。名稱放在第一欄，用 `rsplit` 取後面的
    固定欄位，名稱中萬一有逗號也不會錯位。

    Args:
        text: `nvidia-smi` 的標準輸出。
        with_compute_cap: 查詢的欄位是否包含 `compute_cap`。
        unified_memory_mb: `memory.total` 不可用（`[N/A]`）的 GPU 改用這個值當記憶體
            總量，並標成統一記憶體（見 `unified_gpu_memory_mb()`）；None 或不是正數時
            這種行照舊視為無法解析。

    Returns:
        （GPU 清單, 被跳過的行的錯誤訊息）。
    """
    expected = len(GPU_QUERY_FIELDS) if with_compute_cap else len(GPU_QUERY_FIELDS) - 1
    gpus: list[GpuInfo] = []
    errors: list[str] = []
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if len(lines) > MAX_GPUS:
        errors.append(f"nvidia-smi listed {len(lines)} GPUs; only {MAX_GPUS} kept")
        lines = lines[:MAX_GPUS]
    for line in lines:
        parts = [p.strip() for p in line.rsplit(",", expected - 1)]
        try:
            if len(parts) != expected:
                raise ValueError(f"expected {expected} fields, got {len(parts)}")
            name = " ".join(parts[0].split())
            if not name or len(name) > MAX_GPU_NAME_CHARS or not name.isprintable():
                raise ValueError("invalid GPU name")
            total = _optional_int(parts[1], "memory.total")
            # 統一記憶體的晶片（GB10）沒有 VRAM 可以回報：改用呼叫端估的量
            unified = total is None and (unified_memory_mb or 0) > 0
            if unified:
                total = unified_memory_mb
            if total is None or total <= 0:
                raise ValueError("memory.total is missing")
            used = _optional_int(parts[2], "memory.used")
            gpus.append(
                GpuInfo(
                    index=len(gpus),
                    name=name,
                    memory_total_mb=total,
                    memory_used_mb=used,
                    driver_version=_optional_text(parts[3], _is_version),
                    compute_capability=_optional_text(parts[4], _is_compute_cap)
                    if with_compute_cap
                    else None,
                    unified_memory=unified,
                )
            )
        except ValueError as exc:
            errors.append(f"ignored nvidia-smi line {line[:120]!r}: {exc}")
    return gpus, errors


def _run_query(
    executable: Path,
    fields: Sequence[str],
    run: Runner,
    timeout: float,
    extra: Sequence[str] = (),
) -> "subprocess.CompletedProcess[str]":
    # 引擎是無主控台的 sidecar：不加 CREATE_NO_WINDOW 時 Windows 會為子行程彈出主控台視窗
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0
    return run(
        [
            os.fspath(executable),
            f"--query-gpu={','.join(fields)}",
            "--format=csv,noheader,nounits",
            *extra,
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        check=False,
        stdin=subprocess.DEVNULL,
        creationflags=flags,
    )


def query_nvidia_gpus(
    executable: Path,
    run: Runner = subprocess.run,
    timeout: float = NVIDIA_SMI_TIMEOUT_SECS,
    unified_memory_mb: int | None = None,
) -> tuple[list[GpuInfo], list[str]]:
    """執行 `nvidia-smi` 查詢 GPU。

    舊驅動（< 510）不認得 `compute_cap` 欄位，此時改用不含它的欄位重查。
    `unified_memory_mb` 見 `parse_nvidia_smi_csv()`。

    Returns:
        （GPU 清單, 被跳過的行的錯誤訊息）。

    Raises:
        NvidiaSmiError: 無法執行、逾時、結束碼非 0，或沒有任何一行可解析。
    """
    try:
        result = _run_query(executable, GPU_QUERY_FIELDS, run, timeout)
        with_cap = True
        output = (result.stdout or "") + (result.stderr or "")
        if result.returncode != 0 and "compute_cap" in output:
            result = _run_query(executable, GPU_QUERY_FIELDS[:-1], run, timeout)
            with_cap = False
    except subprocess.TimeoutExpired as exc:
        raise NvidiaSmiError(f"nvidia-smi timed out after {timeout:g} s") from exc
    except OSError as exc:
        raise NvidiaSmiError(f"cannot run nvidia-smi: {exc}") from exc
    stdout = (result.stdout or "")[:65536]
    if result.returncode != 0:
        detail = " ".join(((result.stderr or "") + " " + stdout).split())[:300]
        raise NvidiaSmiError(
            f"nvidia-smi exited with {result.returncode}: {detail or '(no output)'}"
        )
    gpus, errors = parse_nvidia_smi_csv(
        stdout, with_compute_cap=with_cap, unified_memory_mb=unified_memory_mb
    )
    if not gpus and stdout.strip():
        raise NvidiaSmiError("; ".join(errors) or "unrecognised nvidia-smi output")
    return gpus, errors


def parse_gpu_usage(text: str) -> GpuUsage:
    """解析 `GPU_USAGE_FIELDS` 查詢一張 GPU（`--id=`）的輸出。

    任何一欄不可用（`[N/A]` 等）都視為失敗：負荷圖寧可沒有這筆資料，也不要顯示半筆。

    Raises:
        ValueError: 不是剛好一行，或欄位不合法。
    """
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if len(lines) != 1:
        raise ValueError(f"expected one line, got {len(lines)}")
    fields = len(GPU_USAGE_FIELDS)
    parts = [p.strip() for p in lines[0].rsplit(",", fields - 1)]
    if len(parts) != fields:
        raise ValueError(f"expected {fields} fields, got {len(parts)}")
    name = " ".join(parts[0].split())
    if not name or len(name) > MAX_GPU_NAME_CHARS or not name.isprintable():
        raise ValueError("invalid GPU name")
    values: list[int] = []
    for field, value in zip(GPU_USAGE_FIELDS[1:], parts[1:], strict=True):
        number = _optional_int(value, field)
        if number is None:
            raise ValueError(f"{field} is not available")
        values.append(number)
    used, total, util = values
    if not 0 < total <= MAX_USAGE_VRAM_MB or used > MAX_USAGE_VRAM_MB:
        raise ValueError(f"memory out of range: {used} / {total}")
    if util > 100:
        raise ValueError(f"utilization.gpu out of range: {util}")
    return GpuUsage(name=name, vram_used_mb=used, vram_total_mb=total, util_pct=util)


def sample_gpu_usage(
    index: int,
    *,
    executable: Path,
    run: Runner = subprocess.run,
    timeout: float = GPU_USAGE_TIMEOUT_SECS,
) -> GpuUsage | None:
    """取樣第 `index` 張 GPU（`nvidia-smi` 的順序）目前的 VRAM 與使用率。

    失敗（逾時、無法執行、結束碼非 0、輸出不合法）時回傳 None 並記 debug：取樣每幾秒
    一次、只是輔助顯示，不該讓 session 失敗，也不該每次都留 warning。

    Raises:
        ValueError: `index` 不是 [0, `MAX_GPUS`) 的整數（呼叫端的程式錯誤）。
    """
    if (
        isinstance(index, bool)
        or not isinstance(index, int)
        or not 0 <= index < MAX_GPUS
    ):
        raise ValueError(f"index must be an integer in [0, {MAX_GPUS}), got {index!r}")
    try:
        result = _run_query(
            executable, GPU_USAGE_FIELDS, run, timeout, extra=(f"--id={index}",)
        )
    except subprocess.TimeoutExpired:
        logger.debug("GPU usage: nvidia-smi timed out after %g s", timeout)
        return None
    except OSError as exc:
        logger.debug("GPU usage: cannot run nvidia-smi: %s", exc)
        return None
    if result.returncode != 0:
        detail = " ".join(((result.stderr or "") + " " + (result.stdout or "")).split())
        logger.debug(
            "GPU usage: nvidia-smi exited with %d: %s",
            result.returncode,
            detail[:300] or "(no output)",
        )
        return None
    try:
        return parse_gpu_usage((result.stdout or "")[:65536])
    except ValueError as exc:
        logger.debug("GPU usage: unrecognised nvidia-smi output: %s", exc)
        return None


# --- cuBLAS ------------------------------------------------------------------


def _absolute(value: str, windows: bool) -> bool:
    path: PurePath = PureWindowsPath(value) if windows else PurePosixPath(value)
    return path.is_absolute()


def system_library_dirs(
    name: OsName,
    env: Mapping[str, str],
    glob_dirs: Callable[[str], list[str]] = glob.glob,
) -> list[Path]:
    """系統上可能放 cuBLAS 12 的目錄（依優先順序，未檢查是否存在）。

    - Windows：`CUDA_PATH_V12_*`、`CUDA_PATH` 的 `bin`、Program Files 下的
      CUDA v12.x，最後是 `PATH`（CTranslate2 以檔名載入時 Windows 也會搜尋 PATH）。
    - Linux：`LD_LIBRARY_PATH`、`/usr/local/cuda*/lib64`、發行版的函式庫目錄。
      ldconfig 快取中的其他目錄不列（需要執行外部程式）。
    """
    dirs: list[Path] = []
    windows = name == "windows"
    if windows:
        versioned = sorted(
            (k for k in env if k.upper().startswith("CUDA_PATH_V12")), reverse=True
        )
        for key in [*versioned, "CUDA_PATH"]:
            value = env.get(key, "").strip()
            if value and _absolute(value, windows=True):
                dirs.append(Path(value) / "bin")
        program_files = env.get("ProgramFiles", "").strip()
        if program_files and _absolute(program_files, windows=True):
            pattern = os.path.join(
                program_files, "NVIDIA GPU Computing Toolkit", "CUDA", "v12.*", "bin"
            )
            dirs.extend(Path(p) for p in sorted(glob_dirs(pattern), reverse=True))
        path_var = env.get("PATH", "")
    elif name == "linux":
        path_var = env.get("LD_LIBRARY_PATH", "")
    else:
        return []
    # 依目標平台的分隔字元切，不用 os.pathsep：在其他平台模擬 Windows（測試、CI）時
    # os.pathsep 是 ":"，會把 "C:\..." 從磁碟代號處切斷。
    for entry in path_var.split(";" if windows else ":"):
        entry = entry.strip().strip('"')
        if entry and _absolute(entry, windows=windows):
            dirs.append(Path(entry))
    if name == "linux":
        dirs.append(Path("/usr/local/cuda/lib64"))
        dirs.extend(
            Path(p)
            for p in sorted(glob_dirs("/usr/local/cuda-12*/lib64"), reverse=True)
        )
        dirs.extend(
            Path(p)
            for p in (
                "/usr/lib/x86_64-linux-gnu",
                "/usr/lib64",
                "/usr/lib",
                "/usr/local/lib",
            )
        )
    seen: set[str] = set()
    unique: list[Path] = []
    for d in dirs:
        key = os.path.normcase(os.fspath(d))
        if key not in seen:
            seen.add(key)
            unique.append(d)
    return unique


def find_cublas(
    name: OsName,
    machine: str,
    *,
    configured_dirs: Sequence[Path] = (),
    runtime_dir: Path | None = None,
    env: Mapping[str, str] | None = None,
    is_file: Callable[[Path], bool] = Path.is_file,
    glob_dirs: Callable[[str], list[str]] = glob.glob,
    built_with_cuda: Callable[[], bool] = ctranslate2_has_cuda,
) -> CublasInfo:
    """依序在設定目錄、kikitori GPU 執行環境、系統目錄中找 cuBLAS 12。

    每個必要檔案取第一個找到的位置（與 `asr.preload_cuda_libraries()` 相同的規則）。

    官方 wheel 沒有 CUDA 的 Linux 架構（aarch64）改問安裝的 CTranslate2 本身
    （`built_with_cuda`）：自行編譯的版本連結哪一版 cuBLAS 由它決定、由系統載入器去找，
    所以不找檔案，`library_dirs` 是空的。
    """
    supported = cublas_platform_supported(name, machine)
    names = cublas_file_names(name)
    if not supported and name == "linux" and built_with_cuda():
        return CublasInfo(supported_platform=True, available=True, source="system")
    if not supported or not names:
        return CublasInfo(supported_platform=False, available=False)
    env = os.environ if env is None else env
    ordered: list[tuple[Path, CublasSource]] = [
        (Path(d), "configured") for d in configured_dirs
    ]
    if runtime_dir is not None:
        ordered.append((runtime_dir, "runtime"))
    ordered.extend((d, "system") for d in system_library_dirs(name, env, glob_dirs))

    found_dirs: list[str] = []
    first_source: CublasSource | None = None
    for filename in names:
        hit = next(
            ((d, src) for d, src in ordered if _safe_is_file(is_file, d / filename)),
            None,
        )
        if hit is None:
            return CublasInfo(supported_platform=True, available=False)
        directory, source = hit
        if first_source is None:
            first_source = source
        if os.fspath(directory) not in found_dirs:
            found_dirs.append(os.fspath(directory))
    return CublasInfo(
        supported_platform=True,
        available=True,
        library_dirs=tuple(found_dirs),
        source=first_source,
    )


def _safe_is_file(is_file: Callable[[Path], bool], path: Path) -> bool:
    try:
        return is_file(path)
    except OSError as exc:
        # 權限不足或網路磁碟離線：當作不存在，但留下紀錄
        logger.info("cannot check %s: %s", path, exc)
        return False
