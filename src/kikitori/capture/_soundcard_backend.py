"""soundcard 後端：Linux PulseAudio／PipeWire（monitor + 麥克風）與 macOS CoreAudio（麥克風）。

位於 `devices.py`（列裝置、開裝置的分派）之下。裝置一律以 48 kHz、原生聲道數開啟，
由 `ThreadedSource` 的擷取執行緒轉成 16 kHz 單聲道 int16。Windows 不用 soundcard：
它的 WASAPI 實作要求混音格式必須是 WAVEFORMATEXTENSIBLE，遇到回報
WAVE_FORMAT_IEEE_FLOAT 的裝置會 assert 失敗（見 `docs/specs/capture.md`）。
soundcard 只在 `load_soundcard()` 時匯入，讓本模組在沒有音訊系統的環境也能匯入。
"""

import importlib
import logging
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from types import ModuleType
from typing import Any

import numpy as np
import numpy.typing as npt

from kikitori.capture import _macos_permission
from kikitori.capture.errors import (
    BackendUnavailableError,
    CaptureError,
    DeviceLostError,
    DeviceNotFoundError,
    MicrophonePermissionError,
)
from kikitori.capture.hands_free import Endpoint, hands_free_flags, stereo_alternatives
from kikitori.capture.resample import MAX_CHANNELS
from kikitori.capture.threaded import (
    JOIN_TIMEOUT,
    MAX_BUFFER_SECONDS,
    OPEN_TIMEOUT,
    ThreadedSource,
    positive_seconds,
)
from kikitori.capture.types import DeviceInfo, DeviceKind

logger = logging.getLogger(__name__)

BACKEND = "soundcard"
# 多數裝置原生就是 48 kHz，以此開啟時系統不必轉換，重採樣品質由我們的濾波器決定。
CAPTURE_RATE = 48000
# 20 ms：PulseAudio 的 fragsize 由它決定（不設會是秒級延遲）。
BLOCK_SECONDS = 0.02
# macOS：soundcard 的 CoreAudio 後端要求 blocksize 不超過 AudioUnit 的
# MaximumFramesPerSlice（M1／macOS 27 實測 512 frames），20 ms（960 frames）一開就
# TypeError。10 ms（48 kHz 時 480 frames）在限制內。
MACOS_BLOCK_SECONDS = 0.01
# 多久確認一次裝置還在。PulseAudio／PipeWire 在裝置移除時會把串流搬到預設 source
# 而不報錯（例如拔掉 USB 耳機後，monitor 的串流被搬到麥克風），所以要自己檢查。
# 不在清單上時隔 PRESENCE_RECHECK 秒當場再查一次，仍不在才算消失：避免列舉偶爾
# 漏掉一次就結束 session，又不必等下一次 record() 返回（搬走後的 source 可能一次
# 只送秒級的區塊，多等一輪就多混進那麼多他處音訊——容器內 sine source 實測約 2 s）。
PRESENCE_INTERVAL = 0.25
PRESENCE_RECHECK = 0.1
# macOS 第一次開麥克風時會跳權限詢問，CoreAudio 卡到使用者回答才返回；一般的開啟逾時
# （幾秒）不夠人讀完對話框。session.start 在開啟裝置前就回應了，等久一點不會讓介面逾時。
PERMISSION_PROMPT_TIMEOUT = 120.0
MICROPHONE_SETTINGS_HINT = (
    "enable kikitori in System Settings > Privacy & Security > Microphone, "
    "then start again"
)
AuthorizationCheck = Callable[[], _macos_permission.MicrophoneAuthorization]

_PULSE_STREAM_FAILED = "stream is in status failed"
_ACCESS_DENIED = "0x80070005"
"""E_ACCESSDENIED：Windows 的麥克風隱私設定關閉時 WASAPI 回報的 HRESULT（soundcard 原樣放進訊息）。"""


def load_soundcard(
    importer: Callable[[str], ModuleType] = importlib.import_module,
) -> ModuleType:
    """匯入 soundcard；缺少系統音訊函式庫（例如 libpulse）時拋 `BackendUnavailableError`。"""
    try:
        return importer("soundcard")
    # soundcard 0.4.6 匯入時就連上 PulseAudio，連不上時以 assert 檢查 context 狀態，
    # 所以「沒有伺服器」是 AssertionError（容器實測）。
    except (
        ImportError,
        OSError,
        NotImplementedError,
        RuntimeError,
        AssertionError,
    ) as exc:
        detail = str(exc) or type(exc).__name__
        raise BackendUnavailableError(
            f"soundcard backend unavailable: {detail}"
        ) from exc


def make_device_id(kind: DeviceKind, native_id: str) -> str:
    """組成對外的不透明裝置 id。"""
    return f"{BACKEND}:{kind}:{native_id}"


def map_error(exc: BaseException) -> CaptureError:
    """把 soundcard／系統回報的例外轉成 capture 的例外類別，保留原因。"""
    if isinstance(exc, CaptureError):
        return exc
    message = f"{type(exc).__name__}: {exc}"
    mapped: CaptureError
    if isinstance(exc, IndexError):
        mapped = DeviceNotFoundError(f"audio device not found: {message}")
    elif isinstance(exc, PermissionError) or _ACCESS_DENIED in str(exc).lower():
        mapped = MicrophonePermissionError(f"microphone access denied: {message}")
    elif _PULSE_STREAM_FAILED in str(exc).lower():
        mapped = DeviceLostError(f"audio device disconnected: {message}")
    else:
        mapped = CaptureError(f"audio capture failed: {message}")
    mapped.__cause__ = exc
    return mapped


def _kind_of(mic: Any) -> DeviceKind:
    return "loopback" if bool(getattr(mic, "isloopback", False)) else "microphone"


def _default_loopback_id(sc: ModuleType, platform: str) -> str | None:
    """預設輸出裝置對應的 monitor source 原生 id；沒有預設輸出裝置時回傳 None。"""
    if platform == "darwin":
        return None  # CoreAudio 沒有 loopback；系統聲音走 ScreenCaptureKit。
    try:
        speaker = sc.default_speaker()
    except (RuntimeError, IndexError) as exc:
        logger.info("no default output device: %s", exc)
        return None
    # PulseAudio 為每個 sink 建立名為 "<sink>.monitor" 的 monitor source。
    return f"{speaker.id}.monitor"


def _default_microphone_id(sc: ModuleType) -> str | None:
    try:
        return str(sc.default_microphone().id)
    except (RuntimeError, IndexError) as exc:
        logger.info("no default input device: %s", exc)
        return None


def _all_microphones(sc: ModuleType, platform: str) -> list[Any]:
    try:
        # macOS 的 soundcard 遇到 include_loopback=True 只會發警告，所以只在其他平台要求。
        return list(sc.all_microphones(include_loopback=platform != "darwin"))
    except (RuntimeError, IndexError, OSError) as exc:
        raise map_error(exc) from exc


def _endpoints(mics: list[Any], platform: str) -> list[Endpoint]:
    # Linux 的原生 id 是 PulseAudio／PipeWire 的名稱，帶藍牙 profile 與位址；macOS 的是
    # CoreAudio 的數字 id，沒有可判斷的資訊，只看名稱。
    return [
        Endpoint(str(m.name), _kind_of(m), str(m.id) if platform == "linux" else "")
        for m in mics
    ]


def list_devices(sc: ModuleType, platform: str) -> list[DeviceInfo]:
    """列出 soundcard 看得到的 loopback（monitor）與麥克風裝置。

    預設 monitor 是藍牙免持 profile 時也不換掉（聲音就播在那個 sink），只以 `hands_free`／
    `stereo_device_id` 讓介面請使用者切回 A2DP。
    """
    mics = _all_microphones(sc, platform)
    endpoints = _endpoints(mics, platform)
    flags = hands_free_flags(endpoints)
    stereo = stereo_alternatives(endpoints, flags)
    defaults: dict[DeviceKind, str | None] = {
        "loopback": _default_loopback_id(sc, platform),
        "microphone": _default_microphone_id(sc),
    }
    ids = [make_device_id(_kind_of(m), str(m.id)) for m in mics]
    devices = []
    for mic, device_id, flag, alt in zip(mics, ids, flags, stereo, strict=True):
        kind = _kind_of(mic)
        devices.append(
            DeviceInfo(
                id=device_id,
                name=str(mic.name),
                kind=kind,
                is_default=str(mic.id) == defaults[kind],
                hands_free=flag,
                stereo_device_id=None if alt is None else ids[alt],
            )
        )
    return devices


def find_microphone(
    sc: ModuleType, platform: str, kind: DeviceKind, native_id: str | None
) -> Any:
    """依原生 id（None 表示預設裝置）找到 soundcard 的 microphone 物件。

    只做完全比對；soundcard 自己的 get_microphone 會做名稱模糊比對，可能開錯裝置。
    """
    if native_id is None:
        native_id = (
            _default_loopback_id(sc, platform)
            if kind == "loopback"
            else _default_microphone_id(sc)
        )
        if native_id is None:
            raise DeviceNotFoundError(f"no default {kind} device")
    for mic in _all_microphones(sc, platform):
        if str(mic.id) == native_id and _kind_of(mic) == kind:
            return mic
    raise DeviceNotFoundError(f"{kind} device not found: {native_id}")


def _device_listed(
    sc: ModuleType, platform: str, kind: DeviceKind, native_id: str
) -> bool:
    return any(
        str(mic.id) == native_id and _kind_of(mic) == kind
        for mic in _all_microphones(sc, platform)
    )


def open_microphone(
    sc: ModuleType,
    platform: str,
    kind: DeviceKind,
    native_id: str | None,
    *,
    presence_interval: float = PRESENCE_INTERVAL,
    authorization: AuthorizationCheck | None = None,
    open_timeout: float = OPEN_TIMEOUT,
    prompt_timeout: float = PERMISSION_PROMPT_TIMEOUT,
) -> "SoundcardSource":
    """找到裝置（同 `find_microphone()`）並建立來源；擷取中裝置從清單消失時拋 `DeviceLostError`。

    macOS 的所有輸入裝置（含 BlackHole）都受「麥克風」權限管制，而 CoreAudio 不回報權限
    錯誤，所以先查權限（`authorization`，預設查 AVFoundation）：

    - 被拒或受限制：直接拋 `MicrophonePermissionError`，不開裝置（否則只會錄到全零）。
    - 尚未詢問：開啟時系統會跳出詢問並卡住，開啟逾時改為 `prompt_timeout`；開啟後再查一次，
      使用者按了「不允許」或一直沒回答都拋 `MicrophonePermissionError`。

    Raises:
        DeviceNotFoundError: 找不到裝置。
        MicrophonePermissionError: macOS 已拒絕麥克風權限。
    """
    status: _macos_permission.MicrophoneAuthorization = "unknown"
    if platform == "darwin":
        check = authorization or _macos_permission.microphone_authorization
        status = check()
        if status in ("denied", "restricted"):
            raise MicrophonePermissionError(
                f"microphone access is {status} for this app; "
                f"{MICROPHONE_SETTINGS_HINT}"
            )
    mic = find_microphone(sc, platform, kind, native_id)
    mic_id = str(mic.id)
    block_seconds = MACOS_BLOCK_SECONDS if platform == "darwin" else BLOCK_SECONDS
    if status != "not_determined":
        return SoundcardSource(
            mic,
            is_present=lambda: _device_listed(sc, platform, kind, mic_id),
            presence_interval=presence_interval,
            block_seconds=block_seconds,
            open_timeout=open_timeout,
        )
    logger.info("macOS has not asked for microphone access yet; waiting for an answer")

    def answered() -> None:
        after = check()
        if after in ("denied", "restricted"):
            raise MicrophonePermissionError(
                f"microphone access was not allowed; {MICROPHONE_SETTINGS_HINT}"
            )

    def unanswered(seconds: float) -> CaptureError:
        return MicrophonePermissionError(
            f"no answer to the macOS microphone permission prompt within "
            f"{seconds:.0f}s; {MICROPHONE_SETTINGS_HINT}"
        )

    return SoundcardSource(
        mic,
        is_present=lambda: _device_listed(sc, platform, kind, mic_id),
        presence_interval=presence_interval,
        block_seconds=block_seconds,
        open_timeout=prompt_timeout,
        after_open=answered,
        open_timeout_error=unanswered,
    )


def _channel_count(mic: Any) -> int:
    channels = mic.channels
    if isinstance(channels, list | tuple):
        channels = len(channels)
    if isinstance(channels, bool) or not isinstance(channels, int):
        raise CaptureError(f"device reported an invalid channel count: {channels!r}")
    if not 1 <= channels <= MAX_CHANNELS:
        raise CaptureError(f"device reported an unsupported channel count: {channels}")
    return channels


class _RecorderReader:
    def __init__(
        self,
        recorder: Any,
        sample_rate: int,
        channels: int,
        *,
        device_id: str,
        is_present: Callable[[], bool] | None,
        presence_interval: float,
    ) -> None:
        self._recorder = recorder
        self.sample_rate = sample_rate
        self.channels = channels
        self._device_id = device_id
        self._is_present = is_present
        self._presence_interval = presence_interval
        self._last_check = time.monotonic()
        self._check_failed = False

    def _check_presence(self, is_present: Callable[[], bool]) -> None:
        try:
            present = is_present()
            if not present:
                time.sleep(PRESENCE_RECHECK)
                present = is_present()
        except CaptureError as exc:
            # 列舉失敗不代表裝置消失（裝置真的壞了時 record() 會自己報錯）；
            # 不然會變成 device_not_found，叫使用者重選還在的裝置。只記第一次。
            if not self._check_failed:
                logger.warning(
                    "cannot check whether %s is still present: %s", self._device_id, exc
                )
            self._check_failed = True
            return
        self._check_failed = False
        if not present:
            raise DeviceLostError(f"audio device disappeared: {self._device_id}")

    def read_block(self) -> npt.NDArray[np.float32]:
        is_present = self._is_present
        if (
            is_present is not None
            and time.monotonic() - self._last_check >= self._presence_interval
        ):
            self._last_check = time.monotonic()
            self._check_presence(is_present)
        # numframes=None：拿系統目前已有的資料，不為湊滿固定長度而多等。
        return self._recorder.record(numframes=None)


class SoundcardSource(ThreadedSource):
    """以 soundcard 擷取單一裝置（`find_microphone()` 的結果）的 `AudioSource`。

    `is_present` 給了的話，擷取中每 `presence_interval` 秒呼叫一次，回傳 False 且
    `PRESENCE_RECHECK` 秒後再查仍是 False 時以 `DeviceLostError` 結束；它拋出 `CaptureError`
    （列舉失敗）時只記錄、不結束（`open_microphone()` 會設定它）。
    `after_open` 在裝置開啟後、開始讀取前於擷取執行緒呼叫，拋出的 `CaptureError` 即開啟失敗
    （macOS 用來確認使用者在權限詢問中的回答）。
    """

    def __init__(
        self,
        microphone: Any,
        *,
        is_present: Callable[[], bool] | None = None,
        presence_interval: float = PRESENCE_INTERVAL,
        capture_rate: int = CAPTURE_RATE,
        block_seconds: float = BLOCK_SECONDS,
        max_buffer_seconds: float = MAX_BUFFER_SECONDS,
        open_timeout: float = OPEN_TIMEOUT,
        join_timeout: float = JOIN_TIMEOUT,
        after_open: Callable[[], None] | None = None,
        open_timeout_error: Callable[[float], CaptureError] | None = None,
    ) -> None:
        if isinstance(capture_rate, bool) or not isinstance(capture_rate, int):
            raise TypeError(f"capture_rate must be an int, got {capture_rate!r}")
        if not 8000 <= capture_rate <= 384000:
            raise ValueError(
                f"capture_rate must be in [8000, 384000], got {capture_rate}"
            )
        self.microphone = microphone
        self.is_present = is_present
        interval = positive_seconds("presence_interval", presence_interval)
        block_frames = max(
            1, round(positive_seconds("block_seconds", block_seconds) * capture_rate)
        )

        @contextmanager
        def opener() -> Iterator[_RecorderReader]:
            channels = _channel_count(microphone)
            recorder = microphone.recorder(
                samplerate=capture_rate, channels=channels, blocksize=block_frames
            )
            with recorder as rec:
                if after_open is not None:
                    after_open()
                yield _RecorderReader(
                    rec,
                    capture_rate,
                    channels,
                    device_id=str(microphone.id),
                    is_present=is_present,
                    presence_interval=interval,
                )

        super().__init__(
            opener,
            map_error=map_error,
            max_buffer_seconds=max_buffer_seconds,
            open_timeout=open_timeout,
            join_timeout=join_timeout,
            open_timeout_error=open_timeout_error,
        )
