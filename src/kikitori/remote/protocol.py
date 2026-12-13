"""遠端運算的訊息格式（A ↔ B）：嚴格驗證的 JSON 控制訊息與二進位音訊訊框。

位於 remote 模組的協定層（docs/specs/remote-compute.md「協定」）。網路另一端送來的一切都是
不可信的輸入：每則訊息先檢查大小、型別與欄位（未知欄位一律拒絕），不合法就丟
`ProtocolViolation`，連線層據此關閉連線。這裡不碰網路，方便逐一測試錯誤路徑。

- 音訊訊框（A → B，二進位）：`>IQ` 標頭（序號 u32、起始樣本 u64）＋ 16 kHz 單聲道 int16 little-endian。
- `session.start` 帶的設定**只接受白名單**：語言、翻譯開關、術語表、原文校正、本場資訊、
  說話者標籤、切句時間。翻譯伺服器網址、模型、金鑰的環境變數、ASR 的模型、裝置與精度、
  遠端設定都不能在這裡由 A 改（否則能讓 B 的引擎連到任意網址），一律用 B 自己的設定。
- `hello` 的 `intent`：`probe` 只查 B 的能力（`welcome.host`，見 `remote.capacity`），B 回完就
  關閉、不佔 GPU；`manage` 之後送一則 `host.set_models`（改 B 設定檔裡的辨識／翻譯模型）、
  `host.download`（請 B 下載 registry 裡的辨識模型）或 `host.pull_translation`（請 B 的 Ollama
  下載內建清單裡的翻譯模型，docs/specs/host-translation-download.md），同樣不佔 GPU
  （docs/specs/compute-capacity.md「七」）；省略＝`session`（舊版 A）。模型是否已下載、
  翻譯模型是否已安裝由 B（`remote.server`）判斷，這裡只擋不像模型名稱的值。翻譯模型名稱
  一律用 `is_portable_model_name`（與 A 的 Rust／TS 同一條規則）。
- `welcome.host`、`host.updated.host`（B 的能力）由 A 逐欄驗證（`parse_host_info`）：辨識的
  欄位不合格整個當 null、翻譯的欄位（含 `translation_catalog`）不合格只丟那一欄，連線照常。
"""

import json
import logging
import math
import re
import struct
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Literal, cast

import numpy as np
import numpy.typing as npt

from kikitori.config import Settings, SettingsError
from kikitori.pipeline.types import MODES, Mode
from kikitori.remote.manage import ERROR_CODES

logger = logging.getLogger(__name__)

PATH = "/kikitori/v1"
"""運算主機的 WebSocket 路徑（其他路徑一律 404）。"""

PROTOCOL_VERSION = 1
"""A 與 B 的協定版本；握手時不同就拒絕（`incompatible`）。"""

MAX_TEXT_BYTES = 512 * 1024
"""單則 JSON 訊息上限：術語表最多 500 筆、原文校正 200 筆，遠小於此。"""

SAMPLE_RATE = 16_000
MAX_AUDIO_FRAME_SAMPLES = SAMPLE_RATE  # 一則最多 1 秒；A 約每 100 ms 送一則
_AUDIO_HEADER = struct.Struct(">IQ")
_U32_MAX = 2**32 - 1
_MAX_NONCE = 2**53
_APP_VERSION = re.compile(r"^[0-9A-Za-z.+-]{1,32}$")

# A 能帶進 session 的設定（其餘一律用 B 的）。值為 None 表示整個欄位，集合表示只接受這些子欄位。
_SESSION_SETTINGS: dict[str, frozenset[str] | None] = {
    "source_language": None,
    "target_language": None,
    "partner_language": None,
    "translation": frozenset({"enabled", "session_info", "glossary"}),
    "speakers": frozenset({"enabled", "count"}),
    "media": frozenset({"pause_secs", "max_secs"}),
    "interpret": frozenset({"pause_secs", "max_secs"}),
}
_MODEL_KEYS = ("fast_model", "final_model")
_MODEL_ID = re.compile(r"^[A-Za-z0-9._-]{1,100}$")
"""ASR 模型 id 的格式（與設定檔 `asr.*_model` 相同）；是否在 registry 裡由 B 判斷。"""
MAX_TRANSLATION_MODEL_CHARS = 200
"""翻譯模型名稱的上限（與 `HostInfo.translation_model` 相同）。"""
_PORTABLE_MODEL_NAME = re.compile(
    rf"[A-Za-z0-9][A-Za-z0-9._:/-]{{0,{MAX_TRANSLATION_MODEL_CHARS - 1}}}"
)

Intent = Literal["session", "probe", "manage"]
INTENTS: tuple[Intent, ...] = ("session", "probe", "manage")

# B 的能力（welcome.host）的上限：A 逐欄驗證，B 壞掉或惡意時不能塞進大量或怪異的資料
MAX_HOST_MODELS = 32
MAX_GPU_NAME_CHARS = 64
MAX_VRAM_MB = 1_048_576
MAX_HOST_TRANSLATION_MODELS = 64
_COMPUTE_TYPE = re.compile(r"^[a-z0-9_]{1,32}$")
_HOST_DEVICES = ("cuda", "cpu")
_FITS = ("ok", "tight", "over")
TRANSLATION_PULL_STATES = ("ok", "unreachable", "auth_failed", "not_ollama")
"""`translation_catalog.pull`（與 `remote.capacity.PULL_STATES` 相同；本模組不匯入 capacity）。"""
MAX_CATALOG_TEXT_CHARS = 64
"""`translation_catalog` 每筆的 `label`、`license` 上限。"""
MAX_CATALOG_GB = 1024.0
MAX_CATALOG_REGIONS = 8
_REGION = re.compile(r"^[A-Za-z0-9-]{1,16}$")
_TRANSLATION_ROLES = ("fast", "final")

_SERVER_EVENTS = frozenset({"subtitle", "metrics", "log"})
_STATES = frozenset({"loading", "running", "idle", "error"})
STATUS_CODES = frozenset(
    {"model_not_downloaded", "unknown_model", "load_error", "pipeline_error"}
)
"""B 的 `status error` 可能帶的 code；A 只轉換這些，其他一律當成不合法的訊息。"""
MAX_DETAIL_CHARS = 500
_MAX_STEP_CHARS = 64
HOST_ERROR_CODES = ERROR_CODES
"""`host.error` 的 code（compute-capacity 七）；A 只接受這些。"""
DOWNLOAD_STATES = ("downloading", "done", "error")
DOWNLOAD_ERROR_CODES = (
    "network",
    "integrity",
    "disk_full",
    "cancelled",
    "tls",
    "other",
)
"""`host.download_progress.code`：與 `engine.download_errors.DOWNLOAD_ERROR_CODES` 相同（本模組不匯入
engine）。A 收到不認得的代碼時當成 `other`（較新的 B 可能多出新的種類）。"""
_DOWNLOAD_CODE = re.compile(r"^[a-z_]{1,32}$")
_DOWNLOAD_CODES_SINCE = (0, 5)
"""從這個 app 版本起 A 認得 `host.download_progress.code`；更舊的 A 拒絕不認得的欄位。"""
_LEADING_VERSION = re.compile(r"^(\d+)\.(\d+)")
_MAX_BYTES = 2**53


class ProtocolViolation(ValueError):
    """對方送來不合法的訊息；連線層應關閉連線（不回傳細節以外的內容）。"""


# --------------------------------------------------------------------------- 音訊


@dataclass(frozen=True)
class AudioFrame:
    """一則音訊訊框。"""

    seq: int
    start_sample: int
    audio: npt.NDArray[np.int16]


def encode_audio(seq: int, start_sample: int, audio: npt.NDArray[np.int16]) -> bytes:
    """A 端：組一則音訊訊框。

    Raises:
        ValueError: 序號或起始樣本超出範圍、音訊不是一維 int16。
    """
    if not 0 <= seq <= _U32_MAX or start_sample < 0:
        raise ValueError(f"seq {seq} or start_sample {start_sample} out of range")
    if audio.ndim != 1 or audio.dtype != np.int16:
        raise ValueError(f"audio must be 1-D int16, got {audio.dtype} {audio.shape}")
    return _AUDIO_HEADER.pack(seq, start_sample) + audio.astype("<i2").tobytes()


def decode_audio(data: bytes) -> AudioFrame:
    """B 端：解一則音訊訊框（不檢查連續性，那是 session 的事）。

    Raises:
        ProtocolViolation: 太短、奇數位元組、沒有音訊或超過 1 秒。
    """
    header = _AUDIO_HEADER.size
    if len(data) <= header or (len(data) - header) % 2:
        raise ProtocolViolation(f"malformed audio frame of {len(data)} bytes")
    samples = (len(data) - header) // 2
    if samples > MAX_AUDIO_FRAME_SAMPLES:
        raise ProtocolViolation(f"audio frame of {samples} samples is too long")
    seq, start = _AUDIO_HEADER.unpack_from(data)
    audio = np.frombuffer(data, dtype="<i2", offset=header).astype(np.int16)
    return AudioFrame(seq, start, audio)


# --------------------------------------------------------------------------- A → B


@dataclass(frozen=True)
class Hello:
    """握手：A 的協定版本與 app 版本；`intent` 是 `probe` 時只查 B 的能力。"""

    protocol_version: int
    app_version: str
    intent: Intent = "session"


@dataclass(frozen=True)
class SessionStart:
    """開始一場：模式與白名單內的設定（`session_settings()` 合併進 B 的設定）。"""

    mode: Mode
    settings: dict[str, Any]


@dataclass(frozen=True)
class SessionStop:
    """結束這一場（A 的使用者按停止）。"""


@dataclass(frozen=True)
class EndAudio:
    """A 的聲音來源讀完了（例如音檔）：B 處理完剩下的音訊後回 `status idle`。"""


@dataclass(frozen=True)
class SetTranslation:
    """執行中開關翻譯（與本機的 `session.set_translation` 相同）。"""

    enabled: bool


@dataclass(frozen=True)
class SessionResume:
    """斷線後重連：接回 `session_id` 這一場，補送 `utterance_id > last_final_id` 的完整字幕。"""

    session_id: int
    last_final_id: int


@dataclass(frozen=True)
class Ping:
    """心跳；`nonce` 原樣在 `pong` 送回（A 用來量來回時間）。"""

    nonce: int


@dataclass(frozen=True)
class HostSetModels:
    """`manage`：改 B 設定檔裡的模型（只帶要改的；空的 dict 表示那一類不改）。"""

    asr: dict[str, str]
    translation: dict[str, str]


@dataclass(frozen=True)
class HostDownload:
    """`manage`：請 B 下載 registry 裡的一個 ASR 模型。"""

    model: str


@dataclass(frozen=True)
class HostPullTranslation:
    """`manage`：請 B 的翻譯伺服器（Ollama）下載內建清單裡的一個翻譯模型。"""

    model: str


ClientMessage = (
    Hello
    | SessionStart
    | SessionStop
    | SessionResume
    | EndAudio
    | SetTranslation
    | Ping
    | HostSetModels
    | HostDownload
    | HostPullTranslation
)


def _load(text: str) -> dict[str, Any]:
    if len(text.encode("utf-8")) > MAX_TEXT_BYTES:
        raise ProtocolViolation("message is too large")
    try:
        data = json.loads(text)
    except (ValueError, RecursionError) as exc:  # 深層巢狀會丟 RecursionError
        raise ProtocolViolation("message is not JSON") from exc
    if not isinstance(data, dict) or not isinstance(data.get("type"), str):
        raise ProtocolViolation("message must be an object with a string type")
    return data


def _is_one_of(value: object, allowed: frozenset[str] | tuple[str, ...]) -> bool:
    """`value in allowed`，但不合法的型別（list／dict 不能雜湊）不會丟 TypeError。"""
    return isinstance(value, str) and value in allowed


def _fields(data: dict[str, Any], allowed: tuple[str, ...]) -> None:
    unknown = set(data) - {"type", *allowed}
    if unknown:
        raise ProtocolViolation(f"{data['type']}: unknown field {min(unknown)!r}")


def _int(value: object, name: str, low: int, high: int) -> int:
    if (
        isinstance(value, bool)
        or not isinstance(value, int)
        or not low <= value <= high
    ):
        raise ProtocolViolation(f"{name} must be an integer in [{low}, {high}]")
    return value


def _session_patch(value: object) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ProtocolViolation("session.start settings must be an object")
    for key, sub in value.items():
        if key not in _SESSION_SETTINGS:
            raise ProtocolViolation(f"session.start may not set {key!r}")
        allowed = _SESSION_SETTINGS[key]
        if allowed is not None:
            if not isinstance(sub, dict):
                raise ProtocolViolation(f"session.start {key} must be an object")
            extra = set(sub) - allowed
            if extra:
                raise ProtocolViolation(f"session.start may not set {key}.{min(extra)}")
    return value


def is_portable_model_name(value: object) -> bool:
    """翻譯模型名稱能不能在 A 與 B 之間傳：英數開頭、其餘只有英數與 `._:/-`、不含 `..`、≤ 200 字。

    與 A 的 Rust `validate_translation_model`、TS `isTranslationModelName` 同一條規則（也與
    `hardware.ollama.validate_pull_model_name` 的字元相同）：B 列給 A 選的、A 要 B 改成的名稱
    都要過這一關，A 才不會選了 B 列出的名稱卻被自己的驗證擋下。Ollama 的名稱（`qwen3.5:9b`、
    `hf.co/org/repo:tag`）都符合；含空白或 `@` 的其他服務名稱只能在 B 本機設定。
    """
    return (
        isinstance(value, str)
        and _PORTABLE_MODEL_NAME.fullmatch(value) is not None
        and ".." not in value
    )


def _is_model_id(value: object) -> bool:
    return isinstance(value, str) and _MODEL_ID.fullmatch(value) is not None


def _model_patch(
    value: object, name: str, valid: Callable[[object], bool]
) -> dict[str, str]:
    """`host.set_models` 的 `asr`／`translation`：只有 `fast_model`／`final_model`，至少一個。"""
    if value is None:
        return {}
    if not isinstance(value, dict) or not value:
        raise ProtocolViolation(f"host.set_models {name} must be a non-empty object")
    extra = set(value) - set(_MODEL_KEYS)
    if extra:
        raise ProtocolViolation(f"host.set_models may not set {name}.{min(extra)}")
    for key, model in value.items():
        if not valid(model):
            raise ProtocolViolation(f"host.set_models {name}.{key} is not a model name")
    return {key: str(value[key]) for key in _MODEL_KEYS if key in value}


def check_set_models(asr: object, translation: object) -> HostSetModels:
    """驗證要改的模型（B 解析 `host.set_models`、A 的引擎檢查 `remote.host_set_models` 共用）。

    Args:
        asr: `{fast_model?, final_model?}`（ASR 模型 id）或 None。
        translation: `{fast_model?, final_model?}`（翻譯模型名稱）或 None。

    Raises:
        ProtocolViolation: 格式不對、有其他欄位，或兩類都沒有要改的。
    """
    request = HostSetModels(
        _model_patch(asr, "asr", _is_model_id),
        _model_patch(translation, "translation", is_portable_model_name),
    )
    if not request.asr and not request.translation:
        raise ProtocolViolation("host.set_models must change at least one model")
    return request


def check_download_model(model: object) -> str:
    """`host.download` 的模型 id 格式（是否在 registry 裡由 B 判斷）。

    Raises:
        ProtocolViolation: 不像模型 id。
    """
    if not _is_model_id(model):
        raise ProtocolViolation("host.download model must be a model id")
    return str(model)


def check_pull_translation_model(model: object) -> str:
    """`host.pull_translation` 的模型名稱格式（是否在內建清單裡由 B 判斷）。

    Raises:
        ProtocolViolation: 不是能在 A 與 B 之間傳的翻譯模型名稱。
    """
    if not is_portable_model_name(model):
        raise ProtocolViolation("host.pull_translation model must be a model name")
    return str(model)


def _check_progress_model(model: object) -> None:
    """`host.download_started`／`progress` 的 model：辨識模型 id 或翻譯模型名稱。"""
    if not _is_model_id(model) and not is_portable_model_name(model):
        raise ProtocolViolation("host.download model must be a model name")


def parse_client(text: str) -> ClientMessage:
    """B 端：解析並驗證 A 送來的一則文字訊息。

    Raises:
        ProtocolViolation: 不合法（太大、不是 JSON、未知型別或欄位、型別錯誤、設定不在白名單）。
    """
    data = _load(text)
    kind = data["type"]
    if kind == "hello":
        _fields(data, ("protocol_version", "app_version", "intent"))
        version = _int(data.get("protocol_version"), "protocol_version", 0, _U32_MAX)
        app = data.get("app_version")
        if not isinstance(app, str) or not _APP_VERSION.fullmatch(app):
            raise ProtocolViolation("app_version must be a short version string")
        intent = data.get("intent", "session")
        if not _is_one_of(intent, INTENTS):
            raise ProtocolViolation(f"intent must be one of {list(INTENTS)}")
        return Hello(version, app, cast(Intent, intent))
    if kind == "session.start":
        _fields(data, ("mode", "settings"))
        mode = data.get("mode")
        if not _is_one_of(mode, MODES):
            raise ProtocolViolation(f"mode must be one of {list(MODES)}")
        return SessionStart(mode, _session_patch(data.get("settings")))
    if kind == "session.stop":
        _fields(data, ())
        return SessionStop()
    if kind == "session.resume":
        _fields(data, ("session_id", "last_final_id"))
        return SessionResume(
            _int(data.get("session_id"), "session_id", 1, _MAX_NONCE),
            _int(data.get("last_final_id"), "last_final_id", 0, _MAX_NONCE),
        )
    if kind == "session.end_audio":
        _fields(data, ())
        return EndAudio()
    if kind == "session.set_translation":
        _fields(data, ("enabled",))
        enabled = data.get("enabled")
        if not isinstance(enabled, bool):
            raise ProtocolViolation("enabled must be true or false")
        return SetTranslation(enabled)
    if kind == "ping":
        _fields(data, ("nonce",))
        return Ping(_int(data.get("nonce"), "nonce", 0, _MAX_NONCE))
    if kind == "host.set_models":
        _fields(data, ("asr", "translation"))
        return check_set_models(data.get("asr"), data.get("translation"))
    if kind == "host.download":
        _fields(data, ("model",))
        return HostDownload(check_download_model(data.get("model")))
    if kind == "host.pull_translation":
        _fields(data, ("model",))
        return HostPullTranslation(check_pull_translation_model(data.get("model")))
    raise ProtocolViolation(f"unknown message type {kind[:40]!r}")


def session_settings(base: Settings, start: SessionStart) -> Settings:
    """B 的設定加上 A 帶來的白名單設定（照本機設定的規則驗證）。

    Raises:
        ProtocolViolation: 合併後不合法（例如未知語言）。
    """
    try:
        return base.merged(start.settings)
    except SettingsError as exc:
        raise ProtocolViolation(f"session.start settings: {exc}") from exc


def client_hello(app_version: str, intent: Intent = "session") -> str:
    """A 端：握手訊息。`session` 不送 `intent`（省略＝session），舊版 B 才不會拒絕。"""
    message: dict[str, Any] = {
        "type": "hello",
        "protocol_version": PROTOCOL_VERSION,
        "app_version": app_version,
    }
    if intent != "session":
        message["intent"] = intent
    return json.dumps(message)


def client_session_start(mode: Mode, settings: Settings) -> str:
    """A 端：開始一場，帶上這台電腦的白名單設定（模型一律用 B 的設定）。"""
    full = settings.to_dict()
    patch: dict[str, Any] = {}
    for key, allowed in _SESSION_SETTINGS.items():
        value = full[key]
        patch[key] = (
            value if allowed is None else {k: value[k] for k in sorted(allowed)}
        )
    return json.dumps(
        {"type": "session.start", "mode": mode, "settings": patch}, ensure_ascii=False
    )


def client_session_stop() -> str:
    """A 端：使用者按停止。"""
    return json.dumps({"type": "session.stop"})


def client_end_audio() -> str:
    """A 端：聲音來源讀完了。"""
    return json.dumps({"type": "session.end_audio"})


def client_set_translation(enabled: bool) -> str:
    """A 端：執行中開關翻譯。"""
    return json.dumps({"type": "session.set_translation", "enabled": enabled})


def client_session_resume(session_id: int, last_final_id: int) -> str:
    """A 端：重連後接回這一場。"""
    return json.dumps(
        {
            "type": "session.resume",
            "session_id": session_id,
            "last_final_id": last_final_id,
        }
    )


def client_ping(nonce: int) -> str:
    """A 端：心跳。"""
    return json.dumps({"type": "ping", "nonce": nonce})


def client_set_models(asr: Mapping[str, str], translation: Mapping[str, str]) -> str:
    """A 端（`manage`）：改 B 的模型；沒有要改的那一類不送。"""
    message: dict[str, Any] = {"type": "host.set_models"}
    if asr:
        message["asr"] = dict(asr)
    if translation:
        message["translation"] = dict(translation)
    return json.dumps(message, ensure_ascii=False)


def client_download(model: str) -> str:
    """A 端（`manage`）：請 B 下載一個 ASR 模型。"""
    return json.dumps({"type": "host.download", "model": model})


def client_pull_translation(model: str) -> str:
    """A 端（`manage`）：請 B 的 Ollama 下載一個內建清單裡的翻譯模型。

    只在 B 的 `HostInfo.translation_catalog` 不是 null 時送：舊版 B 不認得這個訊息類型。
    """
    return json.dumps({"type": "host.pull_translation", "model": model})


# --------------------------------------------------------------------------- B → A


def welcome(
    app_version: str,
    models: dict[str, str],
    host: Mapping[str, Any] | None = None,
    serving: Mapping[str, int] | None = None,
) -> str:
    """握手成功；`models` 是 B 會用的模型（給 A 顯示），`host` 是 B 的能力（`HostInfo`），
    `serving` 是 B 正在服務幾台電腦 `{computers, others, max}`（一對多；v0.5 的 A 會略過）。"""
    return json.dumps(
        {
            "type": "welcome",
            "protocol_version": PROTOCOL_VERSION,
            "app_version": app_version,
            "models": models,
            "host": None if host is None else dict(host),
            "serving": None if serving is None else dict(serving),
        },
        ensure_ascii=False,
    )


def busy(reason: str) -> str:
    """B 正在服務別人或自己在跑字幕。"""
    return json.dumps({"type": "busy", "reason": reason[:200]})


def incompatible(reason: str) -> str:
    """協定版本不同。"""
    return json.dumps(
        {
            "type": "incompatible",
            "protocol_version": PROTOCOL_VERSION,
            "reason": reason[:200],
        }
    )


def status(
    state: str, detail: str | None, code: str | None, data: dict[str, Any] | None = None
) -> str:
    """session 狀態（與本機引擎的 `status` 事件相同欄位）。"""
    return json.dumps(
        {
            "type": "status",
            "state": state,
            # 錯誤說明可能很長（例外訊息）：截斷，A 端才不會因為超過上限而斷線
            "detail": None if detail is None else detail[:MAX_DETAIL_CHARS],
            "code": code,
            "data": data,
        },
        ensure_ascii=False,
    )


def event(name: str, data: dict[str, Any]) -> str:
    """轉送 pipeline 的事件（subtitle／metrics／log），欄位與本機引擎事件相同。"""
    return json.dumps({"type": "event", "name": name, "data": data}, ensure_ascii=False)


def session_started(session_id: int) -> str:
    """B 接受了 `session.start`；`session_id` 是續接時要帶的編號。"""
    return json.dumps({"type": "session.started", "session_id": session_id})


def resumed(session_id: int, sample: int, state: str) -> str:
    """續接成功：B 實際收到 A 時間軸上 `sample` 個樣本，A 從那裡補送。"""
    return json.dumps(
        {"type": "resumed", "session_id": session_id, "sample": sample, "state": state}
    )


def resume_failed(reason: str) -> str:
    """續接失敗（保留時間已過、不是同一台電腦、編號不符）：A 改成連線中斷。"""
    return json.dumps({"type": "resume_failed", "reason": reason[:200]})


def ack(sample: int) -> str:
    """B 已收到 A 時間軸上到 `sample` 為止的音訊（斷線續傳用）。"""
    return json.dumps({"type": "ack", "sample": sample})


def pong(nonce: int) -> str:
    """心跳回應。"""
    return json.dumps({"type": "pong", "nonce": nonce})


def host_updated(host: Mapping[str, Any] | None) -> str:
    """`host.set_models` 已套用：B 套用後的能力（`fit` 依新的組合重算）。"""
    return json.dumps(
        {"type": "host.updated", "host": None if host is None else dict(host)},
        ensure_ascii=False,
    )


def host_error(code: str, detail: str) -> str:
    """`manage` 的請求被拒（`HOST_ERROR_CODES`）。"""
    return json.dumps(
        {"type": "host.error", "code": code, "detail": detail[:MAX_DETAIL_CHARS]},
        ensure_ascii=False,
    )


def host_download_started(model: str) -> str:
    """B 開始下載（之後是 `host.download_progress`）。"""
    return json.dumps({"type": "host.download_started", "model": model})


def understands_download_codes(app_version: str) -> bool:
    """`hello.app_version` 的 A 認不認得 `host.download_progress.code`（0.5 起）。

    版本號看不懂（例如開發版亂填）時當成不認得：少一個代碼只是說明比較籠統，送了不認得的
    欄位卻會讓舊版 A 把整個下載當成失敗。
    """
    match = _LEADING_VERSION.match(app_version)
    if match is None:
        return False
    return (int(match[1]), int(match[2])) >= _DOWNLOAD_CODES_SINCE


def host_download_progress(
    model: str,
    downloaded: int,
    total: int,
    state: str,
    error: str | None,
    code: str | None = None,
) -> str:
    """B 的下載進度（約每秒一則，直到 done／error）。

    `code`（下載錯誤代碼）只在有值時帶上：呼叫端只對認得它的 A（`understands_download_codes`）
    傳入。
    """
    message: dict[str, Any] = {
        "type": "host.download_progress",
        "model": model,
        "downloaded_bytes": downloaded,
        "total_bytes": total,
        "state": state,
        "error": None if error is None else error[:MAX_DETAIL_CHARS],
    }
    if code is not None:
        message["code"] = code
    return json.dumps(message, ensure_ascii=False)


def _check_status(data: dict[str, Any]) -> None:
    _fields(data, ("state", "detail", "code", "data"))
    if not _is_one_of(data.get("state"), _STATES):
        raise ProtocolViolation("status.state is not a known state")
    detail = data.get("detail")
    if detail is not None and (
        not isinstance(detail, str) or len(detail) > MAX_DETAIL_CHARS
    ):
        raise ProtocolViolation("status.detail must be a short string or null")
    code = data.get("code")
    if code is not None and not _is_one_of(code, STATUS_CODES):
        raise ProtocolViolation("status.code is not a known code")
    progress = data.get("data")
    if progress is None:
        return
    if not isinstance(progress, dict) or set(progress) != {"step", "done", "total"}:
        raise ProtocolViolation("status.data must be {step, done, total}")
    step = progress["step"]
    if not isinstance(step, str) or not 0 < len(step) <= _MAX_STEP_CHARS:
        raise ProtocolViolation("status.data.step must be a short string")
    total = _int(progress["total"], "status.data.total", 0, 1000)
    _int(progress["done"], "status.data.done", 0, total)


class _BadHost(ValueError):
    """`welcome.host` 的某個欄位不合格（整個 host 當 null）。"""


def _host_text(value: object, name: str, pattern: re.Pattern[str]) -> str:
    if not isinstance(value, str) or not pattern.fullmatch(value):
        raise _BadHost(f"{name} is not valid")
    return value


def _host_int(value: object, name: str, high: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= high:
        raise _BadHost(f"{name} must be an integer in [0, {high}]")
    return value


def _host_object(value: object, name: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise _BadHost(f"{name} must be an object")
    return value


def _host_pair(value: object, name: str) -> dict[str, str] | None:
    """`current`／`recommended`：`{fast, final}` 兩個模型 id。"""
    if value is None:
        return None
    pair = _host_object(value, name)
    return {
        key: _host_text(pair.get(key), f"{name}.{key}", _MODEL_ID)
        for key in ("fast", "final")
    }


def _drop_translation_field(name: str, reason: str) -> None:
    """翻譯欄位不合格：只丟這一欄（記下原因），辨識的部分照常給使用者看。"""
    logger.warning("ignoring %s of the compute host's capabilities: %s", name, reason)


def _host_translation_pair(value: object) -> dict[str, str] | None:
    """`current.translation`：B 設定的 `{fast, final}` 翻譯模型；舊版 B 沒有或不合格時 None。

    空字串＝B 沒設那一路的翻譯模型。任一個不合格就整組 None（不給半組）。
    """
    if value is None:
        return None
    if not isinstance(value, Mapping):
        _drop_translation_field("current.translation", "not an object")
        return None
    names: dict[str, str] = {}
    for key in ("fast", "final"):
        name = value.get(key)
        if name != "" and not is_portable_model_name(name):
            _drop_translation_field("current.translation", f"{key} is not a model name")
            return None
        names[key] = str(name)
    return names


def _host_translation_models(value: object) -> list[str] | None:
    """`translation_models`：B 的翻譯伺服器已安裝的模型；連不上（或舊版 B）時 None。

    不合格的名稱逐筆略過；不是清單或超過上限時整欄 None（與 A 的 TS 相同）。
    """
    if value is None:
        return None
    if not isinstance(value, list) or len(value) > MAX_HOST_TRANSLATION_MODELS:
        _drop_translation_field(
            "translation_models",
            f"not a list of at most {MAX_HOST_TRANSLATION_MODELS}",
        )
        return None
    names: list[str] = []
    for i, name in enumerate(value):
        if is_portable_model_name(name):
            names.append(str(name))
        else:
            _drop_translation_field(f"translation_models[{i}]", "not a model name")
    return names


def _catalog_text(value: object, name: str) -> str:
    if (
        not isinstance(value, str)
        or not 0 < len(value) <= MAX_CATALOG_TEXT_CHARS
        or not value.isprintable()
    ):
        raise _BadHost(
            f"{name} must be 1-{MAX_CATALOG_TEXT_CHARS} printable characters"
        )
    return value


def _catalog_entry(value: object, name: str) -> dict[str, Any]:
    """`translation_catalog.models[i]`：只留認得的欄位。

    Raises:
        _BadHost: 任一欄不合格。
    """
    entry = _host_object(value, name)
    model = entry.get("name")
    if not is_portable_model_name(model):
        raise _BadHost(f"{name}.name is not a model name")
    approx = entry.get("approx_gb")
    if approx is not None and not _host_number(approx, MAX_CATALOG_GB):
        raise _BadHost(f"{name}.approx_gb is out of range")
    commercial = entry.get("commercial_use")
    if not isinstance(commercial, bool):
        raise _BadHost(f"{name}.commercial_use must be true or false")
    regions = entry.get("excluded_regions")
    if (
        not isinstance(regions, list)
        or len(regions) > MAX_CATALOG_REGIONS
        or not all(isinstance(r, str) and _REGION.fullmatch(r) for r in regions)
    ):
        raise _BadHost(f"{name}.excluded_regions is not a short list of regions")
    roles = entry.get("recommended_for")
    if (
        not isinstance(roles, list)
        or not all(_is_one_of(r, _TRANSLATION_ROLES) for r in roles)
        or len(set(roles)) != len(roles)
    ):
        raise _BadHost(f"{name}.recommended_for must list fast and/or final")
    return {
        "name": str(model),
        "label": _catalog_text(entry.get("label"), f"{name}.label"),
        "approx_gb": approx,
        "license": _catalog_text(entry.get("license"), f"{name}.license"),
        "commercial_use": commercial,
        "excluded_regions": list(regions),
        "recommended_for": list(roles),
        "fit": _host_fit(entry.get("fit"), f"{name}.fit"),
    }


def _host_translation_catalog(value: object) -> dict[str, Any] | None:
    """`translation_catalog`：B 能替 A 下載的內建翻譯模型；舊版 B 或不合格時 None。

    `pull` 或清單本身不合格時整欄 None（A 維持「請到運算主機安裝」的提示）；個別項目不合格
    時只略過那一筆（與 `translation_models` 相同），名稱重複的只留第一筆。
    """
    if value is None:
        return None
    if not isinstance(value, Mapping):
        _drop_translation_field("translation_catalog", "not an object")
        return None
    pull = value.get("pull")
    if not _is_one_of(pull, TRANSLATION_PULL_STATES):
        _drop_translation_field("translation_catalog", "pull is not a known state")
        return None
    raw = value.get("models")
    if not isinstance(raw, list) or len(raw) > MAX_HOST_TRANSLATION_MODELS:
        _drop_translation_field(
            "translation_catalog",
            f"models is not a list of at most {MAX_HOST_TRANSLATION_MODELS}",
        )
        return None
    models: list[dict[str, Any]] = []
    seen: set[str] = set()
    for i, item in enumerate(raw):
        name = f"translation_catalog.models[{i}]"
        try:
            entry = _catalog_entry(item, name)
        except _BadHost as exc:
            _drop_translation_field(name, str(exc))
            continue
        if entry["name"] in seen:
            _drop_translation_field(name, "repeats a model")
            continue
        seen.add(entry["name"])
        models.append(entry)
    return {"pull": pull, "models": models}


def _host_gpu(value: object) -> dict[str, Any] | None:
    if value is None:
        return None
    gpu = _host_object(value, "gpu")
    name = gpu.get("name")
    if (
        not isinstance(name, str)
        or not 0 < len(name) <= MAX_GPU_NAME_CHARS
        or not name.isprintable()
    ):
        raise _BadHost(f"gpu.name must be 1-{MAX_GPU_NAME_CHARS} printable characters")
    return {
        "name": name,
        "vram_total_mb": _host_int(
            gpu.get("vram_total_mb"), "gpu.vram_total_mb", MAX_VRAM_MB
        ),
    }


def _host_models(value: object) -> list[dict[str, Any]]:
    if not isinstance(value, list) or len(value) > MAX_HOST_MODELS:
        raise _BadHost(f"models must be a list of at most {MAX_HOST_MODELS}")
    models: list[dict[str, Any]] = []
    seen: set[str] = set()
    for i, raw in enumerate(value):
        entry = _host_object(raw, f"models[{i}]")
        model_id = _host_text(entry.get("id"), f"models[{i}].id", _MODEL_ID)
        if model_id in seen:
            raise _BadHost(f"models[{i}].id is repeated")
        seen.add(model_id)
        downloaded = entry.get("downloaded")
        if not isinstance(downloaded, bool):
            raise _BadHost(f"models[{i}].downloaded must be true or false")
        models.append(
            {
                "id": model_id,
                "downloaded": downloaded,
                "need_mb": _host_int(
                    entry.get("need_mb"), f"models[{i}].need_mb", MAX_VRAM_MB
                ),
                "fit": _host_fit(entry.get("fit"), f"models[{i}].fit"),
                # 舊版 B 沒有這欄（get 得到 None）：當成「無法判斷」
                "fit_as_fast": _host_fit(
                    entry.get("fit_as_fast"), f"models[{i}].fit_as_fast"
                ),
                "speed": _host_speed(entry.get("speed"), f"models[{i}].speed"),
            }
        )
    return models


_MAX_RTF = 1000.0
_MAX_SESSIONS = 1_000_000
_MAX_LATENCY_MS = 600_000
_MAX_TIMESTAMP_CHARS = 64


def _host_number(value: object, high: float) -> bool:
    return (
        isinstance(value, int | float)
        and not isinstance(value, bool)
        and math.isfinite(value)
        and 0 <= value <= high
    )


def _host_speed(value: object, name: str) -> dict[str, Any] | None:
    """`models[*].speed`：B 的實測速度（hardware.md「效能告知與速度校正」）。

    舊版 B 沒有時 None。不合格時只丟這個模型的 speed（記 warning）：它只是參考，記憶體的
    `fit` 照常顯示。沒有實測（`measured: false`）卻帶了速度判斷或數字時也不採信。
    """
    if value is None:
        return None
    try:
        speed = _host_object(value, name)
        measured = speed.get("measured")
        if not isinstance(measured, bool):
            raise _BadHost(f"{name}.measured must be true or false")
        device = speed.get("device")
        if not _is_one_of(device, _HOST_DEVICES):
            raise _BadHost(f"{name}.device must be one of {list(_HOST_DEVICES)}")
        fit = speed.get("speed_fit")
        rtf, busy = speed.get("rtf"), speed.get("final_busy")
        measured_at = speed.get("measured_at")
        if measured:
            if not _is_one_of(fit, _FITS):
                raise _BadHost(f"{name}.speed_fit must be one of {list(_FITS)}")
            if not _host_number(rtf, _MAX_RTF) or not _host_number(busy, 1.0):
                raise _BadHost(f"{name}.rtf or final_busy is out of range")
            if (
                not isinstance(measured_at, str)
                or not 0 < len(measured_at) <= _MAX_TIMESTAMP_CHARS
                or not measured_at.isprintable()
            ):
                raise _BadHost(f"{name}.measured_at is not valid")
        elif any(v is not None for v in (fit, rtf, busy, measured_at)):
            raise _BadHost(f"{name} has values without a measurement")
        estimate = speed.get("estimated_cpu_latency_ms")
        return {
            "measured": measured,
            "device": device,
            "compute_type": _host_text(
                speed.get("compute_type"), f"{name}.compute_type", _COMPUTE_TYPE
            ),
            "speed_fit": fit,
            "rtf": rtf,
            "final_busy": busy,
            "sessions": _host_int(
                speed.get("sessions"), f"{name}.sessions", _MAX_SESSIONS
            ),
            "measured_at": measured_at,
            "estimated_cpu_latency_ms": None
            if estimate is None
            else _host_int(
                estimate, f"{name}.estimated_cpu_latency_ms", _MAX_LATENCY_MS
            ),
        }
    except _BadHost as exc:
        logger.warning("ignoring %s of the compute host's capabilities: %s", name, exc)
        return None


def _host_fit(value: object, name: str) -> str | None:
    """`fit`／`fit_as_fast`：`ok`／`tight`／`over` 或 null（不知道可用量）。"""
    if value is not None and not _is_one_of(value, _FITS):
        raise _BadHost(f"{name} must be one of {list(_FITS)} or null")
    return None if value is None else str(value)


def _host_translation_model(value: object) -> str | None:
    """`translation_model`：B 的完整路徑翻譯模型；沒有或不合格時 None（只丟這一欄）。"""
    if value is None:
        return None
    if not is_portable_model_name(value):
        _drop_translation_field("translation_model", "not a model name")
        return None
    return str(value)


def parse_host_info(value: object) -> dict[str, Any] | None:
    """A 端：驗證 B 送來的 `HostInfo`，只留認得的欄位；不合格（或沒有）時 None。

    不合格不中斷連線：能力只是給使用者參考的資訊，舊版或壞掉的 B 照樣能跑字幕。辨識的欄位
    （顯示卡、模型、fit）全有或全無：半份會把模型標錯。翻譯的欄位（`current.translation`、
    `translation_model`、`translation_models` 的每一筆、`translation_catalog`）不合格時只丟那一欄：它們不標示任何
    辨識模型，翻譯伺服器上一個怪名稱不該讓辨識模型也看不到（與 A 的 TS `parseHostInfo` 相同）。
    """
    if value is None:
        return None
    try:
        host = _host_object(value, "host")
        device = host.get("device")
        if not _is_one_of(device, _HOST_DEVICES):
            raise _BadHost(f"device must be one of {list(_HOST_DEVICES)}")
        current: dict[str, Any] | None = _host_pair(host.get("current"), "current")
        if current is None:
            raise _BadHost("current is required")
        current["translation"] = _host_translation_pair(
            _host_object(host.get("current"), "current").get("translation")
        )
        return {
            "gpu": _host_gpu(host.get("gpu")),
            "device": device,
            "compute_type": _host_text(
                host.get("compute_type"), "compute_type", _COMPUTE_TYPE
            ),
            "current": current,
            "recommended": _host_pair(host.get("recommended"), "recommended"),
            "models": _host_models(host.get("models")),
            "translation_model": _host_translation_model(host.get("translation_model")),
            "translation_models": _host_translation_models(
                host.get("translation_models")
            ),
            "translation_catalog": _host_translation_catalog(
                host.get("translation_catalog")
            ),
        }
    except _BadHost as exc:
        logger.warning("ignoring the compute host's capabilities: %s", exc)
        return None


MAX_SERVING_COMPUTERS = 8
"""`welcome.serving` 的上限（`compute.max_clients` 的範圍是 1–8）。"""


def parse_serving(value: object) -> dict[str, int] | None:
    """A 端：驗證 `welcome.serving`（`{computers, others, max}`）；不合格或沒有時 None。

    範圍：三個都是整數，`0 ≤ others ≤ computers ≤ 8`、`1 ≤ max ≤ 8`。不要求 `computers ≤ max`：
    B 的使用者把上限調低時不斷開已連上的電腦，那段期間台數本來就會超過上限。不合格不中斷連線
    （只是給使用者看的資訊，與 `host` 相同）。
    """
    if value is None:
        return None
    try:
        if not isinstance(value, dict):
            raise ProtocolViolation("serving must be an object")
        computers = _int(value.get("computers"), "computers", 0, MAX_SERVING_COMPUTERS)
        others = _int(value.get("others"), "others", 0, computers)
        maximum = _int(value.get("max"), "max", 1, MAX_SERVING_COMPUTERS)
    except ProtocolViolation as exc:
        logger.warning("ignoring what the compute host says it is serving: %s", exc)
        return None
    return {"computers": computers, "others": others, "max": maximum}


def _check_host_reply(data: dict[str, Any]) -> None:
    """`manage` 的回覆（compute-capacity 七）；`host.updated.host` 不合格時當 null。"""
    kind = data["type"]
    if kind == "host.updated":
        _fields(data, ("host",))
        if "host" not in data:
            raise ProtocolViolation("host.updated must carry host")
        data["host"] = parse_host_info(data["host"])
    elif kind == "host.error":
        _fields(data, ("code", "detail"))
        if not _is_one_of(data.get("code"), HOST_ERROR_CODES):
            raise ProtocolViolation("host.error.code is not a known code")
        detail = data.get("detail")
        if not isinstance(detail, str) or len(detail) > MAX_DETAIL_CHARS:
            raise ProtocolViolation("host.error.detail must be a short string")
    elif kind == "host.download_started":
        _fields(data, ("model",))
        _check_progress_model(data.get("model"))
    elif kind == "host.download_progress":
        _fields(
            data, ("model", "downloaded_bytes", "total_bytes", "state", "error", "code")
        )
        _check_progress_model(data.get("model"))
        _int(data.get("downloaded_bytes"), "downloaded_bytes", 0, _MAX_BYTES)
        _int(data.get("total_bytes"), "total_bytes", 0, _MAX_BYTES)
        if not _is_one_of(data.get("state"), DOWNLOAD_STATES):
            raise ProtocolViolation("host.download_progress.state is not known")
        error = data.get("error")
        if error is not None and (
            not isinstance(error, str) or len(error) > MAX_DETAIL_CHARS
        ):
            raise ProtocolViolation("host.download_progress.error must be short text")
        code = data.get("code")
        if code is not None and (
            not isinstance(code, str) or not _DOWNLOAD_CODE.fullmatch(code)
        ):
            raise ProtocolViolation("host.download_progress.code must be an identifier")
    else:
        raise ProtocolViolation(f"unknown message type {kind[:40]!r}")


def parse_server(text: str) -> dict[str, Any]:
    """A 端：驗證 B 送來的一則訊息的外形（事件內容再由現有的事件驗證處理）。

    Raises:
        ProtocolViolation: 不合法。
    """
    data = _load(text)
    kind = data["type"]
    if kind == "welcome":
        _int(data.get("protocol_version"), "protocol_version", 0, _U32_MAX)
        if not isinstance(data.get("models"), dict):
            raise ProtocolViolation("welcome.models must be an object")
        data["host"] = parse_host_info(data.get("host"))
        data["serving"] = parse_serving(data.get("serving"))
    elif kind == "session.started":
        _fields(data, ("session_id",))
        _int(data.get("session_id"), "session_id", 1, _MAX_NONCE)
    elif kind == "resumed":
        _fields(data, ("session_id", "sample", "state"))
        _int(data.get("session_id"), "session_id", 1, _MAX_NONCE)
        _int(data.get("sample"), "sample", 0, 2**63 - 1)
        if not _is_one_of(data.get("state"), _STATES):
            raise ProtocolViolation("resumed.state is not a known state")
    elif kind in ("busy", "incompatible", "resume_failed"):
        if not isinstance(data.get("reason"), str):
            raise ProtocolViolation(f"{kind}.reason must be a string")
    elif kind == "status":
        _check_status(data)
    elif kind == "event":
        if not _is_one_of(data.get("name"), _SERVER_EVENTS) or not isinstance(
            data.get("data"), dict
        ):
            raise ProtocolViolation(
                "event must name subtitle, metrics or log and carry an object"
            )
    elif kind == "ack":
        _int(data.get("sample"), "sample", 0, 2**63 - 1)
    elif kind == "pong":
        _int(data.get("nonce"), "nonce", 0, _MAX_NONCE)
    elif kind.startswith("host."):
        _check_host_reply(data)
    else:
        raise ProtocolViolation(f"unknown message type {kind[:40]!r}")
    return data
