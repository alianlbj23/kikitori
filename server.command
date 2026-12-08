#!/bin/sh
# kikitori 運算主機啟動器（macOS：在 Finder 雙擊）。選單本身在 scripts/server.py。
#
# Finder 不一定繼承互動 shell 設定的 PATH；uv 與 Homebrew 的 tmux 要自己加進來。
PATH="$HOME/.local/bin:$HOME/.cargo/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"
export PATH

if ! cd "$(dirname "$0")"; then
    printf '\n無法開啟 kikitori 專案資料夾。按 Enter 關閉。\n'
    read -r answer
    exit 1
fi

if ! command -v uv >/dev/null 2>&1; then
    printf '\n找不到 uv，還不能執行 kikitori。\n'
    printf '安裝說明：https://docs.astral.sh/uv/getting-started/installation/\n'
    printf '安裝後重新雙擊本檔。\n\n按 Enter 關閉。\n'
    read -r answer
    exit 1
fi

printf '\nkikitori 運算主機：正在準備選單，第一次可能需要下載 Python。\n'
uv run --no-project --python 3.12 python -X utf8 scripts/server.py
server_status=$?
printf '\n選單已結束。按 Enter 關閉。\n'
read -r answer
exit "$server_status"
