#!/bin/sh
# Finder does not necessarily inherit the PATH configured in an interactive shell.
# Homebrew's rustup and node@24 are keg-only, so cargo/rustc/node/npm are not in
# Homebrew's bin unless the user linked them; their shell rc adds these instead.
PATH="$HOME/.local/bin:$HOME/.cargo/bin:/opt/homebrew/opt/rustup/bin:/usr/local/opt/rustup/bin:/opt/homebrew/opt/node@24/bin:/usr/local/opt/node@24/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"
export PATH

if ! cd "$(dirname "$0")"; then
    printf '\n無法開啟 kikitori 專案資料夾。按 Enter 關閉。\n'
    read -r answer
    exit 1
fi

if ! command -v uv >/dev/null 2>&1; then
    printf '\n缺少 uv，還不能準備 Python 測試環境。\n'
    printf '安裝說明：https://docs.astral.sh/uv/getting-started/installation/\n'
    printf '安裝後重新雙擊本檔；其他工具會由測試選單檢查。\n'
    printf '完整說明：QUICK-TEST.md\n\n按 Enter 關閉。\n'
    read -r answer
    exit 1
fi

printf '\nkikitori 快速測試：正在準備選單，第一次可能需要下載 Python。\n'
uv run --no-project --python 3.12 python -X utf8 scripts/quick_test.py
quick_test_status=$?
printf '\n測試選單已結束。按 Enter 關閉。\n'
read -r answer
exit "$quick_test_status"
