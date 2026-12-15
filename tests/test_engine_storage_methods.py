"""引擎的 `storage.*` 方法（docs/specs/model-storage-location.md「三」）。

同行程、假服務（`test_engine_remote_methods.EngineCase`）。資料根目錄一律指到暫存資料夾：
預設位置是使用者真正的快取目錄，測試絕不能碰。
"""

import threading
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from kikitori import storage
from kikitori import storage_move as sm
from kikitori.engine.testing import ENDLESS_DEVICE, FAKE_SLOW_MODEL
from tests.test_engine_remote_methods import WAIT, EngineCase


def _write(path: Path, size: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * size)


class StorageCase(EngineCase):
    def setUp(self) -> None:
        super().setUp()
        self.start = self.root / "start"
        self.start.mkdir()
        self.services.settings_store.update({"storage": {"data_dir": str(self.start)}})
        storage.configure(str(self.start))
        self.addCleanup(storage.configure, "")
        self.old = self.start / "kikitori"
        _write(self.old / "models" / "medium" / "model.bin", 3000)
        _write(self.old / "speakers" / "campplus.onnx", 200)
        self.target = self.root / "target"
        self.target.mkdir()

    def done(self) -> dict[str, Any]:
        return self.sink.wait(lambda m: m.get("event") == "storage_done")["data"]

    def data_dir(self) -> str:
        return self.services.settings_store.get().storage.data_dir


class InfoTest(StorageCase):
    def test_reports_the_place_and_what_it_holds(self) -> None:
        info = self.ok("storage.info")
        self.assertEqual(info["root"], str(self.old))
        self.assertEqual(info["data_dir"], str(self.start))
        self.assertTrue(info["custom"])
        self.assertTrue(info["available"])
        self.assertEqual(info["used_bytes"], 3200)
        self.assertEqual(
            info["parts"],
            {"models": 3000, "speakers": 200, "furigana": 0, "gpu_runtime": 0},
        )
        self.assertEqual(info["old_root_bytes"], 0)
        self.assertFalse(info["moving"])
        self.assertIsInstance(info["free_bytes"], int)
        self.assertEqual(info["default_root"], str(storage.default_root()))

    def test_a_missing_folder_is_reported_not_an_error(self) -> None:
        storage.configure(str(self.root / "unplugged"))
        info = self.ok("storage.info")
        self.assertFalse(info["available"])
        self.assertEqual(info["used_bytes"], 0)
        self.assertIsNone(info["free_bytes"])

    def test_unknown_params_are_refused(self) -> None:
        self.assertEqual(self.error("storage.info", {"x": 1}), "invalid_params")


class CheckTest(StorageCase):
    def test_a_good_folder(self) -> None:
        result = self.ok("storage.check", {"dir": str(self.target)})
        self.assertEqual(result["root"], str(self.target / "kikitori"))
        self.assertEqual(result["problems"], [])
        self.assertEqual(result["needed_bytes"], 3200)
        self.assertTrue(result["same_volume"])
        self.assertFalse(result["existing"])

    def test_problems_are_listed(self) -> None:
        result = self.ok("storage.check", {"dir": str(self.old / "models")})
        self.assertIn("nested", result["problems"])

    def test_bad_params(self) -> None:
        for params in ({}, {"dir": "relative"}, {"dir": 3}, {"dir": "C:/x", "y": 1}):
            with self.subTest(params=params):
                self.assertEqual(self.error("storage.check", params), "invalid_params")


class MoveTest(StorageCase):
    def test_moves_saves_and_reports(self) -> None:
        result = self.ok("storage.move", {"dir": str(self.target), "mode": "move"})
        self.assertEqual(result, {"started": True})
        done = self.done()
        self.assertEqual(
            done,
            {"ok": True, "root": str(self.target / "kikitori"), "left_behind_bytes": 0},
        )
        self.assertTrue(
            (self.target / "kikitori" / "models" / "medium" / "model.bin").exists()
        )
        self.assertFalse((self.old / "models").exists())
        self.assertEqual(self.data_dir(), str(self.target))
        self.assertEqual(storage.configured_dir(), str(self.target))
        progress = self.sink.wait(lambda m: m.get("event") == "storage_progress")
        self.assertEqual(set(progress["data"]), {"phase", "done_bytes", "total_bytes"})
        self.assertFalse(self.ok("storage.info")["moving"])

    def test_switch_leaves_old_files_to_delete_later(self) -> None:
        self.ok("storage.move", {"dir": str(self.target), "mode": "switch"})
        self.assertEqual(self.done()["left_behind_bytes"], 3200)
        self.assertEqual(self.ok("storage.info")["old_root_bytes"], 3200)
        self.assertEqual(self.ok("storage.delete_old"), {"old_root_bytes": 0})
        self.assertFalse((self.old / "models").exists())

    def test_reset_goes_back_to_the_default_place(self) -> None:
        default = self.root / "default" / "kikitori"
        with mock.patch.object(storage, "default_root", return_value=default):
            self.ok("storage.reset", {"mode": "move"})
            self.assertTrue(self.done()["ok"])
        self.assertEqual(self.data_dir(), "")
        self.assertTrue((default / "models" / "medium" / "model.bin").exists())

    def test_a_failed_move_says_why_and_changes_nothing(self) -> None:
        with mock.patch.object(
            sm, "move", side_effect=sm.MoveError("storage_no_space", "too small")
        ):
            self.ok("storage.move", {"dir": str(self.target), "mode": "move"})
            done = self.done()
        self.assertEqual(
            done, {"ok": False, "code": "storage_no_space", "message": "too small"}
        )
        self.assertEqual(self.data_dir(), str(self.start))
        self.assertFalse(self.ok("storage.info")["moving"])

    def test_bad_params(self) -> None:
        for params in (
            {"dir": str(self.target)},
            {"dir": str(self.target), "mode": "copy"},
            {"dir": "relative", "mode": "move"},
            {"mode": "move"},
        ):
            with self.subTest(params=params):
                self.assertEqual(self.error("storage.move", params), "invalid_params")
        self.assertEqual(self.error("storage.reset", {}), "invalid_params")

    def test_settings_set_cannot_change_the_place(self) -> None:
        # 只改設定不搬檔案會讓模型「消失」：一律走 storage.move
        self.assertEqual(
            self.error("settings.set", {"storage": {"data_dir": str(self.target)}}),
            "invalid_settings",
        )
        self.ok("settings.set", {"storage": {"data_dir": str(self.start)}})


class BlockingMoveCase(StorageCase):
    """搬移卡在中途（注入的搬移函式等測試放行），用來測搬移期間的阻擋與取消。"""

    def setUp(self) -> None:
        super().setUp()
        self.release = threading.Event()
        self.entered = threading.Event()

        def blocking(data_dir: str, mode: str, **kwargs: Any) -> sm.MoveResult:
            self.entered.set()
            cancel: threading.Event = kwargs["cancel"]
            while not self.release.wait(0.02):
                if cancel.is_set():
                    raise sm.MoveCancelled
            return sm.MoveResult(str(Path(data_dir) / "kikitori"), data_dir, 0)

        patcher = mock.patch.object(sm, "move", blocking)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self.release.set)

    def begin(self) -> None:
        self.ok("storage.move", {"dir": str(self.target), "mode": "move"})
        self.assertTrue(self.entered.wait(WAIT))


class WhileMovingTest(BlockingMoveCase):
    def test_starting_downloading_and_deleting_wait(self) -> None:
        self.begin()
        self.assertTrue(self.ok("storage.info")["moving"])
        self.assertEqual(
            self.error("session.start", {"mode": "media", "device_id": ENDLESS_DEVICE}),
            "storage_busy",
        )
        self.assertEqual(
            self.error("models.download", {"model": FAKE_SLOW_MODEL}), "storage_busy"
        )
        self.assertEqual(self.error("models.delete", {"model": "base"}), "storage_busy")
        self.assertEqual(
            self.error("storage.move", {"dir": str(self.target), "mode": "move"}),
            "storage_busy",
        )
        self.assertEqual(self.error("storage.delete_old"), "storage_busy")
        # 另一台電腦也不能在這時用這台運算
        self.assertFalse(self.engine._acquire_gpu_for_remote())
        self.release.set()
        self.assertTrue(self.done()["ok"])
        self.assertTrue(self.engine._acquire_gpu_for_remote())
        self.engine._release_gpu_for_remote()

    def test_cancel(self) -> None:
        self.assertEqual(self.ok("storage.cancel"), {"cancelling": False})
        self.begin()
        self.assertEqual(self.ok("storage.cancel"), {"cancelling": True})
        self.assertEqual(self.done(), {"ok": False, "code": "cancelled"})
        self.assertFalse(self.ok("storage.info")["moving"])

    def test_closing_the_engine_cancels_the_move(self) -> None:
        self.begin()
        self.engine.close()
        self.assertEqual(self.done(), {"ok": False, "code": "cancelled"})


class BusyBeforeMovingTest(StorageCase):
    def test_a_download_must_finish_first(self) -> None:
        self.ok("models.download", {"model": FAKE_SLOW_MODEL})
        self.assertEqual(
            self.error("storage.move", {"dir": str(self.target), "mode": "move"}),
            "storage_busy",
        )
        self.ok("models.cancel_download", {"model": FAKE_SLOW_MODEL})

    def test_subtitles_must_stop_first(self) -> None:
        self.ok("session.start", {"mode": "media", "device_id": ENDLESS_DEVICE})
        self.assertEqual(
            self.error("storage.move", {"dir": str(self.target), "mode": "switch"}),
            "storage_busy",
        )
        self.ok("session.stop")

    def test_background_quantization_is_stopped_first(self) -> None:
        stopped: list[bool] = []

        def stop() -> bool:
            stopped.append(True)
            return True

        with mock.patch.object(self.engine._storage, "_stop_background", stop):
            self.ok("storage.move", {"dir": str(self.target), "mode": "move"})
            self.assertTrue(self.done()["ok"])
        self.assertEqual(stopped, [True])

    def test_quantization_that_will_not_stop_blocks_the_move(self) -> None:
        with mock.patch.object(self.engine._storage, "_stop_background", lambda: False):
            self.ok("storage.move", {"dir": str(self.target), "mode": "move"})
            done = self.done()
        self.assertEqual(done["code"], "storage_busy")
        self.assertEqual(self.data_dir(), str(self.start))


class RecoverAtStartTest(StorageCase):
    def test_an_interrupted_copy_is_cleaned_up_when_the_engine_starts(self) -> None:
        staging = self.target / "kikitori.moving"
        _write(staging / "models" / "x.bin", 5)
        journal = sm.journal_for(self.services.settings_store.path.parent)
        journal.write(
            sm.JournalState(
                move=sm.PendingMove(
                    str(self.old), str(self.target / "kikitori"), str(staging), "copy"
                )
            )
        )
        self.engine._storage.recover()
        self.assertFalse(staging.exists())
        self.assertEqual(journal.read(), sm.JournalState())


if __name__ == "__main__":
    unittest.main()
