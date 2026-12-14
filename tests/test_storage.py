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
