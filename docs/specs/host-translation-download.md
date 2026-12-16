# 規格：從用戶端在運算主機下載翻譯模型

> 使用者（2026-12-12）：「要列出來，然後點下去要能夠安裝。在我這邊要能看到那些可選的都要在我的頁面列出來，
> 然後點下去安裝要在該台遠端電腦安裝，安裝期間還要出現進度條。」

延伸 [compute-capacity.md](compute-capacity.md)「七、從用戶端管理運算主機的模型」。七只讓 A 選 B **已安裝**的翻譯模型，
翻譯模型要到 B 那台的「模型」頁下載；本規格讓 A 直接請 B 下載。

## 目標

用遠端運算時（A 用 B 的 GPU），A 的「模型」頁：

1. 翻譯模型選單下面列出 B **還沒安裝**、但 kikitori 內建清單裡有的翻譯模型（目前 7 個，`translate/presets.py` 的 `PRESETS`），
   每列附名稱、大小、授權、建議標記、負荷標記。
2. 每列一個「在運算主機下載」按鈕；按下去由 **B 的 Ollama** 下載（`/api/pull`），不是 A 自己下載。
3. 下載期間該列顯示進度條與百分比（和辨識模型的「在運算主機下載」一樣）；完成後 B 的已安裝清單更新，
   模型出現在上面的翻譯模型選單，並提示「可以在上面的選單選用了」。失敗時顯示白話原因。

成功的樣子：使用者在 A 上，不用走到 B 那台，就能把 `qwen3.5:9b` 裝到 GB10 並選用。

## 不在範圍

- 從 A 取消下載、刪除 B 上的翻譯模型（辨識模型的遠端下載也沒有，之後要再一起做）。
- 下載內建清單以外的任意模型名稱（B 只接受內建清單，避免配對過的電腦叫 B 下載任意東西）。
- 翻譯伺服器不是 Ollama（例如 LM Studio、vLLM）時代為下載：只顯示「請在運算主機自行安裝」。
- 下載完自動改選該模型（使用者自己在選單選）。

## 現況（2026-12-12 讀程式確認）

- B 的 `HostInfo.translation_models`：B 偵測翻譯伺服器時 `GET /models` 的清單（`remote/capacity.py`，快取 30 秒）。
- A 的翻譯選單：`app/src/lib/host-models.ts` 的 `translationOptions()`，只列 `translation_models`。
- 辨識模型遠端下載：A `host.download {model}` → B `host.download_started`、`host.download_progress`（約每秒一則）直到 done／error。
  B 端 `RemoteServer._download()` 交給 `HostManager.start_download()`：GUI 引擎走 `models.download`（B 的介面也看得到進度），
  無介面主機（`remote/host.py`）直接下載並在終端機印進度。
- 本機翻譯模型下載：引擎 `models.pull_translation {model}`（`engine/server.py`），先檢查翻譯伺服器可連、金鑰、是不是 Ollama，
  再以 `download_progress`（kind translation）回報；完成後 `hardware.invalidate()`、`remote.invalidate_capacity()`。

## 設計

### 一、`HostInfo` 新增 `translation_catalog`

```
translation_catalog: {
  pull: "ok" | "unreachable" | "auth_failed" | "not_ollama",
  models: [{
    name: string,              // Ollama 名稱，例如 "qwen3.5:9b"
    label: string,             // "Qwen3.5 9B"
    approx_gb: number | null,  // 下載／權重大小（presets 的 approx_vram_gb）
    license: string,
    commercial_use: boolean,
    excluded_regions: [string],
    recommended_for: ["fast" | "final"],   // B 的硬體建議（與 B 本機模型頁相同）
    fit: "ok" | "tight" | "over" | null
  }]
} | null
```

- `models` 只列 B **還沒安裝**的內建模型（已安裝的已經在選單裡）。`pull` 不是 `ok` 時 `models` 仍列出（讓使用者知道有哪些），但按鈕停用並顯示原因。
- `null`：舊版 B，或 B 偵測失敗。A 收到 `null` 時維持現在的提示「翻譯模型要在運算主機上安裝…」。
- `pull` 在 B 偵測時判斷（與 `models.pull_translation` 的檢查相同：可連 → 金鑰 → `/api/version` 判斷是不是 Ollama），跟著 30 秒快取。
- `fit`：B 目前的辨識組合需求 + 這個模型的權重（當成即時與完整翻譯都用它，只算一次），對照 B 扣掉翻譯模型**之前**的可用量，
  門檻與辨識模型相同（≤ 80% ok、≤ 100% tight、更多 over）。翻譯伺服器不在 B 本機（`base_url` 不是 localhost）時 `null`
  （記憶體不在 B 上，判斷不了）。
- A 端驗證：欄位型別或範圍不對時只丟 `translation_catalog` 這一欄（與 `translation_models` 的做法相同），最多 64 筆、字串長度有上限。

### 二、協定：`host.pull_translation {model}`

| A → B | B → A |
|---|---|
| `host.pull_translation {model}` | `host.download_started {model}`，接著 `host.download_progress {...}` 直到 done／error（沿用辨識模型的訊息與間隔）；或 `host.error {code, detail}` |

- 只在 B 的 `HostInfo` 有 `translation_catalog` 時才送（舊版 B 不認得這個訊息類型）。
- B 驗證：`model` 必須是內建清單裡的名稱，否則 `unknown_model`；已安裝 → 直接送 `host.download_progress` done（不重下）；
  同一個模型已在下載 → `download_in_progress`；翻譯伺服器連不上 → `translation_server_unreachable`；
  金鑰錯 → `translation_server_auth_failed`；不是 Ollama → `pull_unsupported`。後三個是新的 `host.error.code`
  （只有新版 A 會送 `host.pull_translation`，所以只會回給認得它們的 A）。
- `host.download_progress.model` 的驗證放寬為「辨識模型 id 或合法的翻譯模型名稱」（`validate_pull_model_name` 同一套規則）。
- A 斷線不中斷 B 的下載（與辨識模型相同）。下載結束（done／error）後 B 清掉能力快取，A 下一次讀 `HostInfo` 就看得到新模型。

### 三、B 的兩種宿主

- `HostManager` 新增 `start_translation_pull(by, model, progress)`，錯誤與 `start_download` 相同用 `HostManageError`。
- GUI 引擎（`engine/remote_service.py`）：走引擎既有的 `models.pull_translation` 下載登記，B 的介面同時看到進度。
  （實作時改了：不另送「〇〇 要這台下載」的 `remote` 事件，與辨識模型的遠端下載一致；B 的畫面看到的是一般的
  `download_progress`（kind translation）。見文末「實作紀錄」。）
- 無介面主機（`remote/host.py`）：直接呼叫 Ollama 的下載函式（`DefaultTranslationModels.pull` 同一個），在終端機印「〇〇 要這台下載翻譯模型…」與每 10% 進度。
- 回給 A 的 `error` 只用固定字句（B 的例外原文可能含路徑），`code` 用 `engine.download_errors` 的分類（network／disk_full／cancelled／other）。

### 四、A 端引擎與 Tauri

- 引擎方法 `remote.host_pull_translation {model}` → `{started: true}`；進度沿用 `remote` 事件 `{kind: "host_download", ...}`。
  錯誤碼沿用七的 `remote_*`，另加 `remote_translation_server_unreachable`、`remote_translation_server_auth_failed`、`remote_pull_unsupported`。
- Tauri 指令 `remote_host_pull_translation`（只進 `main.json`）。

### 五、A 的介面（遠端模式的「模型」頁）

在翻譯模型兩個選單下面，取代「翻譯模型要在運算主機上安裝…」那行：

```
運算主機還沒安裝的翻譯模型
  Qwen3.5 9B   qwen3.5:9b   約 6.6 GB  [記憶體夠] [建議：完整翻譯]  Apache-2.0     [在運算主機下載]
  Sakura-GalTransl 7B v3    約 4.3 GB  [記憶體夠] [不可商用]  CC BY-NC-SA 4.0   [████████░░ 運算主機下載中 72%]
```

- 每列：名稱（label，和 Ollama 名稱不同時也列 name）、大小、負荷標記（與辨識模型同一套字樣）、建議、不可商用／地區限制標記、授權。
- 按鈕「在運算主機下載」；`fit` 是 `over` 時先問一次（與辨識模型的「仍要下載」相同）。
- 下載中：該列換成進度條與百分比（不知道總大小時「運算主機下載中…」），其他列的按鈕照常可按。
- 完成：「qwen3.5:9b 已下載到運算主機，可以在上面的選單選用了。」並重讀 `HostInfo`。
- 失敗：「運算主機下載 qwen3.5:9b 失敗：〈依 code 的白話原因〉」。
- `pull` 不是 `ok`：按鈕停用，列表上方一行原因：
  - `unreachable`：「運算主機連不上它的翻譯伺服器（Ollama），請先在那台啟動 Ollama。」
  - `auth_failed`：「運算主機的翻譯伺服器拒絕了金鑰，請在那台檢查設定。」
  - `not_ollama`：「運算主機的翻譯伺服器不是 Ollama，請在那台自行安裝模型。」
- 全部都裝了：「運算主機已經安裝了所有內建的翻譯模型。」
- 新字串 13 種語言都要有（`app/src/locales/`）。

#### 已安裝的翻譯模型（2026-12-16 加）

在「還沒安裝」清單的上面，列出 B 翻譯伺服器已安裝的模型（`HostInfo.translation_models`，照伺服器的順序）。
選單只列名稱，使用者看不出 `deepseek-r1:14b` 和 `hf.co/tencent/…` 各適合什麼，所以每列下面寫一行介紹：

```
運算主機已安裝的翻譯模型
  qwen3.5:9b   [使用中：完整翻譯]
    實測整體最好，直播用語尤其準；需要較多記憶體
  deepseek-r1:14b
    kikitori 沒有評測過這個模型，不清楚它的翻譯品質；授權請自行確認
```

- 介紹沿用 A「模型」頁的 `tr.desc.*`（`translationDescription`，沒有標籤的名稱視為 `:latest`）；
  不在內建清單的模型說「沒有評測過」，不猜。
- 「使用中：即時／完整翻譯」：和 B 目前的設定比對，`x` 與 `x:latest` 視為同一個。
- 只用 A 已經收到的欄位，協定不變；B 是舊版也一樣能顯示。
- 翻譯伺服器沒有回應（`translation_models` 為 null）：不顯示這一段（選單那裡已經說了）；回應了但一個都沒裝：「運算主機還沒有安裝任何翻譯模型。」

## 技術與指令

- Python 3.12（uv）、TypeScript（Vite + Tauri）。不新增相依套件。
- 測試：`uv run python -m unittest discover -s tests`；app 的測試與型別檢查用 `app/` 既有的 npm 指令（實作前先確認 `package.json`）。
- Lint：`uv run ruff check`。

## 會動到的地方

- `src/kikitori/remote/capacity.py`（`translation_catalog`）、`remote/protocol.py`（訊息、驗證、錯誤碼）、`remote/server.py`（處理請求）、
  `remote/manage.py`（介面與錯誤碼）、`remote/host.py`（無介面主機）、`engine/remote_service.py`（GUI 引擎）、A 端引擎的 `remote.*` 方法。
- `app/src-tauri`（指令）、`app/src/lib/api.ts`、`app/src/lib/host-models.ts`、`app/src/lib/validate.ts`、`app/src/main/main.ts`、`app/src/locales/*`。
- `docs/specs/compute-capacity.md` 七加一行指向本規格。

## 測試策略

- 純邏輯先寫測試（TDD）：`translation_catalog` 的組成（只列沒安裝的、`pull` 狀態、`fit`、翻譯伺服器不在本機時 `null`）、
  協定的編解碼與驗證（不合格只丟那一欄、`host.download_progress` 接受翻譯模型名稱）、B 的驗證（不在清單、已安裝、下載中、三種伺服器錯誤）、
  A 的列表資料（`host-models.ts` 的列、進度套用、完成後移除）。
- 整合：用既有的假 B／假 Ollama 測試工具跑一次 A → B 下載到 done 與 error，確認 A 收到進度、B 斷線時下載照常。
- 正常路徑與錯誤路徑都要有。
- 無法自動測的（列出給使用者手動驗證）：實機 A（Windows）→ GB10 下載一個模型，看進度條、完成後出現在選單、B 的畫面與終端機訊息。

## 邊界

- 一律：B 只下載內建清單；回給 A 的錯誤不含 B 的路徑或例外原文；網路請求都有 timeout；舊版 A／B 照舊能用。
- 先問：新增相依套件、改協定版本號或 CI。
- 絕不：讓 A 指定任意模型名稱或網址給 B 下載；把 API key 放進訊息或 log。

## 成功條件

1. A 連新版 B：模型頁列出 B 沒安裝的內建翻譯模型，含大小、授權、建議、負荷標記。
2. 按「在運算主機下載」後 B 開始用 Ollama 下載，A 的該列顯示進度條，約每秒更新。
3. 完成後 30 秒內（不需重開頁面）模型出現在 A 的翻譯模型選單。
4. B 的翻譯伺服器連不上／金鑰錯／不是 Ollama 時，A 顯示對應原因且按鈕停用；下載失敗時顯示白話原因。
5. A 連舊版 B、或舊版 A 連新版 B：都不出錯，行為與現在相同。
6. 全部測試、ruff、app 的型別檢查與測試通過。

## 待確認（依建議決定）

1. 取消下載、刪除 B 上的翻譯模型：本次不做（與辨識模型一致）。
2. 只列內建的翻譯模型；不提供輸入任意 Ollama 名稱（「絕不」那條：A 不能指定任意名稱給 B 下載）。

## 實作紀錄（2026-12-13）

- **共用判斷**：伺服器能不能下載（可連 → 金鑰 → 是不是 Ollama）只寫一次：`remote/manage.py` 的
  `translation_pull_problem(state)` 回 `HostManageError` 或 None；`remote/capacity.py` 的 `pull_state_of(state)`
  把同一個結果轉成 `HostInfo.translation_catalog.pull`。GUI 引擎與無介面主機都用引擎的 `TranslationServerState`。
- **A 端事件**：`remote` 事件 `host_download` 新增 `model_kind: "asr" | "translation"`（Python、Rust、TS 都驗證；
  舊版引擎不送時當 `asr`）。翻譯模型名稱用 `check_translation_model`／`isTranslationModelName` 驗證。
- **三邊相同的驗證上限**：label／license 1–64 字元（「可列印」以 A 端引擎的 Python `isprintable()` 為準，它是 B 的資料進 A 的第一道；
  後面的 Rust 只擋控制字元、TS 擋 `\p{C}`／行分隔字元，當第二道防線，不另加 Unicode 類別的相依套件）；`approx_gb` 0–1024 或 null；`excluded_regions` ≤ 8 筆、
  每筆 `[A-Za-z0-9-]{1,16}`；`recommended_for` 是 fast／final 的子集、不重複；`models` ≤ 64 筆。結構不對丟整欄、
  單筆不對跳過那筆、重複名稱跳過。
- **與設計不同**：GUI 引擎不另送「〇〇 要這台下載」的 `remote` 事件（理由：辨識模型的遠端下載也沒有；B 的介面已經
  用 `download_progress` 顯示進度）。無介面主機照設計在終端機印「「〇〇」要這台下載翻譯模型 X…」。
- **順手修掉的既有問題**：Tauri 的 `RemoteHostDownload` 以前沒有 `code` 欄位，B 送來的下載錯誤代碼在 Rust 被丟掉，
  A 的介面一直只能顯示 B 的英文原文。現在 `code` 經 `check_identifier` 驗證後轉給介面，失敗原因改成白話。
- **相容性**：舊版 A 的 `parse_host_info` 只留認得的欄位、Rust `HostInfo` 不拒絕未知欄位，所以舊 A 連新 B 不受
  `translation_catalog` 影響；新錯誤碼只回給送 `host.pull_translation` 的新版 A。
- **測試**：`tests/test_remote_capacity.py`、`test_remote_protocol.py`（含 `build_host_info` → `parse_host_info` 來回）、
  `test_remote_server.py`（`PullTranslationTest`）、`test_engine_remote.py`、`test_engine_remote_methods.py`
  （端到端：A 要求 → B 下載 → 選單出現）、`test_remote_client.py`、`test_remote_host.py`（無介面主機，含真實連線）；
  Rust `commands.rs`／`protocol.rs` 單元測試；app 的 `remote.test.ts`、`host-models.test.ts`。

## 修正紀錄（2026-12-14）

- **HY-MT1.5 下載必定失敗**：GX10 上按「在運算主機下載」HY-MT1.5 1.8B／7B 都回 `pull model manifest: file does not exist`。
  原因是 `hy-mt1.5-*` 不在 Ollama 的 registry（本機版本是當初手動從官方 GGUF 建的），與遠端無關，本機下載一樣會失敗。
  修法在共用的下載函式（`hardware.ollama.install_model()`，本機與兩種宿主都走它），見 `translate.md`「HY-MT1.5 的下載」。
- **每個模型一行介紹**：可下載清單每列、Models 頁的翻譯模型清單、組合表單與運算主機翻譯選單（選中的模型）都顯示
  `translationDescription()`（`app/src/lib/models-page.ts`）。
