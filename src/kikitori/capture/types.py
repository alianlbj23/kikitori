"""capture 模組對外的契約：`AudioSource` 介面、`DeviceInfo` 與輸出格式常數。

位於整條管線的最前端；其他模組（pipeline、engine）只透過這裡的型別與
capture 互動。定義與 `docs/specs/app-architecture.md` 的 capture 一節一致。
"""

from dataclasses import dataclass
from typing import Literal, Protocol

import numpy as np
import numpy.typing as npt

SAMPLE_RATE = 16000
"""`AudioSource.read()` 回傳的音訊取樣率（Hz）。"""

DeviceKind = Literal["loopback", "microphone"]
DEVICE_KINDS: tuple[DeviceKind, ...] = ("loopback", "microphone")

AudioChunk = npt.NDArray[np.int16]
"""int16、16 kHz、單聲道、一維的音訊片段。"""


class AudioSource(Protocol):
    """產生 16 kHz 單聲道 int16 音訊的來源。"""

    def start(self) -> None:
        """開啟裝置並開始擷取；失敗時拋出 `CaptureError` 的子類別。"""
        ...

    def read(self, timeout: float) -> AudioChunk:
        """等待最多 `timeout` 秒，回傳累積的音訊；逾時回傳空陣列。"""
        ...

    def stop(self) -> None:
        """停止擷取並釋放裝置；可重複呼叫。"""
        ...


@dataclass(frozen=True)
class DeviceInfo:
    """可供擷取的裝置。`id` 為不透明字串，只能原樣傳回 `open_source()`。

    `is_default`：系統預設裝置（`device_id` 為 None 時開啟它）。
    `hands_free`：藍牙耳機的免持（HFP／HSP）端點或免持模式的麥克風；開啟它會讓整副耳機切成
    通話音質（`hands_free.py`）。預設是免持端點時也不自動換掉：預設播放裝置就是它時，聲音也
    播到那裡，換掉只會錄到靜音；由介面請使用者改系統設定。
    `stereo_device_id`：免持端點所屬耳機的同類型非免持端點（立體聲端點）的 id，給介面帶出
    實際名稱；沒有或不是免持端點時為 None。
    """

    id: str
    name: str
    kind: DeviceKind
    is_default: bool
    # 有預設值：測試與假引擎沿用四個位置參數的寫法。
    hands_free: bool = False
    stereo_device_id: str | None = None
