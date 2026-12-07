"""macOS 麥克風權限查詢：狀態對應、查不到時退回 "unknown"。"""

import sys
import unittest
from typing import Any

from kikitori.capture import _macos_permission as permission


class FakeCaptureDevice:
    def __init__(self, raw: Any) -> None:
        self.raw = raw
        self.media_types: list[str] = []

    def authorizationStatusForMediaType_(self, media: str) -> Any:
        self.media_types.append(media)
        return self.raw


class MicrophoneAuthorizationTest(unittest.TestCase):
    def test_maps_every_avfoundation_status(self) -> None:
        expected = {
            0: "not_determined",
            1: "restricted",
            2: "denied",
            3: "authorized",
        }
        for raw, status in expected.items():
            with self.subTest(raw=raw):
                device = FakeCaptureDevice(raw)
                self.assertEqual(
                    permission.microphone_authorization(lambda d=device: d), status
                )
                self.assertEqual(device.media_types, ["soun"])

    def test_unexpected_value_is_unknown(self) -> None:
        for raw in (7, None, "3", True):
            with (
                self.subTest(raw=raw),
                self.assertLogs("kikitori.capture._macos_permission", "WARNING"),
            ):
                self.assertEqual(
                    permission.microphone_authorization(
                        lambda r=raw: FakeCaptureDevice(r)
                    ),
                    "unknown",
                )

    def test_loader_failure_is_unknown(self) -> None:
        def broken() -> Any:
            raise ImportError("No module named 'objc'")

        with self.assertLogs("kikitori.capture._macos_permission", "WARNING"):
            self.assertEqual(permission.microphone_authorization(broken), "unknown")

    @unittest.skipUnless(sys.platform == "darwin", "只有 macOS 有 AVFoundation")
    def test_real_query_returns_a_known_status(self) -> None:
        self.assertIn(
            permission.microphone_authorization(),
            ("not_determined", "restricted", "denied", "authorized"),
        )


if __name__ == "__main__":
    unittest.main()
