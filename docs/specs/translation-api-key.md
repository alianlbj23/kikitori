# 規格：在 app 裡填翻譯 API 金鑰（雲端翻譯服務）

> 使用者（2026-12-14）：「先幫我加入可以填入 api key 這個功能 讓使用者可以選」；
> 存放處選「系統鑰匙圈」；運算主機：「主要是翻譯的部分要能送給 deepseek 翻譯」。
> 「api key 只能儲存在使用者本地端 絕對不上傳到git」「幫我上 CI 和 hook」。

## 目標

讓使用者不用設環境變數，就能把翻譯交給 DeepSeek 這類 OpenAI 相容的雲端服務：

1. 設定頁的翻譯區可以選「翻譯服務」：**本機 Ollama**（預設，現況）、**DeepSeek**、**其他 OpenAI 相容服務**。
2. 選雲端服務時出現「API 金鑰」欄位（密碼欄），貼上就存進**系統鑰匙圈**（Windows 認證管理員、macOS 鑰匙圈、
   Linux Secret Service）。之後只顯示「已儲存（結尾 `…abcd`）」，可以「更換」「刪除」。
3. 用遠端運算時（翻譯在 B 上跑），在 **B 的 `kikitori host` 選單**設定 B 的翻譯服務與金鑰（金鑰存在 B 自己的
   設定資料夾，不經網路傳送）；A 用現有的「運算主機」模型選單選 B 列出的雲端模型。

成功的樣子：使用者在 A 上選 DeepSeek、貼上金鑰、選 `deepseek-chat`，開始字幕後翻譯由 DeepSeek 產生；
連 GX10 時在 GX10 的主機選單設定一次，GX10 就把翻譯送給 DeepSeek，不必設環境變數。

## 不在範圍

- 每個模型各自一組金鑰（一台機器一把翻譯金鑰）。
- 用量／費用統計、額度提醒（DeepSeek 主控台看得到）。
- 即時／完整分別接不同服務（例如即時本機、完整雲端）——之後再做；本規格一台一個翻譯服務。
- 把 A 的翻譯改成在 A 本機做、B 只做辨識。

## 現況（2026-12-14 讀程式確認）

- 設定 `translation.base_url`（預設 `http://localhost:11434/v1`）與 `translation.api_key_env`（預設
  `KIKITORI_TRANSLATE_API_KEY`，只存**變數名稱**）。介面文字寫著「kikitori 不會儲存金鑰」（`settings.apiKeyEnvHelp`）。
- 讀金鑰的地方有兩處：`translate/client.py` 的 `_api_key()`／`_redact()`（每次請求讀 `os.environ`）與
  `hardware/translation_server.py` 的 `read_api_key(env, api_key_env)`（偵測、Ollama 管理 API 用）。
- 非本機服務已自動關掉 partial prefill、預熱（`pipeline/factory.py` 的 `_is_local_server`）。
- 遠端運算時翻譯在 B 上跑，用 **B 的設定檔與 B 的環境變數**；A 只能改 B 的模型（`host.set_models`），不能改 B 的服務網址。
- 引擎由 Tauri 啟動（`app/src-tauri/src/engine.rs`），以 stdio JSON 行協定溝通；無介面主機是 `kikitori host`。

## 設計

> 2026-12-15 修訂（實作前）：服務種類由 `base_url` 判斷，不新增設定欄位；運算主機的金鑰改在**主機自己的終端機選單**設定
> （金鑰不經網路、不改遠端協定，新舊版混用不受影響）；存起來的金鑰只送往 `https://`。

### 一、金鑰存放與解析（單一入口）

- 新模組 `src/kikitori/config/secrets.py`，行程內一個 `SecretStore`（`STORE`）：
  - **app 金鑰**（記憶體）：桌面 app 從系統鑰匙圈讀出、啟動引擎時以環境變數 `KIKITORI_APP_TRANSLATE_KEY` 交給引擎；
    引擎啟動時**立刻從環境變數取出**（`os.environ.pop`），之後開的子程序不會繼承。執行中換金鑰用引擎指令
    `secrets.set_translation_key`（見二）。
  - **檔案金鑰**：設定資料夾的 `secrets.json`（`{"translation_api_key": "..."}`，與 `settings.json` 分開），給沒有桌面
    環境的運算主機用（`kikitori host` 的選單寫入）。寫入用暫存檔＋取代，Linux／macOS 權限 `0600`；讀到權限更寬時照用、
    log 警告一次（不含金鑰）。依修改時間快取，主機選單改了不必重開。
  - 驗證（`check_key`）：去頭尾空白後 1–512 字元、ASCII 可見字元（`!`–`~`，能放進 HTTP 標頭），否則 `ValueError`
    （訊息不含金鑰）。`key_hint`：最後 4 碼（金鑰短於 12 字元時 None），只給介面顯示。
- **解析順序**（`hardware/translation_server.read_api_key(env, api_key_env, base_url=...)`，翻譯器的 `_api_key()`／`_redact()`
  與偵測、Ollama 管理 API 都走它）：
  1. `base_url` 是 `https://` 時：app 金鑰 → 檔案金鑰。
  2. 都沒有，或不是 https：環境變數 `api_key_env`（現行行為不變）。
  存起來的金鑰**只送往 https**：切回本機 Ollama 或區網的 http 伺服器時不會把雲端金鑰帶出去；那些伺服器要金鑰時照舊用環境變數。
  `_redact` 同時遮蔽兩個來源。

### 二、桌面 app（A）

- Rust 新模組 `secrets.rs`：`keyring==4.2.0`（預設 feature `v1`：Windows 認證管理員、macOS 鑰匙圈、Linux Secret Service），
  service `kikitori`、account `translation-api-key`。做成 trait，測試用記憶體版。
- 引擎每次啟動（含自動重啟）前讀鑰匙圈，有金鑰就放進 `KIKITORI_APP_TRANSLATE_KEY`；讀失敗只 log（不含金鑰），照常啟動。
- Tauri 指令（UI 呼叫）：
  - `translation_key_status` → `{stored: bool, hint: str | null, error: str | null}`（`error`：`keychain_unavailable`）。
  - `translation_key_set {key}` → 驗證、寫入鑰匙圈、送 `secrets.set_translation_key {key}` 給執行中的引擎，回同上。
  - `translation_key_clear` → 刪除鑰匙圈項目、送 `{key: null}`，回同上。
- 引擎指令 `secrets.set_translation_key {key: str | null}` → `{stored: bool}`；不寫 log、不回傳金鑰。
- 金鑰不進 Rust／Python 的 log：指令參數本來就不記錄；引擎側處理函式不記參數。

### 三、介面（設定 › 翻譯）

- 「翻譯服務」下拉選單：**本機 Ollama**（`http://localhost:11434/v1`）、**DeepSeek**（`https://api.deepseek.com`）、
  **其他 OpenAI 相容服務**。選項由目前的 `base_url` 推得（`lib/translation-service.ts`，純函式）；
  切換時改 `base_url` 並沿用現有的自動儲存。服務網址欄一直顯示（實作時決定：隱藏時存檔失敗的「重試」會看不到，
  也讓使用者看得到字幕送去哪裡）。
- 選雲端服務（DeepSeek、或其他服務且網址是 https）時顯示「API 金鑰」：密碼欄＋「儲存」；存好後顯示「已儲存（結尾 …abcd）」與
  「更換」「刪除」。網址不是 https 時顯示「金鑰只會送往 https 網址；這個服務請改用環境變數」。
- 雲端服務時顯示一行提醒：「字幕原文會送到這個服務的伺服器翻譯，依用量計費，需要網路。」
- 原本的「API 金鑰的環境變數名稱」留在可展開區，說明改成「沒在上面填金鑰時，改讀這個環境變數」。
- 模型選單沿用現有元件：翻譯伺服器的 `/models` 清單（DeepSeek 會列出它的模型）。13 種語系都要翻譯新字串。

### 四、運算主機（B，`kikitori host`）

- 主機選單新增「設定翻譯服務」：選本機 Ollama／DeepSeek／其他（輸入網址），雲端服務時用 `getpass` 輸入金鑰（不回顯）
  存進 `secrets.json`，再從服務的 `/models` 清單選即時／完整翻譯模型，寫進主機的設定檔（下一場字幕生效）。也能刪除金鑰。
- A 不需要改：B 的 `HostInfo.translation_models` 本來就是 B 翻譯伺服器的 `/models` 清單，A 用現有的「運算主機」模型選單選即可。

### 五、錯誤與降級

- 金鑰錯誤（401／403）：沿用 `translation_auth_failed`，訊息改成同時提到「設定裡的 API 金鑰」與環境變數。
- 額度用完、限流、斷線：沿用現有翻譯錯誤處理（字幕照樣出原文，翻譯欄顯示錯誤）。
- 鑰匙圈無法使用：介面顯示原因與退路（環境變數），不改存明文。

## 測試策略

- Python（`unittest`，TDD）：`secrets.py` 的驗證、解析順序、檔案後端（權限、原子寫入、壞檔）；
  https 規則；`client.py` 用存起來的金鑰送 `Authorization` 並在錯誤訊息遮蔽；引擎指令；主機選單（假輸入）；
  所有路徑驗證金鑰不出現在 log 與錯誤訊息。
- Rust：鑰匙圈封裝做成 trait，測試用記憶體版；驗證、hint、啟動引擎時帶入環境變數；`cargo test`、clippy。
- TS（vitest）：服務推斷、欄位顯示邏輯、hint 顯示；13 語系鍵齊全（既有測試）。
- 手動（需要你的 DeepSeek 金鑰，由你操作）：Windows 上存／換／清金鑰，認證管理員看得到 `kikitori` 項目；
  實際跑一段日文直播，量翻譯延遲與品質；在 GX10 的主機選單設定 DeepSeek，A 選它的模型。

## 指令

- `uv run python -m unittest discover -s tests`、`uv run ruff check`
- `cd app && npm run typecheck && npm test && npm run build`
- `cd app/src-tauri && cargo fmt --check && cargo clippy -- -D warnings && cargo test`

## 邊界

- 一律：金鑰只存在使用者自己的機器（鑰匙圈，或運算主機設定資料夾的 `secrets.json`），不進 repo、設定檔、log、
  診斷資訊、錯誤訊息、`repr`；新字串 13 語系。repo 由 `scripts/check_secrets.py` 把關：git pre-commit hook、
  Claude Code hook 與 CI 都跑它（見 [packaging-ci.md](packaging-ci.md)「金鑰掃描」），GitHub 的 secret scanning
  與 push protection 也已開啟。
- 先問：其他新相依（`keyring==4.2.0` 已隨本規格核准）。
- 絕不：把金鑰存成設定檔裡的明文；鑰匙圈失敗時偷偷改存明文；在測試或文件裡放真的金鑰。

## 實作順序

1. Python `secrets.py`＋`read_api_key` 解析順序＋翻譯器改走它（TDD）。
2. 引擎指令 `secrets.set_translation_key`＋啟動時取出環境變數。
3. Rust `secrets.rs`、Tauri 指令、啟動引擎時帶入。
4. 介面（服務選單、金鑰欄、13 語系）。
5. 主機選單「設定翻譯服務」。
6. 文件、release notes、發布。之後用使用者的 DeepSeek 金鑰手動驗證（本機與 GX10）。
