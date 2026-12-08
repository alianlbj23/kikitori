"""運算主機啟動選單（`scripts/server.py`）的測試。

選單在 Windows、macOS、Linux 都要能用，所以邏輯寫在 Python；這裡把外部指令（uv、tmux、
nvidia-smi、ollama）換成只記錄參數的假實作，三種平台的行為都在任何一台電腦上測得到。
"""

import importlib.util
import os
import tempfile
import unittest
from collections.abc import Mapping, Sequence
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "kikitori_server_menu", ROOT / "scripts" / "server.py"
)
assert SPEC is not None and SPEC.loader is not None
sv = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(sv)

HOST_COMMAND = ["uv", "run", "--locked", "--no-dev", "kikitori", "host"]
SESSION = "=kikitori-server"


class World:
    """假的電腦：記錄選單執行了哪些指令，並模擬 tmux 的工作階段。"""

    def __init__(
        self,
        answers: Sequence[str],
        *,
        tools: Sequence[str] = ("uv", "tmux"),
        session: bool = False,
        platform: str = "linux",
        env: Mapping[str, str] | None = None,
        terminal: bool = True,
        root: Path = ROOT,
    ) -> None:
        self.root = root
        self.answers = list(answers)
        self.tools = set(tools)
        self.session = session
        self.platform = platform
        self.env = dict(env or {"PATH": "/usr/bin", "HOME": "/home/me"})
        self.terminal = terminal
        self.calls: list[list[str]] = []
        self.run_env: list[dict[str, str]] = []
        self.run_cwd: list[Path] = []
        self.lines: list[str] = []
        self.status: dict[str, int] = {}
        self.output: dict[str, str] = {}
        self.timeouts: set[str] = set()
        # 收到幾次 Ctrl+C 後工作階段自己結束；None 表示怎麼送都不結束
        self.quits_after_interrupts: int | None = None
        self.interrupts = 0
        self.slept = 0.0

    def which(self, name: str) -> str | None:
        return f"/fake/{name}" if name in self.tools else None

    def input(self, prompt: str) -> str:
        self.lines.append(prompt)
        if not self.answers:
            raise EOFError
        answer = self.answers.pop(0)
        if answer == "^C":
            raise KeyboardInterrupt
        return answer

    def out(self, text: str) -> None:
        self.lines.append(text)

    def sleep(self, seconds: float) -> None:
        self.slept += seconds

    def _tmux(self, argv: Sequence[str]) -> int:
        action = argv[1]
        if action == "has-session":
            return 0 if self.session else 1
        if action == "new-session":
            self.session = True
        elif action == "kill-session":
            self.session = False
        elif action == "send-keys":
            self.interrupts += 1
            if self.interrupts == self.quits_after_interrupts:
                self.session = False
        return self.status.get("tmux " + action, 0)

    def _record(self, argv: Sequence[str]) -> int:
        self.calls.append(list(argv))
        if argv[0] == "tmux":
            return self._tmux(argv)
        return self.status.get(argv[0], 0)

    def run(self, argv: Sequence[str], *, cwd: Path, env: Mapping[str, str]) -> int:
        self.run_env.append(dict(env))
        self.run_cwd.append(cwd)
        return self._record(argv)

    def capture(
        self, argv: Sequence[str], *, cwd: Path, env: Mapping[str, str], timeout: float
    ) -> tuple[int, str]:
        if argv[0] in self.timeouts:
            self.calls.append(list(argv))
            raise sv.CommandTimeout(argv[0], timeout)
        return self._record(argv), self.output.get(argv[0], "")

    def main(self) -> int:
        return sv.main(
            input_fn=self.input,
            out=self.out,
            which=self.which,
            run=self.run,
            capture=self.capture,
            sleep=self.sleep,
            env=self.env,
            platform=self.platform,
            is_terminal=lambda: self.terminal,
            root=self.root,
        )

    @property
    def screen(self) -> str:
        return "\n".join(self.lines)

    def tmux_calls(self, action: str) -> list[list[str]]:
        return [c for c in self.calls if c[:2] == ["tmux", action]]


class ForegroundTest(unittest.TestCase):
    def test_opens_the_compute_host_menu_in_the_foreground(self) -> None:
        world = World(["1", "7"])
        self.assertEqual(world.main(), 0)
        self.assertIn(HOST_COMMAND, world.calls)
        self.assertEqual(world.run_cwd[-1], ROOT)
        # 選單與裝置名稱是中文：終端機的地區設定不是 UTF-8 時仍以 UTF-8 讀寫
        self.assertEqual(world.run_env[-1]["PYTHONUTF8"], "1")

    def test_works_without_tmux_on_windows(self) -> None:
        world = World(["1", "7"], tools=["uv"], platform="win32")
        self.assertEqual(world.main(), 0)
        self.assertIn(HOST_COMMAND, world.calls)
        self.assertEqual(world.tmux_calls("has-session"), [])

    def test_is_refused_while_the_background_host_runs(self) -> None:
        # 兩個運算主機會搶同一個埠
        world = World(["1", "7"], session=True)
        self.assertEqual(world.main(), 0)
        self.assertNotIn(HOST_COMMAND, world.calls)
        self.assertIn("背景已經有一個運算主機在執行", world.screen)

    def test_reports_a_host_menu_that_failed(self) -> None:
        world = World(["1", "7"])
        world.status["uv"] = 1
        self.assertEqual(world.main(), 0)
        self.assertIn("運算主機選單沒有正常結束（結束碼 1）", world.screen)


class MenuTest(unittest.TestCase):
    def test_end_of_input_quits(self) -> None:
        world = World([])
        self.assertEqual(world.main(), 0)
        self.assertEqual(world.calls, [])

    def test_ctrl_c_at_the_menu_quits(self) -> None:
        world = World(["^C"])
        self.assertEqual(world.main(), 0)

    def test_invalid_choice_is_reported_and_the_menu_returns(self) -> None:
        world = World(["9", "7"])
        self.assertEqual(world.main(), 0)
        self.assertIn("無效的選項：9", world.screen)
        self.assertEqual(world.screen.count("kikitori 運算主機"), 2)

    def test_missing_uv_explains_how_to_install_it(self) -> None:
        world = World(["1"], tools=[])
        self.assertEqual(world.main(), 1)
        self.assertIn("找不到 uv", world.screen)
        self.assertIn("https://docs.astral.sh/uv/", world.screen)
        self.assertEqual(world.calls, [])

    def test_refuses_to_run_without_a_terminal(self) -> None:
        # 提供運算要能按鍵配對；輸入不是終端機（nohup、排程）時啟動了也馬上結束
        world = World(["1"], terminal=False)
        self.assertEqual(world.main(), 1)
        self.assertIn("要在終端機裡執行", world.screen)
        self.assertEqual(world.calls, [])

    def test_finds_uv_where_its_installer_puts_it(self) -> None:
        # SSH 的非互動登入與雙擊啟動不一定讀 shell 設定檔
        world = World(["1", "7"], env={"PATH": "/usr/bin", "HOME": "/home/me"})
        world.main()
        first = world.run_env[-1]["PATH"].split(os.pathsep)[0]
        self.assertEqual(Path(first), Path("/home/me") / ".local" / "bin")

    def test_install_runs_a_locked_sync_without_dev_tools(self) -> None:
        world = World(["6", "7"])
        self.assertEqual(world.main(), 0)
        self.assertIn(["uv", "sync", "--locked", "--no-dev"], world.calls)
        self.assertIn("相依套件已就緒", world.screen)

    def test_install_reports_a_failed_sync(self) -> None:
        world = World(["6", "7"])
        world.status["uv"] = 2
        self.assertEqual(world.main(), 0)
        self.assertIn("安裝失敗", world.screen)
        self.assertNotIn("相依套件已就緒", world.screen)


class BackgroundTest(unittest.TestCase):
    def test_start_runs_the_host_menu_inside_tmux_and_attaches(self) -> None:
        world = World(["2", "7"])
        self.assertEqual(world.main(), 0)
        (created,) = world.tmux_calls("new-session")
        self.assertEqual(created[2:7], ["-d", "-s", "kikitori-server", "-c", str(ROOT)])
        # tmux 伺服器已經在執行時，新工作階段拿到的是伺服器啟動當時的環境：用 env 帶過去
        self.assertEqual(created[7], "env")
        self.assertTrue(created[8].startswith("PATH="))
        self.assertEqual(created[9], "PYTHONUTF8=1")
        self.assertEqual(created[10:], HOST_COMMAND)
        self.assertEqual(
            world.tmux_calls("attach-session"),
            [["tmux", "attach-session", "-t", SESSION]],
        )

    def test_start_attaches_to_a_host_already_running(self) -> None:
        world = World(["2", "7"], session=True)
        self.assertEqual(world.main(), 0)
        self.assertEqual(world.tmux_calls("new-session"), [])
        self.assertEqual(len(world.tmux_calls("attach-session")), 1)
        self.assertIn("背景的運算主機已經在執行", world.screen)

    def test_attach_switches_client_when_already_inside_tmux(self) -> None:
        # 在 tmux 裡再 attach 會變成巢狀
        world = World(
            ["3", "7"],
            session=True,
            env={"PATH": "/usr/bin", "HOME": "/home/me", "TMUX": "/tmp/tmux-1/x,1,0"},
        )
        self.assertEqual(world.main(), 0)
        self.assertEqual(world.tmux_calls("attach-session"), [])
        self.assertEqual(
            world.tmux_calls("switch-client"),
            [["tmux", "switch-client", "-t", SESSION]],
        )

    def test_start_reports_a_session_that_cannot_be_created(self) -> None:
        world = World(["2", "7"])
        world.status["tmux new-session"] = 1
        self.assertEqual(world.main(), 0)
        self.assertIn("無法建立 tmux 工作階段", world.screen)
        self.assertEqual(world.tmux_calls("attach-session"), [])

    def test_needs_tmux_and_says_how_to_get_it_on_linux(self) -> None:
        world = World(["2", "3", "4", "7"], tools=["uv"])
        self.assertEqual(world.main(), 0)
        self.assertEqual(world.screen.count("找不到 tmux"), 3)
        self.assertIn("sudo apt install tmux", world.screen)
        self.assertEqual(world.calls, [])

    def test_needs_tmux_and_says_how_to_get_it_on_macos(self) -> None:
        world = World(["2", "7"], tools=["uv"], platform="darwin")
        self.assertEqual(world.main(), 0)
        self.assertIn("brew install tmux", world.screen)

    def test_windows_has_no_background_mode(self) -> None:
        # Windows 沒有 tmux：不叫使用者去裝，直接說明改用前景
        world = World(["2", "7"], tools=["uv"], platform="win32")
        self.assertEqual(world.main(), 0)
        self.assertIn("Windows 沒有 tmux", world.screen)
        self.assertNotIn("apt install", world.screen)
        self.assertEqual(world.calls, [])

    def test_resume_without_a_background_host_says_so(self) -> None:
        world = World(["3", "7"])
        self.assertEqual(world.main(), 0)
        self.assertIn("背景沒有運算主機在執行", world.screen)
        self.assertEqual(world.tmux_calls("attach-session"), [])

    def test_stop_asks_first_and_keeps_the_host_on_no(self) -> None:
        world = World(["4", "", "7"], session=True)
        self.assertEqual(world.main(), 0)
        self.assertIn("沒有停止", world.screen)
        self.assertEqual(world.tmux_calls("send-keys"), [])
        self.assertTrue(world.session)

    def test_stop_lets_the_host_disconnect_by_itself(self) -> None:
        # 第一次 Ctrl+C 離開「提供運算中」，第二次離開選單
        world = World(["4", "y", "7"], session=True)
        world.quits_after_interrupts = 2
        self.assertEqual(world.main(), 0)
        # send-keys 要的是窗格：目標結尾的冒號不能省，只寫 =名稱 會找不到
        self.assertEqual(
            world.tmux_calls("send-keys"),
            [["tmux", "send-keys", "-t", SESSION + ":", "C-c"]] * 2,
        )
        self.assertEqual(world.tmux_calls("kill-session"), [])
        self.assertIn("已停止背景的運算主機", world.screen)

    def test_stop_kills_a_host_that_does_not_quit_in_time(self) -> None:
        world = World(["4", "Y", "7"], session=True)
        self.assertEqual(world.main(), 0)
        self.assertEqual(
            world.tmux_calls("kill-session"),
            [["tmux", "kill-session", "-t", SESSION]],
        )
        self.assertGreaterEqual(world.slept, sv.STOP_WAIT_SECONDS)
        self.assertIn("強制關閉", world.screen)
        self.assertIn("已停止背景的運算主機", world.screen)

    def test_stop_reports_a_session_that_cannot_be_killed(self) -> None:
        world = World(["4", "y", "7"], session=True)
        world.status["tmux kill-session"] = 1
        self.assertEqual(world.main(), 0)
        self.assertIn("無法關閉 tmux 工作階段", world.screen)
        self.assertNotIn("已停止背景的運算主機", world.screen)

    def test_stop_without_a_background_host_says_so(self) -> None:
        world = World(["4", "7"])
        self.assertEqual(world.main(), 0)
        self.assertIn("背景沒有運算主機在執行", world.screen)


class LocalPackagesTest(unittest.TestCase):
    """`build/host-wheels/` 裡自行編譯的套件（例如 CUDA 版的 CTranslate2）。"""

    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.wheels = self.root / "build" / "host-wheels"

    def add(self, name: str) -> Path:
        self.wheels.mkdir(parents=True, exist_ok=True)
        path = self.wheels / name
        path.write_bytes(b"")
        return path

    def test_packages_are_layered_over_the_locked_environment(self) -> None:
        # --with 疊在鎖定的環境上：uv sync 不會把自己編的版本換回 PyPI 的
        b = self.add("b-1.0-py3-none-any.whl")
        a = self.add("a-1.0-cp312-cp312-linux_aarch64.whl")
        world = World(["1", "7"], root=self.root)
        self.assertEqual(world.main(), 0)
        self.assertIn(
            [
                "uv",
                "run",
                "--locked",
                "--no-dev",
                "--with",
                str(a),
                "--with",
                str(b),
                "kikitori",
                "host",
            ],
            world.calls,
        )
        self.assertIn("a-1.0-cp312-cp312-linux_aarch64.whl", world.screen)

    def test_background_host_gets_the_same_packages(self) -> None:
        a = self.add("a-1.0-py3-none-any.whl")
        world = World(["2", "7"], root=self.root)
        self.assertEqual(world.main(), 0)
        (created,) = world.tmux_calls("new-session")
        self.assertEqual(
            created[-8:],
            ["uv", "run", "--locked", "--no-dev", "--with", str(a), "kikitori", "host"],
        )

    def test_only_wheel_files_directly_in_the_folder_count(self) -> None:
        self.add("notes.txt")
        self.add("a-1.0-py3-none-any.whl.part")
        (self.wheels / "nested.whl").mkdir()
        world = World(["1", "7"], root=self.root)
        self.assertEqual(world.main(), 0)
        self.assertIn(HOST_COMMAND, world.calls)

    def test_no_folder_means_the_plain_command(self) -> None:
        world = World(["1", "7"], root=self.root)
        self.assertEqual(world.main(), 0)
        self.assertIn(HOST_COMMAND, world.calls)
        self.assertNotIn("自行編譯的套件", world.screen)

    def test_environment_check_lists_them(self) -> None:
        self.add("ctranslate2-4.9.1-cp312-cp312-linux_aarch64.whl")
        world = World(["5", "7"], root=self.root)
        self.assertEqual(world.main(), 0)
        self.assertIn(
            "自行編譯的套件：ctranslate2-4.9.1-cp312-cp312-linux_aarch64.whl",
            world.screen,
        )

    def test_environment_check_says_when_there_are_none(self) -> None:
        world = World(["5", "7"], root=self.root)
        self.assertEqual(world.main(), 0)
        self.assertIn("自行編譯的套件：沒有", world.screen)


class EnvironmentTest(unittest.TestCase):
    def test_reports_what_is_installed(self) -> None:
        world = World(["5", "7"], tools=["uv", "tmux", "nvidia-smi", "ollama"])
        world.output.update(
            {
                "uv": "uv 0.9.0",
                "nvidia-smi": "NVIDIA GeForce RTX 4090, 24564 MiB, 812 MiB",
                "ollama": "NAME          ID\nqwen3.5:9b    abc",
            }
        )
        self.assertEqual(world.main(), 0)
        self.assertIn("uv：uv 0.9.0", world.screen)
        self.assertIn("RTX 4090, 24564 MiB, 812 MiB", world.screen)
        self.assertIn("qwen3.5:9b", world.screen)
        self.assertIn("tmux：已安裝；背景沒有運算主機在執行", world.screen)

    def test_reports_what_is_missing(self) -> None:
        world = World(["5", "7"], tools=["uv"])
        self.assertEqual(world.main(), 0)
        self.assertIn("顯示卡：找不到 nvidia-smi", world.screen)
        self.assertIn("Ollama：找不到", world.screen)
        self.assertIn("tmux：找不到", world.screen)

    def test_reports_a_running_background_host(self) -> None:
        world = World(["5", "7"], session=True)
        self.assertEqual(world.main(), 0)
        self.assertIn("tmux：已安裝；背景的運算主機執行中", world.screen)

    def test_a_stuck_nvidia_smi_does_not_hang_the_menu(self) -> None:
        # 驅動程式壞掉時 nvidia-smi 會卡住不回來
        world = World(["5", "7"], tools=["uv", "nvidia-smi"])
        world.timeouts.add("nvidia-smi")
        self.assertEqual(world.main(), 0)
        self.assertIn("nvidia-smi 沒有在 10 秒內回應", world.screen)
        self.assertIn("Ollama：找不到", world.screen)

    def test_reports_an_ollama_service_that_is_not_running(self) -> None:
        world = World(["5", "7"], tools=["uv", "ollama"])
        world.status["ollama"] = 1
        world.output["ollama"] = "Error: could not connect to ollama app"
        self.assertEqual(world.main(), 0)
        self.assertIn("Ollama：已安裝，但連不上服務", world.screen)

    def test_macos_does_not_look_for_an_nvidia_card(self) -> None:
        world = World(["5", "7"], tools=["uv"], platform="darwin")
        self.assertEqual(world.main(), 0)
        self.assertNotIn("nvidia-smi", world.screen)

    def test_windows_does_not_mention_tmux(self) -> None:
        world = World(["5", "7"], tools=["uv"], platform="win32")
        self.assertEqual(world.main(), 0)
        self.assertNotIn("tmux：", world.screen)


class RealCommandTest(unittest.TestCase):
    """真的啟動子行程（只執行目前的 Python），確認不經 shell、有時限。"""

    def test_capture_returns_status_and_output(self) -> None:
        import sys

        code, text = sv.run_captured(
            [sys.executable, "-c", "import sys; print('好'); sys.exit(3)"],
            cwd=ROOT,
            env={**os.environ, "PYTHONUTF8": "1"},
            timeout=30,
        )
        self.assertEqual((code, text.strip()), (3, "好"))

    def test_capture_stops_a_command_that_takes_too_long(self) -> None:
        import sys

        with self.assertRaises(sv.CommandTimeout):
            sv.run_captured(
                [sys.executable, "-c", "import time; time.sleep(30)"],
                cwd=ROOT,
                env=dict(os.environ),
                timeout=0.5,
            )

    def test_capture_reports_a_command_that_cannot_start(self) -> None:
        with self.assertRaises(OSError):
            sv.run_captured(
                [str(ROOT / "no-such-program")],
                cwd=ROOT,
                env=dict(os.environ),
                timeout=5,
            )

    def test_interactive_run_returns_the_exit_code(self) -> None:
        import sys

        code = sv.run_interactive(
            [sys.executable, "-c", "import sys; sys.exit(4)"],
            cwd=ROOT,
            env=dict(os.environ),
        )
        self.assertEqual(code, 4)


if __name__ == "__main__":
    unittest.main()
