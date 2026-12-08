#!/usr/bin/env bash
# kikitori 運算主機啟動器（Linux／macOS 的終端機，例如 SSH 進去的主機）。
#
# 選單本身在 scripts/server.py（Windows、macOS、Linux 共用）；這支腳本只負責找到 uv，
# 再用它執行選單。雙擊啟動請用 server.command（macOS）或 server.cmd（Windows）。
#
# 用法：./server.sh（沒有參數；一律用選單）。

set -u

# SSH 的非互動登入不一定讀 shell rc；uv 的安裝程式預設裝在 ~/.local/bin。
PATH="$HOME/.local/bin:$HOME/.cargo/bin:$PATH"
export PATH

cd "$(dirname "$0")" || {
    printf '無法進入 kikitori 專案資料夾。\n' >&2
    exit 1
}

if ! command -v uv >/dev/null 2>&1; then
    printf '找不到 uv，還不能執行 kikitori。\n' >&2
    printf '安裝說明：https://docs.astral.sh/uv/getting-started/installation/\n' >&2
    exit 1
fi

# --no-project：選單只用標準庫，相依套件還沒安裝時也要能開（選單裡有「安裝相依套件」）。
exec uv run --no-project --python 3.12 python -X utf8 scripts/server.py
