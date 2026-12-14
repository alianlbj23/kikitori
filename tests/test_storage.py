"""資料根目錄（`kikitori.storage`，docs/specs/model-storage-location.md「一」）。

只做路徑運算與設定，不碰使用者真正的快取目錄。
"""

import tempfile
import unittest
from pathlib import Path, PurePosixPath, PureWindowsPath
from unittest import mock

from kikitori import storage
from kikitori.asr.cache import cache_dir_for


class DefaultRootTest(unittest.TestCase):
    def test_default_root_holds_the_models_folder_on_every_platform(self) -> None:
        # 預設位置與現在完全相同：模型快取目錄的上一層
        cases = (
            (
                "Windows",
                {"LOCALAPPDATA": r"C:\Users\a\AppData\Local"},
                PureWindowsPath(r"C:\Users\a"),
            ),
            ("Windows", {}, PureWindowsPath(r"C:\Users\a")),
            ("Darwin", {}, PurePosixPath("/Users/a")),
            ("Linux", {"XDG_CACHE_HOME": "/data/cache"}, PurePosixPath("/home/a")),
            ("Linux", {}, PurePosixPath("/home/a")),
        )
        for system, env, home in cases:
            with self.subTest(system=system, env=env):
                root = storage.default_root_for(system, env, home)
                self.assertEqual(root.name, "kikitori")
                self.assertEqual(cache_dir_for(system, env, home), root / "models")

    def test_windows_default_is_under_local_app_data(self) -> None:
        root = storage.default_root_for(
            "Windows", {"LOCALAPPDATA": r"D:\Local"}, PureWindowsPath(r"C:\Users\a")
        )
        self.assertEqual(root, PureWindowsPath(r"D:\Local\kikitori"))


class RootForTest(unittest.TestCase):
    def test_blank_means_the_default_root(self) -> None:
        self.assertEqual(storage.root_for(""), storage.default_root())

    def test_a_chosen_folder_gets_its_own_kikitori_subfolder(self) -> None:
        chosen = Path(tempfile.gettempdir()) / "AI 模型"
        self.assertEqual(storage.root_for(str(chosen)), chosen / "kikitori")

    def test_relative_folders_are_refused(self) -> None:
        with self.assertRaises(ValueError):
            storage.root_for("models")


class ConfigureTest(unittest.TestCase):
    def setUp(self) -> None:
        self.addCleanup(storage.configure, "")

    def test_every_download_folder_follows_the_configured_root(self) -> None:
        chosen = Path(tempfile.gettempdir()) / "kikitori-storage-test"
        storage.configure(str(chosen))
        root = chosen / "kikitori"
        self.assertEqual(storage.data_root(), root)
        self.assertEqual(storage.models_dir(), root / "models")
        self.assertEqual(storage.speakers_dir(), root / "speakers")
        self.assertEqual(storage.furigana_dir(), root / "furigana")
        self.assertEqual(storage.gpu_runtime_dir(), root / "gpu-runtime")

    def test_blank_goes_back_to_the_default(self) -> None:
        storage.configure(str(Path(tempfile.gettempdir()) / "elsewhere"))
        storage.configure("")
        self.assertEqual(storage.data_root(), storage.default_root())
        self.assertFalse(storage.is_custom())

    def test_the_settings_folder_override_does_not_move_models(self) -> None:
        # KIKITORI_CONFIG_DIR 只管設定檔（config/paths.py）；模型位置只看 storage.data_dir
        before = storage.data_root()
        with mock.patch.dict(
            "os.environ", {"KIKITORI_CONFIG_DIR": tempfile.gettempdir()}
        ):
            self.assertEqual(storage.data_root(), before)


class UnavailableTest(unittest.TestCase):
    """選的位置不見了（外接硬碟沒插、磁碟代號變了）：停下說明，不改用預設位置。"""

    def setUp(self) -> None:
        self.addCleanup(storage.configure, "")
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def test_the_default_place_is_always_available(self) -> None:
        # 第一次使用時預設位置本來就還沒有資料夾
        storage.configure("")
        self.assertIsNone(storage.unavailable_reason())

    def test_a_chosen_folder_that_exists_is_available(self) -> None:
        storage.configure(str(self.tmp))
        self.assertIsNone(storage.unavailable_reason())
        # 底下的 kikitori 還沒建立也可以：需要時建在使用者選的地方
        self.assertFalse((self.tmp / "kikitori").exists())

    def test_a_missing_chosen_folder_is_reported(self) -> None:
        gone = self.tmp / "unplugged drive"
        storage.configure(str(gone))
        reason = storage.unavailable_reason()
        self.assertIsNotNone(reason)
        self.assertIn(str(gone), reason or "")
        gone.mkdir()
        self.assertIsNone(storage.unavailable_reason())


class DownloadFoldersFollowTheRootTest(unittest.TestCase):
    """四種下載都從 `storage` 取資料夾：換位置只改一個地方。"""

    def setUp(self) -> None:
        self.addCleanup(storage.configure, "")
        self.chosen = Path(tempfile.gettempdir()) / "kikitori-follow-test"
        storage.configure(str(self.chosen))
        self.root = self.chosen / "kikitori"

    def test_asr_models(self) -> None:
        from kikitori.asr import default_cache_dir

        self.assertEqual(default_cache_dir(), self.root / "models")

    def test_speaker_model(self) -> None:
        from kikitori.speakers.model import default_root

        self.assertEqual(default_root(), self.root / "speakers")

    def test_furigana_dictionary(self) -> None:
        from kikitori.furigana.dictionary import default_root

        self.assertEqual(default_root(), self.root / "furigana")

    def test_gpu_runtime(self) -> None:
        from kikitori.hardware.gpu_runtime import default_runtime_root

        self.assertEqual(default_runtime_root(), self.root / "gpu-runtime")

    def test_nothing_moves_without_a_choice(self) -> None:
        # 沒選位置時與這個功能出現前完全相同
        from kikitori.asr import default_cache_dir
        from kikitori.asr.cache import cache_dir_for

        storage.configure("")
        import os
        import platform

        self.assertEqual(
            default_cache_dir(),
            Path(cache_dir_for(platform.system(), os.environ, Path.home())),
        )


if __name__ == "__main__":
    unittest.main()


def _write(path: Path, size: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * size)


class CheckTest(unittest.TestCase):
    """`storage.check`：換位置前的檢查，只看不動（spec「二」第 2、7 點）。"""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.current = self.base / "old" / "kikitori"
        _write(self.current / "models" / "a" / "model.bin", 3000)
        _write(self.current / "speakers" / "s.onnx", 200)
        _write(self.current / "furigana" / "dict.bin", 50)
        # 不屬於 kikitori 的東西不算進要搬的大小
        _write(self.current / "notes.txt", 7)
        self.target = self.base / "new"
        self.target.mkdir()

    def check(self, target: Path | str, **kwargs: object) -> storage.StorageCheck:
        options: dict[str, object] = {"current": self.current, "app_dir": None}
        options.update(kwargs)
        return storage.check(str(target), **options)  # type: ignore[arg-type]

    def test_a_good_folder_has_no_problems(self) -> None:
        result = self.check(self.target)
        self.assertEqual(result.problems, ())
        self.assertEqual(result.root, str(self.target / "kikitori"))
        self.assertEqual(result.needed_bytes, 3250)
        self.assertTrue(result.same_volume)
        self.assertFalse(result.existing)
        self.assertIsNotNone(result.free_bytes)

    def test_checking_leaves_no_files_behind(self) -> None:
        self.check(self.target)
        self.assertEqual(list(self.target.iterdir()), [])

    def test_a_folder_that_does_not_exist_yet_is_fine(self) -> None:
        # 新位置由搬移建立；這裡檢查最近的上層能不能寫
        result = self.check(self.target / "deeper" / "still")
        self.assertEqual(result.problems, ())
        self.assertFalse((self.target / "deeper").exists())

    def test_choosing_the_current_place_again(self) -> None:
        result = self.check(self.current.parent)
        self.assertEqual(result.problems, ("same_as_current",))

    def test_folders_inside_each_other_are_refused(self) -> None:
        # 新位置在目前的根目錄裡面
        self.assertIn("nested", self.check(self.current / "models").problems)
        self.assertIn("nested", self.check(self.current / "x").problems)
        # 目前的根目錄在新位置裡面
        holder = storage.check(
            str(self.base), current=self.base / "kikitori" / "sub", app_dir=None
        )
        self.assertIn("nested", holder.problems)

    def test_the_app_install_folder_is_refused(self) -> None:
        # 移除或更新 kikitori 時安裝資料夾會被清掉，模型跟著不見
        app = self.base / "Programs" / "kikitori"
        app.mkdir(parents=True)
        self.assertIn("inside_app", self.check(app, app_dir=app).problems)
        self.assertIn("inside_app", self.check(app / "data", app_dir=app).problems)
        self.assertEqual(self.check(self.target, app_dir=app).problems, ())

    def test_a_file_in_the_way(self) -> None:
        _write(self.base / "file.txt", 1)
        self.assertEqual(self.check(self.base / "file.txt").problems, ("not_a_folder",))
        _write(self.target / "kikitori", 1)
        self.assertEqual(self.check(self.target).problems, ("not_a_folder",))

    def test_a_folder_that_cannot_be_written(self) -> None:
        with mock.patch.object(
            storage.tempfile, "mkstemp", side_effect=PermissionError("denied")
        ):
            result = self.check(self.target)
        self.assertEqual(result.problems, ("not_writable",))

    def test_another_drive_needs_room_for_everything_plus_a_margin(self) -> None:
        other_drive = {
            "volume_of": lambda path: 2 if self.target in (path, *path.parents) else 1
        }
        enough = storage.MOVE_MARGIN_BYTES + 3250
        roomy = self.check(self.target, free_space=lambda path: enough, **other_drive)
        self.assertEqual(roomy.problems, ())
        self.assertFalse(roomy.same_volume)
        self.assertEqual(roomy.free_bytes, enough)
        tight = self.check(
            self.target, free_space=lambda path: enough - 1, **other_drive
        )
        self.assertEqual(tight.problems, ("no_space",))

    def test_the_same_drive_needs_no_room(self) -> None:
        # 同一顆磁碟只改名，不佔空間
        result = self.check(self.target, free_space=lambda path: 0)
        self.assertEqual(result.problems, ())

    def test_nothing_to_move_needs_no_room(self) -> None:
        empty = self.base / "empty" / "kikitori"
        result = storage.check(
            str(self.target),
            current=empty,
            app_dir=None,
            volume_of=lambda path: 2 if self.target in (path, *path.parents) else 1,
            free_space=lambda path: 0,
        )
        self.assertEqual(result.needed_bytes, 0)
        self.assertEqual(result.problems, ())

    def test_a_folder_already_holding_models_is_used_as_it_is(self) -> None:
        # 重灌後選回原本的資料夾：不覆蓋，直接改用，不需要空間
        _write(self.target / "kikitori" / "models" / "b" / "model.bin", 10)
        result = self.check(
            self.target,
            volume_of=lambda path: 2 if self.target in (path, *path.parents) else 1,
            free_space=lambda path: 0,
        )
        self.assertTrue(result.existing)
        self.assertEqual(result.problems, ())

    def test_blank_checks_the_default_place(self) -> None:
        with mock.patch.object(
            storage, "default_root", return_value=self.target / "kikitori"
        ):
            result = self.check("")
        self.assertEqual(result.root, str(self.target / "kikitori"))
        self.assertEqual(result.problems, ())

    def test_relative_folders_are_refused(self) -> None:
        with self.assertRaises(ValueError):
            self.check("models")


class UsedBytesTest(unittest.TestCase):
    def test_counts_each_part_and_ignores_other_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "kikitori"
            _write(root / "models" / "a" / "m.bin", 10)
            _write(root / "models" / "b.bin", 5)
            _write(root / "gpu-runtime" / "x.dll", 2)
            _write(root / "other" / "y", 100)
            self.assertEqual(
                storage.used_bytes(root),
                {"models": 15, "speakers": 0, "furigana": 0, "gpu-runtime": 2},
            )

    def test_a_missing_root_is_empty(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            used = storage.used_bytes(Path(tmp) / "nothing")
        self.assertEqual(sum(used.values()), 0)
