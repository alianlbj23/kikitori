"""運算主機選單「變更模型存放位置」（docs/specs/model-storage-location.md「五」）。

用暫存資料夾裡的小檔案當模型，真的搬（同一顆磁碟＝改名）；取消、失敗與 Ctrl+C 用注入的搬移函式。
"""

import threading
import unittest
from typing import Any
from unittest import mock

from kikitori import storage, storage_move
from kikitori.config import SettingsStore, default_settings_path
from kikitori.remote import host as h
from kikitori.remote import host_storage as hs
from tests.test_remote_host import HostCase, Script


class StorageCase(HostCase):
    def setUp(self) -> None:
        super().setUp()
        self.addCleanup(storage.configure, "")
        self.default = self.root / "local" / "kikitori"
        patch = mock.patch.object(storage, "default_root", return_value=self.default)
        patch.start()
        self.addCleanup(patch.stop)
        self.chosen = self.root / "chosen"
        self.chosen.mkdir()
        self.store.update({"storage": {"data_dir": str(self.chosen)}})
        storage.configure(str(self.chosen))
        self.model = self.chosen / "kikitori" / "models" / "tiny" / "model.bin"
        self.model.parent.mkdir(parents=True)
        self.model.write_bytes(b"x" * 3000)

    def saved_dir(self) -> str:
        store = SettingsStore(default_settings_path())
        store.load()
        return store.get().storage.data_dir

    def menu(self, *answers: str, **kwargs: Any) -> None:
        hs.storage_menu(self.store, Script(*answers), self.out, **kwargs)


class FormatBytesTest(unittest.TestCase):
    def test_sizes_read_like_the_app(self) -> None:
        # app/src/lib/format.ts formatBytes：1000 進位，100 以上不帶小數
        self.assertEqual(hs.format_bytes(999), "999 B")
        self.assertEqual(hs.format_bytes(3000), "3.0 KB")
        self.assertEqual(hs.format_bytes(813_643_257), "814 MB")
        self.assertEqual(hs.format_bytes(1_500_000_000), "1.5 GB")


class ShowTest(StorageCase):
    def test_shows_the_place_its_size_and_returns_on_blank(self) -> None:
        self.menu("")
        self.assertTrue(self.said(str(self.chosen / "kikitori")))
        self.assertTrue(self.said("3.0 KB"))
        self.assertFalse(self.said("（預設）"))

    def test_marks_the_default_place(self) -> None:
        self.store.update({"storage": {"data_dir": ""}})
        storage.configure("")
        self.menu("")
        self.assertTrue(self.said(f"{self.default}（預設）"))

    def test_a_missing_chosen_folder_is_explained(self) -> None:
        gone = self.root / "unplugged"
        self.store.update({"storage": {"data_dir": str(gone)}})
        storage.configure(str(gone))
        self.menu("")
        self.assertTrue(self.said("找不到"))
        self.assertTrue(self.said("改回預設位置"))

    def test_the_main_menu_opens_it(self) -> None:
        self.assertEqual(
            h.host_menu(Script("9", "", "0"), self.out, lambda: self.host), 0
        )
        self.assertTrue(self.said("目前位置"))


class MoveTest(StorageCase):
    def test_moves_the_files_to_another_folder(self) -> None:
        target = self.root / "big disk"
        target.mkdir()
        self.menu("1", str(target), "1", "")
        moved = target / "kikitori" / "models" / "tiny" / "model.bin"
        self.assertEqual(moved.read_bytes(), b"x" * 3000)
        self.assertFalse(self.model.exists())
        self.assertEqual(self.saved_dir(), str(target))
        self.assertEqual(storage.data_root(), target / "kikitori")
        self.assertTrue(self.said("完成"))

    def test_switch_only_leaves_the_files_and_offers_to_delete_them(self) -> None:
        target = self.root / "big disk"
        self.menu("1", str(target), "2", "")
        self.assertTrue(self.model.exists())
        self.assertEqual(self.saved_dir(), str(target))
        self.assertTrue(self.said("舊位置還留著 3.0 KB"))
        # 不確定就不刪
        self.lines.clear()
        self.menu("3", "n", "")
        self.assertTrue(self.model.exists())
        self.menu("3", "y", "")
        self.assertFalse(self.model.exists())
        self.assertTrue(self.said("已刪除舊檔案"))

    def test_back_to_the_default_place(self) -> None:
        self.menu("2", "1", "")
        self.assertEqual(
            (self.default / "models" / "tiny" / "model.bin").read_bytes(), b"x" * 3000
        )
        self.assertEqual(self.saved_dir(), "")

    def test_a_folder_with_kikitori_files_is_used_as_it_is(self) -> None:
        target = self.root / "other"
        theirs = target / "kikitori" / "models" / "small" / "model.bin"
        theirs.parent.mkdir(parents=True)
        theirs.write_bytes(b"y")
        self.menu("1", str(target), "y", "")
        self.assertTrue(self.said("已經有 kikitori 下載的檔案"))
        self.assertEqual(theirs.read_bytes(), b"y")
        self.assertTrue(self.model.exists())
        self.assertEqual(self.saved_dir(), str(target))

    def test_blank_answers_change_nothing(self) -> None:
        target = self.root / "big disk"
        self.menu("1", "", "1", str(target), "", "")
        self.assertEqual(self.saved_dir(), str(self.chosen))
        self.assertTrue(self.model.exists())


class RefusedTest(StorageCase):
    def test_a_relative_path_is_refused(self) -> None:
        self.menu("1", "models", "")
        self.assertTrue(self.said("完整路徑"))
        self.assertEqual(self.saved_dir(), str(self.chosen))

    def test_the_current_folder_is_refused_with_the_reason(self) -> None:
        self.menu("1", str(self.chosen), "")
        self.assertTrue(self.said("這就是目前的位置"))
        self.assertEqual(self.saved_dir(), str(self.chosen))

    def test_a_folder_inside_the_current_one_is_refused(self) -> None:
        self.menu("1", str(self.chosen / "kikitori" / "inner"), "")
        self.assertTrue(self.said("裡面"))

    def test_without_room_only_switching_is_offered(self) -> None:
        target = self.root / "small disk"
        target.mkdir()

        def another_full_disk(data_dir: str, **kwargs: Any) -> storage.StorageCheck:
            return storage.check(
                data_dir,
                volume_of=lambda p: 1 if "small disk" in str(p) else 0,
                free_space=lambda _p: 10,
                **kwargs,
            )

        self.menu("1", str(target), "1", "", check_fn=another_full_disk)
        self.assertTrue(self.said("空間不夠"))
        self.assertTrue(self.said("無效的選項"))
        self.assertEqual(self.saved_dir(), str(self.chosen))
        self.assertTrue(self.model.exists())

    def test_default_place_when_already_there(self) -> None:
        self.store.update({"storage": {"data_dir": ""}})
        storage.configure("")
        self.menu("2", "")
        self.assertTrue(self.said("已經是預設位置"))

    def test_nothing_to_delete(self) -> None:
        self.menu("3", "")
        self.assertTrue(self.said("沒有舊位置的檔案"))


class OutcomeTest(StorageCase):
    def test_cancelled_move_says_everything_stayed(self) -> None:
        def cancelled(*_args: Any, **_kwargs: Any) -> storage_move.MoveResult:
            raise storage_move.MoveCancelled

        self.menu("1", str(self.root / "t"), "1", "", move_fn=cancelled)
        self.assertTrue(self.said("已停止，所有檔案都留在原位置"))

    def test_a_failed_move_says_why(self) -> None:
        def failed(*_args: Any, **_kwargs: Any) -> storage_move.MoveResult:
            raise storage_move.MoveError("storage_failed", "disk error at /x")

        self.menu("1", str(self.root / "t"), "1", "", move_fn=failed)
        self.assertTrue(self.said("沒有搬成：讀寫檔案失敗"))

    def test_ctrl_c_cancels_the_move(self) -> None:
        seen: dict[str, threading.Event] = {}
        started = threading.Event()

        def slow(
            *_args: Any, cancel: threading.Event, **_kwargs: Any
        ) -> storage_move.MoveResult:
            seen["cancel"] = cancel
            started.set()
            if not cancel.wait(10):
                raise AssertionError("not cancelled")
            raise storage_move.MoveCancelled

        presses = iter([True])

        def wait(done: threading.Event, timeout: float) -> bool:
            started.wait(10)
            if next(presses, False):
                raise KeyboardInterrupt
            return done.wait(timeout)

        self.menu("1", str(self.root / "t"), "1", "", move_fn=slow, wait_fn=wait)
        self.assertTrue(seen["cancel"].is_set())
        self.assertTrue(self.said("正在停止"))
        self.assertTrue(self.said("已停止"))

    def test_progress_is_printed_a_few_times_not_for_every_chunk(self) -> None:
        def chatty(
            *_args: Any, progress: Any, **_kwargs: Any
        ) -> storage_move.MoveResult:
            for done in range(1001):
                progress(storage_move.PHASE_COPYING, done * 1000, 1_000_000)
            progress(storage_move.PHASE_REMOVING, 1_000_000, 1_000_000)
            return storage_move.MoveResult("/new/kikitori", "/new", 0)

        self.menu("1", str(self.root / "t"), "1", "", move_fn=chatty)
        copying = [line for line in self.lines if line.startswith("正在搬移")]
        self.assertLessEqual(len(copying), 12)
        self.assertTrue(
            any("1000 KB／1000 KB" in line or "100%" in line for line in copying)
        )
        self.assertTrue(self.said("正在刪除舊位置的檔案"))


class OllamaHelpTest(StorageCase):
    def test_linux_steps_follow_ollama_and_kikitori_runs_nothing(self) -> None:
        with mock.patch.object(hs.sys, "platform", "linux"):
            self.menu("4", "")
        self.assertTrue(self.said("systemctl edit ollama.service"))
        self.assertTrue(self.said("OLLAMA_MODELS"))
        self.assertTrue(self.said("不會替你改"))

    def test_windows_steps(self) -> None:
        with mock.patch.object(hs.sys, "platform", "win32"):
            self.menu("4", "")
        self.assertTrue(self.said("Quit Ollama"))


class RecoverTest(StorageCase):
    def test_opening_the_host_cleans_up_an_interrupted_copy(self) -> None:
        target = self.root / "t"
        staging = target / "kikitori.moving"
        (staging / "models").mkdir(parents=True)
        journal = storage_move.journal_for(default_settings_path().parent)
        journal.write(
            storage_move.JournalState(
                storage_move.PendingMove(
                    str(self.chosen / "kikitori"),
                    str(target / "kikitori"),
                    str(staging),
                    storage_move.KIND_COPY,
                ),
                (),
            )
        )
        h.open_host()
        self.assertFalse(staging.exists())
        self.assertTrue(self.model.exists())
        self.assertIsNone(journal.read().move)


if __name__ == "__main__":
    unittest.main()
