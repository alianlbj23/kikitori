"""把 kikitori 下載的東西搬到使用者選的位置（docs/specs/model-storage-location.md「二」）。

位於 `kikitori.storage`（根目錄與檢查）之上、引擎與主機選單之下：這裡只做檔案操作與日誌，
不知道協定或介面；呼叫端給 `save`（寫入設定 `storage.data_dir` 並 `storage.configure`）、進度回呼與取消旗標。

安全原則（不能弄丟使用者好幾 GB 的模型）：

- 只動根目錄底下 kikitori 的四個子資料夾（`storage.PARTS`），不碰使用者放在同一個資料夾的其他東西；
  遇到連結（symlink、junction）整個拒絕，不跟著走到別處。
- 不同磁碟：先複製到 `<新位置>/kikitori.moving`、逐檔核對大小，再改名成 `kikitori`；寫入設定之後才刪舊檔。
  同一顆磁碟：逐個子資料夾改名（瞬間完成），失敗就改回去。
- 中途失敗或取消：收掉複製到一半的東西，設定不變，舊檔完好。
- 日誌 `storage-move.json`（設定資料夾）記下進行中的搬移與還留著舊檔的位置；行程中途結束時，
  下次啟動 `recover` 依日誌收拾，並讓介面顯示「舊位置還有多少」。
"""

import json
import logging
import os
import shutil
import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from kikitori import storage
from kikitori.config.store import write_json_atomic

logger = logging.getLogger(__name__)

MODE_MOVE = "move"
"""搬過去：已下載的檔案搬到新位置，舊位置清空。"""
MODE_SWITCH = "switch"
"""只改位置：之後的下載放新位置，舊檔留在原處（記在日誌，之後可以刪）。"""
MODES: tuple[str, ...] = (MODE_MOVE, MODE_SWITCH)

PHASE_COPYING = "copying"
"""搬檔案（同一顆磁碟是改名，不同磁碟是複製＋核對）；`done_bytes` 逐步增加到 `total_bytes`。"""
PHASE_REMOVING = "removing"
"""設定已改好，正在刪舊位置的檔案。"""

STAGING_SUFFIX = ".moving"
JOURNAL_NAME = "storage-move.json"
COPY_CHUNK_BYTES = 8 * 1024 * 1024

KIND_COPY = "copy"
KIND_RENAME = "rename"

ProgressFn = Callable[[str, int, int], None]
"""`(phase, done_bytes, total_bytes)`。"""
CopyFn = Callable[[Path, Path, Callable[[int], None], threading.Event], None]
"""`(src, dst, on_bytes, cancel)`：複製一個檔案，每寫一段呼叫 `on_bytes(位元組數)`。"""


class MoveError(Exception):
    """搬移沒有完成；`code` 是引擎錯誤碼（`storage_invalid_dir`、`storage_no_space`、
    `storage_failed`），訊息是英文說明（可能含路徑，只給這台的介面與 log）。"""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


class MoveCancelled(Exception):
    """使用者取消；一切照舊。"""


@dataclass(frozen=True)
class MoveResult:
    """搬移（或只改位置）完成。

    Attributes:
        root: 新的根目錄。
        data_dir: 寫入設定的 `storage.data_dir`。
        left_behind_bytes: 留在舊位置的大小（只改位置、改用已有的資料夾、或舊檔刪不掉時）。
    """

    root: str
    data_dir: str
    left_behind_bytes: int


@dataclass(frozen=True)
class PendingMove:
    """進行中的搬移（日誌）：行程中途結束時 `recover` 依此收拾。

    Attributes:
        source: 原本的根目錄。
        target: 新的根目錄。
        staging: 複製用的暫存資料夾（`KIND_COPY`）；改名時空字串。
        kind: `KIND_COPY`（不同磁碟）或 `KIND_RENAME`（同一顆磁碟）。
    """

    source: str
    target: str
    staging: str
    kind: str


@dataclass(frozen=True)
class JournalState:
    """日誌內容。`old_roots`：還留著 kikitori 檔案、但已經不用的位置（介面提供刪除）。"""

    move: PendingMove | None = None
    old_roots: tuple[str, ...] = ()


class Journal:
    """`storage-move.json`：沒有東西要記時刪掉檔案。只在搬移的執行緒與啟動時使用（不加鎖）。"""

    def __init__(self, path: Path) -> None:
        self.path = path

    def read(self) -> JournalState:
        """讀日誌；沒有檔案時是空的。檔案壞掉時記 warning 並當成空的（不能讓 app 開不起來）。"""
        try:
            text = self.path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return JournalState()
        except OSError as exc:
            logger.warning("cannot read %s: %s", self.path, exc)
            return JournalState()
        try:
            return _parse_journal(json.loads(text))
        except (ValueError, TypeError) as exc:
            logger.warning("ignoring the broken move journal %s: %s", self.path, exc)
            return JournalState()

    def write(self, state: JournalState) -> None:
        """寫日誌（原子替換）；空的就刪掉檔案。

        Raises:
            OSError: 寫不進去。
        """
        if state == JournalState():
            self.path.unlink(missing_ok=True)
            return
        data: dict[str, Any] = {"old_roots": list(state.old_roots)}
        if state.move is not None:
            data["move"] = {
                "source": state.move.source,
                "target": state.move.target,
                "staging": state.move.staging,
                "kind": state.move.kind,
            }
        write_json_atomic(self.path, data)


def _parse_journal(data: object) -> JournalState:
    if not isinstance(data, dict):
        raise TypeError("the journal is not an object")
    roots = data.get("old_roots", [])
    if not isinstance(roots, list) or not all(
        isinstance(root, str) and Path(root).is_absolute() for root in roots
    ):
        raise ValueError("old_roots must be a list of absolute paths")
    raw = data.get("move")
    move = None
    if raw is not None:
        if not isinstance(raw, dict):
            raise TypeError("move is not an object")
        fields = [raw.get(name) for name in ("source", "target", "staging", "kind")]
        if not all(isinstance(value, str) for value in fields):
            raise ValueError("move fields must be strings")
        source, target, staging, kind = fields
        if kind not in (KIND_COPY, KIND_RENAME):
            raise ValueError(f"unknown move kind {kind!r}")
        if not (Path(source).is_absolute() and Path(target).is_absolute()):
            raise ValueError("move paths must be absolute")
        if kind == KIND_COPY and not Path(staging).name.endswith(STAGING_SUFFIX):
            raise ValueError("the copy folder must end with .moving")
        move = PendingMove(source, target, staging, kind)
    return JournalState(move, tuple(roots))


def journal_for(config_dir: Path) -> Journal:
    """設定資料夾裡的搬移日誌。"""
    return Journal(config_dir / JOURNAL_NAME)


# ---------------------------------------------------------------------------
# 檔案操作


def _is_link(path: Path) -> bool:
    # junction 不是 symlink（`is_symlink()` 為 False），但同樣會把操作帶到別處
    return path.is_symlink() or path.is_junction()


def _scan(root: Path) -> tuple[list[tuple[Path, int]], list[Path]]:
    """`root` 底下 kikitori 子資料夾裡的檔案（相對路徑、大小）與資料夾（上層在前）。

    Raises:
        MoveError: 遇到連結（`storage_failed`）。
        OSError: 讀不到。
    """
    files: list[tuple[Path, int]] = []
    dirs: list[Path] = []

    def fail(error: OSError) -> None:
        raise error

    for part in storage.PARTS:
        top = root / part
        if _is_link(top):
            raise MoveError("storage_failed", f"{top} is a link; refusing to move it")
        if not top.is_dir():
            continue
        for parent, dirnames, filenames in os.walk(top, onerror=fail):
            here = Path(parent)
            dirs.append(here.relative_to(root))
            for name in (*dirnames, *filenames):
                if _is_link(here / name):
                    raise MoveError(
                        "storage_failed",
                        f"{here / name} is a link; refusing to move it",
                    )
            for name in filenames:
                path = here / name
                files.append((path.relative_to(root), path.lstat().st_size))
    return files, dirs


def _remove_tree(folder: Path) -> None:
    """刪掉 kikitori 自己的資料夾（先確認裡面沒有連結）。

    Raises:
        MoveError: 裡面有連結。
        OSError: 刪不掉。
    """
    if _is_link(folder):
        raise MoveError("storage_failed", f"{folder} is a link; refusing to delete it")
    for parent, dirnames, filenames in os.walk(folder):
        for name in (*dirnames, *filenames):
            if _is_link(Path(parent) / name):
                raise MoveError(
                    "storage_failed",
                    f"{Path(parent) / name} is a link; refusing to delete through it",
                )
    shutil.rmtree(folder)


def _remove_parts(root: Path) -> None:
    """刪掉 `root` 底下 kikitori 的四個子資料夾（其他東西不動）。

    Raises:
        MoveError: 裡面有連結。
        OSError: 刪不掉。
    """
    for part in storage.PARTS:
        if (root / part).exists() or _is_link(root / part):
            _remove_tree(root / part)


def _rmdir_if_empty(folder: Path) -> None:
    """刪掉 kikitori 自己留下的空資料夾（裡面還有任何東西就不動）。"""
    try:
        if folder.is_dir() and not any(folder.iterdir()):
            folder.rmdir()
    except OSError as exc:
        logger.warning("cannot remove the empty folder %s: %s", folder, exc)


def copy_file(
    src: Path, dst: Path, on_bytes: Callable[[int], None], cancel: threading.Event
) -> None:
    """分段複製一個檔案（每段之間看取消旗標），最後複製修改時間。

    Raises:
        MoveCancelled: 取消（`dst` 可能只有一半，由呼叫端收掉整個暫存資料夾）。
        OSError: 讀寫失敗。
    """
    with src.open("rb") as reader, dst.open("xb") as writer:
        while True:
            if cancel.is_set():
                raise MoveCancelled
            chunk = reader.read(COPY_CHUNK_BYTES)
            if not chunk:
                break
            writer.write(chunk)
            on_bytes(len(chunk))
    shutil.copystat(src, dst)


def _save(save: Callable[[str], None], data_dir: str) -> None:
    try:
        save(data_dir)
    except Exception as exc:
        logger.exception("cannot save the new model folder %r", data_dir)
        raise MoveError(
            "storage_failed", f"cannot save the new model folder: {exc}"
        ) from exc


# ---------------------------------------------------------------------------
# 搬移


def move(
    data_dir: str,
    mode: str,
    *,
    journal: Journal,
    save: Callable[[str], None],
    progress: ProgressFn,
    cancel: threading.Event,
    current: Path | None = None,
    app_dir: Path | None = None,
    volume_of: Callable[[Path], int] = storage.volume_id,
    free_space: Callable[[Path], int] = storage.disk_free_bytes,
    copy_file: CopyFn = copy_file,
) -> MoveResult:
    """把根目錄換到 `data_dir`（空字串＝預設位置）。在背景執行緒上呼叫（可能要好幾分鐘）。

    呼叫端負責：沒有字幕或下載在進行、搬移期間擋住新的開始與下載、`save` 寫入設定並 `storage.configure`。

    Args:
        data_dir: 使用者選的資料夾。
        mode: `MODE_MOVE` 或 `MODE_SWITCH`。
        journal: 搬移日誌。
        save: 寫入設定；丟例外時搬移撤銷。
        progress: 進度回呼 `(phase, done_bytes, total_bytes)`。
        cancel: 設起來就盡快停下並撤銷（寫入設定之後就不能取消了）。
        current: 目前的根目錄；None 時用 `storage.data_root()`。
        app_dir: kikitori 的安裝資料夾（見 `storage.check`）。
        volume_of, free_space, copy_file: 測試注入。

    Raises:
        ValueError: `mode` 不對或 `data_dir` 不是絕對路徑。
        MoveError: 檢查沒過（`storage_invalid_dir`、`storage_no_space`）或搬移失敗
            （`storage_failed`；設定不變、舊檔完好）。
        MoveCancelled: 取消（設定不變、舊檔完好）。
    """
    if mode not in MODES:
        raise ValueError(f"mode must be one of {MODES}, got {mode!r}")
    source = current if current is not None else storage.data_root()
    if cancel.is_set():
        raise MoveCancelled
    result = storage.check(
        data_dir,
        current=source,
        app_dir=app_dir,
        volume_of=volume_of,
        free_space=free_space,
    )
    problems = [
        problem
        for problem in result.problems
        if not (mode == MODE_SWITCH and problem == storage.PROBLEM_NO_SPACE)
    ]
    if problems == [storage.PROBLEM_NO_SPACE]:
        raise MoveError(
            "storage_no_space",
            f"{result.root} needs {result.needed_bytes + storage.MOVE_MARGIN_BYTES} bytes "
            f"free, has {result.free_bytes}",
        )
    if problems:
        raise MoveError(
            "storage_invalid_dir",
            f"cannot use {result.root}: {', '.join(problems)}",
        )
    target = Path(result.root)
    if mode == MODE_SWITCH or result.existing or result.needed_bytes == 0:
        _save(save, data_dir)
        left = _remember_old(journal, source, target)
        return MoveResult(str(target), data_dir, left)
    try:
        files, dirs = _scan(source)
    except OSError as exc:
        logger.exception("cannot read %s before moving it", source)
        raise MoveError("storage_failed", f"cannot read {source}: {exc}") from exc
    except MoveError:
        logger.error("refusing to move %s: it holds a link", source)
        raise
    total = sum(size for _path, size in files)
    if result.same_volume:
        left = _rename_parts(
            source, target, data_dir, total, journal, save, progress, cancel
        )
    else:
        left = _copy_parts(
            source,
            target,
            data_dir,
            files,
            dirs,
            journal,
            save,
            progress,
            cancel,
            copy_file,
        )
    return MoveResult(str(target), data_dir, left)


def _rename_parts(
    source: Path,
    target: Path,
    data_dir: str,
    total: int,
    journal: Journal,
    save: Callable[[str], None],
    progress: ProgressFn,
    cancel: threading.Event,
) -> int:
    """同一顆磁碟：逐個子資料夾改名；失敗或取消就改回去。回傳留在舊位置的大小。"""
    state = journal.read()
    parts = [part for part in storage.PARTS if (source / part).exists()]
    created = not target.exists()
    moved: list[str] = []
    try:
        journal.write(
            JournalState(
                PendingMove(str(source), str(target), "", KIND_RENAME), state.old_roots
            )
        )
        progress(PHASE_COPYING, 0, total)
        target.mkdir(parents=True, exist_ok=True)
        for part in parts:
            if cancel.is_set():
                raise MoveCancelled
            os.replace(source / part, target / part)
            moved.append(part)
        progress(PHASE_COPYING, total, total)
        _save(save, data_dir)
    except BaseException as exc:
        for part in reversed(moved):
            try:
                os.replace(target / part, source / part)
            except OSError:
                logger.exception("cannot put %s back into %s", part, source)
        if created:
            _rmdir_if_empty(target)
        _forget_move(journal, state)
        if isinstance(exc, OSError):
            logger.exception("cannot move %s to %s", source, target)
            raise MoveError("storage_failed", f"cannot move the models: {exc}") from exc
        raise
    return _finish(journal, state, source, target, total, progress, remove_old=False)


def _copy_parts(
    source: Path,
    target: Path,
    data_dir: str,
    files: list[tuple[Path, int]],
    dirs: list[Path],
    journal: Journal,
    save: Callable[[str], None],
    progress: ProgressFn,
    cancel: threading.Event,
    copy: CopyFn,
) -> int:
    """不同磁碟：複製到暫存資料夾並核對大小，改名到位、寫入設定，最後才刪舊檔。

    回傳留在舊位置的大小（刪不掉時）。
    """
    state = journal.read()
    staging = target.with_name(target.name + STAGING_SUFFIX)
    total = sum(size for _path, size in files)
    created = not target.exists()
    placed: list[str] = []
    done = 0

    def on_bytes(count: int) -> None:
        nonlocal done
        done += count
        progress(PHASE_COPYING, done, total)

    try:
        if staging.exists() or _is_link(staging):
            # 上次被中斷留下的：是 kikitori 自己的暫存資料夾
            _remove_tree(staging)
        journal.write(
            JournalState(
                PendingMove(str(source), str(target), str(staging), KIND_COPY),
                state.old_roots,
            )
        )
        progress(PHASE_COPYING, 0, total)
        staging.mkdir(parents=True)
        for folder in dirs:
            (staging / folder).mkdir(parents=True, exist_ok=True)
        for relative, size in files:
            if cancel.is_set():
                raise MoveCancelled
            copy(source / relative, staging / relative, on_bytes, cancel)
            copied = (staging / relative).stat().st_size
            if copied != size:
                raise MoveError(
                    "storage_failed",
                    f"{relative} was copied with {copied} of {size} bytes",
                )
        if cancel.is_set():
            raise MoveCancelled
        target.mkdir(parents=True, exist_ok=True)
        for part in storage.PARTS:
            if (staging / part).exists():
                os.replace(staging / part, target / part)
                placed.append(part)
        staging.rmdir()
        _save(save, data_dir)
    except BaseException as exc:
        _undo_copy(staging, target, placed, created)
        _forget_move(journal, state)
        if isinstance(exc, MoveError):
            logger.error("cannot move %s to %s: %s", source, target, exc)
            raise
        if isinstance(exc, OSError):
            logger.exception("cannot copy %s to %s", source, target)
            raise MoveError("storage_failed", f"cannot copy the models: {exc}") from exc
        raise
    return _finish(journal, state, source, target, total, progress, remove_old=True)


def _undo_copy(staging: Path, target: Path, placed: list[str], created: bool) -> None:
    """收掉複製到一半的東西；收不掉的記 error（不蓋過原本的失敗原因）。"""
    for part in placed:
        try:
            _remove_tree(target / part)
        except (OSError, MoveError):
            logger.exception("cannot remove the partial copy %s", target / part)
    if staging.exists():
        try:
            _remove_tree(staging)
        except (OSError, MoveError):
            logger.exception("cannot remove the partial copy %s", staging)
    if created:
        _rmdir_if_empty(target)


def _forget_move(journal: Journal, state: JournalState) -> None:
    try:
        journal.write(JournalState(None, state.old_roots))
    except OSError:
        logger.exception("cannot update the move journal %s", journal.path)


def _finish(
    journal: Journal,
    state: JournalState,
    source: Path,
    target: Path,
    total: int,
    progress: ProgressFn,
    *,
    remove_old: bool,
) -> int:
    """設定已經改好：先把舊位置記進日誌，再刪舊檔（刪不掉就留著讓使用者決定）。

    回傳留在舊位置的大小。
    """
    roots = _without(state.old_roots, target)
    if remove_old:
        roots = (*roots, str(source))
    _write_quietly(journal, JournalState(None, roots))
    if not remove_old:
        # 同一顆磁碟改名後舊的 kikitori 資料夾空了
        _rmdir_if_empty(source)
        return 0
    progress(PHASE_REMOVING, 0, total)
    try:
        _remove_parts(source)
    except (OSError, MoveError) as exc:
        logger.warning("moved, but cannot remove the old files in %s: %s", source, exc)
        return sum(storage.used_bytes(source).values())
    _rmdir_if_empty(source)
    progress(PHASE_REMOVING, total, total)
    _write_quietly(journal, JournalState(None, _without(roots, source)))
    return 0


def _write_quietly(journal: Journal, state: JournalState) -> None:
    """設定已經改好之後的日誌更新：寫不進去只記 error（搬移本身已經成功）。"""
    try:
        journal.write(state)
    except OSError:
        logger.exception("cannot update the move journal %s", journal.path)


def _without(roots: tuple[str, ...], path: Path | str) -> tuple[str, ...]:
    return tuple(root for root in roots if not storage.same_path(root, path))


def _remember_old(journal: Journal, source: Path, target: Path) -> int:
    """只改位置之後：舊位置還有 kikitori 的檔案就記下來；回傳留在那裡的大小。"""
    left = sum(storage.used_bytes(source).values())
    roots = _without(journal.read().old_roots, target)
    if left > 0 and not any(storage.same_path(root, source) for root in roots):
        roots = (*roots, str(source))
    _write_quietly(journal, JournalState(None, roots))
    return left


# ---------------------------------------------------------------------------
# 啟動時收拾、舊檔


def recover(journal: Journal, current_root: Path) -> None:
    """依日誌收拾上次被中斷的搬移（引擎與主機啟動時、`storage.configure` 之後呼叫）。

    - 設定已指向新位置：搬移其實完成了，舊位置記進 `old_roots`。
    - 設定還是舊的：刪掉複製到一半的東西、把改名到一半的子資料夾改回去。

    失敗只記 log，不丟例外（不能讓 app 因此開不起來）。
    """
    state = journal.read()
    roots = state.old_roots
    pending = state.move
    if pending is not None:
        source, target = Path(pending.source), Path(pending.target)
        if pending.staging and Path(pending.staging).exists():
            try:
                _remove_tree(Path(pending.staging))
            except (OSError, MoveError):
                logger.exception("cannot remove the leftover %s", pending.staging)
        if storage.same_path(current_root, target):
            logger.info(
                "the move to %s had finished; %s keeps old files", target, source
            )
            roots = (*_without(roots, source), str(source))
        elif pending.kind == KIND_RENAME:
            for part in storage.PARTS:
                if (target / part).exists() and not (source / part).exists():
                    try:
                        os.replace(target / part, source / part)
                    except OSError:
                        logger.exception("cannot put %s back into %s", part, source)
            _rmdir_if_empty(target)
        else:
            try:
                _remove_parts(target)
            except (OSError, MoveError):
                logger.exception("cannot remove the unfinished copy in %s", target)
            _rmdir_if_empty(target)
    roots = tuple(
        root
        for root in _without(roots, current_root)
        if sum(storage.used_bytes(Path(root)).values()) > 0
    )
    _write_quietly(journal, JournalState(None, roots))


def old_bytes(journal: Journal, current_root: Path) -> int:
    """不再使用、但還留著 kikitori 檔案的位置合計多大（目前的位置不算）。"""
    return sum(
        sum(storage.used_bytes(Path(root)).values())
        for root in _without(journal.read().old_roots, current_root)
    )


def delete_old(journal: Journal, current_root: Path) -> None:
    """刪掉舊位置裡 kikitori 的子資料夾（目前的位置絕不刪）。

    Raises:
        MoveError: 有位置刪不掉（`storage_failed`）；刪不掉的位置留在日誌裡。
    """
    remaining: list[str] = []
    failures: list[str] = []
    for root in journal.read().old_roots:
        if storage.same_path(root, current_root):
            continue
        try:
            _remove_parts(Path(root))
        except (OSError, MoveError) as exc:
            logger.exception("cannot remove the old files in %s", root)
            remaining.append(root)
            failures.append(f"{root}: {exc}")
            continue
        _rmdir_if_empty(Path(root))
    journal.write(JournalState(None, tuple(remaining)))
    if failures:
        raise MoveError(
            "storage_failed", "cannot remove the old files: " + "; ".join(failures)
        )
