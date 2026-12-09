"""運算主機啟動選單：在只有文字介面的電腦上把 `kikitori host` 叫起來。

屬 repo 工具，只用標準庫（這支程式執行時專案的相依套件可能還沒安裝）。Windows、macOS、
Linux 共用同一份選單；各平台的啟動檔（`server.cmd`、`server.command`、`server.sh`）只負責
找到 uv 再執行這支程式。契約見 docs/specs/remote-compute.md「啟動器」。

運算主機本身是 `kikitori host` 的互動選單（配對、選模型、開始提供運算）。提供運算是前景的
互動程式（執行中要能按 p 配對、輸入 6 位數），輸入一結束就停止，所以不能丟到背景，只能用
tmux 這類保留終端機的工具；Windows 沒有 tmux，只能在前景執行並讓視窗開著。
"""

import os
import shutil
import subprocess
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

ROOT = Path(__file__).resolve().parents[1]
SESSION = "kikitori-server"
# 名稱前的 = 是完全比對：沒有它 tmux 會把 kikitori-server-old 也當成符合。
SESSION_TARGET = f"={SESSION}"
# send-keys 要的是窗格：結尾的冒號不能省，只寫 =名稱 會找不到（can't find pane）。
PANE_TARGET = f"={SESSION}:"
# --no-dev：運算主機不需要測試與 lint 工具。--locked：只用 uv.lock 記錄的版本。
HOST_COMMAND = ("uv", "run", "--locked", "--no-dev", "kikitori", "host")
# 自行編譯的套件（wheel）放這裡，啟動運算主機時用 --with 疊在鎖定的環境上。給官方沒有
# 提供 GPU 版的平台：例如 Linux aarch64（DGX Spark／GB10）要自己編 CUDA 版的 CTranslate2。
# 不改 uv.lock、也不裝進 .venv，所以「安裝或更新相依套件」不會把它換回 PyPI 的版本。
# build/ 不進版本控制：這些檔案只對編出它的那台電腦有效。
LOCAL_WHEELS_DIR = ("build", "host-wheels")
SYNC_COMMAND = ("uv", "sync", "--locked", "--no-dev")
# 等背景的運算主機自己收尾（斷開連線、停止監聽）的秒數，過了才強制關閉。
STOP_WAIT_SECONDS = 10
# 查詢類指令（版本、顯示卡、模型清單、tmux 狀態）的時限：驅動程式壞掉時 nvidia-smi 會卡住。
TOOL_TIMEOUT = 10.0
UV_URL = "https://docs.astral.sh/uv/getting-started/installation/"
OLLAMA_URL = "https://ollama.com/download"
MENU = """
kikitori 運算主機
  1) 開啟運算主機選單（前景；關掉視窗或 SSH 斷線就停止）
  2) 在背景開啟運算主機選單（tmux；SSH 斷線後繼續執行）
  3) 接回背景的運算主機
  4) 停止背景的運算主機
  5) 檢查環境（uv、顯示卡、Ollama、tmux）
  6) 安裝或更新相依套件
  7) 離開"""

Output = Callable[[str], None]
Input = Callable[[str], str]
Which = Callable[[str], str | None]


class CommandTimeout(Exception):
    """查詢類指令沒有在時限內結束（已經停止它）。"""

    def __init__(self, command: str, timeout: float) -> None:
        super().__init__(f"{command} 沒有在 {timeout:g} 秒內回應")
        self.command = command
        self.timeout = timeout


class Run(Protocol):
    """接上終端機執行互動指令；測試注入假實作。"""

    def __call__(
        self, argv: Sequence[str], *, cwd: Path, env: Mapping[str, str]
    ) -> int: ...


class Capture(Protocol):
    """執行查詢類指令並取回輸出；測試注入假實作。"""

    def __call__(
        self, argv: Sequence[str], *, cwd: Path, env: Mapping[str, str], timeout: float
    ) -> tuple[int, str]: ...


def run_interactive(argv: Sequence[str], *, cwd: Path, env: Mapping[str, str]) -> int:
    """不經 shell 執行互動指令，回傳結束碼。

    刻意不設時限：運算主機會連續執行好幾天。Ctrl+C 會同時送給這裡與子行程；由子行程決定
    怎麼收尾（運算主機第一次離開「提供運算中」、第二次離開選單），這裡只繼續等它結束。
    """
    process = subprocess.Popen(list(argv), cwd=cwd, env=dict(env))
    while True:
        try:
            return process.wait()
        except KeyboardInterrupt:
            continue


def run_captured(
    argv: Sequence[str], *, cwd: Path, env: Mapping[str, str], timeout: float
) -> tuple[int, str]:
    """不經 shell 執行查詢類指令，回傳（結束碼, 標準輸出與錯誤輸出）。

    Raises:
        CommandTimeout: 超過時限（子行程已停止）。
        OSError: 指令無法啟動。
    """
    try:
        done = subprocess.run(
            list(argv),
            cwd=cwd,
            env=dict(env),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise CommandTimeout(argv[0], timeout) from exc
    return done.returncode, done.stdout.strip()


def _is_terminal() -> bool:
    return sys.stdin.isatty() and sys.stdout.isatty()


def child_environment(env: Mapping[str, str]) -> dict[str, str]:
    """子行程的環境：找得到 uv，並以 UTF-8 讀寫。

    SSH 的非互動登入與雙擊啟動不一定讀 shell 設定檔；uv 的安裝程式預設裝在 ~/.local/bin。
    選單與裝置名稱是中文，終端機的地區設定不是 UTF-8 時 Python 仍以 UTF-8 讀寫。
    """
    home = env.get("HOME") or env.get("USERPROFILE") or str(Path.home())
    extra = [str(Path(home, ".local", "bin")), str(Path(home, ".cargo", "bin"))]
    path = os.pathsep.join([*extra, env.get("PATH", "")]).rstrip(os.pathsep)
    return {**env, "PATH": path, "PYTHONUTF8": "1"}


@dataclass(frozen=True)
class Launcher:
    """選單各項的實作；外部世界（指令、輸入輸出、平台）全部由建構時注入。"""

    input_fn: Input
    out: Output
    which: Which
    run: Run
    capture: Capture
    sleep: Callable[[float], None]
    env: Mapping[str, str]
    platform: str
    root: Path

    # ---------------------------------------------------------------- tmux

    def _has_tmux(self) -> bool:
        return self.which("tmux") is not None

    def _tmux_query(self, *args: str) -> int:
        """執行不需要終端機的 tmux 指令；失敗或逾時都回非零（原因印出來）。"""
        try:
            code, text = self.capture(
                ["tmux", *args], cwd=self.root, env=self.env, timeout=TOOL_TIMEOUT
            )
        except (CommandTimeout, OSError) as exc:
            self.out(f"tmux 無法執行：{exc}")
            return 1
        # has-session 找不到工作階段是正常的否定回答，不是要給使用者看的錯誤
        if code and text and args[0] != "has-session":
            self.out(text)
        return code

    def _session_exists(self) -> bool:
        return (
            self._has_tmux()
            and self._tmux_query("has-session", "-t", SESSION_TARGET) == 0
        )

    def _require_tmux(self) -> bool:
        if self._has_tmux():
            return True
        if self.platform == "win32":
            self.out(
                "Windows 沒有 tmux：請用「開啟運算主機選單」，並讓這個視窗保持開啟。"
            )
            return False
        hint = (
            "macOS：brew install tmux"
            if self.platform == "darwin"
            else "Ubuntu／Debian：sudo apt install tmux"
        )
        self.out(f"找不到 tmux。{hint}")
        self.out("沒有 tmux 時只能用「開啟運算主機選單」，SSH 斷線運算主機就會停止。")
        return False

    def _attach(self) -> None:
        self.out("接回後按 Ctrl+B 再按 D 可以離開畫面，運算主機會繼續執行。")
        # 已經在 tmux 裡時不能再 attach（會變成巢狀），改成切換過去。
        action = "switch-client" if self.env.get("TMUX") else "attach-session"
        code = self.run(
            ["tmux", action, "-t", SESSION_TARGET], cwd=self.root, env=self.env
        )
        if code:
            self.out(f"無法接回背景的運算主機（tmux 結束碼 {code}）。")

    # ---------------------------------------------------------------- 自行編譯的套件

    def local_wheels(self) -> list[Path]:
        """`build/host-wheels/` 裡的 wheel 檔（依檔名排序）；資料夾不存在時是空的。"""
        folder = self.root.joinpath(*LOCAL_WHEELS_DIR)
        try:
            return sorted(
                p for p in folder.iterdir() if p.suffix == ".whl" and p.is_file()
            )
        except FileNotFoundError:
            return []
        except OSError as exc:
            self.out(f"無法讀取 {folder}：{exc}")
            return []

    def host_command(self) -> list[str]:
        """啟動運算主機選單的指令，帶上自行編譯的套件。"""
        wheels = self.local_wheels()
        if wheels:
            self.out("使用自行編譯的套件：" + "、".join(w.name for w in wheels))
        extra = [arg for wheel in wheels for arg in ("--with", str(wheel))]
        return [*HOST_COMMAND[:-2], *extra, *HOST_COMMAND[-2:]]

    # ---------------------------------------------------------------- 選單各項

    def foreground(self) -> None:
        """1：在這個終端機開啟運算主機選單。"""
        if self._session_exists():
            self.out("背景已經有一個運算主機在執行；同時開兩個會搶同一個埠。")
            self.out("請改用「接回背景的運算主機」。")
            return
        code = self.run(self.host_command(), cwd=self.root, env=self.env)
        if code:
            self.out(f"運算主機選單沒有正常結束（結束碼 {code}）。")

    def start_background(self) -> None:
        """2：在 tmux 裡開啟運算主機選單並接上去。"""
        if not self._require_tmux():
            return
        if self._session_exists():
            self.out("背景的運算主機已經在執行，直接接回。")
        else:
            # 用 env 帶 PATH 與 PYTHONUTF8：tmux 伺服器已經在執行時，新工作階段拿到的是
            # 伺服器啟動當時的環境，不是這支程式的。
            created = self._tmux_query(
                "new-session",
                "-d",
                "-s",
                SESSION,
                "-c",
                str(self.root),
                "env",
                f"PATH={self.env.get('PATH', '')}",
                "PYTHONUTF8=1",
                *self.host_command(),
            )
            if created:
                self.out("無法建立 tmux 工作階段。")
                return
            self.out(
                "已在背景開啟運算主機選單；在選單裡選「開始提供運算」才會開始監聽。"
            )
        self._attach()

    def resume_background(self) -> None:
        """3：接回背景的運算主機。"""
        if not self._require_tmux():
            return
        if not self._session_exists():
            self.out("背景沒有運算主機在執行。")
            return
        self._attach()

    def stop_background(self) -> None:
        """4：停止背景的運算主機（先問）。"""
        if not self._require_tmux():
            return
        if not self._session_exists():
            self.out("背景沒有運算主機在執行。")
            return
        answer = self.input_fn(
            "停止背景的運算主機？正在使用它的電腦會斷線。[y/N] "
        ).strip()
        if answer not in ("y", "Y"):
            self.out("沒有停止。")
            return
        # 先送 Ctrl+C 讓它自己斷開連線、停止監聽：第一次離開「提供運算中」，第二次離開選單。
        self._tmux_query("send-keys", "-t", PANE_TARGET, "C-c")
        self.sleep(1)
        self._tmux_query("send-keys", "-t", PANE_TARGET, "C-c")
        waited = 0
        while waited < STOP_WAIT_SECONDS and self._session_exists():
            self.sleep(1)
            waited += 1
        if self._session_exists():
            self.out(f"{STOP_WAIT_SECONDS} 秒內沒有自己結束，強制關閉。")
            if self._tmux_query("kill-session", "-t", SESSION_TARGET):
                self.out("無法關閉 tmux 工作階段。")
                return
        self.out("已停止背景的運算主機。")

    def _query(self, argv: Sequence[str]) -> tuple[int, str]:
        """執行查詢類指令；逾時或無法啟動時回（1, 原因）。"""
        try:
            return self.capture(argv, cwd=self.root, env=self.env, timeout=TOOL_TIMEOUT)
        except (CommandTimeout, OSError) as exc:
            return 1, str(exc)

    def check_environment(self) -> None:
        """5：列出 uv、顯示卡、Ollama、tmux 的狀態。"""
        code, text = self._query(["uv", "--version"])
        self.out(f"uv：{text}" if code == 0 else f"uv：無法執行：{text}")

        if self.platform == "darwin":
            self.out("顯示卡：macOS 沒有 NVIDIA 驅動程式，辨識使用 CPU。")
        elif self.which("nvidia-smi") is None:
            self.out(
                "顯示卡：找不到 nvidia-smi（沒有 NVIDIA 驅動程式時辨識會用 CPU，慢很多）"
            )
        else:
            code, text = self._query(
                [
                    "nvidia-smi",
                    "--query-gpu=name,memory.total,memory.used",
                    "--format=csv,noheader",
                ]
            )
            if code == 0:
                self.out(f"顯示卡（名稱, 全部記憶體, 已使用）：\n{text}")
            else:
                self.out(f"顯示卡：nvidia-smi 執行失敗：{text}")

        if self.which("ollama") is None:
            self.out(f"Ollama：找不到（只做辨識不需要；要翻譯請安裝 {OLLAMA_URL}）")
        else:
            code, text = self._query(["ollama", "list"])
            if code == 0:
                self.out(f"Ollama（翻譯用）已下載的模型：\n{text}")
            else:
                self.out(
                    f"Ollama：已安裝，但連不上服務（ollama serve 沒有在執行？）：{text}"
                )

        wheels = self.local_wheels()
        names = "、".join(w.name for w in wheels) if wheels else "沒有"
        self.out(f"自行編譯的套件：{names}")

        if self.platform == "win32":
            return  # Windows 沒有 tmux，列出來只會讓人以為少裝了東西
        if not self._has_tmux():
            self.out("tmux：找不到（要在 SSH 斷線後繼續提供運算才需要）")
        elif self._session_exists():
            self.out("tmux：已安裝；背景的運算主機執行中")
        else:
            self.out("tmux：已安裝；背景沒有運算主機在執行")

    def install_dependencies(self) -> None:
        """6：依 uv.lock 安裝相依套件。"""
        self.out("依 uv.lock 安裝相依套件（第一次會下載 Python 與套件，需要一些時間）…")
        if self.run(SYNC_COMMAND, cwd=self.root, env=self.env):
            self.out("安裝失敗，請看上面的訊息。")
        else:
            self.out("相依套件已就緒。")


def main(
    *,
    input_fn: Input = input,
    out: Output = print,
    which: Which | None = None,
    run: Run = run_interactive,
    capture: Capture = run_captured,
    sleep: Callable[[float], None] = time.sleep,
    env: Mapping[str, str] | None = None,
    platform: str = sys.platform,
    is_terminal: Callable[[], bool] = _is_terminal,
    root: Path = ROOT,
) -> int:
    """執行選單；回傳結束碼。輸入結束（Ctrl+D、Ctrl+Z）或 Ctrl+C 視同離開。"""
    child_env = child_environment(os.environ if env is None else env)
    if which is None:
        search_path = child_env["PATH"]

        def which(name: str) -> str | None:
            return shutil.which(name, path=search_path)

    if not is_terminal():
        out("這是互動選單，要在終端機裡執行（例如 SSH 登入後執行，或直接雙擊啟動檔）。")
        return 1
    if which("uv") is None:
        out("找不到 uv，還不能執行 kikitori。")
        out(f"安裝說明：{UV_URL}")
        return 1

    launcher = Launcher(
        input_fn=input_fn,
        out=out,
        which=which,
        run=run,
        capture=capture,
        sleep=sleep,
        env=child_env,
        platform=platform,
        root=root,
    )
    actions: dict[str, Callable[[], None]] = {
        "1": launcher.foreground,
        "2": launcher.start_background,
        "3": launcher.resume_background,
        "4": launcher.stop_background,
        "5": launcher.check_environment,
        "6": launcher.install_dependencies,
    }
    while True:
        # 每做完一件事重印選單：做完的輸出可能很長，選項已經捲出畫面。
        out(MENU)
        try:
            choice = input_fn("請輸入編號：").strip()
        except (EOFError, KeyboardInterrupt):
            out("")
            return 0
        if choice == "7":
            return 0
        action = actions.get(choice)
        if action is None:
            out(f"無效的選項：{choice}")
            continue
        try:
            action()
        except (EOFError, KeyboardInterrupt):
            out("\n已取消，回到選單。")
        except OSError as exc:
            out(f"無法完成：{exc}")


if __name__ == "__main__":
    raise SystemExit(main())
