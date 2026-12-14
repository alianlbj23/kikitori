"""引擎與模型存放位置（docs/specs/model-storage-location.md）：位置不見時停下說明。

用假模式引擎子行程（`tests/test_engine.py` 的 `EngineProcess`）；設定檔先寫好再啟動。
"""

import json
import tempfile
import unittest
from pathlib import Path

from kikitori.config import SCHEMA_VERSION
from tests.test_engine import EngineProcess, Message


class UnavailableStorageTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.config_dir = Path(tmp.name) / "config"
        self.config_dir.mkdir()
        self.chosen = Path(tmp.name) / "unplugged drive"
        (self.config_dir / "settings.json").write_text(
            json.dumps(
                {
                    "schema_version": SCHEMA_VERSION,
                    "storage": {"data_dir": str(self.chosen)},
                }
            ),
            encoding="utf-8",
        )
        self.engine = EngineProcess(str(self.config_dir))
        self.addCleanup(self.engine.dispose)

    def assertError(self, response: Message, code: str) -> None:
        self.assertIn("error", response, response)
        self.assertEqual(response["error"]["code"], code, response)

    def test_downloads_stop_instead_of_filling_the_default_drive(self) -> None:
        response = self.engine.request("models.download", {"model": "fake-missing"})
        self.assertError(response, "storage_unavailable")
        self.assertIn(str(self.chosen), response["error"]["message"])
        self.assertFalse(self.chosen.exists())

    def test_starting_subtitles_stops_too(self) -> None:
        response = self.engine.request("session.start", {"mode": "media"})
        self.assertError(response, "storage_unavailable")

    def test_everything_works_again_once_the_folder_is_back(self) -> None:
        self.assertError(
            self.engine.request("models.download", {"model": "fake-missing"}),
            "storage_unavailable",
        )
        self.chosen.mkdir()
        response = self.engine.request("models.download", {"model": "fake-missing"})
        self.assertEqual(
            response.get("result"), {"model": "fake-missing", "started": True}
        )


if __name__ == "__main__":
    unittest.main()
