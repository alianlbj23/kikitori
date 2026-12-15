"""引擎的 `storage.*` 方法：模型存放位置的資訊、檢查、搬移、取消、改回預設、刪舊檔
（docs/specs/model-storage-location.md「三」）。

位於引擎層，介於協定（`server.py` 轉來的 params）與 `kikitori.storage`／`kikitori.storage_move`
（路徑與檔案操作）之間。搬移在自己的執行緒上跑，進度用 `storage_progress`、結果用 `storage_done`
事件回報；搬移期間由 `server.py` 擋住開始字幕、下載與刪除模型（`begin`／`end` 回呼）。

碰磁碟的查詢（量大小、檢查新位置）在背景工作執行緒上做並設逾時：網路磁碟或快睡著的外接硬碟
可能讓檔案系統呼叫卡住，不能讓引擎跟著卡住。
"""

import logging
import threading
import time
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from kikitori import storage, storage_move
from kikitori.config import SettingsStore
from kikitori.config.settings import MAX_PATH_CHARS
from kikitori.engine import protocol as p
from kikitori.engine.deferred import Deferred
from kikitori.engine.io import ChannelClosedError

logger = logging.getLogger(__name__)

DISK_TIMEOUT_SECS = 60.0
"""量大小、檢查新位置、刪舊檔的上限：超過就回 `storage_failed`（工作執行緒留在背景結束）。"""
PROGRESS_INTERVAL_SECS = 0.25
"""`storage_progress` 的最短間隔（換階段與完成時一定送）。"""
MOVE_JOIN_TIMEOUT = 10.0

PART_KEYS: dict[str, str] = {
    storage.MODELS_SUBDIR: "models",
    storage.SPEAKERS_SUBDIR: "speakers",
    storage.FURIGANA_SUBDIR: "furigana",
    storage.GPU_RUNTIME_SUBDIR: "gpu_runtime",
}
"""子資料夾名稱 → `storage.info` 的 `parts` 鍵（協定用底線）。"""


def _with_timeout[T](work: Callable[[], T], what: str) -> T:
    """在另一條執行緒上做 `work`，最多等 `DISK_TIMEOUT_SECS`。

    Raises:
        ProtocolError: 逾時（`storage_failed`）。
        Exception: `work` 自己丟的例外照原樣往上拋。
    """
    box: list[T] = []
    errors: list[Exception] = []

    def run() -> None:
        try:
            box.append(work())
        except Exception as exc:  # noqa: BLE001 — 交給呼叫端，在呼叫端的執行緒重新拋出
            errors.append(exc)

    thread = threading.Thread(target=run, name=f"storage-{what}", daemon=True)
    thread.start()
    thread.join(DISK_TIMEOUT_SECS)
    if thread.is_alive():
        logger.error("%s did not finish within %.0f s", what, DISK_TIMEOUT_SECS)
        raise p.ProtocolError(
            p.STORAGE_FAILED,
            f"{what} took longer than {DISK_TIMEOUT_SECS:.0f} s (is the drive asleep or disconnected?)",
        )
    if errors:
        raise errors[0]
    return box[0]


def _dir_param(params: Mapping[str, Any], *, allow_blank: bool) -> str:
    value = params.get("dir")
    if not isinstance(value, str):
        raise p.ProtocolError(p.INVALID_PARAMS, "dir must be a folder path")
    text = value.strip()
    if not text and not allow_blank:
        raise p.ProtocolError(p.INVALID_PARAMS, "dir must not be empty")
    if text and (len(text) > MAX_PATH_CHARS or not text.isprintable()):
        raise p.ProtocolError(
            p.INVALID_PARAMS, "dir is too long or has control characters"
        )
    if text and not Path(text).is_absolute():
        raise p.ProtocolError(
            p.INVALID_PARAMS, f"dir must be an absolute path, got {text!r}"
        )
    return text


def _mode_param(params: Mapping[str, Any]) -> str:
    mode = params.get("mode")
    if mode not in storage_move.MODES:
        raise p.ProtocolError(
            p.INVALID_PARAMS,
            f"mode must be one of {', '.join(storage_move.MODES)}, got {mode!r}",
        )
    return str(mode)


class _Move:
    def __init__(self) -> None:
        self.cancel = threading.Event()
        self.thread: threading.Thread | None = None


class StorageService:
    """`storage.*` 方法與搬移工作。一個引擎一個實例。"""

    def __init__(
        self,
        *,
        store: SettingsStore,
        send_event: Callable[[str, Mapping[str, Any]], None],
        begin: Callable[[], str | None],
        end: Callable[[], None],
        stop_background: Callable[[], bool],
        app_dir: Path | None = None,
    ) -> None:
        """
        Args:
            store: 設定（搬完寫入 `storage.data_dir`）；日誌放在同一個資料夾。
            send_event: 送出事件。
            begin: 搬移開始前呼叫；有字幕、下載或另一台在用時回傳原因（英文），否則記下「搬移中」
                並回傳 None（之後開始字幕、下載等會被擋住）。
            end: 搬移結束（成功、失敗、取消）時呼叫，解除阻擋。
            stop_background: 停下背景預先量化（它也寫模型資料夾）；停不下來時回傳 False。
            app_dir: kikitori 的安裝資料夾；None 時由 `storage.app_install_dir()` 判斷。
        """
        self._store = store
        self._send_event = send_event
        self._begin = begin
        self._end = end
        self._stop_background = stop_background
        self._app_dir = app_dir
        self._journal = storage_move.journal_for(store.path.parent)
        self._lock = threading.Lock()
        self._move: _Move | None = None

    @property
    def moving(self) -> bool:
        """正在搬移。"""
        with self._lock:
            return self._move is not None

    def recover(self) -> None:
        """收拾上次被中斷的搬移（引擎啟動、`storage.configure` 之後呼叫）。"""
        storage_move.recover(self._journal, storage.data_root())

    def close(self) -> None:
        """取消進行中的搬移並等它收拾完（引擎結束）。"""
        with self._lock:
            move = self._move
        if move is None:
            return
        move.cancel.set()
        if move.thread is not None and move.thread.ident is not None:
            move.thread.join(MOVE_JOIN_TIMEOUT)
            if move.thread.is_alive():
                logger.warning(
                    "the model folder move did not stop within %.0f s",
                    MOVE_JOIN_TIMEOUT,
                )

    # --- 方法 ---------------------------------------------------------------

    def info(self, params: dict[str, Any]) -> Deferred:
        p.reject_unknown_params(params)
        return Deferred(lambda: _with_timeout(self._info, "measuring the model folder"))

    def _info(self) -> Mapping[str, Any]:
        root = storage.data_root()
        reason = storage.unavailable_reason()
        used = (
            storage.used_bytes(root)
            if reason is None
            else dict.fromkeys(storage.PARTS, 0)
        )
        free: int | None = None
        if reason is None:
            anchor = next((d for d in (root, *root.parents) if d.is_dir()), None)
            try:
                free = storage.disk_free_bytes(anchor) if anchor is not None else None
            except OSError as exc:
                logger.warning("cannot read the free space of %s: %s", anchor, exc)
        return {
            "root": str(root),
            "default_root": str(storage.default_root()),
            "data_dir": storage.configured_dir(),
            "custom": storage.is_custom(),
            "available": reason is None,
            "free_bytes": free,
            "used_bytes": sum(used.values()),
            "parts": {PART_KEYS[part]: size for part, size in used.items()},
            "old_root_bytes": storage_move.old_bytes(self._journal, root),
            "moving": self.moving,
        }

    def check(self, params: dict[str, Any]) -> Deferred:
        p.reject_unknown_params(params, ("dir",))
        data_dir = _dir_param(params, allow_blank=True)

        def job() -> Mapping[str, Any]:
            result = _with_timeout(
                lambda: storage.check(data_dir, app_dir=self._app_dir),
                "checking the new model folder",
            )
            return {
                "root": result.root,
                "problems": list(result.problems),
                "free_bytes": result.free_bytes,
                "needed_bytes": result.needed_bytes,
                "same_volume": result.same_volume,
                "existing": result.existing,
            }

        return Deferred(job)

    def move(self, params: dict[str, Any]) -> Deferred:
        p.reject_unknown_params(params, ("dir", "mode"))
        return self._start(_dir_param(params, allow_blank=False), _mode_param(params))

    def reset(self, params: dict[str, Any]) -> Deferred:
        p.reject_unknown_params(params, ("mode",))
        return self._start("", _mode_param(params))

    def cancel(self, params: dict[str, Any]) -> Mapping[str, Any]:
        p.reject_unknown_params(params)
        with self._lock:
            move = self._move
        if move is None:
            return {"cancelling": False}
        move.cancel.set()
        return {"cancelling": True}

    def delete_old(self, params: dict[str, Any]) -> Deferred:
        p.reject_unknown_params(params)
        if self.moving:
            raise p.ProtocolError(p.STORAGE_BUSY, "the model folder is being moved")

        def work() -> Mapping[str, Any]:
            root = storage.data_root()
            try:
                storage_move.delete_old(self._journal, root)
            except storage_move.MoveError as exc:
                raise p.ProtocolError(exc.code, str(exc)) from exc
            return {"old_root_bytes": storage_move.old_bytes(self._journal, root)}

        return Deferred(lambda: _with_timeout(work, "removing the old model files"))

    # --- 搬移工作 -------------------------------------------------------------

    def _start(self, data_dir: str, mode: str) -> Deferred:
        """登記搬移（同步，之後的請求就會被擋住），回應寫出後才啟動執行緒。"""
        with self._lock:
            if self._move is not None:
                raise p.ProtocolError(
                    p.STORAGE_BUSY, "the model folder is already being moved"
                )
            reason = self._begin()
            if reason is not None:
                raise p.ProtocolError(p.STORAGE_BUSY, reason)
            move = _Move()
            self._move = move
        move.thread = threading.Thread(
            target=self._run,
            args=(move, data_dir, mode),
            name="storage-move",
            daemon=True,
        )

        def start() -> None:
            try:
                assert move.thread is not None
                move.thread.start()
            except RuntimeError:
                logger.exception("cannot start moving the model folder")
                self._finish(move)
                self._send_event(
                    "storage_done",
                    {
                        "ok": False,
                        "code": p.STORAGE_FAILED,
                        "message": "cannot start the move",
                    },
                )

        return Deferred(
            lambda: {"started": True}, after=start, unsent=lambda: self._finish(move)
        )

    def _finish(self, move: _Move) -> None:
        with self._lock:
            if self._move is move:
                self._move = None
                self._end()

    def _run(self, move: _Move, data_dir: str, mode: str) -> None:
        done: dict[str, Any]
        try:
            if not self._stop_background():
                done = {
                    "ok": False,
                    "code": p.STORAGE_BUSY,
                    "message": "background model preparation did not stop; try again in a minute",
                }
            else:
                result = storage_move.move(
                    data_dir,
                    mode,
                    journal=self._journal,
                    save=self._save,
                    progress=self._progress_sender(),
                    cancel=move.cancel,
                    app_dir=self._app_dir,
                )
                logger.info("models are now stored in %s", result.root)
                done = {
                    "ok": True,
                    "root": result.root,
                    "left_behind_bytes": result.left_behind_bytes,
                }
        except ChannelClosedError:
            # 搬移已撤銷（設定寫入前）或已完成；沒有地方可以回報了
            logger.error("moving the model folder: protocol output closed")
            return
        except storage_move.MoveCancelled:
            logger.info("moving the model folder was cancelled")
            done = {"ok": False, "code": "cancelled"}
        except storage_move.MoveError as exc:
            done = {"ok": False, "code": exc.code, "message": str(exc)}
        except Exception as exc:
            logger.exception("moving the model folder failed")
            done = {
                "ok": False,
                "code": p.STORAGE_FAILED,
                "message": f"{type(exc).__name__}: {exc}",
            }
        finally:
            self._finish(move)
        try:
            self._send_event("storage_done", done)
        except ChannelClosedError:
            logger.error("cannot report the model folder move: protocol output closed")

    def _save(self, data_dir: str) -> None:
        """寫入設定並改用新位置（搬移流程在檔案就位之後呼叫）。"""
        self._store.update({"storage": {"data_dir": data_dir}})
        storage.configure(data_dir)

    def _progress_sender(self) -> storage_move.ProgressFn:
        last = {"phase": "", "at": 0.0}

        def send(phase: str, done: int, total: int) -> None:
            now = time.monotonic()
            if (
                phase == last["phase"]
                and done < total
                and now - float(last["at"]) < PROGRESS_INTERVAL_SECS
            ):
                return
            last["phase"], last["at"] = phase, now
            self._send_event(
                "storage_progress",
                {"phase": phase, "done_bytes": done, "total_bytes": total},
            )

        return send
