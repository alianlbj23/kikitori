"""下載失敗的錯誤代碼：`download_progress` 事件 `state: "error"` 時的 `code`。

位於引擎層：各下載工作（ASR 模型、GPU 執行環境、Ollama 翻譯模型、振假名辭典、說話者模型）
丟出的例外各不相同，介面卻只需要知道「下一步是什麼」——重試（網路）、重新下載（檔案不完整，
已自動刪除）、清出空間（磁碟不足），或什麼都不用做（使用者取消）。這裡把例外對應到五個穩定的
代碼（docs/specs/pipeline-engine.md「download_progress」）；原文仍放在 `error` 給診斷資訊。

只看例外的類別、errno／winerror 與例外鏈（`__cause__`／`__context__`），不解析英文訊息；唯一的
例外是 Ollama 的磁碟不足，它只以伺服器回的文字出現（`PullError("Ollama: …")`）。
"""

import errno
import http.client
import urllib.error
from typing import Literal

from kikitori.asr.download import (
    DownloadCancelledError,
    InsufficientDiskSpaceError,
    ModelDownloadError,
    ModelIntegrityError,
)
from kikitori.hardware.ollama import (
    OllamaUnreachableError,
    PullCancelledError,
    PullError,
)

DownloadErrorCode = Literal["network", "integrity", "disk_full", "cancelled", "other"]
DOWNLOAD_ERROR_CODES: tuple[DownloadErrorCode, ...] = (
    "network",
    "integrity",
    "disk_full",
    "cancelled",
    "other",
)

_DISK_FULL_ERRNOS = frozenset(
    {errno.ENOSPC, *([errno.EDQUOT] if hasattr(errno, "EDQUOT") else [])}
)
_DISK_FULL_WINERRORS = frozenset({39, 112})
"""ERROR_HANDLE_DISK_FULL、ERROR_DISK_FULL。"""
_OLLAMA_DISK_FULL = ("no space left on device", "not enough space on the disk")
"""Ollama 在 Linux／macOS 與 Windows 上回報寫入失敗的固定字樣（Go 的 syscall 錯誤文字）。"""
_MAX_CHAIN = 16
"""例外鏈最多看幾層（防止循環或過長的鏈）。"""


def _chain(exc: BaseException) -> list[BaseException]:
    """`exc` 與它的成因，先近後遠；`__cause__` 優先於 `__context__`。"""
    seen: list[BaseException] = []
    current: BaseException | None = exc
    while current is not None and len(seen) < _MAX_CHAIN:
        if any(current is s for s in seen):
            break
        seen.append(current)
        # `raise … from None` 刻意切斷的 context 不算成因
        context = None if current.__suppress_context__ else current.__context__
        current = current.__cause__ or context
    return seen


def _disk_full(exc: BaseException) -> bool:
    if isinstance(exc, InsufficientDiskSpaceError):
        return True
    if isinstance(exc, OSError):
        if exc.errno in _DISK_FULL_ERRNOS:
            return True
        if getattr(exc, "winerror", None) in _DISK_FULL_WINERRORS:
            return True
    if isinstance(exc, PullError):
        text = str(exc).lower()
        return any(marker in text for marker in _OLLAMA_DISK_FULL)
    return False


def _network(exc: BaseException) -> bool:
    # ModelDownloadError 的其他情況都是連線、HTTP 狀態、長度不符或中途斷線（見 asr.download）
    return isinstance(
        exc,
        ModelDownloadError
        | OllamaUnreachableError
        | ConnectionError
        | TimeoutError
        | urllib.error.URLError
        | http.client.HTTPException,
    )


def classify_download_error(
    exc: BaseException, *, cancelled: bool = False
) -> DownloadErrorCode:
    """把下載失敗的例外歸成介面用的代碼。

    Args:
        exc: 下載工作丟出的例外。
        cancelled: 這個下載的取消旗標已設定（使用者取消或引擎結束）；此時一律是
            `cancelled`，因為各下載對取消丟的例外不一（假服務丟 RuntimeError）。

    Returns:
        `network`／`integrity`／`disk_full`／`cancelled`／`other`。
    """
    chain = _chain(exc)
    if cancelled or any(
        isinstance(e, DownloadCancelledError | PullCancelledError) for e in chain
    ):
        return "cancelled"
    # 磁碟不足先於網路：寫入時的 ENOSPC 以原始 OSError 丟出，而讀取失敗的 OSError 會被包成
    # ModelDownloadError（成因留在 __cause__）；兩者都在鏈上時，磁碟不足才是使用者要處理的
    if any(_disk_full(e) for e in chain):
        return "disk_full"
    if any(isinstance(e, ModelIntegrityError) for e in chain):
        return "integrity"
    if any(_network(e) for e in chain):
        return "network"
    return "other"
