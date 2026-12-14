# 規格：在 app 裡填翻譯 API 金鑰（雲端翻譯服務）

> 使用者（2026-12-14）：「先幫我加入可以填入 api key 這個功能 讓使用者可以選」；
> 存放處選「系統鑰匙圈」；運算主機：「主要是翻譯的部分要能送給 deepseek 翻譯」。
> 「api key 只能儲存在使用者本地端 絕對不上傳到git」「幫我上 CI 和 hook」。

## 目標

讓使用者不用設環境變數，就能把翻譯交給 DeepSeek 這類 OpenAI 相容的雲端服務：

1. 設定頁的翻譯區可以選「翻譯服務」：**本機 Ollama**（預設，現況）、**DeepSeek**、**其他 OpenAI 相容服務**。
2. 選雲端服務時出現「API 金鑰」欄位（密碼欄），貼上就存進**系統鑰匙圈**（Windows 認證管理員、macOS 鑰匙圈、
   Linux Secret Service）。之後只顯示「已儲存（結尾 `…abcd`）」，可以「更換」「清除」「測試連線」。
3. 用遠端運算時（翻譯在 B 上跑），A 的「運算主機」頁可以設定 **B 的翻譯服務**：服務網址、金鑰、模型。
   金鑰經已配對的加密連線送到 B，存在 B 那台。

成功的樣子：使用者在 A 上選 DeepSeek、貼上金鑰、選 `deepseek-chat`，開始字幕後翻譯由 DeepSeek 產生；
連 GX10 時一樣能讓 GX10 把翻譯送給 DeepSeek，不必 ssh 到 GX10 設環境變數。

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

### 一、金鑰存放與解析（單一入口）

- 新模組 `src/kikitori/config/secrets.py`：引擎內一個「翻譯金鑰」槽位 `TranslationKeyStore`。
  - `get() -> str | None`、`set(key: str | None)`；值只在記憶體與下面的後端，不進設定檔、不進 log、不進 `repr`。
  - 驗證：去頭尾空白後 1–512 字元、ASCII 可列印（能放進 HTTP 標頭），否則 `ValueError("api key has invalid characters")`（訊息不含金鑰）。
- **解析順序**（`resolve_api_key(api_key_env, env)`）：槽位裡的金鑰 → 環境變數 `api_key_env` → 沒有。
  `client.py` 的 `_api_key()`／`_redact()` 與 `read_api_key` 都改走這個函式；`_redact` 同時遮蔽兩個來源。
- **後端**依引擎怎麼啟動而定：
  - **app 啟動的引擎**（A，或用 app 當主機的 B）：系統鑰匙圈，由 **Rust** 讀寫（新增相依 `keyring==4.2.0`，
    service `kikitori`、account `translation-api-key`）。app 在引擎握手後送 `secrets.set_translation_key {key | null}`；
    引擎要存（B 收到 A 送來的金鑰時）就送事件 `secrets.persist_translation_key {key | null}` 請 Rust 寫入鑰匙圈。
  - **無介面主機**（`kikitori host`）：設定資料夾的 `secrets.json`（`{"translation_api_key": "..."}`，與 `settings.json` 分開），
    寫入用暫存檔＋取代，Linux／macOS 權限 `0600`；讀到權限比 `0600` 寬時照用但 log 警告一次。
- 鑰匙圈讀寫失敗（Linux 沒有 Secret Service、使用者拒絕存取）：介面顯示白話原因與退路
  「請改用環境變數 `KIKITORI_TRANSLATE_API_KEY`」，不靜默失敗、不改存明文。

### 二、引擎協定（A 的 app ↔ 引擎）

| 方向 | 名稱 | 內容 | 說明 |
|---|---|---|---|
| app → 引擎 | `secrets.set_translation_key` | `{key: str \| null}` | 握手後送一次（鑰匙圈有就帶值），使用者更換或清除時再送。回 `{stored: bool, hint: str \| null}` |
| 引擎 → app | 事件 `secrets.persist_translation_key` | `{key: str \| null}` | 只在 B 收到 A 設定時送；Rust 寫入鑰匙圈後不回傳內容 |
| app → 引擎 | `translation.test_service` | `{}` | 用目前設定＋金鑰 `GET {base_url}/models`；回 `{ok, models: [..] \| null, error_code}` |

- `hint` 是金鑰最後 4 碼（金鑰短於 12 字元時 null），只給介面顯示。
- **不寫進 log**：Rust 端對這兩個名稱的請求／事件不印內容；`connection.rs` 解析失敗時印的行預覽遇到這兩個名稱改印 `<redacted>`。
  Python 端 log 不印參數。協定測試要驗證金鑰不出現在 log。

### 三、設定與介面（本機）

- 設定新增 `translation.service`：`"ollama" | "deepseek" | "openai_compatible"`（缺少時依 `base_url`
  推斷：本機位址 → `ollama`，`api.deepseek.com` → `deepseek`，其他 → `openai_compatible`，不需遷移）。
- 選 **DeepSeek**：`base_url` 自動填 `https://api.deepseek.com`（唯讀顯示）；模型選單列出 `GET /models` 的結果
  （DeepSeek 會回 `deepseek-chat` 等）；預設建議不推理的對話模型，推理模型標「較慢，不適合即時字幕」。
- 選 **其他 OpenAI 相容服務**：可編輯 `base_url`，模型可選清單或手填。
- 「API 金鑰」欄（只在雲端服務顯示）：密碼欄＋「儲存」；存好後顯示「已儲存（結尾 …abcd）」與「更換」「清除」「測試連線」。
  原本的「API 金鑰的環境變數名稱」移到「進階」，說明改成「沒在上面填金鑰時，改讀這個環境變數」。
- 雲端服務時在翻譯區顯示一行提醒：「字幕原文會送到 {服務名稱} 的伺服器翻譯，依用量計費，需要網路」。
- 13 種語系都要翻譯新字串。

### 四、運算主機（A 設定 B 的翻譯服務）

- 新 manage 訊息 `host.set_translation_service {service, base_url, api_key?: str | null, fast_model?, final_model?}`：
  - `api_key` 沒帶＝不改，`null`＝清除，字串＝更換。B 存進自己的後端（見一），改 B 的設定檔（下一場字幕生效），
    終端機印「『{by}』把翻譯服務改成 {服務名稱}」（**不印金鑰與網址的帳密**）。
  - B 驗證：`base_url` 規則同設定檔；**金鑰只送往 `https://` 或本機／私有網段位址**（含 Tailscale 100.64/10），
    否則 `invalid_params`（`detail`：key requires https）。
  - 舊版 B 不認得 → A 顯示「運算主機版本太舊，請先更新運算主機」（`remote_incompatible`）。
- `HostInfo` 新增 `translation_service: {service, host: str, has_key: bool, key_hint: str | null}`
  （`host` 是網址的主機名稱，不含帳密與路徑）；舊版 B 沒有時 null，A 的介面就只顯示現在的模型選單。
- A 的「運算主機」頁翻譯區加同樣的服務選擇與金鑰欄，送出後重讀 `HostInfo`。
- 雲端服務的模型不在內建清單裡：`host.set_models` 對 `service != "ollama"` 的 B 放寬為「B 的服務 `/models` 有列出」即可。

### 五、錯誤與降級

- 金鑰錯誤（401／403）：沿用現有 `translation_auth_failed`，訊息改成「API 金鑰被拒絕，請到設定更換金鑰」。
- 額度用完（DeepSeek 402）、限流（429）：字幕繼續顯示原文，翻譯欄顯示「翻譯服務暫時無法使用（餘額不足／請求太多）」，
  沿用現有重試；不中斷整場字幕。
- 網路斷線：同現有翻譯伺服器連不上的處理。

## 測試策略

- Python（`unittest`，TDD）：`secrets.py` 的驗證、解析順序、檔案後端（權限、原子寫入、壞檔）；
  `client.py` 用槽位金鑰送 `Authorization` 並在錯誤訊息遮蔽；`translation.test_service`；
  `host.set_translation_service` 的參數驗證（https 規則、帳密遮蔽）、舊版相容、`HostInfo.translation_service` 解析；
  所有路徑驗證金鑰不出現在 log 與錯誤訊息。
- Rust：鑰匙圈封裝做成 trait，測試用記憶體版；協定名稱的 log 遮蔽；`cargo test`、clippy。
- TS（vitest）：服務推斷、欄位顯示邏輯、hint 顯示；13 語系鍵齊全（既有測試）。
- 手動（需要你的 DeepSeek 金鑰，由你操作）：Windows 上存／換／清金鑰，認證管理員看得到 `kikitori` 項目；
  實際跑一段日文直播，量翻譯延遲與品質；連 GX10 時從 A 設定 B 用 DeepSeek。

## 指令

- `uv run python -m unittest discover -s tests`、`uv run ruff check`
- `cd app && npm run typecheck && npm test && npm run build`
- `cd app/src-tauri && cargo fmt --check && cargo clippy -- -D warnings && cargo test`

## 邊界

- 一律：金鑰只存在使用者自己的機器（鑰匙圈，或運算主機設定資料夾的 `secrets.json`），不進 repo、設定檔、log、
  診斷資訊、錯誤訊息、`repr`；新字串 13 語系。repo 由 `scripts/check_secrets.py` 把關：git pre-commit hook、
  Claude Code hook 與 CI 都跑它（見 [packaging-ci.md](packaging-ci.md)「金鑰掃描」），GitHub 的 secret scanning
  與 push protection 也已開啟。
- 先問：新增 `keyring==4.2.0`（本規格核准即視為同意）；其他新相依。
- 絕不：把金鑰存成設定檔裡的明文；鑰匙圈失敗時偷偷改存明文；在測試或文件裡放真的金鑰。

## 實作順序

1. 引擎：`secrets.py`＋解析入口＋`client.py`／`read_api_key` 改走它（只有記憶體槽位，環境變數行為不變）。
2. Rust：鑰匙圈封裝、`secrets.set_translation_key` 啟動時送、log 遮蔽。
3. 介面：服務選擇、金鑰欄、測試連線、DeepSeek 預設、13 語系。——**檢查點：本機用 DeepSeek 翻譯（需要你的金鑰手動驗證）**
4. B 端：檔案後端、`host.set_translation_service`、`HostInfo.translation_service`。
5. A 端：運算主機頁的服務設定。——**檢查點：A 設定 GX10 用 DeepSeek**

## 待決問題

- 「只能儲存在使用者本地端」：四的做法會把金鑰存到**使用者自己的運算主機**（GX10 的 `secrets.json`），不經任何雲端或 git。
  若「本地端」只指使用者面前這台，四要改成「主機上自己設環境變數」，請確認。

- DeepSeek 目前的模型名稱與 `/models` 回應格式：實作時照官方文件確認（source-driven），不寫死模型名稱。
