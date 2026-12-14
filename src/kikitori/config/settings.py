"""使用者設定：dataclass、預設值、嚴格驗證與 schema 遷移。

位於 config 模組的資料層：引擎以 `Settings` 建立 pipeline，`settings.get`／`set`
直接收送 `to_dict()` 的 JSON。設定檔是使用者可以手改的外部輸入，所以每個欄位都
驗證型別與範圍，錯誤訊息帶欄位路徑（例如 `media.pause_secs`）。不存 API key
本身，只存讀取它的環境變數名稱。結構見 `docs/specs/pipeline-engine.md`。
"""

import copy
import ipaddress
import json
import math
import re
import unicodedata
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from pathlib import PurePath
from types import MappingProxyType
from typing import Any, Literal, cast

from kikitori.languages import UnknownLanguageError, get_language, normalize_language
from kikitori.pipeline.corrections import MAX_CORRECTIONS, Correction
from kikitori.pipeline.types import MODES, Mode
from kikitori.translate import DEFAULT_API_KEY_ENV, DEFAULT_BASE_URL, TranslatorConfig
from kikitori.translate.glossary import MAX_USER_ENTRIES, GlossaryEntry, match_key

SCHEMA_VERSION = 3
"""目前的設定檔版本；改變結構時加一並在 `MIGRATIONS` 補上轉換。"""

Migration = Callable[[dict[str, Any]], dict[str, Any]]


def _migrate_v1_to_v2(data: dict[str, Any]) -> dict[str, Any]:
    """v1 → v2：`asr.compute_type`（兩條路徑共用）拆成 `fast_compute_type`／`final_compute_type`。

    hardware 的推薦對兩條路徑可能給不同精度，所以 v2 分開存；v1 的值原樣複製到兩邊。
    v2 新增的 `*_cpu_threads`、`translation.allow_restricted` 缺少時用預設值，不必遷移。
    `asr` 不是物件時原樣保留，交給驗證報錯（訊息才會帶正確的欄位路徑）。
    """
    result = dict(data)
    asr = result.get("asr")
    if isinstance(asr, Mapping) and "compute_type" in asr:
        section = dict(asr)
        value = section.pop("compute_type")
        section.setdefault("fast_compute_type", value)
        section.setdefault("final_compute_type", value)
        result["asr"] = section
    return result


def _migrate_v2_to_v3(data: dict[str, Any]) -> dict[str, Any]:
    """v2 → v3：多國語言。補上 `source_language: "ja"` 與 `translation.enabled: true`。

    v2 的影片翻譯只聽日／英，v3 起收聽語言由使用者指定（不再預設自動偵測），規格選定
    日語為遷移後的值。其他欄位原樣保留；`target_language`、`partner_language` 的 v2
    值（zh-TW、ja／en）在 v3 仍然合法。`translation` 不是物件時原樣保留，交給驗證報錯。
    """
    result = dict(data)
    result.setdefault("source_language", "ja")
    translation = result.get("translation", {})
    if isinstance(translation, Mapping):
        section = dict(translation)
        section.setdefault("enabled", True)
        result["translation"] = section
    return result


MIGRATIONS: dict[int, Migration] = {1: _migrate_v1_to_v2, 2: _migrate_v2_to_v3}
"""`MIGRATIONS[n]` 把版本 n 的設定 dict 轉成版本 n + 1。"""

AsrDevice = Literal["auto", "cpu", "cuda", "mps"]
ASR_DEVICES: tuple[AsrDevice, ...] = ("auto", "cpu", "cuda", "mps")
"""`mps` 是 Apple Metal（CTranslate2 4.9 起，實驗性）：只在明確選擇時使用，無法使用時 asr 退回 CPU。"""
AUTO_LANGUAGE = "auto"
"""`source_language` 的「自動偵測」（範圍限語言清單內的 Whisper 語言）。"""

PAUSE_RANGE = (0.1, 5.0)
MAX_RANGE = (1.0, 30.0)
PARTIAL_INTERVAL_RANGE = (200, 5000)
CONTEXT_LINES_RANGE = (0, 10)
MAX_DEVICE_ID_CHARS = 512
MAX_ASR_MODEL_CHARS = 100
MAX_TRANSLATION_MODEL_CHARS = 200
MAX_OPAQUE_BYTES = 16 * 1024
MAX_OPAQUE_DEPTH = 5
"""`subtitle` 與 `ui`（UI 原樣保存的物件）序列化後的大小與巢狀層數上限。"""

MAX_CUDA_DIRS = 16
CPU_THREADS_RANGE = (1, 256)
KEEP_WARM_RANGE = (10, 3600)
"""`translation.keep_warm_secs` 的範圍（0 另外允許，表示關閉）。"""
MAX_PATH_CHARS = 1024
COMPUTE_TYPES: tuple[str, ...] = (
    "int8",
    "int8_float32",
    "int8_float16",
    "int8_bfloat16",
    "int16",
    "float16",
    "bfloat16",
    "float32",
)
"""CTranslate2 支援的精度名稱（不含 "auto"／"default"：精度由 asr 模組依裝置決定）。"""

_ASR_MODEL_ID = re.compile(r"^[A-Za-z0-9._-]+$")


class SettingsError(ValueError):
    """設定不合法；訊息以欄位路徑開頭，例如 `media.pause_secs: ...`。"""


@dataclass(frozen=True)
class ModeSettings:
    """單一模式的句尾判斷與擷取裝置。

    Attributes:
        pause_secs: 靜音多久算一句結束。
        max_secs: 句長上限。
        device_id: `list_devices()` 給的裝置 id；None 表示該類型的預設裝置。
    """

    pause_secs: float
    max_secs: float
    device_id: str | None = None


@dataclass(frozen=True)
class AsrSettings:
    """即時與完整路徑的 ASR 模型（asr registry 的 id）與運算設定。

    預設值以「沒有 GPU 的一般電腦」為準（docs/specs/asr.md 的 CPU ≥ 16 GB 等級：
    即時 base、完整 small），hardware 偵測後可用 `settings.apply_recommendation` 覆寫。
    `device` 兩條路徑共用：asr 模組在同一行程內 CUDA 失敗一次就不再嘗試，分開設定
    也無法讓兩條路徑各自成功，而 hardware 的推薦也一律讓兩條路徑用同一個裝置。

    Attributes:
        fast_model: 即時路徑的模型。
        final_model: 完整路徑的模型。
        device: "auto" 有可用的 CUDA 就用，否則 CPU。"mps"（Apple Silicon，實驗性）用 Apple
            Metal，失敗時退回 CPU；"auto" 不會選 mps，Apple Silicon 的推薦仍是 CPU。
        fast_compute_type: 即時路徑的 CTranslate2 精度；None 依實際裝置用 asr 的預設值。
        final_compute_type: 完整路徑的精度；同上。
        fast_cpu_threads: 即時路徑在 CPU 上的執行緒數；None 為自動
            （`hardware.auto_cpu_threads()`：兩條路徑合計不超過實體核心數）。
        final_cpu_threads: 完整路徑的執行緒數；同上。
        cuda_library_dirs: 使用者指定的 cuBLAS 12 目錄（絕對路徑）；kikitori 下載的
            GPU 執行環境不必列在這裡，factory 會自動加上。
    """

    fast_model: str = "base"
    final_model: str = "small"
    device: AsrDevice = "auto"
    fast_compute_type: str | None = None
    final_compute_type: str | None = None
    fast_cpu_threads: int | None = None
    final_cpu_threads: int | None = None
    cuda_library_dirs: tuple[str, ...] = ()


@dataclass(frozen=True)
class GlossarySettings:
    """翻譯術語表（`translate.glossary`）。

    Attributes:
        builtin: 是否使用內建的日語直播用語（原文是日語、譯文是 zh-TW／zh-CN／en／ko 時）。
        entries: 使用者詞條（最多 `MAX_USER_ENTRIES` 筆）；同一個原文寫法優先於內建表。
        corrections: 原文校正（v0.3 G4，最多 `MAX_CORRECTIONS` 筆）：辨識結果裡錯的寫法 →
            正確寫法；錯的寫法在比對規則下不重複。
    """

    builtin: bool = True
    entries: tuple[GlossaryEntry, ...] = ()
    corrections: tuple[Correction, ...] = ()


@dataclass(frozen=True)
class TranslationSettings:
    """OpenAI 相容翻譯 API 的位置與模型；`api_key_env` 是環境變數名稱，不是金鑰。

    Attributes:
        allow_restricted: 使用者是否確認自己不在翻譯模型授權排除的地區（例如 HY-MT 的授權
            不適用於歐盟、英國、南韓）。預設 False：引擎不知道使用者身在何處，用語系猜地區
            並不可靠。推薦組合目前只用沒有地區限制的模型（Qwen3.5；`RECOMMENDATION_TIERS`），
            所以實際只影響手動選用這些模型時的驗證警告，不阻止使用者手動選用。
        keep_warm_secs: session 執行中翻譯請求停了這麼多秒，就對本機翻譯伺服器送一次
            預熱請求，讓模型不被卸載（Ollama 預設閒置 5 分鐘就卸載；新版 Ollama 已由請求帶的
            keep_alive 保留，這是給舊版的後備）。0 關閉；遠端服務一律不送。
        enabled: False 時只顯示原文：pipeline 不呼叫翻譯伺服器，也不預熱、不保溫。
        glossary: 術語表設定；每句只把原文出現的詞放進提示詞。
        multi_turn: 完整路徑改用多輪對話式翻譯（T3）：前幾句的原文與譯文當對話歷史。
        partial_prefill: 即時翻譯以這句已穩定的譯文前綴當 assistant prefill（T4）；只對
            本機服務生效（靠 Ollama renderer 的行為）。
        session_info: 本場資訊（v0.3 G5）：主播名、遊戲名、直播說明…，翻譯時只供參考；
            去頭尾空白、只留換行以外不含控制字元、最多 `MAX_SESSION_INFO_CHARS` 字。
    """

    enabled: bool = True
    base_url: str = DEFAULT_BASE_URL
    fast_model: str = "qwen3.5:4b"
    final_model: str = "qwen3.5:4b"
    api_key_env: str = DEFAULT_API_KEY_ENV
    allow_restricted: bool = False
    keep_warm_secs: int = 240
    multi_turn: bool = False
    partial_prefill: bool = False
    glossary: GlossarySettings = field(default_factory=GlossarySettings)
    session_info: str = ""


@dataclass(frozen=True)
class PipelineSettings:
    """雙路徑協調器的參數。

    Attributes:
        partial_interval_ms: 句子進行中每隔多少毫秒的新音訊做一次即時辨識。
        no_speech_threshold: `no_speech_probability` 高於此值視為非語音。
        context_lines: 完整路徑帶幾句前文（翻譯 context 與 ASR prompt）。
        asr_prompt_context: 完整路徑是否以前文原文當 ASR prompt。
    """

    partial_interval_ms: int = 700
    no_speech_threshold: float = 0.6
    context_lines: int = 3
    asr_prompt_context: bool = True


@dataclass(frozen=True)
class FuriganaSettings:
    """日文原文字幕的振假名（`docs/specs/furigana.md`）。

    Attributes:
        enabled: 是否在原文是日文的字幕上標振假名。需要先下載辭典（`models.download
            {"model": "furigana-dictionary"}`）；執行中以 `session.set_furigana` 切換。
    """

    enabled: bool = False


SPEAKER_COUNT_RANGE = (2, 6)


@dataclass(frozen=True)
class SpeakerSettings:
    """影片翻譯模式的說話者標籤（`docs/specs/speaker-labels.md`）。

    Attributes:
        enabled: 是否替每句完整字幕標出「說話者 N」。需要先下載模型（`models.download
            {"model": "speaker-embedding"}`）；在 session 開始時讀取。
        count: 指定人數（2–6）；None 為自動判斷人數。關閉時也保留，下次打開沿用。
    """

    enabled: bool = False
    count: int | None = None


@dataclass(frozen=True)
class ShortcutSettings:
    """全域快速鍵（`docs/specs/ui.md`「全域快速鍵」）。

    Attributes:
        enabled: False 時 app 不註冊任何全域快速鍵（讓給別的程式，或 macOS 的 ⌃⌥ 與
            VoiceOver 衝突時）。引擎只保存；套用由主視窗呼叫 Tauri 的
            `shortcuts_set_enabled`。
    """

    enabled: bool = True


COMPUTE_MODES: tuple[str, ...] = ("local", "remote")
# 監聽埠＋1 是配對埠，所以監聽埠最大 65534；要連的埠就是對方的監聽埠，範圍相同
# （介面兩個欄位也是 1024–65534）
COMPUTE_LISTEN_PORT_RANGE = (1024, 65534)
COMPUTE_PORT_RANGE = COMPUTE_LISTEN_PORT_RANGE
DEFAULT_COMPUTE_PORT = 47100
COMPUTE_MAX_CLIENTS_RANGE = (1, 8)
"""運算主機同時服務幾台電腦（ADR 0008）：共用一組辨識模型，台數多了每台都變慢。"""
DEFAULT_MAX_CLIENTS = 4
MAX_COMPUTE_HOST_CHARS = 253
MAX_COMPUTE_HOST_LABEL_CHARS = 40
"""使用者替運算主機取的名稱最多幾個字：只顯示在位址旁與窄的左欄、橫幅裡，不必長。"""
# 主機名稱或 IP（IPv4、IPv6、Tailscale 的 MagicDNS 名稱）：只有英數字、點、連字號、冒號；
# 不接受協定、路徑、空白或帳密——只用來連線，不能變成 URL 注入或讀到別的東西。
_COMPUTE_HOST = re.compile(r"^[A-Za-z0-9.:-]+$")


@dataclass(frozen=True)
class ComputeSettings:
    """遠端運算（`docs/specs/remote-compute.md`）：辨識與翻譯在哪台電腦跑。

    Attributes:
        mode: "local" 在這台電腦；"remote" 送到 `host:port` 的運算主機（要先配對）。
        host: 運算主機的 IP 或主機名稱（例如 Tailscale 的 `gpu-box.tail1234.ts.net`）；
            空字串表示還沒設定。
        host_label: 使用者替 `host` 取的名稱（例如「實驗室 GX10」），只顯示在位址旁讓人認得
            是哪台；不用來連線。空字串表示沒取名。換位址時不會自動清掉，和位址一起在表單上改。
        port: 要連的運算主機的埠（這台當 A 時用）。
        server_enabled: 這台電腦是否接受其他電腦連線、替它們運算（預設關閉）。
        listen_host: 當運算主機時監聽的位址（IP）；空字串表示還沒選。刻意不預設
            `0.0.0.0`（威脅模型筆記：預設不綁所有介面），由使用者從這台電腦的私有網段或
            Tailscale 位址選一個。
        listen_port: 當運算主機時監聽的埠（配對用它＋1）。與 `port` 分開：這台既連別台、
            也被別台連時兩者可以不同。
        max_clients: 當運算主機時最多同時服務幾台電腦（含斷線後保留、等待續接的），
            1–8（docs/specs/remote-compute.md「一對多」）。降低時不斷開已連上的電腦，只擋新的。

    遠端運算用的模型一律是運算主機自己設定裡的；要換就從這台改運算主機的設定
    （`remote.host_set_models`，docs/specs/compute-capacity.md「七」）。
    """

    mode: Literal["local", "remote"] = "local"
    host: str = ""
    host_label: str = ""
    port: int = DEFAULT_COMPUTE_PORT
    server_enabled: bool = False
    listen_host: str = ""
    listen_port: int = DEFAULT_COMPUTE_PORT
    max_clients: int = DEFAULT_MAX_CLIENTS


@dataclass(frozen=True)
class StorageSettings:
    """kikitori 下載的東西放在哪裡（docs/specs/model-storage-location.md）。

    Attributes:
        data_dir: 使用者選的資料夾（絕對路徑）；根目錄是它底下的 `kikitori`
            （`kikitori.storage.root_for`）。空字串＝各平台的預設位置。由搬移流程寫入，
            不要直接改：直接改只會換位置，已下載的檔案不會跟著過去。
    """

    data_dir: str = ""


def _default_media() -> ModeSettings:
    return ModeSettings(pause_secs=0.6, max_secs=10.0)


def _default_interpret() -> ModeSettings:
    return ModeSettings(pause_secs=0.5, max_secs=8.0)


@dataclass(frozen=True)
class Settings:
    """全部使用者設定。用 `from_dict()` 從外部資料建立（會驗證），`to_dict()` 輸出 JSON。

    `subtitle` 是 UI 的字幕顯示偏好（字型、位置…），`ui` 是 UI 自己的狀態（例如
    「不要再提醒」過的推薦組合）；兩者引擎都不解讀、原樣保存。請把它們當唯讀資料，
    修改請用 `merged()`。
    """

    schema_version: int = SCHEMA_VERSION
    mode: Mode = "media"
    source_language: str = "ja"
    """影片翻譯的收聽語言（語言清單的語言碼）或 "auto"。"""
    target_language: str = "zh-TW"
    """影片翻譯的字幕語言；即時口譯時是「我的語言」。"""
    partner_language: str = "ja"
    """即時口譯的對方語言；Whisper 語言必須和 `target_language` 不同。"""
    media: ModeSettings = field(default_factory=_default_media)
    interpret: ModeSettings = field(default_factory=_default_interpret)
    asr: AsrSettings = field(default_factory=AsrSettings)
    translation: TranslationSettings = field(default_factory=TranslationSettings)
    pipeline: PipelineSettings = field(default_factory=PipelineSettings)
    furigana: FuriganaSettings = field(default_factory=FuriganaSettings)
    speakers: SpeakerSettings = field(default_factory=SpeakerSettings)
    compute: ComputeSettings = field(default_factory=ComputeSettings)
    shortcuts: ShortcutSettings = field(default_factory=ShortcutSettings)
    storage: StorageSettings = field(default_factory=StorageSettings)
    subtitle: dict[str, Any] = field(default_factory=dict)
    ui: dict[str, Any] = field(default_factory=dict)

    def mode_settings(self, mode: Mode) -> ModeSettings:
        """回傳指定模式的設定。"""
        if mode == "media":
            return self.media
        if mode == "interpret":
            return self.interpret
        raise ValueError(f"unknown mode {mode!r}")

    def to_dict(self) -> dict[str, Any]:
        """轉成可直接 `json.dumps` 的 dict（深複製，呼叫端可以修改）。"""
        return {
            "schema_version": self.schema_version,
            "mode": self.mode,
            "source_language": self.source_language,
            "target_language": self.target_language,
            "partner_language": self.partner_language,
            "media": _mode_to_dict(self.media),
            "interpret": _mode_to_dict(self.interpret),
            "asr": {
                "fast_model": self.asr.fast_model,
                "final_model": self.asr.final_model,
                "device": self.asr.device,
                "fast_compute_type": self.asr.fast_compute_type,
                "final_compute_type": self.asr.final_compute_type,
                "fast_cpu_threads": self.asr.fast_cpu_threads,
                "final_cpu_threads": self.asr.final_cpu_threads,
                "cuda_library_dirs": list(self.asr.cuda_library_dirs),
            },
            "translation": {
                "enabled": self.translation.enabled,
                "base_url": self.translation.base_url,
                "fast_model": self.translation.fast_model,
                "final_model": self.translation.final_model,
                "api_key_env": self.translation.api_key_env,
                "allow_restricted": self.translation.allow_restricted,
                "keep_warm_secs": self.translation.keep_warm_secs,
                "multi_turn": self.translation.multi_turn,
                "partial_prefill": self.translation.partial_prefill,
                "session_info": self.translation.session_info,
                "glossary": {
                    "builtin": self.translation.glossary.builtin,
                    "entries": [
                        {
                            "source": e.source,
                            "target": e.target,
                            "target_language": e.target_language,
                        }
                        for e in self.translation.glossary.entries
                    ],
                    "corrections": [
                        {"wrong": c.wrong, "right": c.right}
                        for c in self.translation.glossary.corrections
                    ],
                },
            },
            "pipeline": {
                "partial_interval_ms": self.pipeline.partial_interval_ms,
                "no_speech_threshold": self.pipeline.no_speech_threshold,
                "context_lines": self.pipeline.context_lines,
                "asr_prompt_context": self.pipeline.asr_prompt_context,
            },
            "furigana": {"enabled": self.furigana.enabled},
            "speakers": {
                "enabled": self.speakers.enabled,
                "count": self.speakers.count,
            },
            "compute": {
                "mode": self.compute.mode,
                "host": self.compute.host,
                "host_label": self.compute.host_label,
                "port": self.compute.port,
                "server_enabled": self.compute.server_enabled,
                "listen_host": self.compute.listen_host,
                "listen_port": self.compute.listen_port,
                "max_clients": self.compute.max_clients,
            },
            "shortcuts": {"enabled": self.shortcuts.enabled},
            "storage": {"data_dir": self.storage.data_dir},
            "subtitle": copy.deepcopy(self.subtitle),
            "ui": copy.deepcopy(self.ui),
        }

    @classmethod
    def from_dict(cls, data: object) -> "Settings":
        """驗證並建立設定；必要時先遷移舊版 schema。

        缺少的欄位用預設值；未知欄位、型別或範圍錯誤一律丟 `SettingsError`。

        Raises:
            SettingsError: 不合法；訊息帶欄位路徑。
        """
        return _parse(migrate(data))

    def merged(self, patch: object) -> "Settings":
        """把部分設定深度合併進目前設定並驗證，回傳新物件（本身不變）。

        物件遞迴合併，其他值整個取代。`patch` 帶 `schema_version` 時必須等於
        目前版本。

        Raises:
            SettingsError: `patch` 不是物件或合併結果不合法。
        """
        if not isinstance(patch, Mapping):
            raise SettingsError(
                f"settings: expected an object, got {type(patch).__name__}"
            )
        if "schema_version" in patch and patch["schema_version"] != SCHEMA_VERSION:
            raise SettingsError(
                f"schema_version: must be {SCHEMA_VERSION}, "
                f"got {patch['schema_version']!r}"
            )
        return Settings.from_dict(_deep_merge(self.to_dict(), patch))


NEW_INSTALL_SUBTITLE: Mapping[str, Any] = MappingProxyType(
    {"original_scale_percent": 72}
)
"""新安裝（還沒有設定檔）時 `subtitle` 的初值。

`subtitle` 是介面原樣保存的物件，引擎不解讀；這裡只放「新安裝和舊設定檔沒有這個欄位時
不一樣」的值。字幕視窗的原文大小（譯文的百分比）舊預設 62%，有注音的日文偏小（v0.5
X-18），新安裝改成 72%；舊設定檔沒有這個欄位時介面仍用 62%，已在用的人畫面不變。
"""


def new_install_settings() -> Settings:
    """還沒有設定檔時使用的設定：預設值加上新安裝才有的初值（`NEW_INSTALL_SUBTITLE`）。

    設定檔存在但無效時不用它（那是使用者存過的設定，用 `Settings()`）。
    """
    return Settings(subtitle=dict(NEW_INSTALL_SUBTITLE))


def migrate(
    data: object,
    migrations: Mapping[int, Migration] = MIGRATIONS,
    current: int = SCHEMA_VERSION,
) -> dict[str, Any]:
    """把任一舊版設定 dict 依序轉成 `current` 版本。

    Raises:
        SettingsError: 不是物件、`schema_version` 缺少或不是正整數、版本比程式新
            （不能降版，以免覆寫新版程式的設定），或缺少某一步的遷移。
    """
    if not isinstance(data, Mapping):
        raise SettingsError(f"settings: expected an object, got {type(data).__name__}")
    if "schema_version" not in data:
        raise SettingsError("schema_version: missing")
    version = data["schema_version"]
    if isinstance(version, bool) or not isinstance(version, int) or version < 1:
        raise SettingsError(
            f"schema_version: expected a positive integer, got {version!r}"
        )
    if version > current:
        raise SettingsError(
            f"schema_version: {version} is newer than this program supports "
            f"({current}); update kikitori"
        )
    result = dict(data)
    for step in range(version, current):
        if step not in migrations:
            raise SettingsError(
                f"schema_version: no migration from {step} to {step + 1}"
            )
        result = migrations[step](result)
        result["schema_version"] = step + 1
    return result


def _mode_to_dict(mode: ModeSettings) -> dict[str, Any]:
    return {
        "pause_secs": mode.pause_secs,
        "max_secs": mode.max_secs,
        "device_id": mode.device_id,
    }


def _deep_merge(base: dict[str, Any], patch: Mapping[str, Any]) -> dict[str, Any]:
    result = dict(base)
    for key, value in patch.items():
        if isinstance(value, Mapping) and isinstance(result.get(key), dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = copy.deepcopy(value)
    return result


# --- 驗證 -------------------------------------------------------------------


def _section(
    data: Mapping[str, Any],
    key: str,
    allowed: tuple[str, ...],
    path: str | None = None,
) -> dict[str, Any]:
    """取出子物件並擋掉未知欄位；缺少時回傳空 dict（全部用預設值）。

    `path` 是錯誤訊息用的完整路徑（巢狀物件用，例如 `translation.glossary`），預設為 `key`。
    """
    if key not in data:
        return {}
    path = key if path is None else path
    value = data[key]
    if not isinstance(value, Mapping):
        raise SettingsError(f"{path}: expected an object, got {type(value).__name__}")
    _reject_unknown(value, allowed, prefix=f"{path}.")
    return dict(value)


def _reject_unknown(
    data: Mapping[str, Any], allowed: tuple[str, ...], prefix: str = ""
) -> None:
    for key in data:
        if key not in allowed:
            raise SettingsError(f"{prefix}{key}: unknown setting")


def _number(value: object, path: str, low: float, high: float) -> float:
    if (
        isinstance(value, bool)
        or not isinstance(value, int | float)
        or not math.isfinite(value)
        or not low <= value <= high
    ):
        raise SettingsError(
            f"{path}: expected a number in [{low}, {high}], got {value!r}"
        )
    return float(value)


def _integer(value: object, path: str, low: int, high: int) -> int:
    if (
        isinstance(value, bool)
        or not isinstance(value, int)
        or not low <= value <= high
    ):
        raise SettingsError(
            f"{path}: expected an integer in [{low}, {high}], got {value!r}"
        )
    return value


def _choice(value: object, path: str, choices: tuple[str, ...]) -> str:
    if not isinstance(value, str) or value not in choices:
        raise SettingsError(f"{path}: expected one of {list(choices)}, got {value!r}")
    return value


def _boolean(value: object, path: str) -> bool:
    if not isinstance(value, bool):
        raise SettingsError(f"{path}: expected true or false, got {value!r}")
    return value


def _parse_mode(
    data: Mapping[str, Any], key: str, default: ModeSettings
) -> ModeSettings:
    section = _section(data, key, ("pause_secs", "max_secs", "device_id"))
    pause = _number(
        section.get("pause_secs", default.pause_secs), f"{key}.pause_secs", *PAUSE_RANGE
    )
    max_secs = _number(
        section.get("max_secs", default.max_secs), f"{key}.max_secs", *MAX_RANGE
    )
    if max_secs <= pause:
        raise SettingsError(
            f"{key}.max_secs: must be greater than pause_secs ({pause}), got {max_secs}"
        )
    device_id = section.get("device_id", default.device_id)
    if device_id is not None and (
        not isinstance(device_id, str)
        or not device_id.strip()
        or len(device_id) > MAX_DEVICE_ID_CHARS
    ):
        raise SettingsError(
            f"{key}.device_id: expected null or a non-empty string of at most "
            f"{MAX_DEVICE_ID_CHARS} characters, got {device_id!r}"
        )
    return ModeSettings(pause_secs=pause, max_secs=max_secs, device_id=device_id)


def _parse_asr(data: Mapping[str, Any]) -> AsrSettings:
    default = AsrSettings()
    section = _section(
        data,
        "asr",
        (
            "fast_model",
            "final_model",
            "device",
            "fast_compute_type",
            "final_compute_type",
            "fast_cpu_threads",
            "final_cpu_threads",
            "cuda_library_dirs",
        ),
    )
    models: dict[str, str] = {}
    for name in ("fast_model", "final_model"):
        value = section.get(name, getattr(default, name))
        if (
            not isinstance(value, str)
            or not 0 < len(value) <= MAX_ASR_MODEL_CHARS
            or not _ASR_MODEL_ID.fullmatch(value)
        ):
            raise SettingsError(
                f"asr.{name}: expected a model id (letters, digits, '.', '_', '-'; "
                f"at most {MAX_ASR_MODEL_CHARS} characters), got {value!r}"
            )
        models[name] = value
    device = _choice(section.get("device", default.device), "asr.device", ASR_DEVICES)
    compute_types: dict[str, str | None] = {}
    threads: dict[str, int | None] = {}
    for role in ("fast", "final"):
        name = f"{role}_compute_type"
        value = section.get(name, getattr(default, name))
        compute_types[name] = (
            None if value is None else _choice(value, f"asr.{name}", COMPUTE_TYPES)
        )
        name = f"{role}_cpu_threads"
        value = section.get(name, getattr(default, name))
        threads[name] = (
            None
            if value is None
            else _integer(value, f"asr.{name}", *CPU_THREADS_RANGE)
        )
    dirs = section.get("cuda_library_dirs", list(default.cuda_library_dirs))
    if not isinstance(dirs, list) or len(dirs) > MAX_CUDA_DIRS:
        raise SettingsError(
            f"asr.cuda_library_dirs: expected a list of at most {MAX_CUDA_DIRS} "
            f"paths, got {dirs!r}"
        )
    for i, entry in enumerate(dirs):
        if (
            not isinstance(entry, str)
            or not 0 < len(entry) <= MAX_PATH_CHARS
            or not PurePath(entry).is_absolute()
        ):
            raise SettingsError(
                f"asr.cuda_library_dirs[{i}]: expected an absolute path, got {entry!r}"
            )
    return AsrSettings(
        fast_model=models["fast_model"],
        final_model=models["final_model"],
        device=cast(AsrDevice, device),
        fast_compute_type=compute_types["fast_compute_type"],
        final_compute_type=compute_types["final_compute_type"],
        fast_cpu_threads=threads["fast_cpu_threads"],
        final_cpu_threads=threads["final_cpu_threads"],
        cuda_library_dirs=tuple(dirs),
    )


def _translator_check(path: str, **kwargs: object) -> None:
    # 沿用 translate 模組的驗證，確保設定能直接建立翻譯器。
    try:
        TranslatorConfig(**kwargs)  # type: ignore[arg-type]
    except (TypeError, ValueError) as exc:
        raise SettingsError(f"{path}: {exc}") from exc


def _parse_translation(data: Mapping[str, Any]) -> TranslationSettings:
    default = TranslationSettings()
    section = _section(
        data,
        "translation",
        (
            "enabled",
            "base_url",
            "fast_model",
            "final_model",
            "api_key_env",
            "allow_restricted",
            "keep_warm_secs",
            "multi_turn",
            "partial_prefill",
            "glossary",
            "session_info",
        ),
    )
    values: dict[str, str] = {}
    for name in ("base_url", "fast_model", "final_model", "api_key_env"):
        value = section.get(name, getattr(default, name))
        if not isinstance(value, str):
            raise SettingsError(
                f"translation.{name}: expected a string, got {type(value).__name__}"
            )
        values[name] = value
    for name in ("fast_model", "final_model"):
        if len(values[name]) > MAX_TRANSLATION_MODEL_CHARS:
            raise SettingsError(
                f"translation.{name}: at most {MAX_TRANSLATION_MODEL_CHARS} characters"
            )
        _translator_check(f"translation.{name}", model=values[name])
    _translator_check("translation.base_url", model="x", base_url=values["base_url"])
    _translator_check(
        "translation.api_key_env", model="x", api_key_env=values["api_key_env"]
    )
    allow_restricted = _boolean(
        section.get("allow_restricted", default.allow_restricted),
        "translation.allow_restricted",
    )
    keep_warm_secs = _integer(
        section.get("keep_warm_secs", default.keep_warm_secs),
        "translation.keep_warm_secs",
        0,
        KEEP_WARM_RANGE[1],
    )
    if 0 < keep_warm_secs < KEEP_WARM_RANGE[0]:
        raise SettingsError(
            f"translation.keep_warm_secs: must be 0 (off) or "
            f"{KEEP_WARM_RANGE[0]}–{KEEP_WARM_RANGE[1]}, got {keep_warm_secs}"
        )
    enabled = _boolean(section.get("enabled", default.enabled), "translation.enabled")
    switches = {
        name: _boolean(section.get(name, getattr(default, name)), f"translation.{name}")
        for name in ("multi_turn", "partial_prefill")
    }
    return TranslationSettings(
        **values,
        **switches,
        enabled=enabled,
        allow_restricted=allow_restricted,
        keep_warm_secs=keep_warm_secs,
        glossary=_parse_glossary(section),
        session_info=_session_info(section.get("session_info", "")),
    )


MAX_SESSION_INFO_CHARS = 500
"""本場資訊最多幾個字（v0.3 G5；太長會稀釋提示詞、增加每句的延遲）。"""


def _session_info(value: object) -> str:
    """`translation.session_info`：使用者隨手貼上的說明欄，整理成可以放進提示詞的樣子。

    不拒絕內容（貼上的文字常有 tab 等控制字元），只清掉換行以外的控制字元、去頭尾空白、
    截到上限；型別不對才是錯誤。
    """
    if not isinstance(value, str):
        raise SettingsError(
            f"translation.session_info: expected a string, got {type(value).__name__}"
        )
    # 只清掉控制字元（Cc）：全形空白、NBSP、表情符號的 ZWJ 都是使用者要的字
    lines = (
        "".join(
            " " if ch == "\t" else ch
            for ch in line
            if ch == "\t" or unicodedata.category(ch) != "Cc"
        )
        for line in value.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    )
    text = "\n".join(line.rstrip() for line in lines).strip()
    return text[:MAX_SESSION_INFO_CHARS].rstrip()


_GLOSSARY_ENTRY_KEYS = ("source", "target", "target_language")


def _parse_glossary(section: Mapping[str, Any]) -> GlossarySettings:
    """`translation.glossary`：內建表開關與使用者詞條（UI 的術語表編輯器直接寫入）。"""
    default = GlossarySettings()
    path = "translation.glossary"
    data = _section(section, "glossary", ("builtin", "entries", "corrections"), path)
    builtin = _boolean(data.get("builtin", default.builtin), f"{path}.builtin")
    raw = data.get("entries", [])
    if not isinstance(raw, list) or len(raw) > MAX_USER_ENTRIES:
        raise SettingsError(
            f"{path}.entries: expected a list of at most {MAX_USER_ENTRIES} entries, "
            f"got {type(raw).__name__} of length "
            f"{len(raw) if isinstance(raw, list) else '-'}"
        )
    entries: list[GlossaryEntry] = []
    seen: set[tuple[str, str | None]] = set()
    for i, item in enumerate(raw):
        entry_path = f"{path}.entries[{i}]"
        if not isinstance(item, Mapping):
            raise SettingsError(
                f"{entry_path}: expected an object, got {type(item).__name__}"
            )
        _reject_unknown(item, _GLOSSARY_ENTRY_KEYS, prefix=f"{entry_path}.")
        for name in ("source", "target"):
            if name not in item:
                raise SettingsError(f"{entry_path}.{name}: missing")
        language = item.get("target_language")
        if language is not None:
            language = _language(language, f"{entry_path}.target_language")
        try:
            entry = GlossaryEntry(item["source"], item["target"], language)
        except (TypeError, ValueError) as exc:
            # 例外訊息以欄位名稱開頭（"source must ..."），取出來組成完整路徑
            name = str(exc).split(" ", 1)[0]
            field_path = name if name in _GLOSSARY_ENTRY_KEYS else "source"
            raise SettingsError(f"{entry_path}.{field_path}: {exc}") from exc
        key = (match_key(entry.source), entry.target_language)
        if key in seen:
            raise SettingsError(
                f"{entry_path}.source: duplicate of an earlier entry "
                f"({entry.source!r} for target_language {entry.target_language!r})"
            )
        seen.add(key)
        entries.append(entry)
    return GlossarySettings(
        builtin=builtin,
        entries=tuple(entries),
        corrections=_parse_corrections(data.get("corrections", []), path),
    )


_CORRECTION_KEYS = ("wrong", "right")


def _parse_corrections(raw: object, path: str) -> tuple[Correction, ...]:
    """`translation.glossary.corrections`：原文校正（v0.3 G4）。缺少時為空，不升 schema。"""
    path = f"{path}.corrections"
    if not isinstance(raw, list) or len(raw) > MAX_CORRECTIONS:
        raise SettingsError(
            f"{path}: expected a list of at most {MAX_CORRECTIONS} entries, got "
            f"{type(raw).__name__} of length {len(raw) if isinstance(raw, list) else '-'}"
        )
    corrections: list[Correction] = []
    seen: set[str] = set()
    for i, item in enumerate(raw):
        item_path = f"{path}[{i}]"
        if not isinstance(item, Mapping):
            raise SettingsError(
                f"{item_path}: expected an object, got {type(item).__name__}"
            )
        _reject_unknown(item, _CORRECTION_KEYS, prefix=f"{item_path}.")
        for name in _CORRECTION_KEYS:
            if name not in item:
                raise SettingsError(f"{item_path}.{name}: missing")
        try:
            correction = Correction(item["wrong"], item["right"])
        except (TypeError, ValueError) as exc:
            name = str(exc).split(" ", 1)[0]
            field_path = name if name in _CORRECTION_KEYS else "wrong"
            raise SettingsError(f"{item_path}.{field_path}: {exc}") from exc
        key = match_key(correction.wrong)
        if key in seen:
            raise SettingsError(
                f"{item_path}.wrong: duplicate of an earlier correction ({correction.wrong!r})"
            )
        seen.add(key)
        corrections.append(correction)
    return tuple(corrections)


def _parse_pipeline(data: Mapping[str, Any]) -> PipelineSettings:
    default = PipelineSettings()
    section = _section(
        data,
        "pipeline",
        (
            "partial_interval_ms",
            "no_speech_threshold",
            "context_lines",
            "asr_prompt_context",
        ),
    )
    return PipelineSettings(
        partial_interval_ms=_integer(
            section.get("partial_interval_ms", default.partial_interval_ms),
            "pipeline.partial_interval_ms",
            *PARTIAL_INTERVAL_RANGE,
        ),
        no_speech_threshold=_number(
            section.get("no_speech_threshold", default.no_speech_threshold),
            "pipeline.no_speech_threshold",
            0.0,
            1.0,
        ),
        context_lines=_integer(
            section.get("context_lines", default.context_lines),
            "pipeline.context_lines",
            *CONTEXT_LINES_RANGE,
        ),
        asr_prompt_context=_boolean(
            section.get("asr_prompt_context", default.asr_prompt_context),
            "pipeline.asr_prompt_context",
        ),
    )


def _parse_furigana(data: Mapping[str, Any]) -> FuriganaSettings:
    """`furigana`：缺少時用預設值（關閉）。新欄位有預設值，不升 schema（與 `translation.glossary` 相同）。"""
    default = FuriganaSettings()
    section = _section(data, "furigana", ("enabled",))
    return FuriganaSettings(
        enabled=_boolean(section.get("enabled", default.enabled), "furigana.enabled")
    )


def _parse_speakers(data: Mapping[str, Any]) -> SpeakerSettings:
    """`speakers`：缺少時用預設值（關閉、自動判斷人數）。新段落有預設值，不升 schema。"""
    default = SpeakerSettings()
    section = _section(data, "speakers", ("enabled", "count"))
    count = section.get("count", default.count)
    return SpeakerSettings(
        enabled=_boolean(section.get("enabled", default.enabled), "speakers.enabled"),
        count=None
        if count is None
        else _integer(count, "speakers.count", *SPEAKER_COUNT_RANGE),
    )


def _parse_shortcuts(data: Mapping[str, Any]) -> ShortcutSettings:
    """`shortcuts`：缺少時用預設值（開）。新段落有預設值，不升 schema。"""
    default = ShortcutSettings()
    section = _section(data, "shortcuts", ("enabled",))
    return ShortcutSettings(
        enabled=_boolean(section.get("enabled", default.enabled), "shortcuts.enabled")
    )


def _parse_storage(data: Mapping[str, Any]) -> StorageSettings:
    """`storage`：缺少時用預設位置。新段落有預設值，不升 schema。"""
    default = StorageSettings()
    section = _section(data, "storage", ("data_dir",))
    value = section.get("data_dir", default.data_dir)
    if not isinstance(value, str):
        raise SettingsError(
            f"storage.data_dir: expected a string, got {type(value).__name__}"
        )
    text = value.strip()
    if text and (
        len(text) > MAX_PATH_CHARS
        or not text.isprintable()
        or not PurePath(text).is_absolute()
    ):
        raise SettingsError(
            "storage.data_dir: expected an empty string or an absolute folder path "
            f"(at most {MAX_PATH_CHARS} characters, no control characters)"
        )
    return StorageSettings(data_dir=text)


def _parse_compute(data: Mapping[str, Any]) -> ComputeSettings:
    """`compute`：缺少時用預設值（本機、不接受連線）。新段落有預設值，不升 schema。"""
    default = ComputeSettings()
    section = _section(
        data,
        "compute",
        (
            "mode",
            "host",
            "host_label",
            "port",
            "server_enabled",
            "listen_host",
            "listen_port",
            "max_clients",
            *_RETIRED_COMPUTE_KEYS,
        ),
    )
    host = section.get("host", default.host)
    if not isinstance(host, str):
        raise SettingsError(
            f"compute.host: expected a string, got {type(host).__name__}"
        )
    host = host.strip()
    if host and (len(host) > MAX_COMPUTE_HOST_CHARS or not _COMPUTE_HOST.match(host)):
        raise SettingsError(
            "compute.host: expected an IP address or host name "
            "(letters, digits, '.', '-', ':'; no scheme, path or spaces)"
        )
    return ComputeSettings(
        mode=cast(
            Literal["local", "remote"],
            _choice(section.get("mode", default.mode), "compute.mode", COMPUTE_MODES),
        ),
        host=host,
        host_label=_host_label(section.get("host_label", default.host_label)),
        port=_integer(
            _legacy_port(section.get("port", default.port), default),
            "compute.port",
            *COMPUTE_PORT_RANGE,
        ),
        server_enabled=_boolean(
            section.get("server_enabled", default.server_enabled),
            "compute.server_enabled",
        ),
        listen_host=_listen_host(section.get("listen_host", default.listen_host)),
        listen_port=_integer(
            section.get("listen_port", _legacy_listen_port(section, default)),
            "compute.listen_port",
            *COMPUTE_LISTEN_PORT_RANGE,
        ),
        max_clients=_integer(
            section.get("max_clients", default.max_clients),
            "compute.max_clients",
            *COMPUTE_MAX_CLIENTS_RANGE,
        ),
    )


def _host_label(value: object) -> str:
    """`compute.host_label`：整理成一行（控制字元換成空白、空白合併），太長是錯誤。

    和配對名稱的整理方式相同；不截斷，介面才能在欄位旁說明太長。
    """
    if not isinstance(value, str):
        raise SettingsError(
            f"compute.host_label: expected a string, got {type(value).__name__}"
        )
    text = "".join(
        " " if unicodedata.category(ch).startswith("C") and ch != "‍" else ch
        for ch in value
    )
    label = " ".join(text.split())
    if len(label) > MAX_COMPUTE_HOST_LABEL_CHARS:
        raise SettingsError(
            f"compute.host_label: at most {MAX_COMPUTE_HOST_LABEL_CHARS} characters, "
            f"got {len(label)}"
        )
    return label


_RETIRED_COMPUTE_KEYS = ("remote_fast_model", "remote_final_model")
"""已移除的 `compute` 欄位（compute-capacity「四」的「A 指定這場的模型」，被「七」取代）。

開發中的版本寫過這兩欄：讀到時忽略、下次存檔就消失，不讓整份設定因為「未知欄位」讀不進來。
"""


_LEGACY_MAX_PORT = 65535
"""v0.5 之前 `compute.port` 的上限。"""


def _legacy_port(value: object, default: ComputeSettings) -> object:
    """舊設定檔的 `port` 是 65535（當時合法）：用預設值，不讓整份設定因此讀不進來。

    65535 的運算主機配不了對（配對埠會超出範圍），所以這個值本來就連不上；與
    `_legacy_listen_port` 相同的處理。其他值照常驗證。
    """
    if type(value) is int and value == _LEGACY_MAX_PORT:
        return default.port
    return value


def _legacy_listen_port(section: Mapping[str, Any], default: ComputeSettings) -> int:
    """沒有 `listen_port` 的舊設定檔：當時 A、B 共用 `port`，沿用它讓已在提供運算的主機不必重設。

    舊 `port` 若是 65535（配對埠會超出範圍），用預設值，不讓整份設定因此讀不進來。
    """
    port = section.get("port", default.listen_port)
    low, high = COMPUTE_LISTEN_PORT_RANGE
    if isinstance(port, int) and not isinstance(port, bool) and low <= port <= high:
        return port
    return default.listen_port


def _listen_host(value: object) -> str:
    if not isinstance(value, str):
        raise SettingsError(
            f"compute.listen_host: expected a string, got {type(value).__name__}"
        )
    value = value.strip()
    if not value:
        return ""
    try:
        return str(ipaddress.ip_address(value))
    except ValueError as exc:
        raise SettingsError(
            f"compute.listen_host: expected an IP address of this computer, got {value!r}"
        ) from exc


def _check_json(value: object, path: str, depth: int) -> None:
    if depth > MAX_OPAQUE_DEPTH:
        raise SettingsError(f"{path}: nested deeper than {MAX_OPAQUE_DEPTH} levels")
    if value is None or isinstance(value, bool | int | str):
        return
    if isinstance(value, float):
        if not math.isfinite(value):
            raise SettingsError(f"{path}: NaN and Infinity are not allowed")
        return
    if isinstance(value, list):
        for i, item in enumerate(value):
            _check_json(item, f"{path}[{i}]", depth + 1)
        return
    if isinstance(value, Mapping):
        for key, item in value.items():
            if not isinstance(key, str):
                raise SettingsError(f"{path}: keys must be strings, got {key!r}")
            _check_json(item, f"{path}.{key}", depth + 1)
        return
    raise SettingsError(f"{path}: unsupported value type {type(value).__name__}")


def _parse_opaque(data: Mapping[str, Any], key: str) -> dict[str, Any]:
    """UI 原樣保存的物件（`subtitle`、`ui`）：只檢查是合法、有大小上限的 JSON。"""
    value = data.get(key, {})
    if not isinstance(value, Mapping):
        raise SettingsError(f"{key}: expected an object, got {type(value).__name__}")
    _check_json(value, key, 1)
    size = len(json.dumps(value, ensure_ascii=False).encode("utf-8"))
    if size > MAX_OPAQUE_BYTES:
        raise SettingsError(
            f"{key}: {size} bytes exceeds the limit of {MAX_OPAQUE_BYTES}"
        )
    return copy.deepcopy(dict(value))


def _language(value: object, path: str, *, allow_auto: bool = False) -> str:
    """語言清單的語言碼（不分大小寫、接受舊別名，正規化後儲存）；可選擇允許 "auto"。"""
    if allow_auto and value == AUTO_LANGUAGE:
        return AUTO_LANGUAGE
    try:
        return normalize_language(value)  # type: ignore[arg-type]
    except UnknownLanguageError as exc:
        hint = f"{AUTO_LANGUAGE!r} or " if allow_auto else ""
        raise SettingsError(
            f"{path}: {exc} (expected {hint}a code from the language list)"
        ) from None


def check_interpret_languages(target_language: str, partner_language: str) -> None:
    """確認兩個語言能用於即時口譯：Whisper 語言必須不同。

    口譯靠 Whisper 的語言偵測分辨誰在說話；兩邊是同一個 Whisper 語言（例如 ja 與 ja、
    繁中與簡中）就無法分辨要翻往哪個方向。影片翻譯不用對方語言，所以只有口譯要檢查。

    Args:
        target_language: 我的語言（正規化後的清單語言碼）。
        partner_language: 對方語言（正規化後的清單語言碼）。

    Raises:
        SettingsError: 兩者 Whisper 語言相同；訊息以 `partner_language` 開頭。
    """
    if (
        get_language(partner_language).whisper_code
        == get_language(target_language).whisper_code
    ):
        raise SettingsError(
            "partner_language: interpret mode needs a different language from "
            f"target_language ({target_language!r}), got {partner_language!r}"
        )


def _parse_languages(
    data: Mapping[str, Any], default: "Settings", mode: Mode
) -> dict[str, str]:
    source = _language(
        data.get("source_language", default.source_language),
        "source_language",
        allow_auto=True,
    )
    target = _language(
        data.get("target_language", default.target_language), "target_language"
    )
    partner = _language(
        data.get("partner_language", default.partner_language), "partner_language"
    )
    # 只在口譯模式檢查：影片翻譯時日語使用者把字幕語言設成 ja，預設的對方語言 ja 不該讓
    # 設定無法儲存。切換到口譯時 `merged()` 會重新驗證；`session.start` 另外檢查。
    if mode == "interpret":
        check_interpret_languages(target, partner)
    return {
        "source_language": source,
        "target_language": target,
        "partner_language": partner,
    }


_TOP_LEVEL = (
    "schema_version",
    "mode",
    "source_language",
    "target_language",
    "partner_language",
    "media",
    "interpret",
    "asr",
    "translation",
    "pipeline",
    "furigana",
    "speakers",
    "compute",
    "shortcuts",
    "storage",
    "subtitle",
    "ui",
)


def _parse(data: Mapping[str, Any]) -> Settings:
    _reject_unknown(data, _TOP_LEVEL)
    default = Settings()
    mode = cast(Mode, _choice(data.get("mode", default.mode), "mode", MODES))
    return replace(
        default,
        schema_version=SCHEMA_VERSION,
        mode=mode,
        **_parse_languages(data, default, mode),
        media=_parse_mode(data, "media", default.media),
        interpret=_parse_mode(data, "interpret", default.interpret),
        asr=_parse_asr(data),
        translation=_parse_translation(data),
        pipeline=_parse_pipeline(data),
        furigana=_parse_furigana(data),
        speakers=_parse_speakers(data),
        compute=_parse_compute(data),
        shortcuts=_parse_shortcuts(data),
        storage=_parse_storage(data),
        subtitle=_parse_opaque(data, "subtitle"),
        ui=_parse_opaque(data, "ui"),
    )
