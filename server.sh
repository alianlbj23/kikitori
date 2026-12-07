#!/usr/bin/env bash
# kikitori 運算主機啟動器：給只有文字介面的電腦（SSH 進去的 Linux 主機）用。
#
# 運算主機本身是 `kikitori host` 的互動選單（配對、選模型、開始提供運算）。這支腳本只負責
# 把它叫起來：檢查 uv、把相依套件裝好，並能放進 tmux，SSH 斷線後繼續提供運算。提供運算
# 是前景的互動程式（執行中要能按 p 配對、輸入 6 位數），輸入一結束就停止，所以不能用
# nohup 或 `&` 丟到背景，只能用 tmux 這類保留終端機的工具。
#
# 用法：./server.sh（沒有參數；一律用選單）。

set -u

SESSION="kikitori-server"
# --no-dev：運算主機不需要測試與 lint 工具。--locked：只用 uv.lock 記錄的版本。
HOST_COMMAND=(uv run --locked --no-dev kikitori host)
# 等背景的運算主機自己收尾（斷開連線、停止監聽）的秒數，過了才強制關閉。
STOP_WAIT_SECONDS=10

# SSH 的非互動登入不一定讀 shell rc；uv 的安裝程式預設裝在 ~/.local/bin。
PATH="$HOME/.local/bin:$HOME/.cargo/bin:$PATH"
export PATH
# 選單與裝置名稱是中文；終端機的地區設定不是 UTF-8 時 Python 仍以 UTF-8 讀寫。
export PYTHONUTF8=1

cd "$(dirname "$0")" || {
    printf '無法進入 kikitori 專案資料夾。\n' >&2
    exit 1
}

if [ ! -t 0 ] || [ ! -t 1 ]; then
    printf '這支腳本是互動選單，要在終端機裡執行（例如 SSH 登入後執行 ./server.sh）。\n' >&2
    exit 1
fi

if ! command -v uv >/dev/null 2>&1; then
    printf '找不到 uv，還不能執行 kikitori。\n' >&2
    printf '安裝說明：https://docs.astral.sh/uv/getting-started/installation/\n' >&2
    exit 1
fi

has_tmux() {
    command -v tmux >/dev/null 2>&1
}

# 名稱前的 = 是完全比對：沒有它 tmux 會把 kikitori-server-old 也當成符合。
session_exists() {
    has_tmux && tmux has-session -t "=$SESSION" 2>/dev/null
}

require_tmux() {
    if has_tmux; then
        return 0
    fi
    printf '找不到 tmux。Ubuntu／Debian：sudo apt install tmux\n'
    printf '沒有 tmux 時只能用「開啟運算主機選單」，SSH 斷線運算主機就會停止。\n'
    return 1
}

run_foreground() {
    if session_exists; then
        printf '背景已經有一個運算主機在執行；同時開兩個會搶同一個埠。\n'
        printf '請改用「接回背景的運算主機」。\n'
        return 1
    fi
    "${HOST_COMMAND[@]}"
}

attach_session() {
    printf '接回後按 Ctrl+B 再按 D 可以離開畫面，運算主機會繼續執行。\n'
    # 已經在 tmux 裡時不能再 attach（會變成巢狀），改成切換過去。
    if [ -n "${TMUX:-}" ]; then
        tmux switch-client -t "=$SESSION"
    else
        tmux attach-session -t "=$SESSION"
    fi
}

start_background() {
    require_tmux || return 1
    if session_exists; then
        printf '背景的運算主機已經在執行，直接接回。\n'
    else
        # 用 env 帶 PATH 與 PYTHONUTF8：tmux 伺服器已經在執行時，新工作階段拿到的是伺服器
        # 啟動當時的環境，不是這支腳本的。
        if ! tmux new-session -d -s "$SESSION" -c "$PWD" \
            env "PATH=$PATH" PYTHONUTF8=1 "${HOST_COMMAND[@]}"; then
            printf '無法建立 tmux 工作階段。\n'
            return 1
        fi
        printf '已在背景開啟運算主機選單；在選單裡選「開始提供運算」才會開始監聽。\n'
    fi
    attach_session
}

resume_background() {
    require_tmux || return 1
    if ! session_exists; then
        printf '背景沒有運算主機在執行。\n'
        return 1
    fi
    attach_session
}

stop_background() {
    require_tmux || return 1
    if ! session_exists; then
        printf '背景沒有運算主機在執行。\n'
        return 0
    fi
    local answer
    read -r -p '停止背景的運算主機？正在使用它的電腦會斷線。[y/N] ' answer || return 1
    case "$answer" in
        y | Y) ;;
        *)
            printf '沒有停止。\n'
            return 0
            ;;
    esac
    # 先送 Ctrl+C 讓它自己斷開連線、停止監聽：第一次離開「提供運算中」，第二次離開選單。
    # 目標結尾的冒號不能省：send-keys 要的是窗格，只寫 =名稱 會找不到（can't find pane）。
    tmux send-keys -t "=$SESSION:" C-c 2>/dev/null
    sleep 1
    tmux send-keys -t "=$SESSION:" C-c 2>/dev/null
    local waited=0
    while session_exists && [ "$waited" -lt "$STOP_WAIT_SECONDS" ]; do
        sleep 1
        waited=$((waited + 1))
    done
    if session_exists; then
        printf '%s 秒內沒有自己結束，強制關閉。\n' "$STOP_WAIT_SECONDS"
        if ! tmux kill-session -t "=$SESSION"; then
            printf '無法關閉 tmux 工作階段。\n'
            return 1
        fi
    fi
    printf '已停止背景的運算主機。\n'
}

# 有 timeout 指令（Linux 的 coreutils）就限制時間：驅動程式壞掉時 nvidia-smi 會卡住不回來。
limited() {
    if command -v timeout >/dev/null 2>&1; then
        timeout 10 "$@"
    else
        "$@"
    fi
}

check_environment() {
    printf 'uv：%s\n' "$(uv --version 2>&1)"

    if command -v nvidia-smi >/dev/null 2>&1; then
        local gpus
        if gpus="$(limited nvidia-smi --query-gpu=name,memory.total,memory.used --format=csv,noheader 2>&1)"; then
            printf '顯示卡（名稱, 全部記憶體, 已使用）：\n%s\n' "$gpus"
        else
            printf '顯示卡：nvidia-smi 執行失敗：%s\n' "$gpus"
        fi
    else
        printf '顯示卡：找不到 nvidia-smi（沒有 NVIDIA 驅動程式時辨識會用 CPU，慢很多）\n'
    fi

    if command -v ollama >/dev/null 2>&1; then
        local models
        if models="$(limited ollama list 2>&1)"; then
            printf 'Ollama（翻譯用）已下載的模型：\n%s\n' "$models"
        else
            printf 'Ollama：已安裝，但連不上服務（ollama serve 沒有在執行？）：%s\n' "$models"
        fi
    else
        printf 'Ollama：找不到（只做辨識不需要；要翻譯請安裝 https://ollama.com/download）\n'
    fi

    if has_tmux; then
        if session_exists; then
            printf 'tmux：已安裝；背景的運算主機執行中\n'
        else
            printf 'tmux：已安裝；背景沒有運算主機在執行\n'
        fi
    else
        printf 'tmux：找不到（要在 SSH 斷線後繼續提供運算才需要）\n'
    fi
}

install_dependencies() {
    printf '依 uv.lock 安裝相依套件（第一次會下載 Python 與套件，需要一些時間）…\n'
    if uv sync --locked --no-dev; then
        printf '相依套件已就緒。\n'
    else
        printf '安裝失敗，請看上面的訊息。\n'
        return 1
    fi
}

PS3='請輸入編號：'
OPTIONS=(
    '開啟運算主機選單（前景；關掉終端機或 SSH 斷線就停止）'
    '在背景開啟運算主機選單（tmux；SSH 斷線後繼續執行）'
    '接回背景的運算主機'
    '停止背景的運算主機'
    '檢查環境（uv、顯示卡、Ollama、tmux）'
    '安裝或更新相依套件'
    '離開'
)

while true; do
    printf '\nkikitori 運算主機\n'
    # 輸入結束（Ctrl+D）時 select 不執行內容就結束，而且回傳成功：用這個變數分辨。
    answered=""
    select _ in "${OPTIONS[@]}"; do
        answered=1
        case "$REPLY" in
            1) run_foreground ;;
            2) start_background ;;
            3) resume_background ;;
            4) stop_background ;;
            5) check_environment ;;
            6) install_dependencies ;;
            7) exit 0 ;;
            *) printf '無效的選項：%s\n' "$REPLY" ;;
        esac
        # 每做完一件事重印選單：做完的輸出可能很長，選項已經捲出畫面。
        break
    done
    if [ -z "$answered" ]; then
        printf '\n'
        exit 0
    fi
done
