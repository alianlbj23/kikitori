"""kikitori 下載的東西放在哪裡：資料根目錄（docs/specs/model-storage-location.md「一」）。

位於最底層（只用標準庫）：辨識模型、說話者模型、振假名辭典、GPU 加速元件都從這裡取得自己的資料夾，
所以換位置只要改一個地方。預設是各平台的使用者快取目錄（Windows `%LOCALAPPDATA%\\kikitori`），
與這個模組出現前完全相同；使用者在設定 `storage.data_dir` 選了資料夾 X 時，根目錄是 `X/kikitori`：
kikitori 只在自己的子資料夾裡建立、搬移、刪除，不碰 X 裡其他東西。

設定檔的位置另外由 `config/paths.py` 決定（`KIKITORI_CONFIG_DIR`），與這裡無關。
"""

import logging
import os
import platform
import shutil
import sys
import tempfile
import threading
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path, PurePath, PurePosixPath, PureWindowsPath

logger = logging.getLogger(__name__)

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


# ---------------------------------------------------------------------------
# 換位置前的檢查（spec「二」第 2、7 點）

MOVE_MARGIN_BYTES = 1024**3
"""跨磁碟搬移時，新位置除了要搬的大小還要留的空間：搬完馬上能下載與預先量化。"""

PROBLEM_SAME = "same_as_current"
PROBLEM_NESTED = "nested"
PROBLEM_INSIDE_APP = "inside_app"
PROBLEM_NOT_A_FOLDER = "not_a_folder"
PROBLEM_NOT_WRITABLE = "not_writable"
PROBLEM_NO_SPACE = "no_space"
PROBLEMS: tuple[str, ...] = (
    PROBLEM_SAME,
    PROBLEM_NESTED,
    PROBLEM_INSIDE_APP,
    PROBLEM_NOT_A_FOLDER,
    PROBLEM_NOT_WRITABLE,
    PROBLEM_NO_SPACE,
)
"""`StorageCheck.problems` 可能出現的代碼（介面依代碼顯示說明）。"""


@dataclass(frozen=True)
class StorageCheck:
    """換到某個位置之前的檢查結果（只看，不動檔案）。

    Attributes:
        root: 新的根目錄（`<選的資料夾>/kikitori`，空字串時是預設位置）。
        problems: `PROBLEMS` 裡的代碼；空的才能換。`no_space` 只擋「搬過去」，不擋「只改位置」。
        free_bytes: 新位置那顆磁碟的剩餘空間；讀不到時 None。
        needed_bytes: 目前根目錄裡 kikitori 四個子資料夾的總大小（搬過去要搬的量）。
        same_volume: 與目前的根目錄在同一顆磁碟（搬過去只要改名，不佔空間）。
        existing: 新位置已經有 kikitori 的資料夾（重灌後選回原本的資料夾）：直接改用，不覆蓋。
    """

    root: str
    problems: tuple[str, ...]
    free_bytes: int | None
    needed_bytes: int
    same_volume: bool
    existing: bool


def folder_bytes(folder: Path) -> int:
    """資料夾裡所有檔案的大小（不跟著連結走；讀不到的項目記 warning 後略過）。"""

    def report(exc: OSError) -> None:
        logger.warning("cannot read %s while measuring it: %s", exc.filename, exc)

    if not folder.is_dir():
        return 0
    total = 0
    for parent, _dirs, files in os.walk(folder, onerror=report):
        for name in files:
            path = os.path.join(parent, name)
            try:
                total += os.lstat(path).st_size
            except OSError as exc:
                # 量的時候被刪掉（下載的暫存檔）不算錯
                logger.debug("skipping %s while measuring: %s", path, exc)
    return total


def used_bytes(root: Path) -> dict[str, int]:
    """根目錄底下 kikitori 每個子資料夾佔的空間（不存在的算 0；其他檔案不算）。"""
    return {part: folder_bytes(root / part) for part in PARTS}


def app_install_dir() -> Path | None:
    """打包後的 kikitori 安裝資料夾（引擎在 `<安裝資料夾>/<engine>/` 裡）；開發時 None。"""
    if not getattr(sys, "frozen", False):
        return None
    return Path(sys.executable).resolve().parent.parent


def volume_id(path: Path) -> int:
    """某個存在的路徑所在磁碟的代號（同一顆磁碟才能直接改名）。"""
    return os.stat(path).st_dev


def disk_free_bytes(path: Path) -> int:
    """某個存在的路徑所在磁碟的剩餘空間。"""
    return shutil.disk_usage(path).free


def _key(path: Path | str) -> str:
    """比較路徑用：絕對、去掉 `..`、Windows 不分大小寫。"""
    return os.path.normcase(os.path.abspath(path))


def same_path(a: Path | str, b: Path | str) -> bool:
    """兩個路徑指向同一個地方（不解析連結；Windows 不分大小寫）。"""
    return _key(a) == _key(b)


def _contains(outer: Path, inner: Path) -> bool:
    outer_key, inner_key = _key(outer), _key(inner)
    if outer_key == inner_key:
        return True
    return inner_key.startswith(outer_key.rstrip(os.sep) + os.sep)


def _nearest_existing(path: Path) -> Path | None:
    """`path` 本身或最近一個存在的上層；途中遇到檔案時 None（資料夾建不起來）。"""
    for candidate in (path, *path.parents):
        if candidate.exists():
            return candidate if candidate.is_dir() else None
    return None


def _can_write(folder: Path) -> bool:
    r"""在 `folder` 寫一個暫存檔再刪掉（唯讀磁碟、沒有權限的 C:\ 都在這裡擋下）。"""
    try:
        handle, name = tempfile.mkstemp(prefix=".kikitori-check-", dir=folder)
    except OSError as exc:
        logger.info("cannot write in %s: %s", folder, exc)
        return False
    os.close(handle)
    try:
        os.unlink(name)
    except OSError as exc:
        logger.warning("cannot remove the test file %s: %s", name, exc)
    return True


def check(
    data_dir: str,
    *,
    current: Path | None = None,
    app_dir: Path | None = None,
    volume_of: Callable[[Path], int] = volume_id,
    free_space: Callable[[Path], int] = disk_free_bytes,
) -> StorageCheck:
    """檢查能不能把根目錄換到 `data_dir`（空字串＝預設位置）。只讀，除了寫一個測試檔再刪掉。

    會碰磁碟（網路磁碟可能很慢）：呼叫端在背景執行緒上呼叫並設逾時。

    Args:
        data_dir: 使用者選的資料夾。
        current: 目前的根目錄；None 時用 `data_root()`。
        app_dir: kikitori 的安裝資料夾；None 時用 `app_install_dir()`（開發時沒有）。
        volume_of: 回傳某個存在的路徑所在磁碟的代號（測試注入「不同磁碟」）。
        free_space: 回傳某個存在的路徑所在磁碟的剩餘空間。

    Raises:
        ValueError: 不是絕對路徑。
    """
    root = root_for(data_dir)
    current_root = current if current is not None else data_root()
    installed = app_dir if app_dir is not None else app_install_dir()
    needed = sum(used_bytes(current_root).values())

    def result(
        problems: list[str],
        free: int | None = None,
        same_volume: bool = False,
        existing: bool = False,
    ) -> StorageCheck:
        return StorageCheck(
            str(root), tuple(problems), free, needed, same_volume, existing
        )

    if same_path(root, current_root):
        return result([PROBLEM_SAME])
    problems: list[str] = []
    if _contains(current_root, root) or _contains(root, current_root):
        problems.append(PROBLEM_NESTED)
    if installed is not None and _contains(installed, root):
        problems.append(PROBLEM_INSIDE_APP)

    anchor = _nearest_existing(root)
    if anchor is None:
        return result([*problems, PROBLEM_NOT_A_FOLDER])
    existing = anchor == root and any((root / part).is_dir() for part in PARTS)
    if not _can_write(anchor):
        return result([*problems, PROBLEM_NOT_WRITABLE], existing=existing)

    try:
        free: int | None = free_space(anchor)
    except OSError as exc:
        logger.warning("cannot read the free space of %s: %s", anchor, exc)
        free = None
    current_anchor = _nearest_existing(current_root)
    try:
        same_volume = current_anchor is not None and volume_of(anchor) == volume_of(
            current_anchor
        )
    except OSError as exc:
        logger.warning("cannot tell which drive %s is on: %s", anchor, exc)
        same_volume = False
    moves_bytes = needed > 0 and not same_volume and not existing
    if moves_bytes and (free is None or free < needed + MOVE_MARGIN_BYTES):
        problems.append(PROBLEM_NO_SPACE)
    return result(problems, free, same_volume, existing)
