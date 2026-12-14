"""kikitori 下載的東西放在哪裡：資料根目錄（docs/specs/model-storage-location.md「一」）。

位於最底層（只用標準庫）：辨識模型、說話者模型、振假名辭典、GPU 加速元件都從這裡取得自己的資料夾，
所以換位置只要改一個地方。預設是各平台的使用者快取目錄（Windows `%LOCALAPPDATA%\\kikitori`），
與這個模組出現前完全相同；使用者在設定 `storage.data_dir` 選了資料夾 X 時，根目錄是 `X/kikitori`：
kikitori 只在自己的子資料夾裡建立、搬移、刪除，不碰 X 裡其他東西。

設定檔的位置另外由 `config/paths.py` 決定（`KIKITORI_CONFIG_DIR`），與這裡無關。
"""

import os
import platform
import threading
from collections.abc import Mapping
from pathlib import Path, PurePath, PurePosixPath, PureWindowsPath

APP_NAME = "kikitori"
MODELS_SUBDIR = "models"
SPEAKERS_SUBDIR = "speakers"
FURIGANA_SUBDIR = "furigana"
GPU_RUNTIME_SUBDIR = "gpu-runtime"
PARTS: tuple[str, ...] = (
    MODELS_SUBDIR,
    SPEAKERS_SUBDIR,
    FURIGANA_SUBDIR,
    GPU_RUNTIME_SUBDIR,
)
"""根目錄底下 kikitori 管理的子資料夾；搬移與刪除只動這幾個。"""


def _absolute_env_path(
    env: Mapping[str, str], name: str, windows: bool
) -> PurePath | None:
    """讀取環境變數中的路徑；空字串或相對路徑視為未設定（XDG 規範要求忽略相對路徑）。"""
    value = env.get(name, "").strip()
    if not value:
        return None
    path: PurePath = PureWindowsPath(value) if windows else PurePosixPath(value)
    return path if path.is_absolute() else None


def default_root_for(system: str, env: Mapping[str, str], home: PurePath) -> PurePath:
    r"""依指定平台計算預設的資料根目錄（純路徑運算，任何平台都能測試其他平台）。

    - Windows：`%LOCALAPPDATA%\kikitori`，未設定時 `~\AppData\Local\kikitori`
    - macOS：`~/Library/Caches/kikitori`
    - Linux 與其他：`$XDG_CACHE_HOME/kikitori`，未設定時 `~/.cache/kikitori`

    放在「快取」而不是「設定」目錄：這些檔案都能重新下載，使用者清快取也不會遺失資料。

    Args:
        system: `platform.system()` 的值，例如 "Windows"、"Darwin"、"Linux"。
        env: 環境變數。
        home: 家目錄。
    """
    base: PurePath | None
    if system == "Windows":
        base = _absolute_env_path(env, "LOCALAPPDATA", windows=True)
        if base is None:
            base = PureWindowsPath(home) / "AppData" / "Local"
    elif system == "Darwin":
        base = PurePosixPath(home) / "Library" / "Caches"
    else:
        base = _absolute_env_path(env, "XDG_CACHE_HOME", windows=False)
        if base is None:
            base = PurePosixPath(home) / ".cache"
    return base / APP_NAME


def default_root() -> Path:
    """這個平台的預設資料根目錄（不會建立目錄）。"""
    return Path(default_root_for(platform.system(), os.environ, Path.home()))


def root_for(data_dir: str) -> Path:
    """設定 `storage.data_dir` 對應的根目錄：空字串是預設位置，否則是 `<data_dir>/kikitori`。

    Raises:
        ValueError: 不是絕對路徑（設定的驗證已經擋掉，這裡再防一次）。
    """
    text = data_dir.strip()
    if not text:
        return default_root()
    chosen = Path(text)
    if not chosen.is_absolute():
        raise ValueError(f"storage.data_dir must be an absolute path, got {text!r}")
    return chosen / APP_NAME


_lock = threading.Lock()
_configured: str = ""


def configure(data_dir: str) -> None:
    """改用 `data_dir`（設定 `storage.data_dir`）；引擎啟動、改設定、搬完時呼叫。

    Raises:
        ValueError: 不是絕對路徑；原本的位置不變。
    """
    global _configured
    root_for(data_dir)
    with _lock:
        _configured = data_dir.strip()


def configured_dir() -> str:
    """目前的 `storage.data_dir`（空字串＝預設位置）。"""
    with _lock:
        return _configured


def is_custom() -> bool:
    """使用者選了自己的位置。"""
    return configured_dir() != ""


def data_root() -> Path:
    """目前的資料根目錄（不會建立目錄）。"""
    return root_for(configured_dir())


def models_dir() -> Path:
    """辨識模型（含預先量化的副本）。"""
    return data_root() / MODELS_SUBDIR


def speakers_dir() -> Path:
    """說話者模型。"""
    return data_root() / SPEAKERS_SUBDIR


def furigana_dir() -> Path:
    """振假名辭典。"""
    return data_root() / FURIGANA_SUBDIR


def gpu_runtime_dir() -> Path:
    """kikitori 下載的 GPU 加速元件（cuBLAS）。"""
    return data_root() / GPU_RUNTIME_SUBDIR

def unavailable_reason() -> str | None:
    """使用者選的位置現在用不了時的原因（英文，含路徑）；可以用時 None。

    只看使用者選的資料夾本身：外接硬碟沒插、磁碟代號變了時它不存在。這時不改用預設位置，
    免得在 C 槽重新下載好幾 GB；底下的 `kikitori` 還沒建立則沒關係（需要時建在選的地方）。
    預設位置一律可用（第一次使用時本來就還沒有資料夾）。
    """
    chosen = configured_dir()
    if not chosen:
        return None
    try:
        if Path(chosen).is_dir():
            return None
    except OSError as exc:
        return f"the model folder {chosen} cannot be read: {exc}"
    return f"the model folder {chosen} is not available (is the drive connected?)"
