"""引擎協定（stdio NDJSON）的常數、請求解析與訊息格式。

位於 engine 的最外層：每一行 stdin 都是不可信的外部輸入，先在這裡驗證成
`Request`，不合法就變成帶錯誤碼的 `ProtocolError`，伺服器據此回錯誤而不會崩潰。
協定定義見 `docs/specs/app-architecture.md`，錯誤碼見 `docs/specs/pipeline-engine.md`。
"""

import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

PROTOCOL_VERSION = 1
MAX_LINE_BYTES = 1024 * 1024
MAX_ID = 2**53 - 1
"""JavaScript 能精確表示的最大整數；Tauri 端以 JSON number 處理 id。"""

PARSE_ERROR = "parse_error"
INVALID_REQUEST = "invalid_request"
UNKNOWN_METHOD = "unknown_method"
INVALID_PARAMS = "invalid_params"
INVALID_SETTINGS = "invalid_settings"
SETTINGS_IO_ERROR = "settings_io_error"
SESSION_ACTIVE = "session_active"
DEVICE_NOT_FOUND = "device_not_found"
CAPTURE_UNAVAILABLE = "capture_unavailable"
CAPTURE_ERROR = "capture_error"
UNKNOWN_MODEL = "unknown_model"
MODEL_NOT_DOWNLOADED = "model_not_downloaded"
"""`models.delete`：模型沒有下載（也是 `session.start` 的 status error code）。"""
MODEL_IN_USE = "model_in_use"
"""`models.delete`：模型正被 session（執行中、載入中）或進行中的下載使用。"""
DOWNLOAD_IN_PROGRESS = "download_in_progress"
LICENSE_NOT_ACCEPTED = "license_not_accepted"
"""`models.download gpu-runtime` 沒有帶 `accept_license: true`（NVIDIA EULA）。"""
GPU_RUNTIME_UNSUPPORTED = "gpu_runtime_unsupported"
"""這個平台沒有 GPU 執行環境（只有 Windows／Linux x86-64）。"""
PULL_UNSUPPORTED = "pull_unsupported"
"""`models.pull_translation`：翻譯伺服器不是 Ollama，引擎無法替使用者下載模型。"""
TRANSLATION_SERVER_UNREACHABLE = "translation_server_unreachable"
"""`models.pull_translation`：連不上翻譯伺服器。"""
TRANSLATION_SERVER_AUTH_FAILED = "translation_server_auth_failed"
"""`models.pull_translation`：翻譯伺服器回 401／403（金鑰錯誤或缺少），無法確認是不是
Ollama；請使用者檢查 `translation.api_key_env` 指向的環境變數。"""
STORAGE_UNAVAILABLE = "storage_unavailable"
"""`session.start`（在這台電腦處理時）與 `models.download`：使用者選的模型存放位置不見了
（外接硬碟沒插、磁碟代號變了）；不改用預設位置（docs/specs/model-storage-location.md）。"""
STORAGE_BUSY = "storage_busy"
"""搬移模型存放位置的前後衝突：有字幕、下載或另一台在用這台時不能搬；搬移期間不能開始字幕、
下載、刪除模型，也不能再搬一次。"""
STORAGE_INVALID_DIR = "storage_invalid_dir"
"""`storage.move` 的新位置沒通過檢查（`storage.check` 的問題碼，見 `message`）；在 `storage_done` 的 `code`。"""
STORAGE_NO_SPACE = "storage_no_space"
"""新位置那顆磁碟放不下要搬的檔案（含 1 GB 餘裕）；在 `storage_done` 的 `code`。"""
STORAGE_FAILED = "storage_failed"
"""搬移、檢查或刪除舊檔失敗（讀寫錯誤、逾時、遇到連結）；設定不變、舊檔完好。"""
INTERNAL_ERROR = "internal_error"


class ProtocolError(Exception):
    """要以錯誤回應回給呼叫端的錯誤。"""

    def __init__(self, code: str, message: str, request_id: int | None = None) -> None:
        """
        Args:
            code: 錯誤碼（本模組的常數）。
            message: 給人看的說明（不得含密鑰）。
            request_id: 能從請求取出 id 時填入，否則 None。
        """
        super().__init__(message)
        self.code = code
        self.message = message
        self.request_id = request_id


@dataclass(frozen=True)
class Request:
    """驗證過的請求。"""

    id: int
    method: str
    params: dict[str, Any]


def parse_request(line: bytes) -> Request:
    """把一行 stdin 解析並驗證成 `Request`。

    Raises:
        ProtocolError: `parse_error`（不是 UTF-8 JSON）或 `invalid_request`
            （不是物件、id／method／params 型別不對）。
    """
    try:
        data = json.loads(line.decode("utf-8"))
    except UnicodeDecodeError as exc:
        raise ProtocolError(PARSE_ERROR, f"line is not valid UTF-8: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise ProtocolError(PARSE_ERROR, f"line is not valid JSON: {exc}") from exc
    except RecursionError:
        raise ProtocolError(PARSE_ERROR, "JSON nested too deeply") from None
    if not isinstance(data, dict):
        raise ProtocolError(
            INVALID_REQUEST, f"request must be a JSON object, got {type(data).__name__}"
        )
    raw_id = data.get("id")
    if isinstance(raw_id, bool) or not isinstance(raw_id, int) or abs(raw_id) > MAX_ID:
        raise ProtocolError(INVALID_REQUEST, f"id must be an integer, got {raw_id!r}")
    unknown = set(data) - {"id", "method", "params"}
    if unknown:
        raise ProtocolError(
            INVALID_REQUEST, f"unknown request fields: {sorted(unknown)}", raw_id
        )
    method = data.get("method")
    if not isinstance(method, str) or not method:
        raise ProtocolError(
            INVALID_REQUEST,
            f"method must be a non-empty string, got {method!r}",
            raw_id,
        )
    params = data.get("params", {})
    if params is None:
        params = {}
    if not isinstance(params, dict):
        raise ProtocolError(
            INVALID_REQUEST,
            f"params must be an object, got {type(params).__name__}",
            raw_id,
        )
    return Request(raw_id, method, params)


def response(request_id: int, result: Mapping[str, Any]) -> dict[str, Any]:
    """成功回應。"""
    return {"id": request_id, "result": dict(result)}


def error_response(request_id: int | None, code: str, message: str) -> dict[str, Any]:
    """錯誤回應；無法取得請求 id 時 `id` 為 null。"""
    return {"id": request_id, "error": {"code": code, "message": message}}


def event(name: str, data: Mapping[str, Any]) -> dict[str, Any]:
    """事件（沒有 id）。"""
    return {"event": name, "data": dict(data)}


def reject_unknown_params(
    params: Mapping[str, Any], allowed: tuple[str, ...] = ()
) -> None:
    """有 `allowed` 以外的參數時丟 `invalid_params`。"""
    unknown = sorted(set(params) - set(allowed))
    if unknown:
        raise ProtocolError(INVALID_PARAMS, f"unknown parameters: {unknown}")
