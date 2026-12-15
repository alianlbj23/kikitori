"""運算主機選單「變更模型存放位置」（docs/specs/model-storage-location.md「五」）。

無介面的運算主機（`kikitori host`）用終端機做 app「設定 › 下載位置」做的事：看目前位置與大小、
換到另一個資料夾（搬過去或只改位置）、改回預設位置、刪除舊位置的檔案、Ollama 模型位置的說明。
與 GUI 共用 `kikitori.storage`（檢查）與 `kikitori.storage_move`（搬移、日誌）。

選單只在沒有提供運算時打開（提供運算是前景的），所以搬移時不會有連進來的電腦在用模型。
同一台電腦上的 kikitori app 用同一份設定與模型：搬之前提醒使用者先關掉它。
"""

import logging
import sys
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

from kikitori import storage, storage_move
from kikitori.config import SettingsStore

logger = logging.getLogger(__name__)

InputFn = Callable[[str], str]
OutFn = Callable[[str], None]
CheckFn = Callable[..., storage.StorageCheck]
MoveFn = Callable[..., storage_move.MoveResult]
WaitFn = Callable[[threading.Event, float], bool]

STORAGE_MENU = """
模型存放位置（語音辨識模型、說話者模型、振假名辭典、GPU 加速元件）
  1) 換到另一個資料夾
  2) 改回預設位置
  3) 刪除舊位置的檔案
  4) 翻譯模型（Ollama）放在哪裡
  空白：返回
"""

PROBLEM_TEXT = {
    storage.PROBLEM_SAME: "這就是目前的位置。",
    storage.PROBLEM_NESTED: "新位置在目前的位置裡面（或反過來），不能這樣搬。",
    storage.PROBLEM_INSIDE_APP: "這是 kikitori 的安裝資料夾；更新或移除 kikitori 時，裡面的檔案會被清掉。",
    storage.PROBLEM_NOT_A_FOLDER: "這裡有一個同名的檔案，請選資料夾。",
    storage.PROBLEM_NOT_WRITABLE: "kikitori 無法寫入這個資料夾。",
}

FAILURE_TEXT = {
    "storage_invalid_dir": "這個資料夾不能用",
    "storage_no_space": "新位置的磁碟空間不夠",
    "storage_failed": "讀寫檔案失敗",
}

PART_NAMES = {
    "models": "語音辨識模型",
    "speakers": "說話者模型",
    "furigana": "振假名辭典",
    "gpu-runtime": "GPU 加速元件",
}

OLLAMA_HELP = {
    "win32": [
        "在系統匣的 Ollama 圖示上按右鍵，選「Quit Ollama」結束它。",
        "把 %USERPROFILE%\\.ollama\\models 整個資料夾搬到新位置（例如 D:\\ollama\\models），已下載的翻譯模型就不必重新下載。",
        "打開「編輯您帳戶的環境變數」，新增使用者變數 OLLAMA_MODELS，值是新位置。",
        "從開始選單重新打開 Ollama。",
        'Ollama 程式本身也可以裝在別顆磁碟：安裝時執行 OllamaSetup.exe /DIR="D:\\Ollama"。',
    ],
    "darwin": [
        "從選單列的 Ollama 圖示結束 Ollama。",
        "把 ~/.ollama/models 整個資料夾搬到新位置。",
        '在「終端機」執行 launchctl setenv OLLAMA_MODELS "/Volumes/Data/ollama/models"（換成你的位置）。',
        "重新打開 Ollama。",
    ],
    "linux": [
        "停止 Ollama（sudo systemctl stop ollama），把 /usr/share/ollama/.ollama/models 搬到新位置。",
        (
            '執行 sudo systemctl edit ollama.service，在 [Service] 底下加上 Environment="OLLAMA_MODELS=/新位置"，'
            "並讓 Ollama 能寫入：sudo chown -R ollama:ollama /新位置。"
        ),
        "執行 sudo systemctl daemon-reload，再 sudo systemctl start ollama。",
    ],
}
OLLAMA_DOCS = {
    "win32": "https://docs.ollama.com/windows",
    "darwin": "https://docs.ollama.com/faq",
    "linux": "https://docs.ollama.com/faq",
}

PROGRESS_STEP = 10
"""進度每過幾個百分點印一行：終端機不被洗版，又看得出還在動。"""


def format_bytes(size: int) -> str:
    """`3.0 KB`、`814 MB`：與 app 的 `formatBytes` 同樣的寫法（1000 進位），兩邊說的大小才一樣。"""
    if size < 1000:
        return f"{size} B"
    value = float(size)
    for unit in ("KB", "MB", "GB", "TB"):
        value /= 1000
        if value < 1000 or unit == "TB":
            return f"{value:.1f} {unit}" if value < 100 else f"{value:.0f} {unit}"
    raise AssertionError("unreachable")


def journal_of(store: SettingsStore) -> storage_move.Journal:
    """這份設定旁邊的搬移日誌（與引擎的 `StorageService` 同一個檔案）。"""
    return storage_move.journal_for(store.path.parent)


def recover_interrupted_move(store: SettingsStore) -> None:
    """收拾上次被中斷的搬移（主機啟動、`storage.configure` 之後呼叫；同引擎啟動時）。"""
    try:
        storage_move.recover(journal_of(store), storage.data_root())
    except Exception:
        # recover 自己會記下刪不掉的東西；這裡只防日誌本身讀寫出錯時讓主機打不開
        logger.exception("cannot clean up an interrupted model folder move")


def storage_menu(
    store: SettingsStore,
    input_fn: InputFn,
    out: OutFn,
    *,
    check_fn: CheckFn = storage.check,
    move_fn: MoveFn = storage_move.move,
    wait_fn: WaitFn = lambda done, timeout: done.wait(timeout),
) -> None:
    """「變更模型存放位置」子選單，直到空白或輸入結束。

    Args:
        store: 這台電腦的設定（`storage.data_dir` 寫在這裡）。
        check_fn, move_fn: `storage.check`／`storage_move.move`（測試注入）。
        wait_fn: 等搬移結束的一小段時間（測試用它模擬 Ctrl+C）。
    """
    journal = journal_of(store)
    while True:
        _show(journal, out)
        out(STORAGE_MENU)
        choice = _ask(input_fn, "請輸入編號：")
        if not choice:
            return
        if choice == "1":
            folder = _ask(
                input_fn,
                "新的資料夾（完整路徑；會在裡面建立 kikitori 資料夾；空白取消）：",
            )
            if folder:
                _change(
                    store, journal, folder, input_fn, out, check_fn, move_fn, wait_fn
                )
        elif choice == "2":
            if not storage.is_custom():
                out("已經是預設位置。")
            else:
                _change(store, journal, "", input_fn, out, check_fn, move_fn, wait_fn)
        elif choice == "3":
            _delete_old(journal, input_fn, out)
        elif choice == "4":
            _ollama_help(out)
        else:
            out(f"無效的選項：{choice!r}")


def _ask(input_fn: InputFn, prompt: str) -> str:
    try:
        return input_fn(prompt).strip()
    except (EOFError, KeyboardInterrupt):
        return ""


def _show(journal: storage_move.Journal, out: OutFn) -> None:
    root = storage.data_root()
    out(f"目前位置：{root}{'' if storage.is_custom() else '（預設）'}")
    if storage.unavailable_reason() is not None:
        out(
            "找不到這個資料夾（外接硬碟沒接上？）。接上之前不能提供運算或下載模型，"
            "也不會改把模型下載到預設位置；可以選 2 改回預設位置。"
        )
    else:
        try:
            used = storage.used_bytes(root)
            parts = "、".join(
                f"{PART_NAMES.get(part, part)} {format_bytes(size)}"
                for part, size in used.items()
            )
            out(f"佔用 {format_bytes(sum(used.values()))}：{parts}")
            anchor = next((d for d in (root, *root.parents) if d.is_dir()), None)
            if anchor is not None:
                out(f"這顆磁碟還有 {format_bytes(storage.disk_free_bytes(anchor))}")
        except OSError as exc:
            logger.warning("cannot read the size of %s: %s", root, exc)
            out(f"讀不到大小：{exc}")
    try:
        old = storage_move.old_bytes(journal, root)
    except OSError as exc:
        logger.warning("cannot read the old model folders: %s", exc)
        return
    if old > 0:
        out(f"不再使用的位置還留著 {format_bytes(old)} 的 kikitori 檔案（選 3 刪除）。")


def _change(
    store: SettingsStore,
    journal: storage_move.Journal,
    folder: str,
    input_fn: InputFn,
    out: OutFn,
    check_fn: CheckFn,
    move_fn: MoveFn,
    wait_fn: WaitFn,
) -> None:
    """檢查新位置、說明會怎麼做、問要搬過去還是只改位置，然後搬。`folder` 空字串＝預設位置。"""
    data_dir = ""
    if folder:
        path = Path(folder).expanduser()
        if not path.is_absolute():
            out("請輸入完整路徑（例如 /mnt/data 或 D:\\AI）。")
            return
        data_dir = str(path)
    try:
        result = check_fn(data_dir)
    except (OSError, ValueError) as exc:
        logger.warning("cannot check the model folder %r: %s", data_dir, exc)
        out(f"無法檢查這個資料夾：{exc}")
        return
    out(f"新位置：{result.root}")
    blocking = [p for p in result.problems if p != storage.PROBLEM_NO_SPACE]
    for problem in blocking:
        out(PROBLEM_TEXT.get(problem, f"這個資料夾不能用（{problem}）。"))
    if blocking:
        return
    if result.existing or result.needed_bytes == 0:
        out(
            "這個資料夾已經有 kikitori 下載的檔案，會直接改用，不會覆蓋。"
            if result.existing
            else "還沒有下載任何東西，只會改位置。"
        )
        if _ask(input_fn, "要改用這個位置嗎？(y/N)：").lower() == "y":
            _run(
                store, journal, data_dir, storage_move.MODE_MOVE, out, move_fn, wait_fn
            )
        return
    size = format_bytes(result.needed_bytes)
    if result.same_volume:
        out(f"同一顆磁碟：只改資料夾名稱，馬上完成（{size}）。")
    else:
        free = format_bytes(result.free_bytes or 0)
        out(f"要搬 {size}；那顆磁碟還有 {free}。")
    no_space = storage.PROBLEM_NO_SPACE in result.problems
    if no_space:
        needed = format_bytes(result.needed_bytes + storage.MOVE_MARGIN_BYTES)
        out(
            f"空間不夠搬過去：需要 {needed}（含 1 GB 餘裕），只有 {format_bytes(result.free_bytes or 0)}。仍然可以「只改位置」。"
        )
    else:
        out("  1) 搬過去（建議）：已下載的檔案移到新位置，舊位置清空")
    out("  2) 只改位置：之後的下載放新位置，已下載的留在原處，需要時會重新下載")
    out("  空白：取消")
    choice = _ask(input_fn, "請選擇：")
    if choice == "1" and not no_space:
        mode = storage_move.MODE_MOVE
    elif choice == "2":
        mode = storage_move.MODE_SWITCH
    else:
        if choice:
            out(f"無效的選項：{choice!r}")
        return
    _run(store, journal, data_dir, mode, out, move_fn, wait_fn)


def _run(
    store: SettingsStore,
    journal: storage_move.Journal,
    data_dir: str,
    mode: str,
    out: OutFn,
    move_fn: MoveFn,
    wait_fn: WaitFn,
) -> None:
    """在背景執行緒搬（Ctrl+C 停止），這裡印進度與結果。"""
    cancel = threading.Event()
    done = threading.Event()
    box: dict[str, Any] = {}

    def save(new_dir: str) -> None:
        # 檔案就位之後才寫設定（同引擎的 StorageService._save）
        store.update({"storage": {"data_dir": new_dir}})
        storage.configure(new_dir)

    def work() -> None:
        try:
            box["result"] = move_fn(
                data_dir,
                mode,
                journal=journal,
                save=save,
                progress=_progress_printer(out),
                cancel=cancel,
            )
        except BaseException as exc:  # noqa: BLE001 — 交給下面依種類說明
            box["error"] = exc
        finally:
            done.set()

    out("這台電腦上的 kikitori app 若開著，請先關掉（它用同一個位置的模型）。")
    out("搬移中…（Ctrl+C 停止，所有檔案會留在原位置）")
    thread = threading.Thread(target=work, name="host-storage-move", daemon=True)
    thread.start()
    while True:
        try:
            if wait_fn(done, 0.5):
                break
        except KeyboardInterrupt:
            if not cancel.is_set():
                cancel.set()
                out("正在停止…")
    thread.join()
    error = box.get("error")
    if error is None:
        moved: storage_move.MoveResult = box["result"]
        logger.info("models are now stored in %s", moved.root)
        if moved.left_behind_bytes > 0:
            out(
                f"完成。模型現在放在 {moved.root}；舊位置還留著 {format_bytes(moved.left_behind_bytes)}（選 3 刪除）。"
            )
        else:
            out(f"完成。模型現在放在 {moved.root}。")
    elif isinstance(error, storage_move.MoveCancelled):
        out("已停止，所有檔案都留在原位置。")
    elif isinstance(error, storage_move.MoveError):
        logger.error("moving the model folder failed: %s", error)
        out(
            f"沒有搬成：{FAILURE_TEXT.get(error.code, '讀寫檔案失敗')}（{error}）。所有檔案都留在原位置。"
        )
    else:
        logger.error("moving the model folder failed", exc_info=error)
        out(f"沒有搬成：{error}。所有檔案都留在原位置。")


def _progress_printer(out: OutFn) -> storage_move.ProgressFn:
    """每過 `PROGRESS_STEP` 個百分點、或換階段時印一行。"""
    last: dict[str, Any] = {"phase": None, "step": -1}

    def report(phase: str, done: int, total: int) -> None:
        if phase == storage_move.PHASE_REMOVING:
            if last["phase"] != phase:
                out("正在刪除舊位置的檔案…")
            last["phase"] = phase
            return
        percent = 100 if total <= 0 else min(100, done * 100 // total)
        step = percent // PROGRESS_STEP
        if phase == last["phase"] and step == last["step"]:
            return
        last["phase"], last["step"] = phase, step
        out(f"正在搬移… {format_bytes(done)}／{format_bytes(total)}（{percent}%）")

    return report


def _delete_old(journal: storage_move.Journal, input_fn: InputFn, out: OutFn) -> None:
    root = storage.data_root()
    try:
        old = storage_move.old_bytes(journal, root)
    except OSError as exc:
        logger.warning("cannot read the old model folders: %s", exc)
        out(f"讀不到舊位置：{exc}")
        return
    if old == 0:
        out("沒有舊位置的檔案。")
        return
    if (
        _ask(
            input_fn, f"刪除 {format_bytes(old)} 的舊檔案？需要時可以重新下載。(y/N)："
        ).lower()
        != "y"
    ):
        return
    try:
        storage_move.delete_old(journal, root)
    except storage_move.MoveError as exc:
        logger.error("cannot delete the old model files: %s", exc)
        out(f"有些舊檔案刪不掉：{exc}")
        return
    out("已刪除舊檔案。")


def _ollama_help(out: OutFn) -> None:
    platform = (
        "win32"
        if sys.platform == "win32"
        else "darwin"
        if sys.platform == "darwin"
        else "linux"
    )
    out(
        "翻譯模型由 Ollama 保管，不在上面的資料夾裡。想放到別顆磁碟，要改 Ollama 自己的設定："
    )
    for i, step in enumerate(OLLAMA_HELP[platform], 1):
        out(f"  {i}. {step}")
    out(
        "kikitori 不會替你改這個設定：它會影響這台電腦所有用 Ollama 的程式，而且要由你結束再打開 Ollama 才生效。"
    )
    out(f"Ollama 官方說明：{OLLAMA_DOCS[platform]}")
