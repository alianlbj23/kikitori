# kikitori UI 審查準則

使用者：「目前前端使用感覺和回饋還是不太好」。對象是非資工背景的使用者（看日文直播、玩遊戲的人），要直觀。
App：Tauri 2 桌面程式，原生 TypeScript（`app/src/main/main.ts`、`app/src/lib/*`、`app/index.html`、`app/src/styles/main.css`），13 種語言（`app/src/locales/*.ts`），深淺色主題。

## 一、互動與回饋（Vercel Web Interface Guidelines，MIT，https://github.com/vercel-labs/web-interface-guidelines AGENTS.md）

- 每個動作立刻有可見回應；送出中的按鈕顯示轉圈並保留原文字，請求開始後才停用，避免重複按。
- 載入狀態：延遲約 150–300 ms 才出現，至少顯示 300–500 ms（避免閃一下）；骨架對齊最終版面，不造成版面跳動。
- 停用的控制項要說明「為什麼不能按、要怎樣才能按」，不要只是灰掉。
- 錯誤貼著出錯的欄位顯示；送出時把焦點移到第一個錯誤；錯誤要說怎麼修，不道歉、不含糊。
- 破壞性動作（刪除、重設）要確認或提供復原。
- 提示（toast／通知）用 polite `aria-live`；不只靠顏色表示狀態，圖示要有文字。
- 不要有死路：空狀態、錯誤狀態都要給下一步。
- 設計空的、稀疏的、密集的、錯誤的狀態；長文字（德文、俄文、泰文）不撐破版面，flex 子元素 `min-width: 0`。
- 鍵盤：全部能用鍵盤操作；`:focus-visible` 焦點框清楚且不被固定元素蓋住；對話框鎖焦點、關閉後焦點回到觸發的按鈕；Esc 關閉。
- 點擊目標 ≥ 24 px；看起來能點的就要能點；label 與控制項共用點擊範圍。
- 動畫只用 transform／opacity，可中斷，尊重 `prefers-reduced-motion`；不要 `transition: all`。
- 數字比較用 `font-variant-numeric: tabular-nums`；用「…」而不是「...」；單位與數字間不斷行。
- 深色主題：`color-scheme: dark`；原生 `<select>` 明確設定背景與文字色（Windows）；對比達標（文字 4.5:1），hover／active／focus 時對比提高。
- 視窗寬度：從 900 px 到寬螢幕都要能用，沒有多餘捲軸。

## 二、設計原則（frontend-design skill 摘要）

- 視覺結構就是資訊：邊框、分隔、編號、標籤都要傳達資訊，不是裝飾。主要動作要一眼找到（「開始」）。
- 文字從使用者角度寫：說它是什麼、做什麼；按鈕文字說出按下去會發生什麼，同一個動作從頭到尾同一個名字。
- 失敗與空狀態是給方向的時機：說清楚發生什麼、怎麼修。
- 克制：大膽只用在一個地方，其他保持安靜；移除不服務使用者的裝飾。
- 回應使用者動作的動畫（開啟、展開、確認）可以，用來說明哪裡變了。

## 三、已知的觀察（主線先看到的，請驗證並補充）

- 「開始」在聲音來源清單載入前是停用的，沒有說明；而且按鈕在左側欄最底下（1400×925 視窗中 y≈906），幾乎看不到。
- 頂端提醒橫幅（推薦組合、GPU 加速元件）一次疊兩三條，把頁首與字幕往下推。
- 字幕頁一整段快捷鍵說明佔掉大半畫面。
- 左側欄很長要捲動；主要動作與次要設定混在一起。
- 不少操作（改運算主機模型、配對、下載）沒有「處理中」的狀態。

## 四、操作方式

- 共用腳本：`C:/Users/ALIANL~1/AppData/Local/Temp/claude/467b7039c1b80ae0/2ee9bef3-0f84-4c55-b926-14d48bf165a7/scratchpad/ui-audit/lib.mjs`（讀它的註解）。`launch({tag, port, preset, theme, locale})` 開一個全新設定資料夾的正式版，引擎是假模式（假硬體 8 GB NVIDIA、假辨識與翻譯、聲音來源「Fake speech」只有兩句、一下就結束）。`app.ready()` 等到「開始」能按。可用 `page.size(w,h)`、`page.theme('light')`、`page.key('Tab')`、`app.shot(name)`、`app.overlay`（字幕視窗）。`page.console` 收集頁面錯誤。
- 範例：同資料夾的 `smoke.mjs`、`probe.mjs`。用 `node <檔案>` 執行（PowerShell）。每個人用自己的 port（題目會指定）與自己的 tag。
- 正式版執行檔：`D:/workspace/kikitori/app/src-tauri/target/release/kikitori-app.exe`（目前 main）。
- 截圖用 Read 工具看。
- 要看「執行中」的畫面：聲音來源選 `fake:microphone:endless`（`SET('#f-device', ...)` 或查 main.ts 的裝置選單 id），字幕會一直產生，再按「停止」。
- 產出：`findings-<你的區域>.md`（同資料夾），每一項：編號、嚴重度（高／中／低）、證據（截圖檔名或 `檔案:行號`）、問題（使用者會遇到什麼）、建議修法（具體到元素與文字）、估計改動範圍。最後列「做得好的地方」（修改時不要弄壞）。
