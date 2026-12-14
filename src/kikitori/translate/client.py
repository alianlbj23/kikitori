"""OpenAI 相容 Chat Completions 翻譯器：`Translator` 的預設實作。

pipeline 的即時路徑用 `stream()` 邊收邊更新字幕，完整路徑用 `translate()`。
預設連本機 Ollama（`http://localhost:11434/v1`），也能接其他相容服務。

`api="ollama"` 時改送 Ollama 原生的 `/api/chat`（NDJSON 串流），每個請求帶 `num_ctx`：
OpenAI 相容端點不能設定 context 長度，Ollama 會依顯示記憶體自己決定（48 GiB 以上給 256k），
在 GB10 這類大記憶體主機上翻譯模型一載入就多佔十幾 GB（ADR 0011）。

HTTP 只用標準庫 `http.client`：只有一個 POST 端點與 SSE 解析，而且它能分開
設定連線 timeout 與讀取 timeout（`urllib` 只有一個共用的 timeout）。
"""

import http.client
import json
import logging
import math
import os
import re
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, replace
from typing import Any
from urllib.parse import urlsplit

from kikitori.https import create_https_context
from kikitori.translate.errors import (
    TranslationConnectionError,
    TranslationError,
    TranslationHTTPError,
    TranslationResponseError,
    TranslationTimeoutError,
)
from kikitori.translate.glossary import Glossary
from kikitori.translate.languages import DEFAULT_MAX_CONTEXT_LINES, validate_request
from kikitori.translate.postprocess import finalize_translation
from kikitori.translate.presets import ModelPreset, preset_for_model
from kikitori.translate.prompts import build_messages
from kikitori.translate.types import TranslationRequest

logger = logging.getLogger(__name__)

DEFAULT_BASE_URL = "http://localhost:11434/v1"
DEFAULT_API_KEY_ENV = "KIKITORI_TRANSLATE_API_KEY"

MAX_RESPONSE_BYTES = 1_000_000
"""非串流回應與單一 SSE 行的大小上限；一句字幕的回應遠小於此。"""
MAX_ERROR_DETAIL_CHARS = 300
MAX_RETRY_DELAY = 8.0
"""重試等待上限（秒）：再等下去字幕早就過時了。"""

# 408／429 與閘道類 5xx 通常稍等就好（例如 Ollama 正在載入模型）；501 等不會。
_RETRYABLE_STATUS = frozenset({408, 429, 500, 502, 503, 504})
_ENV_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
# Ollama 的 keep_alive：秒數或帶單位的時長（"30m"、"1h"）、0（立即卸載）、-1（不卸載）。
# 只接受這幾種寫法：值會原樣送給伺服器，不讓設定檔塞進任意字串。
_KEEP_ALIVE = re.compile(r"^(?:-1|\d{1,6}(?:s|m|h)?)$")
# 伺服器以這些狀態碼拒絕請求、且錯誤訊息提到 keep_alive 時，視為不認得這個擴充欄位
_UNKNOWN_FIELD_STATUS = frozenset({400, 422})
_USER_AGENT = "kikitori-translate"
APIS = ("openai", "ollama")
"""`TranslatorConfig.api`：OpenAI 相容的 `/chat/completions`，或 Ollama 原生的 `/api/chat`。"""
MIN_NUM_CTX = 512
MAX_NUM_CTX = 262_144
# 原生端點回這些狀態碼代表那台伺服器沒有 `/api/chat`（不是 Ollama，或代理沒轉這個路徑）。
# Ollama 對沒安裝的模型也回 404，所以要等 OpenAI 相容端點成功了才能確定（見 `_send`）。
_NO_NATIVE_STATUS = frozenset({404, 405})
_AUTHORITY = re.compile(r"([^/?#]*)(.*)", re.DOTALL)


def redact_url(url: object) -> str:
    """把網址的 userinfo（`user:pass@`）換成 `***@`，才放進錯誤訊息、log 與回應。

    使用者可能把反向代理的帳密寫在 base URL 裡；kikitori 不使用它（金鑰只從環境變數
    讀），但錯誤訊息會回到 UI、寫進 log，不能原樣帶出去。不靠 `urlsplit`：網址不合法
    （例如連接埠錯誤）時正是要回報錯誤的時候，也必須遮蔽。不是字串時回傳空字串。
    """
    text = url.strip() if isinstance(url, str) else ""
    scheme, sep, rest = text.partition("://")
    if not sep:
        scheme, rest = "", text
    match = _AUTHORITY.match(rest)
    assert match is not None  # 兩個群組都可以是空字串，必定符合
    authority, tail = match.groups()
    if "@" in authority:
        authority = "***@" + authority.rpartition("@")[2]
    return f"{scheme}{sep}{authority}{tail}"


def _check_positive(name: str, value: object, upper: float) -> None:
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
        or not 0 < value <= upper
    ):
        raise ValueError(f"{name} must be a number in (0, {upper}], got {value!r}")


def _check_int(name: str, value: object, lower: int, upper: int) -> None:
    if (
        isinstance(value, bool)
        or not isinstance(value, int)
        or not lower <= value <= upper
    ):
        raise ValueError(f"{name} must be an int in [{lower}, {upper}], got {value!r}")


@dataclass(frozen=True)
class TranslatorConfig:
    """翻譯器設定（可存進設定檔；不含金鑰本身）。

    Attributes:
        model: 模型名稱（Ollama 的 `name:tag`）。
        base_url: OpenAI 相容 API 的根網址，請求送到 `{base_url}/chat/completions`。
        api_key_env: 存 API key 的環境變數名稱；變數沒設定就不送 Authorization。
        temperature: None 表示用模型預設組的建議值。
        connect_timeout: 建立連線的上限（秒）。
        read_timeout: 送出請求後每次讀取的上限（秒）。
        max_retries: 暫時性錯誤的重試次數（不含第一次）。
        retry_backoff: 指數退避的基數（秒）。
        max_tokens: 回應長度上限，避免模型失控輸出長文。
        max_context_lines: 前文最多帶幾句。
        convert_script: 是否依譯文語言做 OpenCC 字形轉換（zh-TW 轉台灣正體、
            zh-CN 轉簡體）。
        keep_alive: Ollama 的擴充欄位：請求結束後模型保留多久（"30m"、"-1" 等）。
            None 不送。OpenAI 相容的 `/v1` 端點也接受（本機 Ollama 0.40.19 實測
            `/api/ps` 的到期時間跟著改變）；不認得它的伺服器多半直接忽略，明確拒絕時
            翻譯器不帶它重送一次（見 `OpenAICompatibleTranslator`）。
        api: "openai"（`{base_url}/chat/completions`）或 "ollama"（Ollama 原生的
            `/api/chat`，路徑由 base URL 去掉結尾的 `/v1` 得到）。伺服器沒有原生端點時
            翻譯器自動改用 OpenAI 相容端點（見 `OpenAICompatibleTranslator`）。
        num_ctx: Ollama 載入模型時的 context 長度（只有 `api="ollama"` 能設；None 用伺服器
            的預設值）。同一個模型的每個請求要帶同一個值，否則 Ollama 會重新載入模型。

    Raises:
        ValueError: 欄位值超出範圍或格式不對（數值欄位型別不對也算）。
        TypeError: `base_url` 不是字串或 `convert_script` 不是 bool。
    """

    model: str
    base_url: str = DEFAULT_BASE_URL
    api_key_env: str = DEFAULT_API_KEY_ENV
    temperature: float | None = None
    connect_timeout: float = 3.0
    read_timeout: float = 30.0
    max_retries: int = 2
    retry_backoff: float = 0.5
    max_tokens: int = 256
    max_context_lines: int = DEFAULT_MAX_CONTEXT_LINES
    convert_script: bool = True
    keep_alive: str | None = None
    api: str = "openai"
    num_ctx: int | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.model, str) or not self.model.strip():
            raise ValueError("model must be a non-empty str")
        if not self.model.isprintable():
            raise ValueError("model must not contain control characters")
        _parse_base_url(self.base_url)
        if not isinstance(self.api_key_env, str) or not _ENV_NAME.match(
            self.api_key_env
        ):
            raise ValueError(
                f"api_key_env is not a valid variable name: {self.api_key_env!r}"
            )
        if self.temperature is not None and (
            isinstance(self.temperature, bool)
            or not isinstance(self.temperature, (int, float))
            or not math.isfinite(self.temperature)
            or not 0 <= self.temperature <= 2
        ):
            raise ValueError(f"temperature must be in [0, 2], got {self.temperature!r}")
        _check_positive("connect_timeout", self.connect_timeout, 600)
        _check_positive("read_timeout", self.read_timeout, 600)
        _check_int("max_retries", self.max_retries, 0, 10)
        if (
            isinstance(self.retry_backoff, bool)
            or not isinstance(self.retry_backoff, (int, float))
            or not math.isfinite(self.retry_backoff)
            or not 0 <= self.retry_backoff <= 60
        ):
            raise ValueError(
                f"retry_backoff must be in [0, 60], got {self.retry_backoff!r}"
            )
        _check_int("max_tokens", self.max_tokens, 1, 8192)
        _check_int("max_context_lines", self.max_context_lines, 0, 20)
        if not isinstance(self.convert_script, bool):
            raise TypeError("convert_script must be bool")
        if self.keep_alive is not None and (
            not isinstance(self.keep_alive, str)
            or not _KEEP_ALIVE.fullmatch(self.keep_alive)
        ):
            raise ValueError(
                "keep_alive must be seconds or a duration such as '30m', "
                f"got {self.keep_alive!r}"
            )
        if self.api not in APIS:
            raise ValueError(f"api must be one of {APIS}, got {self.api!r}")
        if self.num_ctx is not None:
            if self.api != "ollama":
                # OpenAI 相容端點沒有這個欄位：設了也不會生效，不能讓呼叫端以為有
                raise ValueError("num_ctx only applies to api='ollama'")
            _check_int("num_ctx", self.num_ctx, MIN_NUM_CTX, MAX_NUM_CTX)


@dataclass(frozen=True)
class _Endpoint:
    https: bool
    host: str
    port: int
    path: str
    native_path: str
    """Ollama 原生的 `/api/chat`：base URL 的路徑去掉結尾的 `/v1`（反向代理的前綴保留）。"""


def _parse_base_url(base_url: object) -> _Endpoint:
    if not isinstance(base_url, str):
        raise TypeError("base_url must be str")
    parts = urlsplit(base_url.strip())
    if parts.scheme not in ("http", "https"):
        raise ValueError(
            f"base_url must start with http:// or https://, got {redact_url(base_url)!r}"
        )
    if parts.query or parts.fragment:
        raise ValueError("base_url must not contain a query or fragment")
    try:
        port = parts.port
    except ValueError as exc:
        raise ValueError(
            f"base_url has an invalid port: {redact_url(base_url)!r}"
        ) from exc
    if not parts.hostname:
        raise ValueError(f"base_url has no host: {redact_url(base_url)!r}")
    https = parts.scheme == "https"
    base = parts.path.rstrip("/")
    return _Endpoint(
        https=https,
        host=parts.hostname,
        port=port or (443 if https else 80),
        path=base + "/chat/completions",
        native_path=base.removesuffix("/v1") + "/api/chat",
    )


class _RetryableHTTPError(TranslationHTTPError):
    """可重試的 HTTP 錯誤；帶伺服器建議的等待秒數。"""

    def __init__(self, status: int, message: str, retry_after: float | None) -> None:
        super().__init__(status, message)
        self.retry_after = retry_after


class OpenAICompatibleTranslator:
    """透過 OpenAI 相容 Chat Completions API 翻譯，實作 `Translator`。

    可以被多個執行緒同時使用。設定了 `keep_alive` 而伺服器以 400／422 拒絕、錯誤訊息又提到
    keep_alive 時，同一個請求不帶它重送一次：嚴格驗證欄位的相容伺服器不能因為一個保溫用的
    欄位就讓每句翻譯都失敗。被拒過一次後這個 client 記住、之後都不送，免得每句都多一趟被拒的
    請求；設定改了會重建 client，屆時重新嘗試。

    `api="ollama"` 而原生端點回 404／405 時，同一個請求改送 OpenAI 相容端點；那次成功才記住
    之後都走它（本機的伺服器可能是 LM Studio 等沒有 `/api/chat` 的服務）。Ollama 對沒安裝的
    模型也回 404，那時相容端點同樣失敗，就不記住：模型裝好之後仍走原生端點。

    這兩個是僅有的跨請求狀態，都只會往一個方向變（多執行緒同時寫也無妨）。
    """

    def __init__(
        self,
        config: TranslatorConfig,
        preset: ModelPreset | None = None,
        *,
        sleep: Callable[[float], None] = time.sleep,
        glossary: Glossary | None = None,
    ) -> None:
        """
        Args:
            config: 連線與生成設定。
            preset: 提示詞格式與取樣參數；None 時依 `config.model` 查預設組，
                不認得的模型用通用格式。
            sleep: 重試等待用的函式；測試時換成不真的等待的版本。
            glossary: 術語表；每句只把原文出現的詞放進提示詞。None 表示不用術語表。
        """
        self.config = config
        self.preset = preset or preset_for_model(config.model)
        self.glossary = glossary
        self._endpoint = _parse_base_url(config.base_url)
        self._sleep = sleep
        self._keep_alive_rejected = False
        self._use_native = config.api == "ollama"

    def __repr__(self) -> str:
        return f"OpenAICompatibleTranslator(model={self.config.model!r}, base_url={redact_url(self.config.base_url)!r})"

    def translate(self, request: TranslationRequest) -> str:
        """送出非串流請求，回傳整理後的完整譯文。

        Raises:
            InvalidRequestError: 請求不合法（不會送出網路請求）。
            TranslationError: 連線、逾時、HTTP 錯誤或回應格式錯誤（見 `errors`）。
        """
        prepared = self._prepare(request)
        req = prepared[0]
        conn, resp, native = self._send(prepared, stream=False)
        try:
            raw = self._read_all(resp)
        finally:
            conn.close()
        content, finish = (
            _parse_native_reply(raw, self._redact) if native else _parse_completion(raw)
        )
        if finish == "length":
            logger.warning(
                "translation truncated by max_tokens=%d", self.config.max_tokens
            )
        # prefill 時回應只有接在前綴後面的部分
        text = finalize_translation(
            req.prefix + content, req.target_language, self.config.convert_script
        )
        if not text:
            raise TranslationResponseError("model returned an empty translation")
        return text

    def stream(self, request: TranslationRequest) -> Iterator[str]:
        """以 SSE 串流翻譯；每次產出「到目前為止的完整譯文」（已整理）。

        請求驗證在呼叫時立即進行；網路請求在第一次迭代時才送出。只有在產出第一個
        片段之前才會重試。中途不要了（例如即時字幕已過時）就呼叫產生器的
        `close()`，連線會隨之關閉。

        Raises:
            InvalidRequestError: 請求不合法（呼叫時立即丟出）。
            TranslationError: 迭代時的連線、逾時、HTTP 錯誤或回應格式錯誤。
        """
        return self._stream(self._prepare(request))

    def _prepare(
        self, request: TranslationRequest
    ) -> tuple[TranslationRequest, list[dict[str, str]]]:
        context_lines = (
            self.config.max_context_lines if self.preset.supports_context else 0
        )
        req = validate_request(
            request, self.preset.languages, self.preset.pairs, context_lines
        )
        if req.background and (
            self.preset.prompt_style != "generic" or not self.preset.supports_context
        ):
            # 本場資訊和前文一樣是「參考資料」：不收前文的格式（HY-MT、Sakura）也不收它，
            # 前文保險才不會因為用不到的本場資訊多重翻一次
            req = replace(req, background="")
        # T4：prefill 只用在 generic 格式（官方範本只有一則 user）。Ollama 的 renderer 會把
        # 最後一則 assistant 的結尾空白 TrimSpace 掉，所以送出與接回都用去掉結尾空白的前綴，
        # 接回時才與模型看到的一致（英文的字間空白由模型自己生成）。
        prefix = req.prefix.rstrip() if self.preset.prompt_style == "generic" else ""
        req = replace(req, prefix=prefix)
        terms = (
            ()
            if self.glossary is None
            else self.glossary.lookup(
                req.text, req.source_language, req.target_language
            )
        )
        messages = build_messages(self.preset.prompt_style, req, terms)
        if prefix:
            messages.append({"role": "assistant", "content": prefix})
        return req, messages

    def _send(
        self, prepared: tuple[TranslationRequest, list[dict[str, str]]], stream: bool
    ) -> tuple[http.client.HTTPConnection, http.client.HTTPResponse, bool]:
        """送出請求，回傳連線、2xx 回應與「是不是原生端點的回應」（決定怎麼解析）。

        原生端點回 404／405 時改送 OpenAI 相容端點；它成功才記住之後不再試原生端點，它也失敗
        時丟出它的錯誤（例如 Ollama 的模型不存在）。
        """
        if self._use_native:
            try:
                conn, resp = self._open(
                    self._native_payload(prepared, stream), stream, native=True
                )
            except TranslationHTTPError as exc:
                if exc.status not in _NO_NATIVE_STATUS:
                    raise
                status = exc.status
            else:
                return conn, resp, True
            conn, resp = self._send_openai(prepared, stream)
            logger.info(
                "the translation server has no Ollama /api/chat (HTTP %d); "
                "using the OpenAI-compatible endpoint from now on",
                status,
            )
            self._use_native = False
            return conn, resp, False
        conn, resp = self._send_openai(prepared, stream)
        return conn, resp, False

    def _send_openai(
        self, prepared: tuple[TranslationRequest, list[dict[str, str]]], stream: bool
    ) -> tuple[http.client.HTTPConnection, http.client.HTTPResponse]:
        """OpenAI 相容端點；伺服器明確拒絕 `keep_alive` 時不帶它重送一次，並記住之後不再送。"""
        include_keep_alive = (
            self.config.keep_alive is not None and not self._keep_alive_rejected
        )
        try:
            return self._open(
                self._payload(prepared, stream, include_keep_alive), stream
            )
        except TranslationHTTPError as exc:
            if not (
                include_keep_alive
                and exc.status in _UNKNOWN_FIELD_STATUS
                and "keep_alive" in str(exc)
            ):
                raise
            logger.info(
                "translation server rejected keep_alive (HTTP %d); "
                "retrying and continuing without it",
                exc.status,
            )
            self._keep_alive_rejected = True
        return self._open(self._payload(prepared, stream, False), stream)

    def _payload(
        self,
        prepared: tuple[TranslationRequest, list[dict[str, str]]],
        stream: bool,
        include_keep_alive: bool = True,
    ) -> bytes:
        _, messages = prepared
        temperature = self.config.temperature
        payload: dict[str, Any] = {
            "model": self.config.model,
            "messages": messages,
            "stream": stream,
            "temperature": self.preset.temperature
            if temperature is None
            else temperature,
            "max_tokens": self.config.max_tokens,
        }
        if self.preset.top_p is not None:
            payload["top_p"] = self.preset.top_p
        if self.preset.presence_penalty is not None:
            payload["presence_penalty"] = self.preset.presence_penalty
        if self.preset.reasoning_effort is not None:
            payload["reasoning_effort"] = self.preset.reasoning_effort
        if include_keep_alive and self.config.keep_alive is not None:
            payload["keep_alive"] = _keep_alive_value(self.config.keep_alive)
        return json.dumps(payload, ensure_ascii=False).encode("utf-8")

    def _native_payload(
        self, prepared: tuple[TranslationRequest, list[dict[str, str]]], stream: bool
    ) -> bytes:
        """Ollama 原生 `/api/chat`：取樣參數放 `options`、`max_tokens` 是 `num_predict`、
        `reasoning_effort` 是 `think`（"none" → false）。訊息與 OpenAI 相容端點相同（Ollama 的
        相容層本來就是把請求轉成這個格式，prefill 的行為也相同，本機實測）。"""
        _, messages = prepared
        temperature = self.config.temperature
        options: dict[str, Any] = {
            "num_predict": self.config.max_tokens,
            "temperature": self.preset.temperature
            if temperature is None
            else temperature,
        }
        if self.config.num_ctx is not None:
            options["num_ctx"] = self.config.num_ctx
        if self.preset.top_p is not None:
            options["top_p"] = self.preset.top_p
        if self.preset.presence_penalty is not None:
            options["presence_penalty"] = self.preset.presence_penalty
        payload: dict[str, Any] = {
            "model": self.config.model,
            "messages": messages,
            "stream": stream,
            "options": options,
        }
        effort = self.preset.reasoning_effort
        if effort is not None:
            payload["think"] = False if effort == "none" else effort
        if self.config.keep_alive is not None:
            payload["keep_alive"] = _keep_alive_value(self.config.keep_alive)
        return json.dumps(payload, ensure_ascii=False).encode("utf-8")

    def _stream(
        self, prepared: tuple[TranslationRequest, list[dict[str, str]]]
    ) -> Iterator[str]:
        req, _ = prepared
        conn, resp, native = self._send(prepared, stream=True)
        try:
            # prefill 時回應只有接在前綴後面的部分；每次產出的仍是「完整譯文」
            raw = req.prefix
            last = ""
            finish: str | None = None
            done = False
            events = (
                _native_events(resp, self._redact)
                if native
                else _openai_events(resp, self._redact)
            )
            for content, chunk_finish, end in events:
                finish = chunk_finish or finish
                if end:
                    done = True
                if not content:
                    if done:
                        break
                    continue
                raw += content
                if len(raw) > MAX_RESPONSE_BYTES:
                    raise TranslationResponseError("streamed response too large")
                text = finalize_translation(
                    raw, req.target_language, self.config.convert_script
                )
                if text and text != last:
                    last = text
                    yield text
                if done:
                    break
            if not done and finish is None:
                raise TranslationResponseError(
                    "stream ended before the response was complete"
                )
            if finish == "length":
                logger.warning(
                    "translation truncated by max_tokens=%d", self.config.max_tokens
                )
            if not last and req.prefix:
                # 前綴已經是完整的譯文，模型立刻結束
                last = finalize_translation(
                    raw, req.target_language, self.config.convert_script
                )
                if last:
                    yield last
            if not last:
                raise TranslationResponseError("model returned an empty translation")
        finally:
            conn.close()

    # --- HTTP ---------------------------------------------------------------

    def _open(
        self, body: bytes, stream: bool, *, native: bool = False
    ) -> tuple[http.client.HTTPConnection, http.client.HTTPResponse]:
        """送出請求並回傳 2xx 回應；暫時性錯誤依設定重試。`native`：送到原生端點。"""
        attempt = 0
        while True:
            try:
                return self._open_once(body, stream, native)
            except (TranslationConnectionError, _RetryableHTTPError) as exc:
                if attempt >= self.config.max_retries:
                    raise
                delay = min(self.config.retry_backoff * (2**attempt), MAX_RETRY_DELAY)
                retry_after = getattr(exc, "retry_after", None)
                if retry_after is not None:
                    delay = min(max(delay, retry_after), MAX_RETRY_DELAY)
                attempt += 1
                # 只記狀態碼或例外類別：錯誤內容來自伺服器（可能夾帶金鑰），不放進 log。
                logger.warning(
                    "translation request failed (%s); retry %d/%d in %.2fs",
                    f"HTTP {exc.status}"
                    if isinstance(exc, TranslationHTTPError)
                    else type(exc).__name__,
                    attempt,
                    self.config.max_retries,
                    delay,
                )
                self._sleep(delay)

    def _open_once(
        self, body: bytes, stream: bool, native: bool
    ) -> tuple[http.client.HTTPConnection, http.client.HTTPResponse]:
        ep = self._endpoint
        if not stream:
            accept = "application/json"
        elif native:
            accept = "application/x-ndjson"
        else:
            accept = "text/event-stream"
        headers = {
            "Content-Type": "application/json",
            "Accept": accept,
            "User-Agent": _USER_AGENT,
        }
        key = self._api_key()
        if key:
            headers["Authorization"] = f"Bearer {key}"

        target = f"{ep.host}:{ep.port}"
        conn = self._connect()
        if not ep.https and ep.host.lower() == "localhost":
            # 實際連到的是 127.0.0.1 或 ::1，Host 標頭仍要寫使用者設定的名稱。
            headers["Host"] = "localhost" if ep.port == 80 else f"localhost:{ep.port}"

        # 連線已建立，之後每次讀取改用 read_timeout（模型生成比建立連線慢得多）。
        if conn.sock is not None:
            conn.sock.settimeout(self.config.read_timeout)
        try:
            conn.request(
                "POST",
                ep.native_path if native else ep.path,
                body=body,
                headers=headers,
            )
            resp = conn.getresponse()
        except TimeoutError as exc:
            conn.close()
            raise TranslationTimeoutError(
                f"no response from {target} within {self.config.read_timeout}s"
            ) from exc
        except (OSError, http.client.HTTPException) as exc:
            conn.close()
            raise TranslationConnectionError(
                f"connection to {target} failed: {type(exc).__name__}"
            ) from exc

        if 200 <= resp.status < 300:
            return conn, resp
        try:
            detail = self._describe_error(resp.read(64 * 1024))
        except (OSError, http.client.HTTPException) as exc:
            detail = f"(error body unreadable: {type(exc).__name__})"
        finally:
            conn.close()
        if resp.status in _RETRYABLE_STATUS:
            raise _RetryableHTTPError(
                resp.status, detail, _parse_retry_after(resp.getheader("Retry-After"))
            )
        raise TranslationHTTPError(resp.status, detail)

    def _connect(self) -> http.client.HTTPConnection:
        """建立連線（只受 connect_timeout 限制）。"""
        ep = self._endpoint
        if ep.https:
            hosts = [ep.host]
        elif ep.host.lower() == "localhost":
            # Windows 上 localhost 先解析成 ::1，而 Ollama 預設只聽 127.0.0.1；
            # 被拒的 IPv6 連線在 Windows 要約 2 秒才失敗，每個請求都多等 2 秒（實測）。
            # 所以先試 IPv4。HTTPS 不改寫，以免憑證主機名稱比對失敗。
            hosts = ["127.0.0.1", "::1"]
        else:
            hosts = [ep.host]

        last_error: OSError | None = None
        for host in hosts:
            conn: http.client.HTTPConnection | None = None
            try:
                # context／連線物件建立失敗也屬連線錯誤，保留成因供診斷。
                if ep.https:
                    conn = http.client.HTTPSConnection(
                        host,
                        ep.port,
                        timeout=self.config.connect_timeout,
                        context=create_https_context(),
                    )
                else:
                    conn = http.client.HTTPConnection(
                        host, ep.port, timeout=self.config.connect_timeout
                    )
                conn.connect()
            except OSError as exc:  # 含 TimeoutError（連線逾時）
                if conn is not None:
                    conn.close()
                last_error = exc
                continue
            return conn
        target = f"{ep.host}:{ep.port}"
        if isinstance(last_error, TimeoutError):
            raise TranslationConnectionError(
                f"connecting to {target} timed out"
            ) from last_error
        raise TranslationConnectionError(
            f"cannot connect to {target}: {type(last_error).__name__}"
        ) from last_error

    def _read_all(self, resp: http.client.HTTPResponse) -> bytes:
        try:
            data = resp.read(MAX_RESPONSE_BYTES + 1)
        except TimeoutError as exc:
            raise TranslationTimeoutError(
                "timed out while reading the response"
            ) from exc
        except (OSError, http.client.HTTPException) as exc:
            raise TranslationConnectionError(
                f"connection lost while reading: {type(exc).__name__}"
            ) from exc
        if len(data) > MAX_RESPONSE_BYTES:
            raise TranslationResponseError("response too large")
        return data

    # --- 金鑰 ---------------------------------------------------------------

    def _api_key(self) -> str | None:
        # 每次請求才讀，讓使用者換了金鑰（app、主機選單或環境變數）不必重建翻譯器；
        # 金鑰不存進屬性。https 時先用存起來的金鑰（config.secrets.resolve_api_key）。
        # 用到才 import：kikitori.config 套件會 import kikitori.translate（循環）。
        from kikitori.config import secrets

        try:
            return secrets.resolve_api_key(
                os.environ, self.config.api_key_env, base_url=self.config.base_url
            )
        except ValueError as exc:
            raise TranslationError(str(exc)) from None

    def _redact(self, text: str) -> str:
        # 兩個來源都遮：錯誤訊息可能來自任一把金鑰被拒絕的請求。
        from kikitori.config import secrets

        for key in (
            secrets.STORE.stored_key(),
            os.environ.get(self.config.api_key_env, "").strip(),
        ):
            if key:
                text = text.replace(key, "***")
        return text

    def _describe_error(self, body: bytes) -> str:
        text = body.decode("utf-8", errors="replace")
        try:
            obj = json.loads(text)
        except ValueError:
            obj = None
        if isinstance(obj, dict):
            err = obj.get("error")
            if isinstance(err, dict) and isinstance(err.get("message"), str):
                text = err["message"]
            elif isinstance(err, str):
                text = err
        text = " ".join(self._redact(text).split())
        if len(text) > MAX_ERROR_DETAIL_CHARS:
            text = text[:MAX_ERROR_DETAIL_CHARS] + "…"
        return text or "(empty body)"


def _keep_alive_value(value: str) -> str | int:
    """ "-1"／"300" 這類純數字送數值（Ollama 對字串只接受帶單位的時長）。"""
    return int(value) if value.lstrip("-").isdigit() else value


def _parse_retry_after(value: str | None) -> float | None:
    # 只接受秒數；HTTP 日期格式在本機服務幾乎不會出現，忽略即可（改用退避秒數）。
    if value is None:
        return None
    try:
        seconds = float(value.strip())
    except ValueError:
        return None
    return seconds if math.isfinite(seconds) and seconds >= 0 else None


def _parse_completion(raw: bytes) -> tuple[str, str | None]:
    try:
        obj = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise TranslationResponseError(
            f"response is not valid JSON: {type(exc).__name__}"
        ) from exc
    choice = _first_choice(obj)
    if choice is None:
        raise TranslationResponseError("response has no choices")
    message = choice.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    if not isinstance(content, str):
        raise TranslationResponseError("response has no message content")
    finish = choice.get("finish_reason")
    return content, finish if isinstance(finish, str) else None


def _parse_chunk(data: str, redact: Callable[[str], str]) -> tuple[str, str | None]:
    try:
        obj = json.loads(data)
    except ValueError as exc:
        raise TranslationResponseError("stream event is not valid JSON") from exc
    if isinstance(obj, dict) and "error" in obj:
        err = obj["error"]
        message = err.get("message") if isinstance(err, dict) else err
        raise TranslationResponseError(
            f"server reported an error: {redact(str(message))[:MAX_ERROR_DETAIL_CHARS]}"
        )
    if not isinstance(obj, dict) or not isinstance(obj.get("choices"), list):
        raise TranslationResponseError("stream event has no choices")
    choice = _first_choice(obj)
    if choice is None:
        return "", None  # 例如 stream_options.include_usage 的最後一筆只有 usage
    delta = choice.get("delta")
    # delta.reasoning／reasoning_content 是思考內容，刻意不讀。
    content = delta.get("content") if isinstance(delta, dict) else None
    if content is not None and not isinstance(content, str):
        raise TranslationResponseError("stream event content is not a string")
    finish = choice.get("finish_reason")
    return content or "", finish if isinstance(finish, str) else None


def _parse_native_reply(
    raw: bytes, redact: Callable[[str], str]
) -> tuple[str, str | None]:
    """原生 `/api/chat` 的非串流回應 → (內容, done_reason)。`message.thinking` 刻意不讀。"""
    try:
        obj = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise TranslationResponseError(
            f"response is not valid JSON: {type(exc).__name__}"
        ) from exc
    return _native_message(obj, redact, "response")


def _native_message(
    obj: object, redact: Callable[[str], str], what: str
) -> tuple[str, str | None]:
    """原生回應（或串流的一行）裡的 `message.content` 與結束原因（還沒結束時 None）。"""
    if not isinstance(obj, dict):
        raise TranslationResponseError(f"{what} is not a JSON object")
    if "error" in obj:
        raise TranslationResponseError(
            "server reported an error: "
            f"{redact(str(obj['error']))[:MAX_ERROR_DETAIL_CHARS]}"
        )
    message = obj.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    if not isinstance(content, str):
        raise TranslationResponseError(f"{what} has no message content")
    if obj.get("done") is not True:
        return content, None
    reason = obj.get("done_reason")
    return content, reason if isinstance(reason, str) and reason else "stop"


def _openai_events(
    resp: http.client.HTTPResponse, redact: Callable[[str], str]
) -> Iterator[tuple[str, str | None, bool]]:
    """SSE 串流 → (內容, finish_reason, 是否結束)；`[DONE]` 是結束。"""
    for data in _iter_sse(resp):
        if data == "[DONE]":
            yield "", None, True
            return
        content, finish = _parse_chunk(data, redact)
        yield content, finish, False


def _native_events(
    resp: http.client.HTTPResponse, redact: Callable[[str], str]
) -> Iterator[tuple[str, str | None, bool]]:
    """原生 NDJSON 串流 → (內容, done_reason, 是否結束)；`done: true` 的那行是結束。"""
    for line in _iter_lines(resp):
        try:
            obj = json.loads(line)
        except ValueError as exc:
            raise TranslationResponseError("stream line is not valid JSON") from exc
        content, finish = _native_message(obj, redact, "stream line")
        yield content, finish, finish is not None


def _first_choice(obj: object) -> dict[str, Any] | None:
    if not isinstance(obj, dict):
        raise TranslationResponseError("response is not a JSON object")
    choices = obj.get("choices")
    if not isinstance(choices, list):
        raise TranslationResponseError("response has no choices")
    if not choices:
        return None
    if not isinstance(choices[0], dict):
        raise TranslationResponseError("response choice is not an object")
    return choices[0]


def _read_line(resp: http.client.HTTPResponse) -> str | None:
    """串流的下一行（去掉行尾）；連線結束時 None。"""
    try:
        line_bytes = resp.readline(MAX_RESPONSE_BYTES + 1)
    except TimeoutError as exc:
        raise TranslationTimeoutError("timed out while streaming the response") from exc
    except (OSError, http.client.HTTPException) as exc:
        raise TranslationConnectionError(
            f"connection lost while streaming: {type(exc).__name__}"
        ) from exc
    if not line_bytes:
        return None
    if len(line_bytes) > MAX_RESPONSE_BYTES:
        raise TranslationResponseError("stream line too long")
    try:
        return line_bytes.decode("utf-8").rstrip("\r\n")
    except UnicodeDecodeError as exc:
        raise TranslationResponseError("stream is not valid UTF-8") from exc


def _iter_lines(resp: http.client.HTTPResponse) -> Iterator[str]:
    """NDJSON：逐一產出每個非空白行。"""
    while (line := _read_line(resp)) is not None:
        if line.strip():
            yield line


def _iter_sse(resp: http.client.HTTPResponse) -> Iterator[str]:
    """依 SSE 規則逐一產出每個事件的 data 內容（多行 data 以換行連接）。"""
    data_lines: list[str] = []
    while True:
        line = _read_line(resp)
        if line is None:
            if data_lines:
                yield "\n".join(data_lines)
            return
        if not line:
            if data_lines:
                yield "\n".join(data_lines)
                data_lines = []
            continue
        if line.startswith(":"):
            continue  # SSE 註解（keep-alive）
        field, _, value = line.partition(":")
        if field == "data":
            data_lines.append(value.removeprefix(" "))
        # event、id、retry 欄位對 Chat Completions 沒有意義，略過。
