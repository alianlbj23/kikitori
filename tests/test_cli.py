"""`kikitori` 指令的測試：子指令分派與互動選單（以假 input 驅動，不開裝置）。"""

import io
import os
import subprocess
import sys
import tempfile
import unittest
from collections.abc import Iterator
from unittest import mock

from kikitori import cli
from kikitori.capture import BackendUnavailableError, DeviceInfo


def scripted(*answers: str) -> "mock.Mock":
    it: Iterator[str] = iter(answers)

    def fake_input(prompt: str) -> str:
        try:
            return next(it)
        except StopIteration:
            raise EOFError from None

    return mock.Mock(side_effect=fake_input)


class MenuTest(unittest.TestCase):
    def setUp(self) -> None:
        self.lines: list[str] = []

    def run_menu(self, *answers: str, engine_code: int = 0) -> int:
        engine = mock.Mock(return_value=engine_code)
        code = cli.menu(scripted(*answers), self.lines.append, engine)
        self.engine = engine
        return code

    def test_quit(self) -> None:
        self.assertEqual(self.run_menu("5"), 0)
        self.engine.assert_not_called()

    def test_eof_quits(self) -> None:
        self.assertEqual(self.run_menu(), 0)

    def test_start_engine_returns_its_exit_code(self) -> None:
        self.assertEqual(self.run_menu("1", engine_code=3), 3)
        self.engine.assert_called_once()

    def test_invalid_choice_then_quit(self) -> None:
        self.assertEqual(self.run_menu("9", "5"), 0)
        self.assertTrue(any("無效" in line for line in self.lines))

    def test_show_settings_path(self) -> None:
        with (
            tempfile.TemporaryDirectory() as tmp,
            mock.patch.dict(os.environ, {"KIKITORI_CONFIG_DIR": tmp}),
        ):
            self.run_menu("3", "5")
        self.assertTrue(
            any(tmp in line and "settings.json" in line for line in self.lines)
        )

    def test_list_devices(self) -> None:
        devices = [DeviceInfo("x:loopback:1", "Speakers", "loopback", True)]
        with mock.patch("kikitori.capture.list_devices", return_value=devices):
            self.run_menu("2", "5")
        self.assertTrue(
            any("Speakers" in line and "x:loopback:1" in line for line in self.lines)
        )

    def test_compute_host_submenu(self) -> None:
        # 「運算主機」子選單：返回後回到主選單
        with mock.patch("kikitori.remote.host.host_menu", return_value=0) as host:
            self.assertEqual(self.run_menu("4", "5"), 0)
        host.assert_called_once()

    def test_list_devices_error_is_shown(self) -> None:
        with mock.patch(
            "kikitori.capture.list_devices",
            side_effect=BackendUnavailableError("no PulseAudio"),
        ):
            self.assertEqual(self.run_menu("2", "5"), 0)
        self.assertTrue(any("no PulseAudio" in line for line in self.lines))


class MainTest(unittest.TestCase):
    def test_engine_subcommand(self) -> None:
        with mock.patch.object(cli, "_run_engine", return_value=0) as run:
            self.assertEqual(cli.main(["engine"]), 0)
        run.assert_called_once()

    def test_host_subcommand_opens_the_compute_host_menu(self) -> None:
        # 啟動選單（scripts/server.py）直接進「運算主機」選單，不必先在主選單選 4
        with mock.patch("kikitori.remote.host.host_menu", return_value=0) as host:
            self.assertEqual(cli.main(["host"]), 0)
        host.assert_called_once()

    def test_host_subcommand_returns_the_menu_exit_code(self) -> None:
        # 身分檔讀不出來又不重建時 host_menu 回 1：啟動選單靠結束碼知道沒有成功
        with mock.patch("kikitori.remote.host.host_menu", return_value=1):
            self.assertEqual(cli.main(["host"]), 1)

    def test_host_subcommand_takes_no_arguments(self) -> None:
        with (
            mock.patch("kikitori.remote.host.host_menu") as host,
            mock.patch("sys.stderr", new_callable=io.StringIO) as err,
        ):
            self.assertEqual(cli.main(["host", "--listen", "0.0.0.0"]), 2)
        host.assert_not_called()
        self.assertIn("usage", err.getvalue())

    def test_unknown_arguments(self) -> None:
        with mock.patch("sys.stderr", new_callable=io.StringIO) as err:
            self.assertEqual(cli.main(["--help"]), 2)
        self.assertIn("usage", err.getvalue())

    def test_no_arguments_shows_menu(self) -> None:
        with mock.patch.object(cli, "menu", return_value=0) as menu:
            self.assertEqual(cli.main([]), 0)
        menu.assert_called_once()

    def test_menu_prints_utf8_whatever_the_locale(self) -> None:
        # stdout 不是主控台時（Git Bash／mintty、管線），Python 用系統地區編碼：日文
        # Windows 的 cp932 沒有「啟」，選單一印出來就 UnicodeEncodeError；裝置名稱
        # 「耳機」則在 UTF-8 終端機上變成「���@」。以 cp932 模擬。
        env = dict(os.environ, PYTHONIOENCODING="cp932")
        proc = subprocess.run(
            [sys.executable, "-m", "kikitori"],
            check=False,
            input=b"4\n",
            capture_output=True,
            env=env,
            timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr.decode("utf-8", "replace"))
        self.assertIn("啟動引擎", proc.stdout.decode("utf-8"))


if __name__ == "__main__":
    unittest.main()
