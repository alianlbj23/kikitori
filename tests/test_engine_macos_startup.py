"""引擎在 macOS 啟動時先在主執行緒建立 NSApplication（docs/specs/capture.md「macOS」）。

ScreenCaptureKit 需要 WindowServer 連線；NSApplication 只能在主執行緒建立，而擷取是在 session
的載入執行緒開始的，所以要在引擎啟動路徑（主執行緒）先做。其他平台什麼都不做。
"""

import threading
import unittest
from types import SimpleNamespace
from typing import Any
from unittest import mock

from kikitori.capture import _screencapturekit_backend as sck
from kikitori.engine import main as engine_main


class FakeApp:
    def __init__(self) -> None:
        self.policies: list[Any] = []

    def setActivationPolicy_(self, policy: Any) -> None:
        self.policies.append(policy)


def _fake_appkit(app: FakeApp) -> SimpleNamespace:
    return SimpleNamespace(
        NSApplication=SimpleNamespace(sharedApplication=lambda: app),
        NSApplicationActivationPolicyProhibited="prohibited",
    )


class InitNSApplicationTest(unittest.TestCase):
    def test_main_thread_creates_a_hidden_application(self) -> None:
        app = FakeApp()
        self.assertTrue(sck.init_ns_application(_fake_appkit(app)))
        # Prohibited：不出現在 Dock、不搶焦點
        self.assertEqual(app.policies, ["prohibited"])

    def test_other_threads_skip_it(self) -> None:
        app = FakeApp()
        result: list[bool] = []
        thread = threading.Thread(
            target=lambda: result.append(sck.init_ns_application(_fake_appkit(app)))
        )
        thread.start()
        thread.join(5)
        self.assertEqual(result, [False])
        self.assertEqual(app.policies, [])


class EngineStartupTest(unittest.TestCase):
    def test_only_macos_initialises_appkit(self) -> None:
        for platform in ("win32", "linux"):
            with self.subTest(platform=platform):
                with mock.patch.object(sck, "init_ns_application") as init:
                    engine_main.prepare_platform(platform)
                init.assert_not_called()
        with mock.patch.object(sck, "init_ns_application", return_value=True) as init:
            engine_main.prepare_platform("darwin")
        init.assert_called_once_with()

    def test_failure_is_logged_and_the_engine_still_starts(self) -> None:
        # pyobjc 缺少或 WindowServer 連不上：擷取開始時會再回報 capture 錯誤，不讓引擎起不來
        with (
            mock.patch.object(
                sck, "init_ns_application", side_effect=ImportError("no AppKit")
            ),
            self.assertLogs(engine_main.logger, "WARNING") as logs,
        ):
            engine_main.prepare_platform("darwin")
        self.assertIn("no AppKit", logs.output[0])


if __name__ == "__main__":
    unittest.main()
