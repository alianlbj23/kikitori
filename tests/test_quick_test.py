"""快速測試選單：外部套件安裝／建置皆用假 runner，子行程測試僅執行 Python。"""

import importlib.util
import os
import subprocess
import sys
import tempfile
import time
import unittest
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "kikitori_quick_test", ROOT / "scripts" / "quick_test.py"
)
assert SPEC is not None and SPEC.loader is not None
qt = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(qt)


class FakeRunner:
    def __init__(self, failure: int | None = None) -> None:
        self.calls: list[dict[str, Any]] = []
        self.failure = failure

    def __call__(
        self, argv: Sequence[str], *, cwd: Path, env: Mapping[str, str], timeout: float
    ) -> int:
        self.calls.append(
            {"argv": list(argv), "cwd": cwd, "env": dict(env), "timeout": timeout}
        )
        return 7 if len(self.calls) == self.failure else 0


class LauncherTest(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory(prefix="quick test ")
        self.addCleanup(folder.cleanup)
        # macOS 的 /var 與 Windows 短檔名可能是別名；與啟動器使用同一個實際路徑，
        # 才能正確比對命令與模擬缺檔，不把同一個檔案誤認為不同位置。
        self.root = Path(folder.name).resolve()
        self.bin = self.root / "tools with spaces"
        self.bin.mkdir()
        self.tools = {
            name: str(self.touch(self.bin / name))
            for name in ("uv", "node", "npm", "cargo", "rustc", "xcode-select")
        }
        self.npm_cli = self.touch(self.bin / "node_modules/npm/bin/npm-cli.js")
        self.tauri = self.touch(self.root / "app/node_modules/@tauri-apps/cli/tauri.js")
        self.frozen = self.touch(self.root / "dist/kikitori-engine/kikitori-engine.exe")
        self.runner = FakeRunner()
        self.output: list[str] = []

    def touch(self, path: Path) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("", encoding="utf-8")
        return path

    def launch(self, mode: str = "source", **kwargs: Any) -> None:
        qt.launch(
            mode,
            root=self.root,
            runner=self.runner,
            which=self.tools.get,
            platform="win32",
            out=self.output.append,
            env=kwargs.pop("env", {}),
            **kwargs,
        )

    def test_source_prepares_and_launches_from_repo_with_spaces(self) -> None:
        self.launch()
        calls = self.runner.calls
        self.assertEqual(
            [c["argv"] for c in calls],
            [
                [self.tools["uv"], "sync", "--locked"],
                [self.tools["node"], str(self.npm_cli), "ci"],
                [self.tools["node"], str(self.tauri), "dev"],
            ],
        )
        self.assertEqual(
            [c["cwd"] for c in calls], [self.root, self.root / "app", self.root / "app"]
        )
        self.assertEqual([c["timeout"] for c in calls], [900, 900, 28800])
        config = self.root / "build/quick-test/source/config"
        self.assertEqual(calls[-1]["env"]["KIKITORI_CONFIG_DIR"], str(config))
        self.assertTrue(config.is_dir())

    def test_frozen_uses_fresh_build_and_absolute_json_command(self) -> None:
        import json

        self.launch("frozen")
        build, app = self.runner.calls[-2:]
        self.assertEqual(
            build["argv"],
            [
                self.tools["uv"],
                "run",
                "--locked",
                "python",
                "packaging/engine/build.py",
                "--no-sidecar",
                "--smoke",
            ],
        )
        self.assertEqual(build["timeout"], 2700)
        self.assertEqual(
            json.loads(app["env"]["KIKITORI_ENGINE_CMD"]), [str(self.frozen)]
        )
        self.assertEqual(app["env"]["KIKITORI_ENGINE_CWD"], str(self.frozen.parent))
        self.assertEqual(
            app["env"]["KIKITORI_CONFIG_DIR"],
            str(self.root / "build/quick-test/frozen/config"),
        )
        self.assertNotIn("KIKITORI_ENGINE_CMD", build["env"])

    def test_fake_and_overrides_are_cleared_but_ca_and_proxy_are_preserved(
        self,
    ) -> None:
        inherited = {
            "KIKITORI_ENGINE_FAKE": "1",
            "KIKITORI_ENGINE_FAKE_HARDWARE": "apple",
            "KIKITORI_ENGINE_FAKE_TRANSLATION": "offline",
            "KIKITORI_ENGINE_CMD": "old",
            "KIKITORI_ENGINE_CWD": "old",
            "KIKITORI_CONFIG_DIR": "old",
            "UV_NO_SYNC": "1",
            "SSL_CERT_FILE": "custom CA",
            "SSL_CERT_DIR": "custom directory",
            "HTTPS_PROXY": "https://private-proxy",
            "PATH": "tools",
        }
        self.launch(env=inherited)
        for call in self.runner.calls:
            env = call["env"]
            self.assertFalse(any(key.startswith("KIKITORI_ENGINE_FAKE") for key in env))
            for key in ("KIKITORI_ENGINE_CMD", "KIKITORI_ENGINE_CWD", "UV_NO_SYNC"):
                self.assertNotIn(key, env)
            for key in ("SSL_CERT_FILE", "SSL_CERT_DIR", "HTTPS_PROXY", "PATH"):
                self.assertEqual(env[key], inherited[key])
        self.assertEqual(inherited["KIKITORI_ENGINE_CMD"], "old")
        self.assertNotIn("private-proxy", "".join(self.output))

    def test_windows_webview_profile_is_independent_of_existing_app(self) -> None:
        self.launch(env={"WEBVIEW2_USER_DATA_FOLDER": "existing app profile"})
        self.assertEqual(
            self.runner.calls[-1]["env"]["WEBVIEW2_USER_DATA_FOLDER"],
            str(self.root / "build/quick-test/source/webview"),
        )

    def test_frozen_uses_its_own_windows_webview_profile(self) -> None:
        self.launch("frozen")
        self.assertEqual(
            self.runner.calls[-1]["env"]["WEBVIEW2_USER_DATA_FOLDER"],
            str(self.root / "build/quick-test/frozen/webview"),
        )

    def test_unix_does_not_add_a_windows_webview_profile(self) -> None:
        qt.launch(
            "source",
            root=self.root,
            runner=self.runner,
            which=self.tools.get,
            platform="linux",
            out=self.output.append,
            env={},
        )
        self.assertNotIn("WEBVIEW2_USER_DATA_FOLDER", self.runner.calls[-1]["env"])

    def test_missing_tool_stops_before_preparation(self) -> None:
        del self.tools["cargo"]
        with self.assertRaises(RuntimeError):
            self.launch()
        self.assertEqual(self.runner.calls, [])
        self.assertIn("https://rustup.rs", "".join(self.output))

    def test_failed_sync_or_npm_stops_following_steps(self) -> None:
        for phase in (1, 2):
            with self.subTest(phase=phase):
                self.runner = FakeRunner(failure=phase)
                with self.assertRaises(RuntimeError):
                    self.launch()
                self.assertEqual(len(self.runner.calls), phase)

    def test_failed_build_does_not_launch_a_stale_frozen_engine(self) -> None:
        self.runner.failure = 3
        with self.assertRaises(RuntimeError):
            self.launch("frozen")
        self.assertEqual(len(self.runner.calls), 3)

    def test_successful_build_without_binary_stops(self) -> None:
        with (
            mock.patch.object(
                Path,
                "is_file",
                autospec=True,
                side_effect=lambda path: path != self.frozen,
            ),
            self.assertRaises(RuntimeError),
        ):
            self.launch("frozen")
        self.assertEqual(len(self.runner.calls), 3)

    def test_missing_local_tauri_does_not_download_with_npx(self) -> None:
        with (
            mock.patch.object(
                Path,
                "is_file",
                autospec=True,
                side_effect=lambda path: path != self.tauri,
            ),
            self.assertRaises(RuntimeError),
        ):
            self.launch()
        self.assertEqual(len(self.runner.calls), 2)

    def test_mac_requires_working_xcode_tools(self) -> None:
        self.runner.failure = 1
        found = qt.check_tools(
            root=self.root,
            env={},
            runner=self.runner,
            which=self.tools.get,
            platform="darwin",
            out=self.output.append,
        )
        self.assertIsNone(found)
        self.assertEqual(
            self.runner.calls[0]["argv"], [self.tools["xcode-select"], "-p"]
        )
        self.assertIn("developer.apple.com", "".join(self.output))

    def test_mac_checks_xcode_successfully(self) -> None:
        found = qt.check_tools(
            root=self.root,
            env={},
            runner=self.runner,
            which=self.tools.get,
            platform="darwin",
            out=self.output.append,
        )
        self.assertIsNotNone(found)
        self.assertEqual(len(self.runner.calls), 1)

    def test_unix_npm_resolved_js_is_used_directly(self) -> None:
        self.tools["npm"] = str(self.npm_cli)
        found = qt.check_tools(
            root=self.root,
            env={},
            runner=self.runner,
            which=self.tools.get,
            platform="linux",
            out=self.output.append,
        )
        self.assertEqual(found["npm_cli"], str(self.npm_cli))

    def test_unknown_mode_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            self.launch("bogus")
        self.assertEqual(self.runner.calls, [])


class MenuTest(unittest.TestCase):
    def test_invalid_option_and_failed_action_return_to_menu(self) -> None:
        answers = iter(["bad", "1", "3", "0"])
        output: list[str] = []
        with (
            mock.patch.object(
                qt, "launch", side_effect=RuntimeError("failed")
            ) as launch,
            mock.patch.object(qt, "check_tools") as check,
        ):
            result = qt.main(input_fn=lambda _: next(answers), out=output.append)
        self.assertEqual(result, 0)
        launch.assert_called_once()
        check.assert_called_once()
        self.assertIn("failed", "".join(output))

    def test_cancelled_action_returns_to_menu(self) -> None:
        answers = iter(["2", "0"])
        output: list[str] = []
        with mock.patch.object(qt, "launch", side_effect=KeyboardInterrupt):
            self.assertEqual(
                qt.main(input_fn=lambda _: next(answers), out=output.append), 0
            )
        self.assertIn("取消", "".join(output))

    def test_end_of_input_exits(self) -> None:
        self.assertEqual(
            qt.main(input_fn=mock.Mock(side_effect=EOFError), out=mock.Mock()), 0
        )


class ProcessTest(unittest.TestCase):
    def test_real_child_exit_code_is_returned(self) -> None:
        result = qt.run_command(
            [sys.executable, "-c", "raise SystemExit(3)"],
            cwd=ROOT,
            env=os.environ,
            timeout=5,
        )
        self.assertEqual(result, 3)

    def test_real_child_timeout_terminates_the_child(self) -> None:
        children: list[subprocess.Popen[bytes]] = []
        real_popen = subprocess.Popen

        def record(*args: Any, **kwargs: Any) -> subprocess.Popen[bytes]:
            child = real_popen(*args, **kwargs)
            if len(args[0]) > 1 and args[0][0] == sys.executable:
                children.append(child)
            return child

        started = time.monotonic()
        with (
            mock.patch.object(qt.subprocess, "Popen", side_effect=record),
            self.assertRaises(subprocess.TimeoutExpired),
        ):
            qt.run_command(
                [sys.executable, "-c", "import time; time.sleep(30)"],
                cwd=ROOT,
                env=os.environ,
                timeout=0.2,
            )
        self.assertLess(time.monotonic() - started, 10)
        self.assertEqual(len(children), 1)
        self.assertIsNotNone(children[0].poll())

    def test_keyboard_interrupt_cleans_only_the_started_process(self) -> None:
        child = mock.Mock()
        child.wait.side_effect = KeyboardInterrupt
        with (
            mock.patch.object(qt.subprocess, "Popen", return_value=child),
            mock.patch.object(qt, "stop_process_tree") as stop,
            self.assertRaises(KeyboardInterrupt),
        ):
            qt.run_command(["app"], cwd=ROOT, env={}, timeout=5)
        stop.assert_called_once_with(child)

    def test_windows_cleanup_targets_pid_and_its_tree(self) -> None:
        child = mock.Mock(pid=1234)
        with (
            mock.patch.object(qt.sys, "platform", "win32"),
            mock.patch.object(
                qt.subprocess, "run", return_value=subprocess.CompletedProcess([], 0)
            ) as run,
        ):
            qt.stop_process_tree(child)
        self.assertEqual(
            run.call_args.args[0], ["taskkill", "/PID", "1234", "/T", "/F"]
        )
        self.assertIsNotNone(run.call_args.kwargs["timeout"])

    def test_failed_tree_cleanup_is_uncertain_even_when_parent_has_exited(self) -> None:
        child = mock.Mock(pid=1234)
        child.poll.return_value = 0
        with (
            mock.patch.object(qt.sys, "platform", "win32"),
            mock.patch.object(
                qt.subprocess, "run", return_value=subprocess.CompletedProcess([], 128)
            ),
            self.assertRaisesRegex(RuntimeError, "確認"),
        ):
            qt.stop_process_tree(child)
        child.kill.assert_not_called()

    def test_cleanup_command_error_does_not_kill_an_exited_parent(self) -> None:
        child = mock.Mock(pid=1234)
        child.poll.return_value = 0
        with (
            mock.patch.object(qt.sys, "platform", "win32"),
            mock.patch.object(
                qt.subprocess, "run", side_effect=OSError("taskkill unavailable")
            ),
            self.assertRaisesRegex(RuntimeError, "確認"),
        ):
            qt.stop_process_tree(child)
        child.kill.assert_not_called()

    def test_windows_cleanup_failure_stops_child_and_reports_uncertain_tree(
        self,
    ) -> None:
        for error in (
            OSError("cannot start taskkill"),
            subprocess.TimeoutExpired("taskkill", 15),
        ):
            with self.subTest(error=type(error).__name__):
                child = mock.Mock(pid=1234)
                child.poll.return_value = None
                with (
                    mock.patch.object(qt.sys, "platform", "win32"),
                    mock.patch.object(qt.subprocess, "run", side_effect=error),
                    self.assertRaisesRegex(RuntimeError, "確認") as raised,
                ):
                    qt.stop_process_tree(child)
                self.assertIs(raised.exception.__cause__, error)
                child.kill.assert_called_once_with()
                child.wait.assert_called_once()

    def test_posix_cleanup_failure_keeps_its_cause(self) -> None:
        error = OSError("cannot stop process group")
        child = mock.Mock(pid=1234)
        child.poll.return_value = None
        with (
            mock.patch.object(qt.sys, "platform", "darwin"),
            mock.patch.object(qt.os, "killpg", create=True, side_effect=error),
            self.assertRaisesRegex(RuntimeError, "確認") as raised,
        ):
            qt.stop_process_tree(child)
        self.assertIs(raised.exception.__cause__, error)
        child.kill.assert_called_once_with()
        child.wait.assert_called_once()


@unittest.skipIf(sys.platform == "win32", "quick-test.command 是 POSIX shell 腳本")
class CommandScriptTest(unittest.TestCase):
    def test_finder_path_includes_homebrew_keg_only_tools(self) -> None:
        # Finder 啟動不讀 shell 設定；Homebrew 的 rustup 與 node@24 是 keg-only，
        # 不進 brew 的 bin。啟動器沒加它們的路徑，就算已安裝仍會回報缺少工具。
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            seen = home / "path.txt"
            uv = home / ".local/bin/uv"
            uv.parent.mkdir(parents=True)
            uv.write_text(
                f'#!/bin/sh\nprintf %s "$PATH" > "{seen}"\n', encoding="utf-8"
            )
            uv.chmod(0o755)
            subprocess.run(
                ["/bin/sh", str(ROOT / "quick-test.command")],
                env={"HOME": str(home), "PATH": "/usr/bin:/bin"},
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                timeout=30,
                check=False,
            )
            entries = seen.read_text(encoding="utf-8").split(os.pathsep)
        self.assertIn("/opt/homebrew/opt/rustup/bin", entries)
        self.assertIn("/usr/local/opt/rustup/bin", entries)
        self.assertIn("/opt/homebrew/opt/node@24/bin", entries)
        self.assertIn("/usr/local/opt/node@24/bin", entries)


if __name__ == "__main__":
    unittest.main()
