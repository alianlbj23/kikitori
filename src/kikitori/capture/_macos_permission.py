"""macOS 麥克風權限（TCC）狀態：soundcard 後端開 CoreAudio 輸入裝置前先查。

CoreAudio 不會回報權限錯誤：權限被拒時錄到全零，第一次（尚未詢問）時開啟裝置會卡在
`AudioUnitSetProperty`，直到使用者回答系統詢問（2026-12 M1／macOS 27 實測）。所以要用
`+[AVCaptureDevice authorizationStatusForMediaType:]` 自己查，才能分辨「被拒」與「等使用者回答」。

只用 pyobjc-core 動態載入 AVFoundation（不另外依賴 pyobjc-framework-avfoundation）；
查不到時回傳 "unknown"，呼叫端照舊開啟裝置。
"""

import logging
from collections.abc import Callable
from typing import Any, Literal

logger = logging.getLogger(__name__)

MicrophoneAuthorization = Literal[
    "not_determined", "restricted", "denied", "authorized", "unknown"
]
AVFOUNDATION_PATH = "/System/Library/Frameworks/AVFoundation.framework"
AV_MEDIA_TYPE_AUDIO = "soun"
"""`AVMediaTypeAudio` 的值（Apple 公開常數，是固定字串）。"""
_STATUSES: dict[int, MicrophoneAuthorization] = {
    0: "not_determined",
    1: "restricted",
    2: "denied",
    3: "authorized",
}


def _load_capture_device() -> Any:
    import objc  # 只有 macOS 裝了 pyobjc-core

    objc.loadBundle("AVFoundation", {}, bundle_path=AVFOUNDATION_PATH)
    return objc.lookUpClass("AVCaptureDevice")


def microphone_authorization(
    loader: Callable[[], Any] = _load_capture_device,
) -> MicrophoneAuthorization:
    """這個行程（app 內則是 kikitori.app）的麥克風權限狀態；查不到時回傳 "unknown"。"""
    try:
        raw = loader().authorizationStatusForMediaType_(AV_MEDIA_TYPE_AUDIO)
    except Exception as exc:  # noqa: BLE001 — pyobjc 的錯誤型別不固定；退回舊行為
        logger.warning("cannot read the macOS microphone permission: %s", exc)
        return "unknown"
    is_int = isinstance(raw, int) and not isinstance(raw, bool)
    status = _STATUSES.get(raw) if is_int else None
    if status is None:
        logger.warning("unexpected macOS microphone permission status %r", raw)
        return "unknown"
    return status
