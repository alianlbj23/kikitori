# 規格：選擇模型的存放位置（不一定放 C 槽）

> 使用者（2026-12-15）：「有些人的電腦可能不想把模型和 ollama 裝在c槽 但我們預設在c槽 但還是要給選擇」

## 目標

讓 C 槽空間不夠、或想把大檔案放在別顆硬碟的使用者，可以自己選位置：

1. kikitori 自己下載的東西（辨識模型、說話者模型、振假名辭典、GPU 加速元件）可以搬到使用者選的資料夾，
   已下載的檔案一起搬過去，不必重新下載。
2. 翻譯模型由使用者自己的 Ollama 保管：kikitori 說明怎麼改 Ollama 的模型位置與安裝位置（照 Ollama 官方做法），
   不替使用者改系統設定。
3. 預設位置不變（Windows 是 C 槽）；沒改過的使用者升級後什麼都不用做。

成功的樣子：使用者在「設定 › 儲存位置」選 `D:\AI`，看到「需要搬 9.8 GB、D 槽剩 120 GB」，按「搬過去」看進度條跑完；
之後開始字幕、下載新模型都在 `D:\AI\kikitori`，C 槽空出 9.8 GB。

## 現況（2026-12-15 盤點）

| 東西 | 目前位置（Windows） | 由誰決定 | 大小（約） |
|---|---|---|---|
| 辨識模型、預先量化的副本 | `%LOCALAPPDATA%\kikitori\models\<id>\…` | `asr/cache.py` `default_cache_dir()` | 每個 0.1–3 GB |
| 說話者模型 | `%LOCALAPPDATA%\kikitori\speakers\…` | `speakers/model.py` `default_root()`（`default_cache_dir().parent`） | 28 MB |
| 振假名辭典 | `%LOCALAPPDATA%\kikitori\furigana\…` | `furigana/dictionary.py` | 217 MB |
| GPU 加速元件（cuBLAS） | `%LOCALAPPDATA%\kikitori\gpu-runtime\…` | `hardware/gpu_runtime.py` | 788 MB |
| 翻譯模型 | Ollama 的模型資料夾（預設 `C:\Users\<名稱>\.ollama\models`） | 使用者的 Ollama（`OLLAMA_MODELS`） | 每個 2–20 GB |
| Ollama 程式本身 | Ollama 安裝程式決定（預設在使用者資料夾） | `OllamaSetup.exe /DIR=…` | 約 1–2 GB |
| kikitori 程式本身 | NSIS 安裝程式（每位使用者安裝） | 安裝時的資料夾頁面 | 數百 MB |
| 設定、金鑰、配對 | `%APPDATA%\kikitori\` | `config/paths.py`（`KIKITORI_CONFIG_DIR`） | 很小，不搬 |

- 四種 kikitori 下載的東西都在同一個根目錄 `<快取>/kikitori/` 底下（macOS `~/Library/Caches/kikitori`，
  Linux `$XDG_CACHE_HOME/kikitori` 或 `~/.cache/kikitori`）。現在只能用 `LOCALAPPDATA`／`XDG_CACHE_HOME` 間接改，沒有設定。
- 下載前的空間檢查（`shutil.disk_usage`）都檢查這個根目錄底下的資料夾，換位置後自然跟著檢查新位置。
- app 沒有選資料夾的對話框（沒有 `tauri-plugin-dialog`）；唯一的路徑設定 `asr.cuda_library_dirs` 是多行文字欄。
- Ollama 官方文件（docs.ollama.com/windows、/faq，2026-12-15 查證）：
  - 安裝位置：`OllamaSetup.exe /DIR="d:\some\location"`。
  - 模型位置：在「編輯您帳戶的環境變數」新增 `OLLAMA_MODELS`，然後從系統匣結束 Ollama、再從開始選單打開。
  - macOS：`launchctl setenv` 後重開 Ollama；Linux（systemd）：`systemctl edit ollama.service` 加
    `Environment="OLLAMA_MODELS=…"`，`daemon-reload`、`restart`，並 `chown -R ollama:ollama <資料夾>`。
  - 文件沒有說會自動搬既有模型，也沒有回報模型資料夾的 API。

## 設計

### 一、資料根目錄（kikitori 下載的東西）

- 新設定 `storage.data_dir: str`，預設 `""`＝用現在的預設位置（行為完全不變）。
- 使用者選的資料夾 `X` 一律在底下建 **`X\kikitori`** 當根目錄（介面顯示完整路徑）。理由：選到 `D:\` 或放了別的檔案的
  資料夾時，kikitori 只會在自己的子資料夾裡建立、搬移、刪除檔案，不會碰到使用者的東西。
- 根目錄底下沿用現在的四個子資料夾：`models/`、`speakers/`、`furigana/`、`gpu-runtime/`。
- 新模組 `kikitori.storage`：`data_root()` 回傳目前根目錄；`asr.cache.default_cache_dir()`、`speakers`、`furigana`、
  `gpu_runtime` 都改成從它取得，不再各自算。引擎啟動、改設定、搬完時更新它。
- 驗證 `storage.data_dir`：空字串，或絕對路徑、最多 1024 字元、不含控制字元。
- **資料夾不見時不偷偷改用 C 槽**：根目錄在啟動時不存在（例如外接硬碟沒插、磁碟代號變了），引擎回報
  `storage_unavailable`，需要模型的開始與下載都停下並說明；介面提供「重試」與「改回預設位置」。不自動在 C 槽重新下載好幾 GB。
  使用者第一次設定的新位置由搬移流程建立，不受這條影響。

### 二、搬移

兩種做法，介面讓使用者選：

- **搬過去（建議）**：已下載的檔案搬到新位置，舊位置清空。
- **只改位置**：之後的下載放新位置；舊檔留在原處（介面顯示舊位置還佔多少，並提供「刪除舊位置的檔案」）。
  已下載的模型在新位置找不到，需要時會重新下載。

搬過去的流程（引擎背景工作，回報進度，可取消）：

1. 前提：沒有字幕在跑、沒有下載或預先量化在進行；搬移期間擋住新的開始與下載（`storage_busy`）。
2. 檢查新位置：可以建立並寫入（寫一個測試檔再刪掉）；不能是目前根目錄的子資料夾或上層（互相包含）；
   不是 kikitori 程式的安裝資料夾；剩餘空間 ≥ 要搬的大小＋1 GB 餘裕（同一顆磁碟時不需要空間）。
3. 同一顆磁碟：逐個子資料夾 `os.replace`（瞬間完成）。
4. 不同磁碟：複製到 `X\kikitori.moving\`，逐檔比對大小，全部完成才改名成 `X\kikitori`。
5. 寫入設定 `storage.data_dir`，然後才刪掉舊位置裡 kikitori 的四個子資料夾（只刪這四個，不刪整個上層）。
6. 中途失敗或取消：刪掉 `kikitori.moving`，設定不變，舊檔完好。行程中途結束：下次啟動看到殘留的 `kikitori.moving`
   就刪掉；看到設定已指向新位置、舊位置還有檔案，就提示「舊位置還有 N GB 沒刪」讓使用者決定。
   實作：設定資料夾裡的日誌 `storage-move.json`（`kikitori.storage_move`）記下進行中的搬移（來源、目標、暫存資料夾、
   改名或複製）與還留著舊檔的位置；啟動時 `recover` 依它收拾：設定已指向新位置就把舊位置記為「舊檔」，
   否則刪掉複製到一半的子資料夾、把改名到一半的改回去。遇到連結（symlink、junction）整個拒絕搬移。
7. 新位置已經有 `X\kikitori`（例如重灌後選回原本的資料夾）：不覆蓋，直接改用它（「改用這個資料夾裡已有的模型」），
   舊位置的檔案照「只改位置」處理。

### 三、引擎協定

| 方法 | 參數 | 結果 |
|---|---|---|
| `storage.info` | — | `{root, default_root, custom, available, free_bytes, used_bytes, parts: {models, speakers, furigana, gpu_runtime}, old_root_bytes}` |
| `storage.check` | `{dir}` | `{root, problems: [code], free_bytes, needed_bytes, same_volume, existing}`（只檢查，不動檔案） |
| `storage.move` | `{dir, mode: "move" \| "switch"}` | 開始背景工作；事件 `storage_progress {phase, done_bytes, total_bytes}`、`storage_done {ok, code?}` |
| `storage.cancel` | — | 取消進行中的搬移 |
| `storage.reset` | — | 改回預設位置（照「只改位置」或「搬過去」，參數同 `storage.move`） |

另有 `storage.delete_old`（刪掉舊位置的檔案，介面的「刪除舊位置的檔案」）；完整的參數與結果見
[pipeline-engine.md](pipeline-engine.md)「方法」。實作在 `engine/storage_service.py`。

錯誤碼：`storage_busy`、`storage_invalid_dir`、`storage_no_space`、`storage_unavailable`、`storage_failed`
（協定錯誤碼；介面的說明放在 app 的 `error.code.*`，13 語系，任務 8）。

### 四、介面（設定 › 儲存位置，新區塊）

- 顯示：目前位置（完整路徑）、kikitori 下載的東西佔多少（分項）、那顆磁碟還剩多少；「開啟資料夾」。
- 「變更位置…」：系統的選資料夾對話框（`tauri-plugin-dialog`，見「已決定」）→ 顯示檢查結果（要搬多少、剩多少、有沒有問題）→
  「搬過去」／「只改位置」／取消 → 進度條（可取消）→ 完成訊息。
- 不是預設位置時多一個「改回預設位置」。
- 搬移中整個 app 的開始與下載按鈕停用並說明原因；關視窗時詢問（沿用關閉守門）。
- **翻譯模型（Ollama）**：同區塊下方說明「翻譯模型由 Ollama 保管，位置在 Ollama 那邊改」，依平台列出官方步驟
  （Windows：環境變數 `OLLAMA_MODELS`＋結束再打開 Ollama；安裝 Ollama 時可用 `OllamaSetup.exe /DIR="D:\…"`），
  並連到 Ollama 官方說明頁（opener 權限加這個網址）。說明裡提醒：先結束 Ollama、把舊的 `models` 資料夾整個搬過去，
  再設定變數，已下載的翻譯模型才不必重抓。
- kikitori 不替使用者寫 `OLLAMA_MODELS`：那是系統層的使用者環境變數，會影響這台所有用 Ollama 的程式，
  而且 Ollama 必須由使用者結束再打開才生效；搬 Ollama 正在用的檔案也可能弄壞模型。
- 13 語系。

### 五、運算主機（`kikitori host`）

- 主機選單新增「變更模型存放位置」：顯示目前位置與大小 → 輸入新資料夾 → 顯示檢查結果 → 搬過去／只改位置 → 終端機進度。
  與 GUI 用同一套 `kikitori.storage` 邏輯。
- 提供運算中不能搬（先停止）。
- 實作（任務 9）：選單第 9 項（「返回」改成 0），`kikitori.remote.host_storage`；搬移在背景執行緒、Ctrl+C 停止；
  主機打開時也照日誌收拾中斷的搬移（同引擎）。大小用 1000 進位，與 app 顯示的一樣。
- Linux 的 Ollama 位置照官方做法（`systemctl edit`、`chown`），選單只顯示說明，不替使用者執行 sudo。

### 六、kikitori 程式本身的安裝位置

- 實作時在 Windows 實測 NSIS 安裝程式有沒有「選擇安裝資料夾」頁；有就在 README 說明，沒有就在
  `tauri.conf.json` 打開（改打包設定，會先問）。程式本身不大，主要空間在模型，所以這項只確認、不另做功能。
- 確認結果（2026-12-15）：Tauri 2 預設的 NSIS 範本（`@tauri-apps/cli` 內建）有 `MUI_PAGE_DIRECTORY`，只在
  passive 模式（自動更新）跳過；第一次安裝就能選資料夾，更新沿用原位置。不改打包設定，README 說明即可。

## 不做

- 不替使用者安裝、搬移或重設 Ollama；不改系統或使用者的環境變數。
- 不搬設定資料夾（`%APPDATA%\kikitori`，很小，而且金鑰與配對憑證放在固定位置比較安全）。
- 不支援網路磁碟機與雲端同步資料夾（OneDrive 等）：選到時警告（模型檔大、同步會出問題），但不擋。
- 不做「每種模型放不同位置」：一個根目錄就夠，介面也簡單。

## 指令

- Python：`uv run python -m unittest discover -s tests`、`uv run ruff check`
- app：`npm run typecheck`、`npm test`、`npm run build`
- Rust：`cargo fmt --check`、`cargo clippy --all-targets -- -D warnings`、`cargo test`

## 測試策略

- Python（TDD）：`kikitori.storage` 的根目錄解析（預設、自訂、不存在、相對路徑被拒）；`storage.check` 的每個問題碼；
  搬移（同一顆磁碟用暫存資料夾模擬、不同磁碟用注入的「是否同一顆磁碟」與複製函式）：成功、空間不夠、中途失敗與取消後
  舊檔完好且沒有殘留、行程中斷後的殘留清理、目標已有 `kikitori`；四種下載改用新根目錄；搬移中擋住開始與下載；
  協定與錯誤碼。
- 前端：檢查結果與進度的文字、按鈕狀態（純函式，vitest）；Ollama 說明依平台。
- 實機：Windows 上從 C 槽搬到另一顆磁碟（或 USB 隨身碟）、搬完開始一場字幕；拔掉隨身碟後啟動看 `storage_unavailable`；
  GX10 用主機選單搬到另一個資料夾。

## 邊界

- 一律：只在 kikitori 自己的子資料夾裡建立、搬移、刪除；先複製完成並寫入設定，才刪舊檔；所有磁碟操作設逾時與錯誤回報。
- 先問：新增依賴（對話框外掛）；改打包設定；刪除使用者資料（介面上的「刪除舊位置的檔案」是使用者自己按的）。
- 絕不：自動改系統環境變數；資料夾不見時自動在 C 槽重新下載；刪除 kikitori 子資料夾以外的任何東西。

## 已決定（使用者 2026-12-15：「三個都照你的建議做」）

1. **選資料夾的對話框**：加 `tauri-plugin-dialog`（Tauri 官方外掛，固定版本）與對應的 npm 套件
   `@tauri-apps/plugin-dialog`。不加的話只能讓使用者貼上路徑（較不友善）。決定：加。
   實作時（任務 7）的調整：對話框由 Rust 開（`storage_pick_folder` 命令，`DialogExt::blocking_pick_folder`），
   webview 不拿任何 `dialog:` 權限、只能要「選一個資料夾」，所以不需要 npm 套件，只加了 Rust crate。
   版本固定 `=2.8.4`：最新的 2.9.0 要求 `tauri ^2.13`，本專案固定 `tauri =2.12.5`（升 Tauri 另案處理）；
   它帶進 `rfd 0.17.2`（MIT）與 `tauri-plugin-fs 2.7.1`（Apache-2.0 OR MIT），都在 `deny.toml` 允許清單內。
2. **一律在選的資料夾底下建 `kikitori` 子資料夾**：決定：這樣做（安全，也能一眼看出是什麼）。
3. **Ollama 只做說明、不自動改**：決定：這樣做（理由見「四」）。

## 實作順序

1. `kikitori.storage`＋設定欄位＋四種下載改用它（TDD）；資料夾不見的處理。
2. 檢查與搬移（背景工作、進度、取消、殘留清理）＋引擎協定。
3. 介面（儲存位置區塊、對話框、進度、Ollama 說明、13 語系）。
4. 主機選單。
5. 安裝資料夾頁確認、文件（README 13 語系）、release notes。
