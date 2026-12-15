"""搬移模型存放位置（`kikitori.storage_move`，docs/specs/model-storage-location.md「二」）。

用暫存資料夾模擬兩個位置；「不同磁碟」由注入的 `volume_of` 決定，複製函式也可注入以模擬中途失敗。
每個失敗與取消的情境都確認：設定沒改、舊檔完好、沒有留下 `kikitori.moving` 或半份的新資料夾。
"""

import os
import tempfile
import threading
import unittest
from collections.abc import Callable
from pathlib import Path
from typing import Any
from unittest import mock

from kikitori import storage
from kikitori import storage_move as sm


def _write(path: Path, size: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * size)


def _tree(root: Path) -> dict[str, int]:
    """`root` 底下每個檔案的相對路徑與大小（比對搬移前後用）。"""
    if not root.exists():
        return {}
    return {
        path.relative_to(root).as_posix(): path.stat().st_size
        for path in root.rglob("*")
        if path.is_file()
    }


class MoveCase(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.old = self.base / "old" / "kikitori"
        _write(self.old / "models" / "medium" / "model.bin", 3000)
        _write(self.old / "models" / "medium" / "config.json", 20)
        _write(self.old / "speakers" / "campplus.onnx", 200)
        (self.old / "furigana").mkdir()
        # kikitori 以外的檔案不搬也不刪
        _write(self.old / "notes.txt", 7)
        self.before = {k: v for k, v in _tree(self.old).items() if k != "notes.txt"}
        self.target = self.base / "new"
        self.target.mkdir()
        self.new = self.target / "kikitori"
        self.journal = sm.Journal(self.base / "config" / "storage-move.json")
        self.saved: list[str] = []
        self.reports: list[tuple[str, int, int]] = []
        self.cancel = threading.Event()

    def save(self, data_dir: str) -> None:
        self.saved.append(data_dir)

    def progress(self, phase: str, done: int, total: int) -> None:
        self.reports.append((phase, done, total))

    def other_drive(self, path: Path) -> int:
        return 2 if self.target in (path, *path.parents) else 1

    def move(self, mode: str = sm.MODE_MOVE, **kwargs: Any) -> sm.MoveResult:
        options: dict[str, Any] = {
            "journal": self.journal,
            "save": self.save,
            "progress": self.progress,
            "cancel": self.cancel,
            "current": self.old,
            "app_dir": None,
        }
        options.update(kwargs)
        return sm.move(str(self.target), mode, **options)

    def assert_untouched(self) -> None:
        """失敗或取消後：設定沒改、舊檔完好、新位置沒有 kikitori 的東西、沒有殘留。"""
        self.assertEqual(self.saved, [])
        self.assertEqual(
            {k: v for k, v in _tree(self.old).items() if k != "notes.txt"}, self.before
        )
        self.assertFalse(self.new.exists() and any(self.new.iterdir()))
        self.assertFalse((self.target / "kikitori.moving").exists())
        self.assertEqual(self.journal.read(), sm.JournalState())


class SameDriveMoveTest(MoveCase):
    def test_folders_are_renamed_into_the_new_place(self) -> None:
        result = self.move()
        self.assertEqual(self.saved, [str(self.target)])
        self.assertEqual(_tree(self.new), self.before)
        for part in storage.PARTS:
            self.assertFalse((self.old / part).exists(), part)
        self.assertTrue((self.old / "notes.txt").exists())
        self.assertEqual(result.root, str(self.new))
        self.assertEqual(result.left_behind_bytes, 0)
        self.assertEqual(self.journal.read(), sm.JournalState())

    def test_a_failed_rename_puts_everything_back(self) -> None:
        real = os.replace
        calls = 0

        def flaky(src: Any, dst: Any) -> None:
            nonlocal calls
            calls += 1
            if calls == 2:
                raise PermissionError("in use")
            real(src, dst)

        with (
            mock.patch.object(sm.os, "replace", flaky),
            self.assertLogs("kikitori.storage_move", "ERROR"),
            self.assertRaises(sm.MoveError) as ctx,
        ):
            self.move()
        self.assertEqual(ctx.exception.code, "storage_failed")
        self.assert_untouched()

    def test_a_setting_that_cannot_be_saved_puts_everything_back(self) -> None:
        def broken(data_dir: str) -> None:
            raise OSError("disk full")

        with (
            self.assertLogs("kikitori.storage_move", "ERROR"),
            self.assertRaises(sm.MoveError) as ctx,
        ):
            self.move(save=broken)
        self.assertEqual(ctx.exception.code, "storage_failed")
        self.assert_untouched()


class OtherDriveMoveTest(MoveCase):
    def move(self, mode: str = sm.MODE_MOVE, **kwargs: Any) -> sm.MoveResult:
        kwargs.setdefault("volume_of", self.other_drive)
        kwargs.setdefault("free_space", lambda path: 10 * storage.MOVE_MARGIN_BYTES)
        return super().move(mode, **kwargs)

    def test_files_are_copied_checked_and_the_old_ones_removed(self) -> None:
        result = self.move()
        self.assertEqual(self.saved, [str(self.target)])
        self.assertEqual(_tree(self.new), self.before)
        self.assertTrue((self.new / "furigana").is_dir())  # 空資料夾也搬
        for part in storage.PARTS:
            self.assertFalse((self.old / part).exists(), part)
        self.assertTrue((self.old / "notes.txt").exists())
        self.assertFalse((self.target / "kikitori.moving").exists())
        self.assertEqual(result.left_behind_bytes, 0)
        self.assertEqual(self.journal.read(), sm.JournalState())

    def test_progress_counts_up_to_the_total(self) -> None:
        self.move()
        copying = [r for r in self.reports if r[0] == sm.PHASE_COPYING]
        self.assertEqual(copying[-1], (sm.PHASE_COPYING, 3220, 3220))
        done = [r[1] for r in copying]
        self.assertEqual(done, sorted(done))
        self.assertIn(sm.PHASE_REMOVING, [r[0] for r in self.reports])

    def test_cancel_leaves_the_old_place_as_it_was(self) -> None:
        def cancel_soon(phase: str, done: int, total: int) -> None:
            if done > 0:
                self.cancel.set()

        with self.assertRaises(sm.MoveCancelled):
            self.move(progress=cancel_soon)
        self.assert_untouched()

    def test_a_copy_that_fails_halfway_is_cleaned_up(self) -> None:
        copied = 0

        def flaky(
            src: Path, dst: Path, on_bytes: Callable[[int], None], cancel: Any
        ) -> None:
            nonlocal copied
            copied += 1
            if copied == 2:
                raise OSError("the drive was unplugged")
            sm.copy_file(src, dst, on_bytes, cancel)

        with (
            self.assertLogs("kikitori.storage_move", "ERROR"),
            self.assertRaises(sm.MoveError) as ctx,
        ):
            self.move(copy_file=flaky)
        self.assertEqual(ctx.exception.code, "storage_failed")
        self.assert_untouched()

    def test_a_copy_with_the_wrong_size_is_refused(self) -> None:
        def short(
            src: Path, dst: Path, on_bytes: Callable[[int], None], cancel: Any
        ) -> None:
            dst.write_bytes(src.read_bytes()[:-1])

        with (
            self.assertLogs("kikitori.storage_move", "ERROR"),
            self.assertRaises(sm.MoveError) as ctx,
        ):
            self.move(copy_file=short)
        self.assertEqual(ctx.exception.code, "storage_failed")
        self.assert_untouched()

    def test_a_setting_that_cannot_be_saved_removes_the_copy(self) -> None:
        def broken(data_dir: str) -> None:
            raise OSError("disk full")

        with (
            self.assertLogs("kikitori.storage_move", "ERROR"),
            self.assertRaises(sm.MoveError) as ctx,
        ):
            self.move(save=broken)
        self.assertEqual(ctx.exception.code, "storage_failed")
        self.assert_untouched()

    def test_old_files_that_cannot_be_removed_are_remembered(self) -> None:
        # 設定已經改好，搬移算成功；刪不掉的舊檔記下來，之後讓使用者刪
        with (
            mock.patch.object(sm, "_remove_parts", side_effect=OSError("in use")),
            self.assertLogs("kikitori.storage_move", "WARNING"),
        ):
            result = self.move()
        self.assertEqual(self.saved, [str(self.target)])
        self.assertEqual(result.left_behind_bytes, 3220)
        self.assertEqual(self.journal.read().old_roots, (str(self.old),))

    def test_not_enough_room_touches_nothing(self) -> None:
        with self.assertRaises(sm.MoveError) as ctx:
            self.move(free_space=lambda path: 10)
        self.assertEqual(ctx.exception.code, "storage_no_space")
        self.assert_untouched()

    def test_a_leftover_from_an_earlier_attempt_is_replaced(self) -> None:
        _write(self.target / "kikitori.moving" / "models" / "junk.part", 5)
        self.move()
        self.assertEqual(_tree(self.new), self.before)
        self.assertFalse((self.target / "kikitori.moving").exists())


class EmptyOldFolderTest(MoveCase):
    """搬完後舊位置只剩空的 `kikitori` 資料夾時一併刪掉；還有別的東西就留著。"""

    def setUp(self) -> None:
        super().setUp()
        (self.old / "notes.txt").unlink()

    def test_after_a_move_to_another_drive(self) -> None:
        self.move(
            volume_of=self.other_drive,
            free_space=lambda path: 10 * storage.MOVE_MARGIN_BYTES,
        )
        self.assertFalse(self.old.exists())

    def test_after_a_rename_on_the_same_drive(self) -> None:
        self.move()
        self.assertFalse(self.old.exists())

    def test_after_deleting_old_files(self) -> None:
        self.move(sm.MODE_SWITCH)
        sm.delete_old(self.journal, self.new)
        self.assertFalse(self.old.exists())


class OtherMovesTest(MoveCase):
    def test_a_folder_with_problems_is_refused(self) -> None:
        with self.assertRaises(sm.MoveError) as ctx:
            sm.move(
                str(self.old / "models"),
                sm.MODE_MOVE,
                journal=self.journal,
                save=self.save,
                progress=self.progress,
                cancel=self.cancel,
                current=self.old,
                app_dir=None,
            )
        self.assertEqual(ctx.exception.code, "storage_invalid_dir")
        self.assertIn("nested", str(ctx.exception))
        self.assert_untouched()

    def test_switch_only_changes_the_place(self) -> None:
        result = self.move(sm.MODE_SWITCH)
        self.assertEqual(self.saved, [str(self.target)])
        self.assertEqual(
            {k: v for k, v in _tree(self.old).items() if k != "notes.txt"}, self.before
        )
        self.assertEqual(result.left_behind_bytes, 3220)
        self.assertEqual(self.journal.read().old_roots, (str(self.old),))

    def test_switch_needs_no_room(self) -> None:
        result = self.move(
            sm.MODE_SWITCH, volume_of=self.other_drive, free_space=lambda path: 0
        )
        self.assertEqual(self.saved, [str(self.target)])
        self.assertEqual(result.root, str(self.new))

    def test_a_folder_that_already_has_models_is_used_as_it_is(self) -> None:
        _write(self.new / "models" / "small" / "model.bin", 9)
        result = self.move()
        self.assertEqual(self.saved, [str(self.target)])
        self.assertEqual(_tree(self.new), {"models/small/model.bin": 9})
        self.assertEqual(result.left_behind_bytes, 3220)
        self.assertEqual(self.journal.read().old_roots, (str(self.old),))

    def test_nothing_downloaded_yet(self) -> None:
        empty = self.base / "empty" / "kikitori"
        result = self.move(current=empty)
        self.assertEqual(self.saved, [str(self.target)])
        self.assertEqual(result.left_behind_bytes, 0)
        self.assertEqual(self.journal.read(), sm.JournalState())

    def test_links_are_not_followed(self) -> None:
        outside = self.base / "outside"
        _write(outside / "secret.bin", 4)
        try:
            os.symlink(outside, self.old / "models" / "link", target_is_directory=True)
        except OSError as exc:
            self.skipTest(f"cannot create a symlink here: {exc}")
        with (
            self.assertLogs("kikitori.storage_move", "ERROR"),
            self.assertRaises(sm.MoveError) as ctx,
        ):
            self.move()
        self.assertEqual(ctx.exception.code, "storage_failed")
        self.assertEqual(self.saved, [])
        self.assertTrue((outside / "secret.bin").exists())

    def test_cancel_before_starting(self) -> None:
        self.cancel.set()
        with self.assertRaises(sm.MoveCancelled):
            self.move()
        self.assert_untouched()


class RecoverTest(MoveCase):
    """行程在搬移途中結束：下次啟動時 `recover` 依日誌收拾（spec「二」第 6 點）。"""

    def test_a_half_copy_is_removed(self) -> None:
        staging = self.target / "kikitori.moving"
        _write(staging / "models" / "medium" / "model.bin", 100)
        self.journal.write(
            sm.JournalState(
                move=sm.PendingMove(str(self.old), str(self.new), str(staging), "copy")
            )
        )
        sm.recover(self.journal, self.old)
        self.assertFalse(staging.exists())
        self.assert_untouched()

    def test_a_finished_copy_without_the_setting_is_removed(self) -> None:
        # 改名成 kikitori 之後、寫入設定之前結束：設定還是舊的，新位置那份是多的
        _write(self.new / "models" / "medium" / "model.bin", 3000)
        _write(self.new / "own.txt", 1)
        self.journal.write(
            sm.JournalState(
                move=sm.PendingMove(
                    str(self.old),
                    str(self.new),
                    str(self.target / "kikitori.moving"),
                    "copy",
                )
            )
        )
        sm.recover(self.journal, self.old)
        self.assertFalse((self.new / "models").exists())
        self.assertTrue((self.new / "own.txt").exists())  # 只刪 kikitori 的子資料夾
        self.assertEqual(self.journal.read(), sm.JournalState())

    def test_a_move_that_saved_the_setting_keeps_the_new_place(self) -> None:
        # 寫入設定之後、刪舊檔之前結束：新位置是對的，舊檔記下來讓使用者決定
        _write(self.new / "models" / "medium" / "model.bin", 3000)
        self.journal.write(
            sm.JournalState(
                move=sm.PendingMove(
                    str(self.old),
                    str(self.new),
                    str(self.target / "kikitori.moving"),
                    "copy",
                )
            )
        )
        sm.recover(self.journal, self.new)
        self.assertTrue((self.new / "models" / "medium" / "model.bin").exists())
        self.assertEqual(self.journal.read().old_roots, (str(self.old),))
        self.assertIsNone(self.journal.read().move)

    def test_a_half_rename_is_put_back(self) -> None:
        self.new.mkdir()
        os.replace(self.old / "models", self.new / "models")
        self.journal.write(
            sm.JournalState(
                move=sm.PendingMove(str(self.old), str(self.new), "", "rename")
            )
        )
        sm.recover(self.journal, self.old)
        self.assert_untouched()

    def test_a_broken_journal_is_logged_and_ignored(self) -> None:
        self.journal.path.parent.mkdir(parents=True)
        self.journal.path.write_text("{not json", encoding="utf-8")
        with self.assertLogs("kikitori.storage_move", "WARNING"):
            sm.recover(self.journal, self.old)
        self.assertEqual(self.journal.read(), sm.JournalState())

    def test_nothing_to_do(self) -> None:
        sm.recover(self.journal, self.old)
        self.assertFalse(self.journal.path.exists())


class OldFilesTest(MoveCase):
    def test_old_files_are_measured_and_removed_on_request(self) -> None:
        self.move(sm.MODE_SWITCH)
        self.assertEqual(sm.old_bytes(self.journal, self.new), 3220)
        sm.delete_old(self.journal, self.new)
        for part in storage.PARTS:
            self.assertFalse((self.old / part).exists(), part)
        self.assertTrue((self.old / "notes.txt").exists())
        self.assertEqual(sm.old_bytes(self.journal, self.new), 0)
        self.assertEqual(self.journal.read().old_roots, ())

    def test_the_place_in_use_is_never_removed(self) -> None:
        # 改回舊位置：它變成目前的位置，不再算「舊檔」，也不能被刪
        self.journal.write(sm.JournalState(old_roots=(str(self.old),)))
        self.assertEqual(sm.old_bytes(self.journal, self.old), 0)
        sm.delete_old(self.journal, self.old)
        self.assertEqual(
            {k: v for k, v in _tree(self.old).items() if k != "notes.txt"}, self.before
        )

    def test_switching_back_forgets_the_old_place(self) -> None:
        self.move(sm.MODE_SWITCH)
        with mock.patch.object(storage, "default_root", return_value=self.old):
            sm.move(
                "",
                sm.MODE_SWITCH,
                journal=self.journal,
                save=self.save,
                progress=self.progress,
                cancel=self.cancel,
                current=self.new,
                app_dir=None,
            )
        self.assertEqual(self.saved, [str(self.target), ""])
        self.assertEqual(self.journal.read().old_roots, ())


if __name__ == "__main__":
    unittest.main()
