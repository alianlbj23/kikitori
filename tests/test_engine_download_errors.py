"""下載失敗的錯誤代碼（`download_progress.code`）與 `models.cancel_download`。

分類只看例外的類別與 errno（以及 Ollama 回報磁碟不足的固定字樣），不看翻譯過的訊息；
引擎端的整合用 `test_engine_models.py` 的同行程引擎（假服務、可停住的下載）。
"""

import errno
import http.client
import ssl
import threading
import unittest
import urllib.error
from unittest import mock

from kikitori.asr.download import (
    DownloadCancelledError,
    InsufficientDiskSpaceError,
    ModelDownloadError,
    ModelIntegrityError,
)
from kikitori.engine.download_errors import (
    DOWNLOAD_ERROR_CODES,
    classify_download_error,
)
from kikitori.hardware.ollama import (
    OllamaUnreachableError,
    PullCancelledError,
    PullError,
)
from tests.test_engine_models import WAIT, EngineCase


class _WinDiskFull(OSError):
    """Windows 的 ERROR_DISK_FULL（winerror 112）；其他平台建不出帶 winerror 的 OSError。"""

    winerror = 112


def _chained(outer: BaseException, cause: BaseException) -> BaseException:
    outer.__cause__ = cause
    return outer


class ClassifyDownloadErrorTest(unittest.TestCase):
    def test_codes_are_the_documented_six(self) -> None:
        self.assertEqual(
            DOWNLOAD_ERROR_CODES,
            ("network", "integrity", "disk_full", "cancelled", "tls", "other"),
        )

    def test_cancelled(self) -> None:
        self.assertEqual(
            classify_download_error(DownloadCancelledError("x")), "cancelled"
        )
        self.assertEqual(classify_download_error(PullCancelledError("x")), "cancelled")
        # 取消旗標已設定時，不論例外是什麼（假服務丟 RuntimeError）
        self.assertEqual(
            classify_download_error(RuntimeError("stop"), cancelled=True), "cancelled"
        )

    def test_integrity(self) -> None:
        self.assertEqual(
            classify_download_error(ModelIntegrityError("sha mismatch")), "integrity"
        )

    def test_disk_full(self) -> None:
        self.assertEqual(
            classify_download_error(InsufficientDiskSpaceError("need 3")), "disk_full"
        )
        self.assertEqual(
            classify_download_error(OSError(errno.ENOSPC, "No space left on device")),
            "disk_full",
        )
        self.assertEqual(classify_download_error(_WinDiskFull("full")), "disk_full")
        # 寫入時的 OSError 被包起來也認得（看 __cause__）
        wrapped = _chained(
            RuntimeError("extract failed"), OSError(errno.ENOSPC, "No space")
        )
        self.assertEqual(classify_download_error(wrapped), "disk_full")
        # Ollama 自己的磁碟不足只能從它回的文字看出來
        self.assertEqual(
            classify_download_error(
                PullError("Ollama: write /models/blob: no space left on device")
            ),
            "disk_full",
        )
        self.assertEqual(
            classify_download_error(
                PullError("Ollama: There is not enough space on the disk.")
            ),
            "disk_full",
        )

    def test_network(self) -> None:
        for exc in (
            ModelDownloadError("HTTP 503 for https://huggingface.co/x"),
            OllamaUnreachableError("no response"),
            ConnectionResetError("reset"),
            TimeoutError("timed out"),
            urllib.error.URLError("dns"),
            http.client.IncompleteRead(b""),
            _chained(RuntimeError("fetch"), ConnectionAbortedError("aborted")),
        ):
            with self.subTest(exc=exc):
                self.assertEqual(classify_download_error(exc), "network")

    def test_other(self) -> None:
        for exc in (
            RuntimeError("boom"),
            PermissionError(errno.EACCES, "denied"),
            PullError("Ollama: pull model manifest: file does not exist"),
            ValueError("bad"),
        ):
            with self.subTest(exc=exc):
                self.assertEqual(classify_download_error(exc), "other")

    def test_tls_errors_direct_and_wrapped(self) -> None:
        cert = ssl.SSLCertVerificationError(1, "certificate verify failed")
        for exc in (
            cert,
            ssl.SSLError(1, "handshake failed"),
            urllib.error.URLError(cert),
            _chained(ModelDownloadError("cannot connect"), urllib.error.URLError(cert)),
            _chained(OllamaUnreachableError("cannot connect"), cert),
        ):
            with self.subTest(exc=exc):
                self.assertEqual(classify_download_error(exc), "tls")

    def test_tls_context_and_explicit_cause(self) -> None:
        exc = ModelDownloadError("cannot connect")
        exc.__context__ = ssl.SSLError(1, "handshake failed")
        self.assertEqual(classify_download_error(exc), "tls")
        # 明確的 cause 取代處理途中無關的 context。
        exc.__cause__ = ConnectionResetError("reset")
        self.assertEqual(classify_download_error(exc), "network")

    def test_suppressed_tls_context_is_ignored(self) -> None:
        exc = ModelDownloadError("HTTP 503")
        exc.__context__ = ssl.SSLError(1, "unrelated handshake")
        exc.__suppress_context__ = True
        self.assertEqual(classify_download_error(exc), "network")

    def test_tls_does_not_override_actionable_failures(self) -> None:
        for exc, expected in (
            (DownloadCancelledError("stop"), "cancelled"),
            (PullCancelledError("stop"), "cancelled"),
            (OSError(errno.ENOSPC, "full"), "disk_full"),
            (ModelIntegrityError("hash mismatch"), "integrity"),
        ):
            with self.subTest(expected=expected):
                exc.__cause__ = ssl.SSLError(1, "handshake failed")
                self.assertEqual(classify_download_error(exc), expected)
        self.assertEqual(
            classify_download_error(ssl.SSLError(1, "failed"), cancelled=True),
            "cancelled",
        )

    def test_url_reason_text_is_not_guessed_as_tls(self) -> None:
        self.assertEqual(
            classify_download_error(urllib.error.URLError("CERTIFICATE_VERIFY_FAILED")),
            "network",
        )
        self.assertEqual(
            classify_download_error(RuntimeError("SSLError: handshake failed")),
            "other",
        )

    def test_url_reason_is_checked_even_with_a_separate_cause(self) -> None:
        exc = urllib.error.URLError(ssl.SSLError(1, "handshake failed"))
        exc.__cause__ = RuntimeError("wrapper")
        exc.__cause__.__cause__ = exc
        self.assertEqual(classify_download_error(exc), "tls")

    def test_cyclic_url_reason_terminates(self) -> None:
        exc = urllib.error.URLError("placeholder")
        exc.reason = exc
        self.assertEqual(classify_download_error(exc), "network")

    def test_exception_traversal_has_a_total_bound(self) -> None:
        exc: BaseException = ssl.SSLError(1, "outside traversal bound")
        for _ in range(20):
            exc = _chained(RuntimeError("wrapper"), exc)
        self.assertEqual(classify_download_error(exc), "other")

    def test_suppressed_context_is_not_a_cause(self) -> None:
        # `raise … from None`：處理途中無關的例外不影響分類
        exc = ModelDownloadError("HTTP 503")
        exc.__context__ = OSError(errno.ENOSPC, "No space")
        exc.__suppress_context__ = True
        self.assertEqual(classify_download_error(exc), "network")

    def test_cyclic_chain_terminates(self) -> None:
        a = RuntimeError("a")
        b = RuntimeError("b")
        a.__context__ = b
        b.__context__ = a
        self.assertEqual(classify_download_error(a), "other")


def _progress(name: str, model: str) -> object:
    def match(m: dict[str, object]) -> bool:
        data = m.get("data")
        return (
            m.get("event") == name
            and isinstance(data, dict)
            and data.get("model") == model
            and data.get("state") in ("done", "error")
        )

    return match


class DownloadProgressCodeTest(EngineCase):
    def test_tls_failure_reports_code_and_preserves_details(self) -> None:
        cert = ssl.SSLCertVerificationError(1, "certificate verify failed")
        error = _chained(
            ModelDownloadError(f"cannot connect: {cert}"), urllib.error.URLError(cert)
        )
        self.downloads.release.set()
        with (
            mock.patch.object(self.downloads.catalog, "download", side_effect=error),
            self.assertLogs("kikitori.engine.server", "ERROR"),
        ):
            self.request("models.download", {"model": "fake-missing"})
            final = self.sink.wait(_progress("download_progress", "fake-missing"))  # type: ignore[arg-type]
        self.assertEqual(final["data"]["state"], "error")
        self.assertEqual(final["data"]["code"], "tls")
        self.assertEqual(final["data"]["error"], f"ModelDownloadError: {error}")

    def test_failed_download_reports_a_code(self) -> None:
        self.downloads.release.set()
        self.request("models.download", {"model": "fake-broken"})
        final = self.sink.wait(_progress("download_progress", "fake-broken"))  # type: ignore[arg-type]
        self.assertEqual(final["data"]["state"], "error")
        self.assertEqual(final["data"]["code"], "network")
        self.assertIn("simulated network failure", final["data"]["error"])

    def test_progress_and_done_have_no_code(self) -> None:
        self.downloads.release.set()
        self.request("models.download", {"model": "fake-missing"})
        self.sink.wait(_progress("download_progress", "fake-missing"))  # type: ignore[arg-type]
        events = [
            m["data"]
            for m in self.sink.messages
            if m.get("event") == "download_progress"
        ]
        self.assertTrue(events)
        for data in events:
            self.assertIn("code", data)
            self.assertIsNone(data["code"])


class CancelDownloadTest(EngineCase):
    def test_cancels_a_running_download(self) -> None:
        self.request("models.download", {"model": "fake-missing"})
        self.assertTrue(self.downloads.entered.wait(WAIT))
        response = self.request(
            "models.cancel_download", {"model": "fake-missing", "kind": "asr"}
        )
        self.assertEqual(
            response["result"], {"model": "fake-missing", "cancelled": True}
        )
        self.downloads.release.set()
        final = self.sink.wait(_progress("download_progress", "fake-missing"))  # type: ignore[arg-type]
        self.assertEqual(final["data"]["state"], "error")
        self.assertEqual(final["data"]["code"], "cancelled")
        # 取消後可以再下載（登記已撤銷）
        self.assertIn(
            "result", self.request("models.download", {"model": "fake-missing"})
        )

    def test_kind_is_optional(self) -> None:
        self.request("models.download", {"model": "fake-missing"})
        self.assertTrue(self.downloads.entered.wait(WAIT))
        response = self.request("models.cancel_download", {"model": "fake-missing"})
        self.assertTrue(response["result"]["cancelled"])
        self.downloads.release.set()

    def test_nothing_to_cancel_is_not_an_error(self) -> None:
        # 下載剛好結束時 UI 的取消會晚一步：回 cancelled false，不是錯誤
        response = self.request("models.cancel_download", {"model": "small"})
        self.assertEqual(response["result"], {"model": "small", "cancelled": False})
        # 種類不同的同名下載不受影響
        self.request("models.download", {"model": "fake-missing"})
        self.assertTrue(self.downloads.entered.wait(WAIT))
        response = self.request(
            "models.cancel_download", {"model": "fake-missing", "kind": "translation"}
        )
        self.assertFalse(response["result"]["cancelled"])
        self.downloads.release.set()

    def test_invalid_params(self) -> None:
        for params in (
            {},
            {"model": ""},
            {"model": 3},
            {"model": "x" * 300},
            {"model": "small", "kind": "video"},
            {"model": "small", "extra": True},
        ):
            with self.subTest(params=params):
                self.assertError(
                    self.request("models.cancel_download", params), "invalid_params"
                )

    def test_cancel_event_is_not_set_by_other_downloads(self) -> None:
        # 只取消指定的那一個
        cancelled: list[threading.Event] = []
        self.request("models.download", {"model": "fake-missing"})
        self.assertTrue(self.downloads.entered.wait(WAIT))
        with self.server._downloads_lock:
            for (kind, model), download in self.server._downloads.items():
                if (kind, model) != ("asr", "fake-missing"):
                    cancelled.append(download.cancel)
        self.request("models.cancel_download", {"model": "other"})
        self.assertFalse(any(e.is_set() for e in cancelled))
        with self.server._downloads_lock:
            self.assertFalse(
                self.server._downloads[("asr", "fake-missing")].cancel.is_set()
            )
        self.downloads.release.set()


if __name__ == "__main__":
    unittest.main()
