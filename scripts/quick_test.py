"""快速實測選單：準備依賴後，以原始碼或新打包的真實引擎啟動 Tauri 開發介面。

屬 repo 開發工具，只用標準庫；獨立設定放在 build/quick-test，模型沿用使用者快取。
契約見 docs/specs/quick-test.md；不等同安裝版 macOS 驗收。
"""

import json
import logging
import os
import shutil
import signal
import subprocess
import sys
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Protocol

ROOT = Path(__file__).resolve().parents[1]
SETUP_TIMEOUT = 15 * 60
BUILD_TIMEOUT = 45 * 60
APP_TIMEOUT = 8 * 60 * 60
TOOL_TIMEOUT = 15
TOOLS = {
    "uv": "https://docs.astral.sh/uv/getting-started/installation/",
    "node": "https://nodejs.org/en/download",
    "npm": "https://nodejs.org/en/download",
    "cargo": "https://rustup.rs",
    "rustc": "https://rustup.rs",
}
XCODE_URL = "https://developer.apple.com/xcode/resources/"
MENU = """
kikitori 快速測試
  1) 啟動真實原始碼引擎
  2) 重新打包引擎並啟動（測試模型下載）
  3) 只檢查開發工具
  0) 離開
"""
logger = logging.getLogger(__name__)
Output = Callable[[str], None]
Which = Callable[[str], str | None]


class Runner(Protocol):
    """外部命令介面，測試注入假實作以免安裝或下載。"""

    def __call__(
        self, argv: Sequence[str], *, cwd: Path, env: Mapping[str, str], timeout: float
    ) -> int: ...


def _stop_tree(process: subprocess.Popen[bytes]) -> None:
    if sys.platform == "win32":
        result = subprocess.run(
            ["taskkill", "/PID", str(process.pid), "/T", "/F"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=TOOL_TIMEOUT,
            check=False,
        )
        if result.returncode:
            if process.poll() is None:
                process.kill()
                process.wait(timeout=TOOL_TIMEOUT)
            raise RuntimeError("無法確認完整測試行程樹已停止；請檢查剛開啟的測試視窗。")
    else:
        try:
            os.killpg(process.pid, signal.SIGTERM)
        except ProcessLookupError:
            process.wait(timeout=TOOL_TIMEOUT)
            return
        try:
            process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            logger.info("測試子行程尚未結束，改為強制停止。")
        # 主行程先退出時，其子行程仍可能留在同一個 group。
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            logger.debug("測試 process group 已結束。")
    process.wait(timeout=TOOL_TIMEOUT)


def stop_process_tree(process: subprocess.Popen[bytes]) -> None:
    """停止自己啟動的行程樹；清理工具失敗時仍嘗試停止持有的行程並回報。"""
    try:
        _stop_tree(process)
    except (OSError, subprocess.TimeoutExpired) as exc:
        try:
            if process.poll() is None:
                process.kill()
                process.wait(timeout=TOOL_TIMEOUT)
        except (OSError, subprocess.TimeoutExpired) as child_error:
            raise RuntimeError(
                "無法停止測試子行程；請檢查剛開啟的測試視窗。"
            ) from child_error
        raise RuntimeError(
            "無法確認完整測試行程樹已停止；請檢查剛開啟的測試視窗。"
        ) from exc


def run_command(
    argv: Sequence[str], *, cwd: Path, env: Mapping[str, str], timeout: float
) -> int:
    """不經 shell 執行命令；逾時或 Ctrl+C 時清理自己啟動的子行程樹。"""
    if not argv or timeout <= 0:
        raise ValueError("命令不能空白，timeout 必須大於零。")
    options: dict[str, object] = (
        {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP}
        if sys.platform == "win32"
        else {"start_new_session": True}
    )
    process = subprocess.Popen(list(argv), cwd=cwd, env=dict(env), **options)
    try:
        return process.wait(timeout=timeout)
    except (subprocess.TimeoutExpired, KeyboardInterrupt):
        stop_process_tree(process)
        raise


def clean_environment(env: Mapping[str, str]) -> dict[str, str]:
    """移除測試引擎覆寫，保留使用者的公開 CA、代理與工具路徑設定。"""
    blocked = {
        "KIKITORI_ENGINE_CMD",
        "KIKITORI_ENGINE_CWD",
        "KIKITORI_CONFIG_DIR",
        "UV_NO_SYNC",
    }
    return {
        key: value
        for key, value in env.items()
        if key.upper() not in blocked
        and not key.upper().startswith("KIKITORI_ENGINE_FAKE")
    }


def check_tools(
    *,
    root: Path = ROOT,
    env: Mapping[str, str] | None = None,
    runner: Runner = run_command,
    which: Which = shutil.which,
    platform: str = sys.platform,
    out: Output = print,
) -> dict[str, str] | None:
    """檢查必要命令及 npm 的 JS 入口；缺少時顯示官方連結，不自行安裝。"""
    found: dict[str, str] = {}
    required = dict(TOOLS)
    if platform == "darwin":
        required["xcode-select"] = XCODE_URL
    for name, url in required.items():
        path = which(name)
        if path is None:
            out(f"缺少 {name}：{url}")
        else:
            found[name] = str(Path(path).resolve())
            out(f"已找到 {name}")
    if len(found) != len(required):
        return None
    npm = Path(found["npm"])
    # Windows 的 npm.cmd 經 shell 會再解析參數；直接交給 node 可保留空白路徑。
    npm_cli = (
        npm if npm.suffix == ".js" else npm.parent / "node_modules/npm/bin/npm-cli.js"
    )
    if not npm_cli.is_file():
        out(f"找不到 npm 的程式入口，請確認 Node.js 安裝完整：{TOOLS['npm']}")
        return None
    found["npm_cli"] = str(npm_cli)
    if platform == "darwin":
        result = runner(
            [found["xcode-select"], "-p"],
            cwd=root,
            env=clean_environment(os.environ if env is None else env),
            timeout=TOOL_TIMEOUT,
        )
        if result:
            out(f"Xcode Command Line Tools 尚未準備好：{XCODE_URL}")
            return None
    out("開發工具檢查通過。")
    return found


def launch(
    mode: str,
    *,
    root: Path = ROOT,
    env: Mapping[str, str] | None = None,
    runner: Runner = run_command,
    which: Which = shutil.which,
    platform: str = sys.platform,
    out: Output = print,
) -> None:
    """準備鎖定依賴，依序建置（選填）並啟動；任何一步失敗立即停止。"""
    if mode not in ("source", "frozen"):
        raise ValueError("不支援的測試模式。")
    root = root.resolve()
    environment = clean_environment(os.environ if env is None else env)
    tools = check_tools(
        root=root,
        env=environment,
        runner=runner,
        which=which,
        platform=platform,
        out=out,
    )
    if tools is None:
        raise RuntimeError("請安裝缺少的開發工具後再試。")
    config = root / "build/quick-test" / mode / "config"
    config.mkdir(parents=True, exist_ok=True)
    environment["KIKITORI_CONFIG_DIR"] = str(config)
    if platform == "win32":
        # WebView2 資料與引擎設定分開；避免和已開啟的正式 app 共用 profile。
        environment["WEBVIEW2_USER_DATA_FOLDER"] = str(config.parent / "webview")
    out(
        "每次啟動都會重新準備依賴（npm ci 會重建 node_modules）；請先關閉其他開發測試。"
    )
    out("設定使用獨立測試資料夾；模型沿用既有快取，可在模型頁下載 tiny／base。")

    def step(label: str, argv: Sequence[str], cwd: Path, timeout: float) -> None:
        out(label)
        code = runner(argv, cwd=cwd, env=environment, timeout=timeout)
        if code:
            raise RuntimeError(f"{label}失敗（結束碼 {code}），已停止後續步驟。")

    step("準備 Python 依賴", [tools["uv"], "sync", "--locked"], root, SETUP_TIMEOUT)
    step(
        "準備介面依賴",
        [tools["node"], tools["npm_cli"], "ci"],
        root / "app",
        SETUP_TIMEOUT,
    )
    if mode == "frozen":
        step(
            "建置並檢查真實引擎",
            [
                tools["uv"],
                "run",
                "--locked",
                "python",
                "packaging/engine/build.py",
                "--no-sidecar",
                "--smoke",
            ],
            root,
            BUILD_TIMEOUT,
        )
        binary = (
            root
            / "dist/kikitori-engine"
            / ("kikitori-engine.exe" if platform == "win32" else "kikitori-engine")
        )
        if not binary.is_file():
            raise RuntimeError("建置未產生預期的引擎，無法啟動。")
        environment["KIKITORI_ENGINE_CMD"] = json.dumps([str(binary)])
        environment["KIKITORI_ENGINE_CWD"] = str(binary.parent)
        out("這次使用剛打包的引擎與開發介面，尚非安裝版驗收。")
    tauri = root / "app/node_modules/@tauri-apps/cli/tauri.js"
    if not tauri.is_file():
        raise RuntimeError("介面依賴不完整：找不到本機 Tauri，請重新準備依賴。")
    step(
        "啟動 kikitori（關閉 app 後回到選單）",
        [tools["node"], str(tauri), "dev"],
        root / "app",
        APP_TIMEOUT,
    )


def main(*, input_fn: Callable[[str], str] = input, out: Output = print) -> int:
    """執行繁中選單；錯誤與取消回選單，輸入結束或選 0 才離開。"""
    while True:
        out(MENU)
        try:
            choice = input_fn("請選擇：").strip()
        except (EOFError, KeyboardInterrupt):
            out("已離開快速測試。")
            return 0
        if choice == "0":
            return 0
        try:
            if choice in ("1", "2"):
                launch("source" if choice == "1" else "frozen", out=out)
            elif choice == "3":
                check_tools(out=out)
            else:
                out("請輸入 0、1、2 或 3。")
        except KeyboardInterrupt:
            out("已取消，回到選單。")
        except subprocess.TimeoutExpired:
            out("作業超過時限，已停止測試子行程並回到選單。")
        except (OSError, RuntimeError) as exc:
            out(f"無法完成：{exc}")


if __name__ == "__main__":
    raise SystemExit(main())
