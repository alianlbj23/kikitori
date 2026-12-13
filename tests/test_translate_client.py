"""OpenAICompatibleTranslator 的測試：用本機假的 OpenAI 相容伺服器，不連外網。

每個測試把要回的內容排進 `FakeServer.script`，再檢查翻譯結果與伺服器收到的請求。
"""

import json
import logging
import os
import socket
import ssl
import threading
import time
import unittest
from collections.abc import Callable
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from unittest import mock

from kikitori.translate import client as client_module
from kikitori.translate.client import OpenAICompatibleTranslator, TranslatorConfig
from kikitori.translate.errors import (
    InvalidRequestError,
    TranslationConnectionError,
    TranslationError,
    TranslationHTTPError,
    TranslationResponseError,
    TranslationTimeoutError,
)
from kikitori.translate.glossary import Glossary, GlossaryEntry
from kikitori.translate.presets import preset_for_model
from kikitori.translate.types import TranslationRequest, Translator

SAKURA = "hf.co/SakuraLLM/Sakura-GalTransl-7B-v3:IQ4_XS"
KEY_ENV = "KIKITORI_TEST_TRANSLATE_KEY"
SECRET = "sk-test-very-secret-123"

Action = Callable[["_Handler"], None]


@dataclass
class RecordedRequest:
    path: str
    headers: dict[str, str]
    body: dict[str, Any]


class _Handler(BaseHTTPRequestHandler):
    server: "_Server"

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length)
        self.server.fake.requests.append(
            RecordedRequest(
                path=self.path,
                headers={k.lower(): v for k, v in self.headers.items()},
                body=json.loads(raw),
            )
        )
        script = self.server.fake.script
        action = script.pop(0) if script else error(500, "no scripted response")
        action(self)

    def log_message(self, format: str, *args: Any) -> None:
        pass  # 測試輸出保持乾淨


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    block_on_close = False
    fake: "FakeServer"


class FakeServer:
    """在背景執行緒跑的假 OpenAI 相容伺服器。"""

    def __init__(self) -> None:
        self.script: list[Action] = []
        self.requests: list[RecordedRequest] = []
        self.release = threading.Event()  # 讓延遲中的處理器在測試結束時立刻返回
        self._server = _Server(("127.0.0.1", 0), _Handler)
        self._server.fake = self
        # poll_interval 預設 0.5 秒，會讓每個測試的 shutdown 多等半秒。
        self._thread = threading.Thread(
            target=self._server.serve_forever,
            kwargs={"poll_interval": 0.02},
            daemon=True,
        )

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self._server.server_address[1]}/v1"

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self.release.set()
        self._server.shutdown()
        self._server.server_close()
        self._thread.join(timeout=5)


def json_response(
    obj: Any, status: int = 200, headers: dict[str, str] | None = None
) -> Action:
    return raw_response(json.dumps(obj).encode(), status, "application/json", headers)


def raw_response(
    body: bytes,
    status: int = 200,
    content_type: str = "application/json",
    headers: dict[str, str] | None = None,
) -> Action:
    def act(h: _Handler) -> None:
        h.send_response(status)
        h.send_header("Content-Type", content_type)
        h.send_header("Content-Length", str(len(body)))
        for k, v in (headers or {}).items():
            h.send_header(k, v)
        h.end_headers()
        h.wfile.write(body)

    return act


def error(status: int, message: str, headers: dict[str, str] | None = None) -> Action:
    return json_response({"error": {"message": message}}, status, headers)


def completion(content: str | None, finish: str = "stop") -> Action:
    return json_response(
        {
            "id": "chatcmpl-1",
            "object": "chat.completion",
            "choices": [
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": content},
                    "finish_reason": finish,
                }
            ],
        }
    )


def chunk(
    content: str | None = None, reasoning: str | None = None, finish: str | None = None
) -> str:
    delta: dict[str, Any] = {}
    if content is not None:
        delta["content"] = content
    if reasoning is not None:
        delta["reasoning"] = reasoning
    return json.dumps(
        {
            "id": "chatcmpl-1",
            "object": "chat.completion.chunk",
            "choices": [{"index": 0, "delta": delta, "finish_reason": finish}],
        }
    )


def sse(
    events: list[str], done: bool = True, gap: float = 0.0, raw_prefix: str = ""
) -> Action:
    """以 SSE 送出每個事件；`gap` 秒的間隔用來測讀取逾時。"""

    def act(h: _Handler) -> None:
        h.send_response(200)
        h.send_header("Content-Type", "text/event-stream")
        h.end_headers()  # HTTP/1.0、沒有 Content-Length：以關閉連線結束內容
        if raw_prefix:
            h.wfile.write(raw_prefix.encode())
        for i, event in enumerate(events):
            if i and gap and h.server.fake.release.wait(gap):
                return
            h.wfile.write(f"data: {event}\n\n".encode())
            h.wfile.flush()
        if done:
            h.wfile.write(b"data: [DONE]\n\n")

    return act


def delayed(seconds: float, then: Action) -> Action:
    def act(h: _Handler) -> None:
        if not h.server.fake.release.wait(seconds):
            then(h)

    return act


class ClientTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.server = FakeServer()
        self.server.start()
        self.addCleanup(self.server.stop)
        self.sleeps: list[float] = []
        env = mock.patch.dict(os.environ, {}, clear=False)
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop(KEY_ENV, None)

    def make(
        self, model: str = "hy-mt1.5-7b:latest", **overrides: Any
    ) -> OpenAICompatibleTranslator:
        settings: dict[str, Any] = {
            "model": model,
            "base_url": self.server.base_url,
            "api_key_env": KEY_ENV,
            "connect_timeout": 2.0,
            "read_timeout": 2.0,
            "max_retries": 2,
            "retry_backoff": 0.5,
        }
        settings.update(overrides)
        return OpenAICompatibleTranslator(
            TranslatorConfig(**settings), sleep=self.sleeps.append
        )


class TranslateTest(ClientTestCase):
    def test_satisfies_translator_protocol(self) -> None:
        translator: Translator = self.make()
        self.assertTrue(callable(translator.translate) and callable(translator.stream))

    def test_success_returns_clean_translation_and_sends_expected_request(self) -> None:
        self.server.script.append(completion("  「早安」 "))
        out = self.make().translate(TranslationRequest("おはよう", "ja"))
        self.assertEqual(out, "早安")

        (req,) = self.server.requests
        self.assertEqual(req.path, "/v1/chat/completions")
        self.assertEqual(req.headers["content-type"], "application/json")
        self.assertEqual(req.body["model"], "hy-mt1.5-7b:latest")
        self.assertIs(req.body["stream"], False)
        self.assertEqual(req.body["temperature"], 0.0)
        self.assertEqual(req.body["top_p"], 0.6)
        self.assertEqual(req.body["max_tokens"], 256)
        self.assertNotIn("reasoning_effort", req.body)
        self.assertEqual(req.body["messages"][0]["role"], "user")
        self.assertIn("おはよう", req.body["messages"][0]["content"])

    def test_qwen_request_disables_thinking(self) -> None:
        self.server.script.append(completion("早安"))
        self.make("qwen3.5:4b").translate(TranslationRequest("おはよう", "ja"))
        body = self.server.requests[0].body
        self.assertEqual(body["reasoning_effort"], "none")
        self.assertEqual(body["presence_penalty"], 1.5)
        self.assertEqual(body["messages"][0]["role"], "system")

    def test_temperature_override(self) -> None:
        self.server.script.append(completion("早安"))
        self.make(temperature=0.1).translate(TranslationRequest("おはよう", "ja"))
        self.assertEqual(self.server.requests[0].body["temperature"], 0.1)

    def test_explicit_preset_is_used(self) -> None:
        self.server.script.append(completion("早安"))
        translator = OpenAICompatibleTranslator(
            TranslatorConfig(model="my-qwen", base_url=self.server.base_url),
            preset=preset_for_model("qwen3.5:4b"),
        )
        translator.translate(TranslationRequest("おはよう", "ja"))
        body = self.server.requests[0].body
        self.assertEqual(body["model"], "my-qwen")
        self.assertEqual(body["reasoning_effort"], "none")

    def test_background_reaches_only_generic_prompts(self) -> None:
        # v0.3 G5：本場資訊只給 generic 格式；HY-MT、Sakura 照官方範本（不收前文也不收它）
        info = "配信者：兎田ぺこら"
        for model, expected in (("qwen3.5:4b", True), ("hy-mt1.5-7b", False)):
            with self.subTest(model=model):
                self.server.requests.clear()
                self.server.script.append(completion("早安"))
                translator = OpenAICompatibleTranslator(
                    TranslatorConfig(model=model, base_url=self.server.base_url)
                )
                translator.translate(
                    TranslationRequest("おはよう", "ja", background=info)
                )
                text = json.dumps(self.server.requests[0].body, ensure_ascii=False)
                self.assertEqual(info in text, expected)

    def test_glossary_terms_present_in_source_go_into_the_prompt(self) -> None:
        self.server.script.extend([completion("謝謝超級留言"), completion("早安")])
        translator = OpenAICompatibleTranslator(
            TranslatorConfig(model="qwen3.5:9b", base_url=self.server.base_url),
            glossary=Glossary([GlossaryEntry("ぺこら", "佩克拉")]),
        )
        translator.translate(TranslationRequest("スパチャありがとう", "ja"))
        translator.translate(TranslationRequest("おはよう", "ja"))
        with_terms = self.server.requests[0].body["messages"][1]["content"]
        without = self.server.requests[1].body["messages"][1]["content"]
        self.assertIn("スパチャ → 超級留言", with_terms)
        self.assertNotIn("ぺこら", with_terms)
        self.assertNotIn("術語", without)

    def test_glossary_used_by_stream_and_absent_by_default(self) -> None:
        self.server.script.extend(
            [sse([chunk("推", finish="stop")]), sse([chunk("推", finish="stop")])]
        )
        list(
            OpenAICompatibleTranslator(
                TranslatorConfig(model="qwen3.5:9b", base_url=self.server.base_url),
                glossary=Glossary(),
            ).stream(TranslationRequest("推しが尊い", "ja", "en"))
        )
        list(
            self.make("qwen3.5:9b").stream(TranslationRequest("推しが尊い", "ja", "en"))
        )
        self.assertIn(
            "推し → oshi", self.server.requests[0].body["messages"][1]["content"]
        )
        self.assertNotIn(
            "Terminology", self.server.requests[1].body["messages"][1]["content"]
        )

    def test_think_tags_are_stripped(self) -> None:
        self.server.script.append(
            completion("<think>\nThe user wants...\n</think>\n\n早安")
        )
        self.assertEqual(
            self.make().translate(TranslationRequest("おはよう", "ja")), "早安"
        )

    def test_only_thinking_is_an_error(self) -> None:
        self.server.script.append(completion("<think>never finished"))
        with self.assertRaises(TranslationResponseError):
            self.make().translate(TranslationRequest("おはよう", "ja"))

    def test_simplified_output_converted_to_taiwan_traditional(self) -> None:
        self.server.script.append(completion("这个视频不错"))
        out = self.make(SAKURA).translate(TranslationRequest("この動画いいね", "ja"))
        self.assertEqual(out, "這個影片不錯")

    def test_conversion_can_be_disabled(self) -> None:
        self.server.script.append(completion("这个"))
        out = self.make(SAKURA, convert_script=False).translate(
            TranslationRequest("これ", "ja")
        )
        self.assertEqual(out, "这个")

    def test_non_chinese_target_not_converted(self) -> None:
        self.server.script.append(completion("Let's go"))
        out = self.make().translate(TranslationRequest("走吧", "zh", "en"))
        self.assertEqual(out, "Let's go")

    def test_truncated_by_max_tokens_returns_text_and_warns(self) -> None:
        self.server.script.append(completion("早安，今天", finish="length"))
        with self.assertLogs(client_module.logger, logging.WARNING):
            out = self.make().translate(TranslationRequest("おはよう", "ja"))
        self.assertEqual(out, "早安，今天")


class MalformedResponseTest(ClientTestCase):
    def check(self, action: Action) -> None:
        self.server.script.append(action)
        with self.assertRaises(TranslationResponseError):
            self.make().translate(TranslationRequest("おはよう", "ja"))
        self.assertEqual(len(self.server.requests), 1)  # 格式錯誤不重試

    def test_not_json(self) -> None:
        self.check(raw_response(b"<html>oops</html>", content_type="text/html"))

    def test_truncated_json(self) -> None:
        self.check(raw_response(b'{"choices": [{"message": '))

    def test_not_utf8(self) -> None:
        self.check(raw_response(b"\xff\xfe\x00"))

    def test_missing_choices(self) -> None:
        self.check(json_response({"id": "x"}))

    def test_empty_choices(self) -> None:
        self.check(json_response({"choices": []}))

    def test_null_content(self) -> None:
        self.check(completion(None))

    def test_non_string_content(self) -> None:
        self.check(json_response({"choices": [{"message": {"content": 42}}]}))

    def test_json_array(self) -> None:
        self.check(json_response([1, 2]))

    def test_oversized_body(self) -> None:
        with mock.patch.object(client_module, "MAX_RESPONSE_BYTES", 64):
            self.check(completion("早安" * 100))


class HttpErrorTest(ClientTestCase):
    def test_client_error_not_retried_and_reports_status(self) -> None:
        self.server.script.append(error(404, 'model "nope" not found'))
        with self.assertRaises(TranslationHTTPError) as ctx:
            self.make().translate(TranslationRequest("おはよう", "ja"))
        self.assertEqual(ctx.exception.status, 404)
        self.assertIn("not found", str(ctx.exception))
        self.assertEqual(len(self.server.requests), 1)
        self.assertEqual(self.sleeps, [])

    def test_error_message_is_truncated(self) -> None:
        self.server.script.append(raw_response(b"x" * 5000, 400, "text/plain"))
        with self.assertRaises(TranslationHTTPError) as ctx:
            self.make().translate(TranslationRequest("おはよう", "ja"))
        self.assertLess(len(str(ctx.exception)), 400)

    def test_server_error_retried_then_succeeds(self) -> None:
        self.server.script += [error(503, "loading model"), completion("早安")]
        out = self.make().translate(TranslationRequest("おはよう", "ja"))
        self.assertEqual(out, "早安")
        self.assertEqual(len(self.server.requests), 2)
        self.assertEqual(self.sleeps, [0.5])

    def test_server_error_gives_up_after_max_retries(self) -> None:
        self.server.script += [error(500, "boom")] * 3
        with self.assertRaises(TranslationHTTPError) as ctx:
            self.make().translate(TranslationRequest("おはよう", "ja"))
        self.assertEqual(ctx.exception.status, 500)
        self.assertEqual(len(self.server.requests), 3)
        self.assertEqual(self.sleeps, [0.5, 1.0])

    def test_zero_retries(self) -> None:
        self.server.script.append(error(502, "bad gateway"))
        with self.assertRaises(TranslationHTTPError):
            self.make(max_retries=0).translate(TranslationRequest("おはよう", "ja"))
        self.assertEqual(len(self.server.requests), 1)

    def test_retry_after_header_is_respected_and_capped(self) -> None:
        self.server.script += [
            error(429, "slow down", {"Retry-After": "3"}),
            error(429, "slow down", {"Retry-After": "999"}),
            completion("早安"),
        ]
        self.make().translate(TranslationRequest("おはよう", "ja"))
        self.assertEqual(self.sleeps, [3.0, client_module.MAX_RETRY_DELAY])

    def test_not_implemented_is_not_retried(self) -> None:
        self.server.script.append(error(501, "nope"))
        with self.assertRaises(TranslationHTTPError):
            self.make().translate(TranslationRequest("おはよう", "ja"))
        self.assertEqual(len(self.server.requests), 1)


class TimeoutAndConnectionTest(ClientTestCase):
    def test_https_uses_shared_context_and_keeps_hostname(self) -> None:
        context = mock.Mock(spec=ssl.SSLContext)
        translator = self.make(base_url="https://localhost:8443/v1")
        with (
            mock.patch.object(
                client_module, "create_https_context", create=True, return_value=context
            ),
            mock.patch.object(
                client_module.http.client, "HTTPSConnection"
            ) as connection,
        ):
            result = translator._connect()
        self.assertIs(result, connection.return_value)
        connection.assert_called_once_with(
            "localhost", 8443, timeout=2.0, context=context
        )
        connection.return_value.connect.assert_called_once_with()

    def test_context_creation_failure_keeps_the_translation_error_contract(
        self,
    ) -> None:
        error = ssl.SSLError("cannot load CA")
        translator = self.make(base_url="https://models.example/v1", max_retries=0)
        with (
            mock.patch.object(
                client_module, "create_https_context", create=True, side_effect=error
            ),
            mock.patch.object(
                client_module.http.client,
                "HTTPSConnection",
                side_effect=AssertionError("must not connect"),
            ),
            self.assertRaises(TranslationConnectionError) as raised,
        ):
            translator.translate(TranslationRequest("おはよう", "ja"))
        self.assertIs(raised.exception.__cause__, error)

    def test_connection_creation_failure_keeps_the_translation_error_contract(
        self,
    ) -> None:
        error = OSError("connection setup failed")
        translator = self.make(base_url="https://models.example/v1", max_retries=0)
        with (
            mock.patch.object(
                client_module,
                "create_https_context",
                create=True,
                return_value=mock.Mock(spec=ssl.SSLContext),
            ),
            mock.patch.object(
                client_module.http.client, "HTTPSConnection", side_effect=error
            ),
            self.assertRaises(TranslationConnectionError) as raised,
        ):
            translator.translate(TranslationRequest("おはよう", "ja"))
        self.assertIs(raised.exception.__cause__, error)

    def test_http_does_not_load_a_tls_context(self) -> None:
        self.server.script.append(completion("早安"))
        with mock.patch.object(
            client_module,
            "create_https_context",
            create=True,
            side_effect=ssl.SSLError("no CA"),
        ) as context:
            self.assertEqual(
                self.make().translate(TranslationRequest("おはよう", "ja")), "早安"
            )
        context.assert_not_called()

    def test_localhost_prefers_ipv4_and_keeps_host_header(self) -> None:
        # Windows 上 localhost 先解析成 ::1；伺服器只聽 IPv4 時，每次被拒要多等約 2 秒。
        port = self.server.base_url.split(":")[2].split("/")[0]
        self.server.script.append(completion("早安"))
        translator = self.make(base_url=f"http://localhost:{port}/v1")
        start = time.perf_counter()
        translator.translate(TranslationRequest("お", "ja"))
        self.assertLess(time.perf_counter() - start, 1.0)
        self.assertEqual(self.server.requests[0].headers["host"], f"localhost:{port}")

    def test_read_timeout_raises_without_retry(self) -> None:
        self.server.script.append(delayed(3.0, completion("早安")))
        with self.assertRaises(TranslationTimeoutError):
            self.make(read_timeout=0.2).translate(TranslationRequest("おはよう", "ja"))
        self.assertEqual(len(self.server.requests), 1)
        self.assertEqual(self.sleeps, [])

    def test_connection_refused_retries_then_raises(self) -> None:
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        translator = self.make(
            base_url=f"http://127.0.0.1:{port}/v1", connect_timeout=0.5, max_retries=1
        )
        with self.assertRaises(TranslationConnectionError):
            translator.translate(TranslationRequest("おはよう", "ja"))
        self.assertEqual(self.sleeps, [0.5])


class StreamTest(ClientTestCase):
    def test_yields_cumulative_translation(self) -> None:
        self.server.script.append(
            sse(
                [
                    chunk(content=""),
                    chunk("早"),
                    chunk("安"),
                    chunk("！", finish="stop"),
                ]
            )
        )
        parts = list(self.make().stream(TranslationRequest("おはよう！", "ja")))
        self.assertEqual(parts, ["早", "早安", "早安！"])
        body = self.server.requests[0].body
        self.assertIs(body["stream"], True)
        self.assertEqual(self.server.requests[0].headers["accept"], "text/event-stream")

    def test_reasoning_deltas_are_ignored(self) -> None:
        self.server.script.append(
            sse(
                [
                    chunk("", reasoning="Thinking"),
                    chunk("", reasoning="..."),
                    chunk("早安"),
                ]
            )
        )
        self.assertEqual(
            list(self.make().stream(TranslationRequest("おはよう", "ja"))), ["早安"]
        )

    def test_think_tags_split_across_chunks_never_shown(self) -> None:
        pieces = ["<thi", "nk>Let me ", "think</th", "ink>\n", "早", "安"]
        self.server.script.append(sse([chunk(p) for p in pieces]))
        parts = list(self.make().stream(TranslationRequest("おはよう", "ja")))
        self.assertEqual(parts, ["早", "早安"])

    def test_stream_converts_to_traditional(self) -> None:
        self.server.script.append(sse([chunk("这个"), chunk("视频")]))
        parts = list(self.make(SAKURA).stream(TranslationRequest("この動画", "ja")))
        self.assertEqual(parts[-1], "這個影片")
        self.assertTrue(all("这" not in p for p in parts))

    def test_ignores_comments_and_extra_fields(self) -> None:
        self.server.script.append(
            sse([chunk("早安")], raw_prefix=": keep-alive\n\nevent: message\nid: 1\n\n")
        )
        self.assertEqual(
            list(self.make().stream(TranslationRequest("お", "ja"))), ["早安"]
        )

    def test_usage_chunk_without_choices_is_ignored(self) -> None:
        usage = json.dumps({"choices": [], "usage": {"total_tokens": 3}})
        self.server.script.append(sse([chunk("早安"), usage]))
        self.assertEqual(
            list(self.make().stream(TranslationRequest("お", "ja"))), ["早安"]
        )

    def test_missing_done_but_finished_is_accepted(self) -> None:
        self.server.script.append(sse([chunk("早安", finish="stop")], done=False))
        self.assertEqual(
            list(self.make().stream(TranslationRequest("お", "ja"))), ["早安"]
        )

    def test_stream_cut_off_is_an_error(self) -> None:
        self.server.script.append(sse([chunk("早")], done=False))
        with self.assertRaises(TranslationResponseError):
            list(self.make().stream(TranslationRequest("お", "ja")))

    def test_error_event_raises(self) -> None:
        self.server.script.append(
            sse([json.dumps({"error": {"message": "model crashed"}})])
        )
        with self.assertRaises(TranslationResponseError) as ctx:
            list(self.make().stream(TranslationRequest("お", "ja")))
        self.assertIn("model crashed", str(ctx.exception))

    def test_malformed_event_raises(self) -> None:
        self.server.script.append(sse(["{not json"]))
        with self.assertRaises(TranslationResponseError):
            list(self.make().stream(TranslationRequest("お", "ja")))

    def test_empty_stream_raises(self) -> None:
        self.server.script.append(sse([chunk("", reasoning="only thinking")]))
        with self.assertRaises(TranslationResponseError):
            list(self.make().stream(TranslationRequest("お", "ja")))

    def test_retries_before_first_chunk(self) -> None:
        self.server.script += [error(503, "loading"), sse([chunk("早安")])]
        self.assertEqual(
            list(self.make().stream(TranslationRequest("お", "ja"))), ["早安"]
        )
        self.assertEqual(len(self.server.requests), 2)

    def test_read_timeout_mid_stream_raises_after_partial(self) -> None:
        self.server.script.append(sse([chunk("早"), chunk("安")], gap=3.0))
        parts = self.make(read_timeout=0.3).stream(TranslationRequest("お", "ja"))
        self.assertEqual(next(parts), "早")
        with self.assertRaises(TranslationTimeoutError):
            next(parts)
        self.assertEqual(len(self.server.requests), 1)

    def test_http_error_before_stream(self) -> None:
        self.server.script.append(error(400, "bad request"))
        with self.assertRaises(TranslationHTTPError):
            list(self.make().stream(TranslationRequest("お", "ja")))

    def test_closing_early_closes_connection(self) -> None:
        self.server.script.append(sse([chunk("早"), chunk("安")], gap=3.0))
        parts = self.make().stream(TranslationRequest("お", "ja"))
        self.assertEqual(next(parts), "早")
        with mock.patch.object(
            client_module.http.client.HTTPConnection, "close", autospec=True
        ) as close:
            parts.close()  # 即時字幕過時就丟掉：不能卡住等剩下的內容
        close.assert_called_once()


class ApiKeyTest(ClientTestCase):
    def test_no_header_when_env_unset_or_blank(self) -> None:
        self.server.script += [completion("早安"), completion("早安")]
        self.make().translate(TranslationRequest("お", "ja"))
        os.environ[KEY_ENV] = "   "
        self.make().translate(TranslationRequest("お", "ja"))
        for req in self.server.requests:
            self.assertNotIn("authorization", req.headers)

    def test_bearer_header_when_env_set(self) -> None:
        os.environ[KEY_ENV] = SECRET
        self.server.script.append(completion("早安"))
        self.make().translate(TranslationRequest("お", "ja"))
        self.assertEqual(
            self.server.requests[0].headers["authorization"], f"Bearer {SECRET}"
        )

    def test_default_env_name(self) -> None:
        self.assertEqual(
            TranslatorConfig(model="m").api_key_env, "KIKITORI_TRANSLATE_API_KEY"
        )

    def test_key_read_at_request_time(self) -> None:
        translator = self.make()
        os.environ[KEY_ENV] = SECRET
        self.server.script.append(completion("早安"))
        translator.translate(TranslationRequest("お", "ja"))
        self.assertIn("authorization", self.server.requests[0].headers)

    def test_key_never_logged_or_echoed(self) -> None:
        os.environ[KEY_ENV] = SECRET
        # 伺服器把金鑰原樣放進錯誤訊息（真的有服務這樣做），重試時也會寫 log。
        echo = error(500, f"invalid key {SECRET}")
        self.server.script += [echo, echo, echo]
        translator = self.make()
        with (
            self.assertLogs(client_module.logger, logging.DEBUG) as logs,
            self.assertRaises(TranslationHTTPError) as ctx,
        ):
            translator.translate(TranslationRequest("お", "ja"))
        self.assertNotIn(SECRET, "\n".join(logs.output))
        self.assertNotIn(SECRET, str(ctx.exception))
        self.assertNotIn(SECRET, repr(translator))
        self.assertNotIn(SECRET, repr(translator.config))

    def test_key_with_control_characters_rejected(self) -> None:
        os.environ[KEY_ENV] = "abc\r\nX-Evil: 1"
        with self.assertRaises(TranslationError) as ctx:
            self.make().translate(TranslationRequest("お", "ja"))
        self.assertNotIn("abc", str(ctx.exception))
        self.assertEqual(self.server.requests, [])


class ValidationTest(ClientTestCase):
    def test_invalid_requests_never_reach_server(self) -> None:
        translator = self.make()
        bad = [
            TranslationRequest("", "ja"),
            TranslationRequest("   ", "ja"),
            TranslationRequest("hej", "sv"),  # 不在語言清單內
            TranslationRequest("おはよう", "ja", "zh"),  # 譯文要分繁簡
            TranslationRequest("你好", "zh", "zh-TW"),  # 同一個 Whisper 語言
        ]
        for req in bad:
            with self.subTest(req=req):
                with self.assertRaises(InvalidRequestError):
                    translator.translate(req)
                with self.assertRaises(InvalidRequestError):
                    translator.stream(req)  # 驗證在呼叫時就發生，不必等迭代
        self.assertEqual(self.server.requests, [])

    def test_sakura_only_accepts_japanese_to_zh_tw(self) -> None:
        with self.assertRaises(InvalidRequestError):
            self.make(SAKURA).translate(TranslationRequest("hello", "en"))
        self.assertEqual(self.server.requests, [])

    def test_context_is_trimmed_in_prompt(self) -> None:
        self.server.script.append(completion("走吧"))
        self.make("qwen3.5:4b", max_context_lines=1).translate(
            TranslationRequest("行こう", "ja", context=("前の一", "前の二"))
        )
        content = self.server.requests[0].body["messages"][1]["content"]
        self.assertIn("前の二", content)
        self.assertNotIn("前の一", content)

    def test_context_dropped_for_models_without_context_support(self) -> None:
        self.server.script.append(completion("走吧"))
        self.make("hy-mt1.5-1.8b:latest").translate(
            TranslationRequest("行こう", "ja", context=("前の文",))
        )
        content = self.server.requests[0].body["messages"][0]["content"]
        self.assertNotIn("前の文", content)
        self.assertTrue(content.startswith("将以下文本翻译为繁体中文"))


class PrefillTest(ClientTestCase):
    """T4：已確定的譯文前綴當 assistant prefill，模型只生成後面的部分。"""

    def test_prefix_is_sent_as_the_last_assistant_message(self) -> None:
        self.server.script.append(completion("的直播！"))
        out = self.make("qwen3.5:4b").translate(
            TranslationRequest("今日も配信だよ", "ja", prefix="今天也是")
        )
        self.assertEqual(out, "今天也是的直播！")
        messages = self.server.requests[0].body["messages"]
        self.assertEqual(messages[-1], {"role": "assistant", "content": "今天也是"})
        self.assertEqual(messages[-2]["role"], "user")

    def test_stream_yields_the_prefix_plus_the_continuation(self) -> None:
        self.server.script.append(sse([chunk("的"), chunk("直播！", finish="stop")]))
        parts = list(
            self.make("qwen3.5:4b").stream(
                TranslationRequest("今日も配信だよ", "ja", prefix="今天也是")
            )
        )
        self.assertEqual(parts, ["今天也是的", "今天也是的直播！"])

    def test_trailing_space_of_an_english_prefix(self) -> None:
        # Ollama 的 renderer 會 TrimSpace：送出去的前綴不帶結尾空白，接回來時以模型看到的
        # 前綴為準（模型會自己生成開頭的空白），不會變成兩個空白或黏在一起
        self.server.script.append(completion(" stream today!"))
        out = self.make("qwen3.5:4b").translate(
            TranslationRequest("今日も配信", "ja", "en", prefix="Another ")
        )
        self.assertEqual(out, "Another stream today!")
        last = self.server.requests[0].body["messages"][-1]
        self.assertEqual(last["content"], "Another")

    def test_finished_prefix_without_new_tokens(self) -> None:
        self.server.script.append(sse([chunk(finish="stop")]))
        parts = list(
            self.make("qwen3.5:4b").stream(
                TranslationRequest("おはよう", "ja", prefix="早安")
            )
        )
        self.assertEqual(parts, ["早安"])

    def test_official_templates_ignore_the_prefix(self) -> None:
        # HY-MT／Sakura 的官方範本只有一則 user：不 prefill，整句從頭生成
        self.server.script.append(completion("早安"))
        out = self.make().translate(TranslationRequest("おはよう", "ja", prefix="早"))
        self.assertEqual(out, "早安")
        roles = [m["role"] for m in self.server.requests[0].body["messages"]]
        self.assertNotIn("assistant", roles)

    def test_blank_prefix_is_not_sent(self) -> None:
        self.server.script.append(completion("早安"))
        self.make("qwen3.5:4b").translate(
            TranslationRequest("おはよう", "ja", prefix="  ")
        )
        roles = [m["role"] for m in self.server.requests[0].body["messages"]]
        self.assertEqual(roles, ["system", "user"])


class KeepAliveTest(ClientTestCase):
    """T1：設定了 `keep_alive` 才送（Ollama 擴充欄位）；伺服器明確拒絕時不帶它重送。"""

    def test_not_sent_by_default(self) -> None:
        self.server.script.append(completion("早安"))
        self.make().translate(TranslationRequest("おはよう", "ja"))
        self.assertNotIn("keep_alive", self.server.requests[0].body)

    def test_sent_in_translate_and_stream(self) -> None:
        self.server.script += [
            completion("早安"),
            sse([chunk("早"), chunk("安", finish="stop")]),
        ]
        translator = self.make(keep_alive="30m")
        translator.translate(TranslationRequest("おはよう", "ja"))
        list(translator.stream(TranslationRequest("おはよう", "ja")))
        self.assertEqual(
            [r.body["keep_alive"] for r in self.server.requests], ["30m", "30m"]
        )

    def test_rejected_field_is_dropped_and_retried_once(self) -> None:
        # 嚴格的相容伺服器可能拒絕不認得的欄位：不能因此讓每句翻譯都失敗
        self.server.script += [
            error(400, "Unrecognized request argument supplied: keep_alive"),
            completion("早安"),
        ]
        out = self.make(keep_alive="30m").translate(
            TranslationRequest("おはよう", "ja")
        )
        self.assertEqual(out, "早安")
        first, second = self.server.requests
        self.assertEqual(first.body["keep_alive"], "30m")
        self.assertNotIn("keep_alive", second.body)
        self.assertEqual(self.sleeps, [])

    def test_stream_rejected_field_is_dropped(self) -> None:
        self.server.script += [
            error(422, "extra fields not permitted: keep_alive"),
            sse([chunk("早安", finish="stop")]),
        ]
        parts = list(
            self.make(keep_alive="30m").stream(TranslationRequest("おはよう", "ja"))
        )
        self.assertEqual(parts, ["早安"])
        self.assertNotIn("keep_alive", self.server.requests[1].body)

    def test_rejected_field_is_remembered_by_the_client(self) -> None:
        # 被拒一次後這個 client 不再送：否則每句翻譯都要多一趟被拒的請求
        self.server.script += [
            error(400, "Unrecognized request argument supplied: keep_alive"),
            completion("早安"),
            completion("晚安"),
            sse([chunk("午安", finish="stop")]),
        ]
        translator = self.make(keep_alive="30m")
        translator.translate(TranslationRequest("おはよう", "ja"))
        self.assertEqual(
            translator.translate(TranslationRequest("こんばんは", "ja")), "晚安"
        )
        self.assertEqual(
            list(translator.stream(TranslationRequest("こんにちは", "ja"))), ["午安"]
        )
        self.assertEqual(len(self.server.requests), 4)
        for request in self.server.requests[1:]:
            self.assertNotIn("keep_alive", request.body)
        # 另一個 client（例如改了設定後重建）重新嘗試
        self.server.script.append(completion("早安"))
        self.make(keep_alive="30m").translate(TranslationRequest("おはよう", "ja"))
        self.assertEqual(self.server.requests[-1].body["keep_alive"], "30m")

    def test_other_client_errors_are_not_retried(self) -> None:
        self.server.script.append(error(400, "bad request"))
        with self.assertRaises(TranslationHTTPError):
            self.make(keep_alive="30m").translate(TranslationRequest("おはよう", "ja"))
        self.assertEqual(len(self.server.requests), 1)

    def test_config_validation(self) -> None:
        for good in ("30m", "1h", "45s", "0", "-1", "300"):
            with self.subTest(good=good):
                TranslatorConfig(model="m", keep_alive=good)
        for bad in ("", "30 m", "30m\n", "forever", "1d", "-5m", 30, True, "9" * 20):
            with self.subTest(bad=bad), self.assertRaises((ValueError, TypeError)):
                TranslatorConfig(model="m", keep_alive=bad)  # type: ignore[arg-type]


def native_reply(content: str | None, done_reason: str = "stop") -> Action:
    """Ollama 原生 `/api/chat` 的非串流回應（格式取自本機 Ollama 0.40.22）。"""
    return json_response(
        {
            "model": "qwen3.5:4b",
            "message": {"role": "assistant", "content": content},
            "done": True,
            "done_reason": done_reason,
            "prompt_eval_count": 22,
        }
    )


def native_line(content: str = "", done_reason: str | None = None) -> dict[str, Any]:
    """原生串流的一行；`done_reason` 不是 None 時是最後一行（done: true）。"""
    line: dict[str, Any] = {
        "model": "qwen3.5:4b",
        "message": {"role": "assistant", "content": content},
        "done": done_reason is not None,
    }
    if done_reason is not None:
        line["done_reason"] = done_reason
    return line


def ndjson(lines: list[Any]) -> Action:
    """以 NDJSON 串流送出每一行（Ollama 原生串流；Content-Type 照實際的 application/x-ndjson）。"""

    def act(h: _Handler) -> None:
        h.send_response(200)
        h.send_header("Content-Type", "application/x-ndjson")
        h.end_headers()
        for line in lines:
            text = line if isinstance(line, str) else json.dumps(line)
            h.wfile.write(text.encode() + b"\n")
            h.wfile.flush()

    return act


def not_found_page() -> Action:
    """不是 Ollama 的伺服器對 `/api/chat` 的回應（也是 Ollama 自己對未知路徑的回應）。"""
    return raw_response(b"404 page not found", 404, "text/plain")


class OllamaNativeTest(ClientTestCase):
    """`api="ollama"`：送 Ollama 原生 `/api/chat`，每個請求帶 `num_ctx`。

    OpenAI 相容的 `/v1` 端點不能設定 context 長度，Ollama 會依顯示記憶體自己決定（48 GiB 以上
    256k；本機實測 qwen3.5:4b 在 256k 佔 14.3 GB，4k 只佔 3.1 GB），在 GB10 這類大記憶體主機上
    翻譯模型一載入就佔掉十幾 GB。
    """

    def make_native(
        self, model: str = "qwen3.5:4b", **overrides: Any
    ) -> OpenAICompatibleTranslator:
        settings: dict[str, Any] = {"api": "ollama", "num_ctx": 8192}
        settings.update(overrides)
        return self.make(model, **settings)

    def test_translate_uses_the_native_chat_endpoint_with_num_ctx(self) -> None:
        self.server.script.append(native_reply("  「早安」 "))
        out = self.make_native(keep_alive="30m").translate(
            TranslationRequest("おはよう", "ja")
        )
        self.assertEqual(out, "早安")
        (req,) = self.server.requests
        self.assertEqual(req.path, "/api/chat")
        self.assertEqual(req.headers["accept"], "application/json")
        body = req.body
        self.assertEqual(body["model"], "qwen3.5:4b")
        self.assertIs(body["stream"], False)
        self.assertEqual(body["messages"][0]["role"], "system")
        self.assertIn("おはよう", body["messages"][-1]["content"])
        # 取樣參數都在 options；max_tokens 是 num_predict；reasoning_effort="none" 是 think: false
        self.assertEqual(
            body["options"],
            {
                "num_ctx": 8192,
                "num_predict": 256,
                "temperature": 0.0,
                "top_p": 0.8,
                "presence_penalty": 1.5,
            },
        )
        self.assertIs(body["think"], False)
        self.assertEqual(body["keep_alive"], "30m")
        for openai_only in ("max_tokens", "temperature", "reasoning_effort", "top_p"):
            self.assertNotIn(openai_only, body)

    def test_models_without_a_thinking_switch_do_not_send_think(self) -> None:
        self.server.script.append(native_reply("早安"))
        self.make_native("hy-mt1.5-7b:latest").translate(
            TranslationRequest("おはよう", "ja")
        )
        body = self.server.requests[0].body
        self.assertNotIn("think", body)
        self.assertEqual(body["options"]["temperature"], 0.0)
        self.assertNotIn("presence_penalty", body["options"])

    def test_temperature_override_and_numeric_keep_alive(self) -> None:
        self.server.script.append(native_reply("早安"))
        self.make_native(temperature=0.1, keep_alive="-1").translate(
            TranslationRequest("おはよう", "ja")
        )
        body = self.server.requests[0].body
        self.assertEqual(body["options"]["temperature"], 0.1)
        self.assertEqual(body["keep_alive"], -1)

    def test_truncated_reply_returns_text_and_warns(self) -> None:
        self.server.script.append(native_reply("早安，大家", done_reason="length"))
        with self.assertLogs(client_module.logger, logging.WARNING):
            out = self.make_native().translate(TranslationRequest("おはよう", "ja"))
        self.assertEqual(out, "早安，大家")

    def test_malformed_replies_are_response_errors(self) -> None:
        for action in (
            raw_response(b"not json"),
            json_response([]),
            json_response({"done": True}),
            json_response({"message": {"role": "assistant", "content": 3}}),
            native_reply(""),
        ):
            with self.subTest():
                self.server.script.append(action)
                with self.assertRaises(TranslationResponseError):
                    self.make_native().translate(TranslationRequest("おはよう", "ja"))

    def test_stream_yields_cumulative_translation(self) -> None:
        self.server.script.append(
            ndjson([native_line("早"), native_line("安"), native_line("", "stop")])
        )
        parts = list(self.make_native().stream(TranslationRequest("おはよう", "ja")))
        self.assertEqual(parts, ["早", "早安"])
        req = self.server.requests[0]
        self.assertEqual(req.path, "/api/chat")
        self.assertIs(req.body["stream"], True)
        self.assertEqual(req.headers["accept"], "application/x-ndjson")
        self.assertEqual(req.body["options"]["num_ctx"], 8192)

    def test_stream_ignores_thinking_and_blank_lines(self) -> None:
        thinking = native_line()
        thinking["message"]["thinking"] = "Let me think"
        self.server.script.append(
            ndjson([thinking, "", native_line("早安"), native_line("", "stop")])
        )
        parts = list(self.make_native().stream(TranslationRequest("おはよう", "ja")))
        self.assertEqual(parts, ["早安"])

    def test_stream_truncated_warns(self) -> None:
        self.server.script.append(
            ndjson([native_line("早安，"), native_line("", "length")])
        )
        with self.assertLogs(client_module.logger, logging.WARNING):
            parts = list(
                self.make_native().stream(TranslationRequest("おはよう", "ja"))
            )
        self.assertEqual(parts, ["早安，"])

    def test_stream_errors(self) -> None:
        cases: list[tuple[str, Action]] = [
            ("cut off", ndjson([native_line("早")])),
            ("error line", ndjson([native_line("早"), {"error": "model crashed"}])),
            ("not json", ndjson(["{broken"])),
            ("not an object", ndjson([[1, 2]])),
            ("bad content", ndjson([{"message": {"content": 1}, "done": False}])),
            ("empty", ndjson([native_line("", "stop")])),
        ]
        for name, action in cases:
            with self.subTest(name):
                self.server.script.append(action)
                with self.assertRaises(TranslationResponseError):
                    list(
                        self.make_native().stream(TranslationRequest("おはよう", "ja"))
                    )

    def test_stream_error_line_is_redacted(self) -> None:
        os.environ[KEY_ENV] = SECRET
        self.server.script.append(ndjson([{"error": f"bad key {SECRET}"}]))
        with self.assertRaises(TranslationResponseError) as ctx:
            list(self.make_native().stream(TranslationRequest("おはよう", "ja")))
        self.assertNotIn(SECRET, str(ctx.exception))

    def test_prefill_continues_the_prefix(self) -> None:
        # 原生 /api/chat 最後一則是 assistant 時接著寫（本機 Ollama 實測），回應只有後半段
        self.server.script += [
            native_reply("的直播！"),
            ndjson([native_line("的"), native_line("直播！"), native_line("", "stop")]),
        ]
        translator = self.make_native()
        request = TranslationRequest("今日も配信だよ", "ja", prefix="今天也是")
        self.assertEqual(translator.translate(request), "今天也是的直播！")
        self.assertEqual(
            list(translator.stream(request)), ["今天也是的", "今天也是的直播！"]
        )
        messages = self.server.requests[0].body["messages"]
        self.assertEqual(messages[-1], {"role": "assistant", "content": "今天也是"})

    def test_path_prefix_of_a_reverse_proxy_is_kept(self) -> None:
        cases = {
            self.server.base_url.removesuffix("/v1") + "/ollama/v1": "/ollama/api/chat",
            self.server.base_url.removesuffix("/v1"): "/api/chat",
            self.server.base_url + "/": "/api/chat",
        }
        for base_url, path in cases.items():
            with self.subTest(base_url=base_url):
                self.server.script.append(native_reply("早安"))
                self.make_native(base_url=base_url).translate(
                    TranslationRequest("おはよう", "ja")
                )
                self.assertEqual(self.server.requests[-1].path, path)

    def test_server_errors_are_retried_on_the_native_endpoint(self) -> None:
        self.server.script += [error(503, "loading model"), native_reply("早安")]
        out = self.make_native().translate(TranslationRequest("おはよう", "ja"))
        self.assertEqual(out, "早安")
        self.assertEqual(
            [r.path for r in self.server.requests], ["/api/chat", "/api/chat"]
        )


class OllamaFallbackTest(ClientTestCase):
    """本機的翻譯伺服器不一定是 Ollama（LM Studio、llama.cpp 等沒有 `/api/chat`）：原生端點
    回 404／405 時改用 OpenAI 相容端點重送；那次成功才記住之後都走 `/v1`。"""

    def make_native(self, **overrides: Any) -> OpenAICompatibleTranslator:
        return self.make("qwen3.5:4b", api="ollama", num_ctx=8192, **overrides)

    def test_not_ollama_falls_back_and_is_remembered(self) -> None:
        self.server.script += [
            not_found_page(),
            completion("早安"),
            completion("晚安"),
            sse([chunk("午安", finish="stop")]),
        ]
        translator = self.make_native(keep_alive="30m")
        with self.assertLogs(client_module.logger, logging.INFO) as logs:
            self.assertEqual(
                translator.translate(TranslationRequest("おはよう", "ja")), "早安"
            )
        self.assertIn("/api/chat", "\n".join(logs.output))
        self.assertEqual(
            translator.translate(TranslationRequest("こんばんは", "ja")), "晚安"
        )
        self.assertEqual(
            list(translator.stream(TranslationRequest("こんにちは", "ja"))), ["午安"]
        )
        paths = [r.path for r in self.server.requests]
        self.assertEqual(
            paths,
            [
                "/api/chat",
                "/v1/chat/completions",
                "/v1/chat/completions",
                "/v1/chat/completions",
            ],
        )
        fallback = self.server.requests[1].body
        self.assertEqual(fallback["max_tokens"], 256)
        self.assertEqual(fallback["reasoning_effort"], "none")
        self.assertEqual(fallback["keep_alive"], "30m")
        self.assertNotIn("options", fallback)
        self.assertEqual(self.sleeps, [])

    def test_stream_falls_back_too(self) -> None:
        self.server.script += [
            raw_response(b"", 405, "text/plain"),
            sse([chunk("早"), chunk("安", finish="stop")]),
        ]
        parts = list(self.make_native().stream(TranslationRequest("おはよう", "ja")))
        self.assertEqual(parts, ["早", "早安"])
        self.assertEqual(
            [r.path for r in self.server.requests],
            ["/api/chat", "/v1/chat/completions"],
        )

    def test_missing_model_is_not_mistaken_for_another_server(self) -> None:
        # Ollama 對沒安裝的模型也回 404：/v1 同樣失敗，所以不記住；裝好之後仍走原生端點
        self.server.script += [
            error(404, "model 'qwen3.5:4b' not found"),
            error(404, "model 'qwen3.5:4b' not found"),
            native_reply("早安"),
        ]
        translator = self.make_native()
        with self.assertRaises(TranslationHTTPError) as ctx:
            translator.translate(TranslationRequest("おはよう", "ja"))
        self.assertEqual(ctx.exception.status, 404)
        self.assertEqual(
            translator.translate(TranslationRequest("おはよう", "ja")), "早安"
        )
        self.assertEqual(
            [r.path for r in self.server.requests],
            ["/api/chat", "/v1/chat/completions", "/api/chat"],
        )

    def test_other_client_errors_do_not_fall_back(self) -> None:
        self.server.script.append(error(400, "invalid options"))
        with self.assertRaises(TranslationHTTPError):
            self.make_native().translate(TranslationRequest("おはよう", "ja"))
        self.assertEqual(len(self.server.requests), 1)

    def test_openai_api_never_touches_the_native_endpoint(self) -> None:
        self.server.script.append(completion("早安"))
        self.make("qwen3.5:4b").translate(TranslationRequest("おはよう", "ja"))
        self.assertEqual(self.server.requests[0].path, "/v1/chat/completions")
        self.assertNotIn("options", self.server.requests[0].body)


class ConfigValidationTest(unittest.TestCase):
    def test_api_and_num_ctx(self) -> None:
        TranslatorConfig(model="m")
        TranslatorConfig(model="m", api="ollama")
        for good in (512, 8192, 262144):
            with self.subTest(good=good):
                TranslatorConfig(model="m", api="ollama", num_ctx=good)
        bad: list[dict[str, Any]] = [
            {"api": "anthropic"},
            {"api": None},
            {"api": "ollama", "num_ctx": 0},
            {"api": "ollama", "num_ctx": 511},
            {"api": "ollama", "num_ctx": 262145},
            {"api": "ollama", "num_ctx": 8192.0},
            {"api": "ollama", "num_ctx": True},
            # OpenAI 相容端點沒有這個欄位：設了也不會生效，不能讓呼叫端以為有
            {"api": "openai", "num_ctx": 8192},
        ]
        for kwargs in bad:
            with (
                self.subTest(kwargs=kwargs),
                self.assertRaises((ValueError, TypeError)),
            ):
                TranslatorConfig(model="m", **kwargs)

    def test_rejects_bad_values(self) -> None:
        bad: list[dict[str, Any]] = [
            {"model": ""},
            {"model": "m\n"},
            {"model": "m", "base_url": "ftp://host/v1"},
            {"model": "m", "base_url": "http:///v1"},
            {"model": "m", "base_url": "localhost:11434"},
            {"model": "m", "base_url": "http://h:99999/v1"},
            {"model": "m", "base_url": "http://h/v1?x=1"},
            {"model": "m", "api_key_env": "1BAD"},
            {"model": "m", "api_key_env": "HAS SPACE"},
            {"model": "m", "temperature": -0.1},
            {"model": "m", "temperature": float("nan")},
            {"model": "m", "connect_timeout": 0},
            {"model": "m", "read_timeout": float("inf")},
            {"model": "m", "max_retries": -1},
            {"model": "m", "max_retries": True},
            {"model": "m", "max_retries": 1.5},
            {"model": "m", "retry_backoff": -1},
            {"model": "m", "max_tokens": 0},
            {"model": "m", "max_context_lines": -1},
            {"model": "m", "convert_script": "yes"},
        ]
        for kwargs in bad:
            with (
                self.subTest(kwargs=kwargs),
                self.assertRaises((ValueError, TypeError)),
            ):
                TranslatorConfig(**kwargs)

    def test_credentials_in_the_url_are_redacted(self) -> None:
        for url in ("http://kiki:s3cret@h:99999/v1", "ftp://kiki:s3cret@h/v1"):
            with self.subTest(url=url[:6]), self.assertRaises(ValueError) as ctx:
                TranslatorConfig(model="m", base_url=url)
            self.assertNotIn("s3cret", str(ctx.exception))
        translator = OpenAICompatibleTranslator(
            TranslatorConfig(model="m", base_url="http://kiki:s3cret@localhost:1/v1")
        )
        self.assertNotIn("s3cret", repr(translator))

    def test_accepts_https_and_custom_port(self) -> None:
        cfg = TranslatorConfig(model="m", base_url="https://api.example.com:8443/v1/")
        self.assertEqual(cfg.base_url, "https://api.example.com:8443/v1/")


if __name__ == "__main__":
    unittest.main()
