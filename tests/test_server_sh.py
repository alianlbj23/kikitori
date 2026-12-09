"""運算主機啟動檔（`server.sh`、`server.command`、`server.cmd`）的測試。

啟動檔只負責找到 uv 再執行 `scripts/server.py`（選單本身，單元測試在
`test_server_menu.py`）。這裡在 Linux／macOS 上以虛擬終端機（pty）從 `server.sh` 一路跑到
選單：`uv` 換成假指令（啟動選單時改用目前的 Python 執行，其餘只記錄參數），`tmux` 也是
假的，不真的啟動運算主機。Windows 上只檢查檔案本身（換行、shebang、執行的指令）。
"""

import os
import select
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "server.sh"
BASH = shutil.which("bash")
TIMEOUT_SECONDS = 60.0
# 腳本自己用到的外部指令（uv、tmux 另外以假指令提供）。
TOOLS = ("dirname",)
MENU_COMMAND = "uv run --no-project --python 3.12 python -X utf8 scripts/server.py"

# 啟動選單的那一次不記錄，改用執行測試的 Python 真的把選單跑起來；選單之後叫的 uv
# （run kikitori host、sync、--version）才記錄。
FAKE_UV = """#!/bin/sh
if [ "uv $*" = "$FAKE_MENU_COMMAND" ]; then
    exec "$FAKE_PYTHON" -X utf8 scripts/server.py
fi
echo "uv $*" >> "$FAKE_LOG"
if [ "$1" = "--version" ]; then echo "uv 0.0.0 (fake)"; fi
exit "${FAKE_UV_STATUS:-0}"
"""

# has-session 的結束碼由 FAKE_TMUX_HAS 決定（0＝背景已經有工作階段）；kill-session 之後
# 一律回報不存在，模擬工作階段被關掉。
FAKE_TMUX = """#!/bin/sh
echo "tmux $*" >> "$FAKE_LOG"
case "$1" in
    has-session)
        if [ -e "$FAKE_LOG.killed" ]; then exit 1; fi
        exit "${FAKE_TMUX_HAS:-1}"
        ;;
    kill-session) : > "$FAKE_LOG.killed" ;;
esac
exit 0
"""


class FileTest(unittest.TestCase):
    def test_uses_unix_newlines_and_a_bash_shebang(self) -> None:
        # CRLF 的 shebang 在 Linux 上找不到直譯器（bash\r）；.gitattributes 固定為 LF
        data = SCRIPT.read_bytes()
        self.assertTrue(data.startswith(b"#!/usr/bin/env bash\n"))
        self.assertNotIn(b"\r", data)

    def test_gitattributes_keeps_shell_scripts_lf(self) -> None:
        rules = (ROOT / ".gitattributes").read_text(encoding="utf-8").splitlines()
        self.assertIn("*.sh text eol=lf", rules)

    def test_macos_launcher_uses_unix_newlines(self) -> None:
        # Finder 直接執行 .command：CRLF 的 shebang 找不到直譯器
        data = (ROOT / "server.command").read_bytes()
        self.assertTrue(data.startswith(b"#!/bin/sh\n"))
        self.assertNotIn(b"\r", data)

    def test_windows_launcher_uses_crlf(self) -> None:
        # cmd 會把只有 LF 的批次檔讀錯行（標籤找不到）
        data = (ROOT / "server.cmd").read_bytes()
        self.assertIn(b"\r\n", data)
        self.assertNotIn(b"\n", data.replace(b"\r\n", b""))

    def test_every_launcher_runs_the_same_menu(self) -> None:
        # --no-project：相依套件還沒安裝時選單也要能開
        for name in ("server.sh", "server.command", "server.cmd"):
            with self.subTest(name):
                text = (ROOT / name).read_text(encoding="utf-8")
                self.assertIn(MENU_COMMAND, text)

    def test_every_launcher_explains_a_missing_uv(self) -> None:
        for name in ("server.sh", "server.command", "server.cmd"):
            with self.subTest(name):
                text = (ROOT / name).read_text(encoding="utf-8")
                self.assertIn("找不到 uv", text)
                self.assertIn(
                    "https://docs.astral.sh/uv/getting-started/installation/", text
                )


@unittest.skipUnless(
    os.name == "posix" and BASH, "server.sh 只在 Linux／macOS 的 bash 上執行"
)
class MenuTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        self.log = self.tmp / "calls.log"
        for tool in TOOLS:
            found = shutil.which(tool)
            assert found, tool
            (self.bin / tool).symlink_to(found)
        self.fake("uv", FAKE_UV)

    def fake(self, name: str, body: str) -> None:
        path = self.bin / name
        # 先拿掉同名的連結：直接寫會寫進連結指向的真正指令
        path.unlink(missing_ok=True)
        path.write_text(body, encoding="utf-8")
        path.chmod(path.stat().st_mode | stat.S_IXUSR)

    def env(self, **extra: str) -> dict[str, str]:
        # HOME 指到空資料夾、PATH 只有假指令：這台電腦真的裝的 uv／tmux 不會被叫到
        return {
            "HOME": str(self.tmp),
            "PATH": str(self.bin),
            "FAKE_LOG": str(self.log),
            "FAKE_MENU_COMMAND": MENU_COMMAND,
            "FAKE_PYTHON": sys.executable,
            "TERM": "dumb",
            **extra,
        }

    def calls(self) -> list[str]:
        if not self.log.exists():
            return []
        return self.log.read_text(encoding="utf-8").splitlines()

    def run_menu(self, answers: str, **extra: str) -> tuple[int, str]:
        """在虛擬終端機裡執行腳本並送出 `answers`；回傳結束碼與畫面上的文字。"""
        import pty

        assert BASH is not None
        master, slave = pty.openpty()
        try:
            proc = subprocess.Popen(
                [BASH, str(SCRIPT)],
                stdin=slave,
                stdout=slave,
                stderr=slave,
                env=self.env(**extra),
                start_new_session=True,
            )
        finally:
            os.close(slave)
        output = b""
        try:
            os.write(master, answers.encode())
            deadline = time.monotonic() + TIMEOUT_SECONDS
            while time.monotonic() < deadline:
                ready, _, _ = select.select([master], [], [], 0.1)
                if ready:
                    try:
                        chunk = os.read(master, 4096)
                    except OSError:
                        # Linux：子行程結束、終端機另一端關閉時 read 丟 EIO
                        break
                    if not chunk:
                        break
                    output += chunk
                elif proc.poll() is not None:
                    break
            else:
                proc.kill()
                self.fail(f"server.sh 沒有結束：{output.decode('utf-8', 'replace')}")
            code = proc.wait(timeout=TIMEOUT_SECONDS)
        finally:
            os.close(master)
            if proc.poll() is None:
                proc.kill()
                proc.wait()
        return code, output.decode("utf-8", "replace")

    def test_opens_the_compute_host_menu_in_the_foreground(self) -> None:
        code, screen = self.run_menu("1\n7\n")
        self.assertEqual(code, 0, screen)
        self.assertEqual(self.calls(), ["uv run --locked --no-dev kikitori host"])

    def test_end_of_input_quits(self) -> None:
        # Ctrl+D：select 不執行內容就結束，腳本不能因此無限重印選單
        code, screen = self.run_menu("\x04")
        self.assertEqual(code, 0, screen)
        self.assertEqual(self.calls(), [])

    def test_invalid_choice_is_reported_and_the_menu_returns(self) -> None:
        code, screen = self.run_menu("9\n7\n")
        self.assertEqual(code, 0, screen)
        self.assertIn("無效的選項：9", screen)

    def test_background_start_runs_the_host_menu_inside_tmux(self) -> None:
        self.fake("tmux", FAKE_TMUX)
        code, screen = self.run_menu("2\n7\n")
        self.assertEqual(code, 0, screen)
        started = [c for c in self.calls() if c.startswith("tmux new-session")]
        self.assertEqual(len(started), 1, self.calls())
        self.assertIn("-d -s kikitori-server", started[0])
        # PATH 與 PYTHONUTF8 用 env 帶進去：tmux 伺服器的環境不是這支腳本的
        self.assertIn(f"env PATH={self.tmp}/.local/bin:", started[0])
        self.assertTrue(
            started[0].endswith("PYTHONUTF8=1 uv run --locked --no-dev kikitori host"),
            started[0],
        )
        self.assertIn("tmux attach-session -t =kikitori-server", self.calls())

    def test_background_start_attaches_to_a_host_already_running(self) -> None:
        self.fake("tmux", FAKE_TMUX)
        code, screen = self.run_menu("2\n7\n", FAKE_TMUX_HAS="0")
        self.assertEqual(code, 0, screen)
        self.assertFalse([c for c in self.calls() if "new-session" in c])
        self.assertIn("tmux attach-session -t =kikitori-server", self.calls())

    def test_foreground_is_refused_while_the_background_host_runs(self) -> None:
        # 兩個運算主機會搶同一個埠
        self.fake("tmux", FAKE_TMUX)
        code, screen = self.run_menu("1\n7\n", FAKE_TMUX_HAS="0")
        self.assertEqual(code, 0, screen)
        self.assertFalse([c for c in self.calls() if c.startswith("uv run")])
        self.assertIn("背景已經有一個運算主機在執行", screen)

    def test_background_needs_tmux(self) -> None:
        code, screen = self.run_menu("2\n3\n4\n7\n")
        self.assertEqual(code, 0, screen)
        self.assertEqual(screen.count("找不到 tmux"), 3, screen)
        self.assertEqual(self.calls(), [])

    def test_resume_without_a_background_host_says_so(self) -> None:
        self.fake("tmux", FAKE_TMUX)
        code, screen = self.run_menu("3\n7\n")
        self.assertEqual(code, 0, screen)
        self.assertIn("背景沒有運算主機在執行", screen)
        self.assertFalse([c for c in self.calls() if "attach-session" in c])

    def test_stop_asks_first_and_keeps_the_host_on_no(self) -> None:
        self.fake("tmux", FAKE_TMUX)
        code, screen = self.run_menu("4\nn\n7\n", FAKE_TMUX_HAS="0")
        self.assertEqual(code, 0, screen)
        self.assertIn("沒有停止", screen)
        self.assertFalse(
            [c for c in self.calls() if "send-keys" in c or "kill-session" in c]
        )

    def test_stop_interrupts_first_and_kills_what_does_not_quit(self) -> None:
        # 假的工作階段送 Ctrl+C 也不會結束：選單等滿 10 秒才強制關閉
        self.fake("tmux", FAKE_TMUX)
        code, screen = self.run_menu("4\ny\n7\n", FAKE_TMUX_HAS="0")
        self.assertEqual(code, 0, screen)
        calls = self.calls()
        interrupt = "tmux send-keys -t =kikitori-server: C-c"
        kill = "tmux kill-session -t =kikitori-server"
        self.assertEqual(calls.count(interrupt), 2, calls)
        self.assertIn(kill, calls)
        self.assertLess(calls.index(interrupt), calls.index(kill))
        self.assertIn("已停止背景的運算主機", screen)

    def test_install_reports_a_failed_sync(self) -> None:
        code, screen = self.run_menu("6\n7\n", FAKE_UV_STATUS="1")
        self.assertEqual(code, 0, screen)
        self.assertEqual(self.calls(), ["uv sync --locked --no-dev"])
        self.assertIn("安裝失敗", screen)

    def test_check_environment_reports_what_is_missing(self) -> None:
        code, screen = self.run_menu("5\n7\n")
        self.assertEqual(code, 0, screen)
        self.assertIn("uv：uv 0.0.0 (fake)", screen)
        # 選單在真的平台上跑：macOS 不找 nvidia-smi（Mac 沒有 NVIDIA 驅動程式）
        if sys.platform == "darwin":
            self.assertIn("macOS 沒有 NVIDIA 驅動程式", screen)
        else:
            self.assertIn("找不到 nvidia-smi", screen)
        self.assertIn("Ollama：找不到", screen)
        self.assertIn("tmux：找不到", screen)

    def test_missing_uv_explains_how_to_install_it(self) -> None:
        (self.bin / "uv").unlink()
        code, screen = self.run_menu("")
        self.assertEqual(code, 1, screen)
        self.assertIn("找不到 uv", screen)
        self.assertIn("docs.astral.sh/uv", screen)

    def test_refuses_to_run_without_a_terminal(self) -> None:
        # nohup、管線、cron：運算主機的選單讀不到輸入就會立刻結束，先說清楚
        assert BASH is not None
        proc = subprocess.run(
            [BASH, str(SCRIPT)],
            check=False,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            env=self.env(),
            timeout=TIMEOUT_SECONDS,
        )
        self.assertEqual(proc.returncode, 1)
        self.assertIn("要在終端機裡執行", proc.stdout.decode("utf-8"))
        self.assertEqual(self.calls(), [])


if __name__ == "__main__":
    unittest.main()
