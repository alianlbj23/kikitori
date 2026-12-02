# kikitori v0.5 修改計畫（UI／UX、macOS；效能與翻譯另節待補）

分支：feat/ux-perf-mac（從 main 4313a99）。使用者授權：照建議全部修改、不必再問；自行驗證；最強模型一起審查。
輸入：同資料夾 findings-transcript.md（T*）、findings-rail.md（R*）、findings-models.md（M*）、findings-settings.md（S*）、findings-crosscutting.md（X*）、plan-macos.md、GUIDELINES.md。

## 決策（主線定案）

- **用語統一**：角色名維持左側欄三個（只用這台電腦／用另一台電腦處理／讓別台電腦用這台處理）；做事的那台一律叫「運算主機」；UI 文字不再出現「遠端主機」「遠端運算」。設定頁兩個區塊收進「多台電腦一起用」（<details>，角色不是本機時預設展開），分成「連到運算主機」與「讓別台電腦用這台處理」。
- **設定儲存**：採 S1 方案 A「改了就存」（欄位 change 時驗證並 settings.set，欄位旁短暫「已儲存」，錯誤貼欄位）；保留按鈕的只有「語言」（會一併改模型）與「術語表」（表格編輯）。S11 隨之消失。
- **清除紀錄**：保留行為（清整份紀錄），改名「清除整份紀錄」、移離「匯出」、按下後提醒「已清除 N 句」＋「復原」（10 秒）。
- **提醒橫幅**：不再 sticky；建議類（update tone）同時最多 1 則，其他收成「還有 N 則提醒」；執行中只顯示錯誤類；在模型頁不顯示 GPU 提醒；下載／刪除成敗只在該列顯示；已由狀態碼或 download_progress 回報的引擎 log 不再推成「引擎提醒」；提醒文字存 key 以便切換語言時重繪；可換行、不撐破版面；容器拿掉 aria-live（各則用自己的 role）。
- **側欄**：三段 grid（上：品牌＋頁面導覽；中：可捲設定；下：固定「開始／停止」＋開始說明＋引擎狀態），負荷區塊放在固定底部上方；說話者說明縮成一行。
- **macOS**：照 plan-macos.md；快捷鍵 Mac 改 ⌃⌥（Control＋Option），保留 hardened runtime 並加 entitlements（audio-input），不付費簽章、不新增 objc2-app-kit；效能告知第一階段 Apple Silicon 主動跳出、模型速度標籤所有平台顯示；恢復 release.yml 的 macOS（使用者「Mac 要跟其他版本一樣」＝授權改 CI）。

## 工作包（依檔案分工；先做 WP1，WP2–WP5 在 WP1 之後平行，最後合併）

### WP1 外殼、提醒、開始流程、字幕頁（最大、最先）
- R1/T7 競態：startSession 在 invoke 前設 loading，或只有該 session 未收到狀態事件時才設；先寫「狀態事件比 invoke 先到」測試。
- R2/X-03/R3：側欄三段 grid；導覽固定上方；開始固定下方；負荷區塊不推動按鈕。
- 開始按鈕：X-01 改 aria-disabled＋aria-busy＋「啟動中…／停止中…」，焦點不掉；R4/T12 start-note 說明停用原因（引擎啟動中、引擎失敗＋重新啟動、遠端未設定＋去設定、未配對＋配對）；R5 遠端未設定時不能開始。
- T2：空狀態跟著狀態（載入中顯示步驟與進度，validate.ts 保留 status data；聆聽中無字幕的說明＋音量）。
- T4：執行中引擎重啟發錯誤提醒＋「開始」，字幕列插入「— 字幕中斷 —」。
- 提醒系統（上方決策；T1、M2、X-02、X-04、X-10、X-12、R9 舊角色錯誤 key 化並在換角色時清除、T9/M2 重複英文 log）。
- T6 快捷鍵說明收成一行／details、依平台只顯示 Ctrl 或 ⌘（Mac 新組合見 WP5）。
- T3 清除紀錄（決策）；T8「↓ 有 N 句新字幕」＋頁首工具 sticky；T10 serve 角色面板排最前並隱藏無關工具；T11 加入術語表不換頁亂捲（依頁面記 scrollTop、新增列未動前不驗證）；T13/X-11 匯出面板 Esc／點外關閉、不超出；T14 匯出提醒自動消失只顯示檔名。
- R7 模式列連線狀態（待命「開始時連線」、connecting、running 才 connected）；R8 切換角色回饋（挑位址步驟、只有被點的顯示切換中、防火牆提示）；R6 主機資訊錯誤給動作；R11 用語；R12 側欄文字精簡；R13 負荷圖白話（「負荷 78%・接近上限」）。
- 檔案：index.html（外殼、字幕頁、側欄）、main.css、main.ts（session、notices、rail、transcript、compute 區段）、lib/mode-bar.ts、load.ts、remote.ts（hostInfoLine）、validate.ts、locales（13）。

### WP2 設定頁與配對（WP1 之後）
- S1 改了就存（決策）、S2 驗證焦點、S3 未選位址不能開接受連線（錯誤碼在地化）、S4、S5 配對等待三步＋位址埠大字可複製＋倒數＋再開放、S6 失敗「重試／修改位址／關閉」與完成「改用這台運算主機」、S7/X-05 對話框焦點（按鈕重用、開啟聚焦、關閉還原）、S8 區段錨點列＋多台電腦 details、S9 技術名詞、S10 捲動目標不被蓋、S12 未配對不是錯誤、S13 小問題（含說話者選單語言切換重建、身分確認 Esc、術語表還原確認、埠範圍一致）。
- 檔案：index.html 設定頁、main.ts 設定／遠端／serve／配對區段、lib/settings.ts、remote.ts、locales。

### WP3 模型頁（WP1 之後）
- M1 頁首「目前使用」摘要卡＋套用建議／自己選；硬體收合；M4 GPU 區塊白話＋停用原因＋保留勾選＋下載中取消（若引擎已有取消指令就共用）＋非 NVIDIA 隱藏；M3 下載錯誤白話（引擎回傳錯誤代碼 network／integrity／disk_full，下載進度事件帶 code；舊字串比對當後備）；M5 推薦只列會變的項目＋套用後「復原」；M6 建議與硬體白話；M7 模型表白話說明＋本機負荷／速度標籤（與 WP5 的速度估計共用）＋不斷行＋aria-label；M8 進度含總大小＋取消；M9 翻譯模型列「下載到 Ollama」＋使用中＋存檔後提示未安裝；M10 自訂組合警告時機與位置；M11 振假名／說話者區塊動作；M12/M13 遠端失敗下一步與選單標記；M14 處理中狀態；M15 刪除後焦點。
- 檔案：index.html 模型頁、main.ts 模型區段、lib/recommend.ts、download-error.ts、host-models.ts、speaker-model.ts、Python 的下載錯誤代碼（engine/server.py 下載回報、asr 下載例外分類）、locales。

### WP4 跨頁面與視覺 tokens（WP1 之後）
- X-08 tokens（--primary-bg、--control-border、--rule 只做分隔線）、X-09/R14 側欄焦點色、X-07 明朝體只給 zh／ja、X-06 radio group 方向鍵（wireRadioGroup＋測試）、X-14 換頁焦點、X-15/T16 暫定字幕對比＋visually-hidden「辨識中」、X-16 捲軸與寬螢幕、X-17 console.error、X-18（tabular-nums、summary 點擊範圍、字幕視窗原文預設約 72%、把手底色）、T15 說話者晶片高度、T18 穿透時字幕視窗提示、R15（「開始」字距只給 zh／ja、.link-button 對齊、聲音來源 title）。
- 檔案：tokens.css、main.css、overlay.css／overlay.ts、main.ts 少量。

### WP5 macOS（可與 WP1 平行：大部分在 Python／Rust／CI）
- plan-macos.md 全部：Info.plist（NSMicrophoneUsageDescription、NSLocalNetworkUsageDescription、螢幕與系統錄音說明）、entitlements、minimumSystemVersion 14.0 與文件、local_addresses 已找到位址時不做 getaddrinfo（並量測 CI macOS 測試時間）、NSApplication 初始化時機、權限被拒的分開文案＋「打開系統設定」、Mac 快捷鍵 ⌃⌥、CPU 執行緒用效能核心數、8 GB Mac 的推薦、capacity speed_fit、registry approx_cpu_latency_ms、hardware.speed_probe（「測一下速度」）、效能告知（第一次啟動卡片、模型頁「效能評估」區塊、模型速度標籤、開始前確認、滿載 60 秒建議一次）、release.yml／release.py／test_release／release-update.md／README 13 語言恢復 macOS、Gatekeeper 指引。
- 檔案：src/kikitori（hardware、capture、asr/registry、remote/host.py、remote/capacity.py、engine）、app/src-tauri（Info.plist、entitlements、tauri.conf.json、hotkeys）、app/src（效能告知 UI 的 lib＋main.ts 模型頁與首次啟動的小片段：與 WP3 協調）、.github/workflows/release.yml、scripts/release.py、tests、docs、README*。

### WP6 效能與翻譯（研究回來後補）

## 驗證
- 每個 WP：TDD；`uv run python -m unittest discover -s tests`、`uv run ruff check`、`ruff format --check src tests scripts`；app：`npx tsc --noEmit`、`npx vitest run`、`npm run build`；src-tauri：`cargo fmt --check`、`cargo clippy --all-targets -- -D warnings`、`cargo test`。
- 合併後：正式版建置，以 ui-audit/lib.mjs 重跑五個區域的關鍵情境截圖（含 900 px、德文、淺色、鍵盤），對照 findings 逐項勾選。
- CI：push 分支（含 [release-dry-run] 的 commit）驗證三平台打包（含 macOS）。
- 最後以最強模型審查整體 diff。

## 修訂（Fable 5.2 審查後，全部採納；與上文衝突時以本節為準）

- **提醒**：移出捲動容器成為固定一列（`.content` 改成「提醒列（auto、限高）＋捲動區」grid），不蓋內容也不會被捲走。分三類：錯誤（常駐、role=alert、永不被擠掉）、確認（短暫自動消失、執行中也顯示）、建議（不進提醒列：改成「模型」導覽上的小圓點＋模型頁頂端卡片；不做「還有 N 則」）。main.ts:854「超過 3 則刪最舊」改成只淘汰確認類。引擎 log 抑制用白名單（比對已知樣式）；未知 error 顯示在地化一句＋「詳細資料」；warning 只進診斷紀錄。容器保留 aria-live="polite"，只有錯誤加 role=alert，拿掉巢狀 role=status。提醒先抽成純資料 `lib/notices.ts`（含切換語言重繪、onClose 語意、關閉後焦點），逐一盤點呼叫端（回傳 DOM、querySelector("p") 更新進度、data-text 去重）。
- **設定儲存**：逐欄 patch（不能整張表單）；遠端位址＋連接埠一組，以「配對／連線」提交；語言、術語表、自訂組合按鈕改叫「套用」並在區塊標題顯示「尚未套用」，這三塊保留離開提示；下次才生效的欄位明講「下一次開始時生效」；存檔失敗欄位旁「沒有存到［重試］」不可靜默還原；滑桿放開才存、預覽即時；文字欄位 blur／Enter 才存，換頁或關視窗補存；全頁一個共用 status 區；頁首一句「其他設定改了就會自動儲存」；加「恢復預設外觀」；原「儲存設定」的副作用（pushOverlayStyle、pushObsOutput、renderModeNotes、renderModels、授權地區說明）逐欄都要發生；引擎重連 fillForm 不覆蓋正在編輯或不合法的欄位。
- **清除紀錄**：復原放在字幕區空狀態（「已清除 176 句［復原］」），不進提醒列；執行中復原＝舊紀錄＋清除後新句子合併；清除後 10 秒內停止時自動存檔（session-end.ts）不得存到被清空的版本；快捷鍵「清除字幕」改名「清空字幕視窗」。
- **側欄**：固定底部只放開始＋一行說明（含動作）＋一行負荷（「負荷 78%」＋細條，折線點開或在字幕頁頁首）＋引擎狀態；執行中把鎖住的中段設定收成摘要；中段上下漸層提示可捲；重新啟動引擎按鈕只留一顆。
- **用語**：「運算主機」第一次出現處加白話「（幫忙辨識的那台電腦）」；設定頁兩個子標題對稱「這台交給別台處理／這台幫別台處理」；所有「去設定」「配對」入口自動展開 <details> 並捲到位。
- **開始競態**：採「該 session 尚未收到任何狀態事件才設 loading」（invoke 前先設 loading 會讓失敗時 sessionEnd 重複存檔）。
- **macOS**：hardened runtime 關閉（不加 entitlements）；發布標示 Preview／實機未驗證（Release 說明、README、app 內 Mac 的關於頁與首次卡片），附「複製診斷資訊」；速度未校正前不標「順暢」（只顯示記憶體判斷），所有平台同理；取消 hardware.speed_probe，改用第一場實際 rtf／final_busy 被動校正並保存；首次卡片一句結論（可以順暢使用／可以用但會慢一點／建議搭配另一台電腦）＋一顆主要按鈕，模型代號收進「詳細」；告知時機只留首次卡片、模型頁、開始前確認，執行中改成負荷區塊的一行連結；README／Release 放 M1 8 GB／16 GB 以上對照表；新 CI job（macos-14、brew、BlackHole、CI 基準）延後；⌃⌥ 為 Mac 預設並確認有「關閉全域快捷鍵」開關（沒有就加）。
- **新增**：字幕視窗狀態列（載入中、字幕中斷回主視窗按開始、跟不上）；無聲音偵測（開始後約 10 秒音量為零 → 字幕區「沒有聽到聲音」＋「換聲音來源」「確認影片正在播放」，Mac 加權限連結）；空狀態改準備清單（✓ 語言 ✓ 模型已下載／還要下載 X GB ✓ 翻譯服務 → 開始，未完成項附按鈕，取代首次啟動堆疊提醒與 start-note 的各種停用原因）。
- **縮小或延後**：S8 只做錨點列（不做 scroll-spy）；R8 只做「還差一步」與防火牆提示；X-18 原文 72% 只改新安裝的預設；補 T17、T20。
- **工作包與順序（實際執行）**：所有介面改動都在 main.ts／index.html／main.css／locales，依序進行並各自 commit：
  1. **WP0** 共用基礎：用語與 locale key 改名、lib/notices.ts（純資料＋渲染器）、按鈕忙碌狀態（aria-disabled＋aria-busy）、欄位旁狀態、焦點還原、wireRadioGroup、X-08／X-09 tokens、明朝體只給 zh／ja。
  2. **WP1a＋1b**：開始競態、開始按鈕、T4、字幕視窗狀態列、無聲音偵測；提醒系統改寫（三類、白名單、建議改導覽圓點）。
  3. **WP1c＋1d**：側欄三段與執行中摘要；字幕頁（準備清單空狀態、T3、T6 快捷鍵含 Mac 組合、T8、T10、T11、T13、T14、T17、T20）。
  4. **WP2** 設定頁與配對（改了就存、配對對話框、多台電腦 details、技術名詞、恢復預設外觀、關閉全域快捷鍵開關）。
  5. **WP3** 模型頁（含 Mac 效能告知介面、速度與記憶體標籤、下載錯誤代碼、取消、翻譯模型下載、WP6 的新設定）。
  6. **WP4** 其餘跨頁面項目＋其餘 11 種語言一次翻譯＋docs/specs/ui.md 與 ADR（改了就存、提醒分類）。
  - 各包只寫 zh-TW 與 en，其餘 11 種先放英文（locales.test 只檢查存在），WP4 一次翻譯。
  - **WP5**（Mac 的 Python／Rust／CI／文件）在 worktree D:\workspace\kikitori-wp5 平行進行，先在 docs/specs 定義效能資料契約給 WP3 用。
  - **WP6**（效能與翻譯）已在 worktree D:\workspace\kikitori-wp6 進行。
