# 字幕頁與一場字幕的生命週期：UI／UX 審查

區域：字幕頁（#page-transcript）開始前、按下開始、執行中、停止、錯誤恢復，字幕視窗開關，「運算主機」面板。正式版＋假引擎 port 9411，預設視窗 1120×740 CSS px（125% 縮放）。深色為主，抽查淺色、900 px、en／de／th。截圖 results/transcript-*；腳本 transcript-1.mjs～transcript-5.mjs、transcript-util.mjs（呼叫 __TAURI_INTERNALS__.callbacks 塞字幕事件測上百句）、transcript-probe.mjs。

## 高
### T1. 提醒橫幅黏在頂端，執行中蓋住約四分之一字幕
- 證據：transcript-2/06-after-160-bottom.png、transcript-3-crash/03-crash-after-rail-bottom.png、transcript-2/10-export-saved.png（三條 244 px）；offline idle 三條 268 px；main.css:519-526（.notices sticky z-index 5）；main.ts:854（最多三條）。首次啟動兩條 168 px，開始後不收；706 px 內容區被蓋 24–35%；字幕從橫幅間 8 px 縫露出。
- 建議：開始後把 tone=update 的建議類（recommendation-offer、gpu-reminder）收成一列「2 則建議 ▾」，只留 bad 類展開；.notices 不透明底色（var(--usuai)）＋padding；執行中最多 1 條。範圍：中

### T2. 開始後「載入中」回饋都在畫面外，空狀態還叫你按「開始」
- 證據：transcript-2/01-loading.png、03-running-empty.png；狀態在左側欄最底 footer（index.html:124-133）；main.ts:1385 空狀態只看有沒有字幕列；引擎有送載入進度 data:{step,done,total}（server.py:1481-1495），validate.ts:193-211 丟掉了。使用者以為沒反應再按一次→停止。
- 建議：空狀態跟著狀態走：loading「正在載入模型（1/2：即時字幕模型）…」＋進度條；running 無字幕「正在聆聽。聽到說話就會出現在這裡；一直沒有字幕請確認影片正在播放、聲音來源選對了」＋音量表；「開始」在 loading 顯示轉圈。範圍：中（main.ts renderTranscript/renderStatus、validate.ts 保留 data、locale）

### T3. 「清除紀錄」沒確認、不能復原，連匯出與自動存檔內容一起刪
- 證據：main.ts:5732-5737（清 subtitles 與 exportLog）；176→0 無對話框、匯出全停用；transcript-2/20-after-clear-running.png。緊鄰「匯出」外觀一樣；快捷鍵「清除字幕」只清字幕視窗，同詞兩義。
- 建議：保留行為但按下後提醒「已清除 176 句」＋「復原」（10 秒），改名「清除整份紀錄」，或只清畫面不清 exportLog 改名「清除畫面」；都移離「匯出」旁邊。範圍：小

### T4. 引擎執行中崩潰：字幕悄悄停止，主畫面沒說明
- 證據：transcript-3-crash（t+300「引擎意外結束，正在重新啟動」→ t+1800「待命中」，無提醒）；main.ts:5520-5554 只有 failed 發提醒。
- 建議：之前在執行時，restarting 發 bad 提醒「字幕引擎意外停止，已自動重新啟動。按『開始』繼續」＋「開始」動作；字幕列插入「— 字幕中斷 —」分隔。範圍：小

### T5. 900 px 寬出現水平捲軸，提醒「關閉」被切掉
- 證據：transcript-2/19-w900-top.png（657/617）、transcript-4-de/02-w900-de.png（737/617）；main.css:553-556、409-415。
- 建議：.notice、.notice-actions flex-wrap；≤980px 時按鈕換到文字下方。範圍：小（CSS）

## 中
### T6. 快捷鍵說明 6–7 行（125–146 px），空狀態被擠出首屏
- 證據：transcript-1/02-idle-firstrun.png、transcript-4-en/01-idle-en.png；main.ts:1524-1546、1532（Windows 也顯示「Ctrl（macOS 為 ⌘）」）。
- 建議：改一行或收進 <details>「鍵盤快速鍵（6）」；依平台只顯示 Ctrl 或 ⌘；被占用的合併成一行警告。範圍：小～中

### T7. 開始後狀態倒退回「正在載入模型」（與 findings-rail #1 同一個 bug）
- 證據：race trace 612 ms running → 627 ms 又變載入中；metrics 與 load hidden；transcript-3-pull 下載翻譯模型時寫「正在載入模型」、按鈕停用的「停止」；main.ts:1184-1192。
- 建議：只有這個 session 還沒收到狀態事件時才設 loading，或 invoke 前先設；先寫「狀態事件比 invoke 先到」測試。範圍：小

### T8. 往上捲時沒有「有新字幕／跳到最新」；工具列捲走
- 證據：scrollTop 2000 新增 10 句無提示；page-head static；transcript-2/08-bottom-no-tools.png；main.ts:1357-1386。
- 建議：右下浮出「↓ 有 3 句新字幕」（polite）；.page-head sticky 或執行中收成精簡工具列。範圍：中

### T9. 下載失敗原始英文錯誤＋重複英文「引擎提醒」
- 證據：transcript-3-asr/03-startdl-failed.png；main.ts:5885-5898。
- 建議：startFlow 追蹤的模型略過對應 log 提醒；錯誤用 downloadErrorText 白話，原文放「詳細資料」。範圍：小

### T10. 運算主機面板排在快捷鍵說明下面，頁首工具與角色無關
- 證據：transcript-3-serve/01-serve-panel.png（y=534 開始）；index.html:150-211。
- 建議：serve 角色時面板排最前，h1 改「運算主機」，隱藏 .page-tools、#shortcut-note 與 lede。範圍：小

### T11. 「加入術語表」跳到設定頁一到就紅色「請填寫」；回來捲動位置亂掉
- 證據：transcript-2/12-glossary-added.png；回字幕頁 scroll 3345（原 0）；main.ts:3553-3568、5425-5442（showPage 共用 .content 捲動位置）。
- 建議：字幕頁就地開小表單；或維持換頁但新增列在使用者動過前不驗證，並依頁面記住／還原 scrollTop。範圍：小～中

### T12. 引擎啟動中「開始」停用無說明且在畫面外
- 證據：transcript-1 EARLY（disabled，start-note 空）；main.ts:927-929；start top 906 > 706。
- 建議：start-note 一般化（「正在準備引擎…」「引擎無法啟動，[重新啟動]」）；空狀態也放一顆主要「開始」。範圍：小

## 低
- T13 匯出選單 Esc 或點外面不關（index.html:164-176）。
- T14 匯出成功提醒不自動消失、顯示完整長路徑（main.ts:1446-1450）→ autoDismiss、只顯示檔名。
- T15 說話者標籤 19 px 高、改名框沒說明（main.css:1392-1405）→ min-height 24px、「Enter 儲存・Esc 取消」。
- T16 淺色主題暫定字幕對比：原文尾 3.11:1、譯文尾 2.45:1（main.css:772-786）→ 用 var(--nezumi) 取代疊兩層透明度。
- T17 「加入術語表」停用原因只在 title（index.html:162）→ 選取處浮出按鈕或 aria-disabled＋polite 說明。
- T18 開著穿透時打開字幕視窗完全空白（overlay.ts:327-329）→ 前 3 秒照樣顯示提示。
- T19 提醒容器 aria-live="assertive"（index.html:137）→ polite。
- T20 只有一種來源語言時每列「日」多餘（main.ts:1280）。

## 做得好的（不要弄壞）
- 暫定字幕黃色邊線＋只有尾巴變淡，「翻譯中」「（沒有譯文）」佔位清楚（main.css:784-815）。
- 口譯「你／對方」用文字標示。
- 往上捲不被拉回底部（main.ts:1359）；最新三列不用 content-visibility 估高。
- 318 事件、170 列 2.3 秒、無 console 錯誤；setIfChanged、content-visibility 保留。
- 開始前下載面板有進度、自動開始、取消、重試，三種翻譯伺服器錯誤有白話（zh-TW.ts:346-363）。
- 引擎崩潰後字幕紀錄保留，1.8 秒內自動恢復。
- 匯出一鍵整場（最多 20000 句）、有「開啟資料夾」。
- 開始時自動打開字幕視窗；加入術語表保留選取並聚焦譯文欄。
- Tab 順序合理、焦點框清楚；開關點擊範圍 ≥24 px。
- 運算主機角色隱藏空狀態，面板層次清楚。
