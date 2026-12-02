# findings-rail：左側欄與頂端模式列

範圍：品牌、模式、聲音來源、運算位置三選一（挑網路位址、主機資訊與模型選單、延遲、配對新電腦）、運算負荷、說話者標籤、本場資訊、開始、頁面導覽、引擎狀態、頂端模式列。正式版＋假引擎 port 9412；深色為主，抽查淺色與 de／ru／th。腳本 rail1.mjs（本機、尺寸、鍵盤、切換角色）、rail2.mjs remote|serve（preset 造角色）、rail3.mjs remote|local（開始後追蹤 30 秒）、rail4.mjs（就緒前的開始、負荷圖靜態）。截圖 results/rail-local、rail-remote、rail-serve、rail-run-local、rail-run-remote、rail-static。

實測（px）：本機待命 1400×925：側欄內容 1158／可視 892，開始 top 906（露 19 px），導覽 top 999（看不到）；1280×800 開始完全看不到；展開本場資訊內容 1348；遠端（主機資訊錯誤）開始 top 1025；運算主機開始 top 944。

## 1. 高：開始後卡在「正在載入模型／停止／已連線」，負荷圖永遠不出現（競態）
- 證據：main.ts:1179-1192 startSession 在 `await api.sessionStart()` 之後才 setSessionState("loading")；status 事件處理 main.ts:5818-5822。rail3 local：12 ms 已「正在聆聽」，516 ms 被蓋回「正在載入模型」，30 秒不變，#load-block 一直 hidden（rail-run-local/01-t15s.png）。rail2 remote：錯誤通知已出但按鈕是「停止」、運算位置全停用、模式列「● 已連線」（rail-remote/03-remote-start-result.png）；另一次正常 → 競態。
- 建議：呼叫前先設 loading，事件來了以事件為準；或回覆後只在同一 session 尚未收到任何 status 時才設 loading。補測試：先送 error／running 再 resolve sessionStart，狀態維持事件值。範圍：小

## 2. 高：「開始」與頁面導覽在首屏外
- 證據：上表；rail-local/02-local-1400.png、03-local-1280x800.png、01-early.png、rail-remote/02-remote-idle.png、rail-serve/02-serve-idle.png；index.html:114-122、main.css:57-66。通知一直叫使用者「到『模型』頁」但導覽看不到。
- 建議：側欄三段 `.rail { display:grid; grid-template-rows:auto minmax(0,1fr) auto; overflow:hidden }`：上段固定品牌＋導覽；中段可捲（模式、聲音來源、運算位置、說話者、本場資訊）；下段固定（.start＋#start-note＋.engine）。或導覽改成內容區頁首分頁列。範圍：中

## 3. 中：執行中「停止」跳位置
- 證據：rail-static/02-load-static.png（負荷區塊 160 px）；index.html:84-95；main.ts:4866-4870。running 才插進中間，停止下移約 180 px，媒體模式甚至推出畫面。
- 建議：與 2 一起：負荷區塊放固定底部「停止」上方，或移到字幕頁頁首。範圍：小

## 4. 中：開始與角色選項停用時不說原因
- 證據：就緒前 disabled、title 空、#start-note 隱藏且空（rail-static/01-start-before-ready.png）；main.ts:925-929 只寫了「借給別台電腦」一種；執行中模式與運算位置灰掉（main.ts:3950-3960）。
- 建議：引擎未就緒：保留「開始」字＋轉圈，#start-note「正在啟動辨識引擎…」；引擎失敗：「引擎沒有啟動，按『重新啟動引擎』」；執行中 #compute-hint 補「停止字幕後才能切換」。範圍：小～中（13 locale）

## 5. 中：遠端未設定或未配對時「開始」照樣可按，結果兩則錯誤（一則英文）
- 證據：rail-local/09-remote-nohost-start.png、rail-remote/03-remote-start-result.png；main.ts:5885-5897（events.log 把引擎原文整句推成通知「引擎提醒：cannot use the compute host…」）。
- 建議：remote 且 host==="" 時停用開始，#start-note「先設定要用哪一台電腦處理」＋「去設定」；remote_not_paired 時「這台還沒和 192.168.8.236 配對」＋「配對」；已有中文 status code 的遠端錯誤，對應 engine log 不再推成通知（比照 isTranslationServerLog 加 isRemoteLog，只寫 recentLog）。範圍：小～中

## 6. 中：遠端主機資訊錯誤是死路
- 證據：rail-remote/02-remote-idle.png 寫「…請重新配對」下面只有「重新整理」；remote.ts:887-894 遠端且有 host 時 action:null；main.ts:4544-4560 drawHostInfo 無配對按鈕。
- 建議：hostInfoLine 依錯誤碼給動作：not_paired→「配對」（startClientPairing）；unreachable→「重新整理」＋「改用這台電腦處理」；not_configured→「去設定」；錯誤句縮短「還沒和這台主機配對」。範圍：小

## 7. 中：模式列連線狀態不準
- 證據：mode-bar.ts:56-59 linkState 只看 sessionActive；待命寫「未連線」像故障（rail-remote/02），失敗了還寫「已連線」（03）。
- 建議：待命寫「開始時連線」或不顯示連線點；新增 connecting（空心圈＋脈動）於 loading；收到該 session 的 running 才 connected。範圍：小（含測試）

## 8. 中：切換角色回饋不清楚，挑位址那步前後矛盾
- 證據：rail-local/11-serve-address-choice.png：「讓別台電腦用這台處理」已選中，模式列仍「使用運算主機：還沒設定　未連線」，開始外框天藍；位址按鈕用 class "compute-choice"（main.ts:3993）看起來像第 4、5 個選項；三顆按鈕一起灰約 90 ms；開始監聽時 Windows 可能跳防火牆詢問、app 內無提示。
- 建議：挑位址時該選項標「還差一步：選網路」；位址改縮排 radio 清單；模式列加「（正在切換到運算主機）」；切換中只有被點的那顆顯示「切換中…」＋轉圈（延遲 200 ms），其他兩顆不灰；切到運算主機時加「如果 Windows 詢問防火牆，請選『允許』」。範圍：中

## 9. 中：換角色後舊角色的錯誤通知還在
- 證據：rail-local/14-running-1400.png：切回本機並開始，紅色「還沒設定運算主機…［改用這台電腦處理］」還在；main.ts:4067-4073 afterComputeChange 只清缺模型通知。
- 建議：notifyStatusError 遠端錯誤用固定 key `remote-error`，afterComputeChange 時移除。範圍：小

## 10. 中：配對對話框缺說明，Esc 後焦點沒回去（與 findings-settings 5、7 同）
- 建議：三步說明＋位址與埠大字可複製＋倒數；關閉時焦點還給 #compute-pair／#serve-pair。

## 11. 中：同一件事五種叫法
- 證據：側欄「運算位置／用另一台電腦處理」、模式列「使用運算主機／運算主機模式」、設定頁「遠端運算」、pair.doneClient「在左側選『遠端主機』」（zh-TW.ts:923、en.ts:964，左側沒有這個字）；main.ts:1133 按鈕寫「設定運算主機」實際打開的是「提供運算」設定。
- 建議：統一用語（主線決定術語表）；pair.doneClient 改「在左側『運算位置』選『用另一台電腦處理』，再按『開始』」；13 語言一起改。範圍：中

## 12. 中：側欄說明文字太多
- 證據：說話者標籤下固定 5 行說明；主機錯誤 3 行粗體；展開本場資訊多 210 px。
- 建議：說話者說明縮成一行「多人連動時標出誰在說話」，其餘放「？」或模型頁。範圍：小

## 13. 低：負荷圖太抽象
- 「辨識速度 0.78 倍時間」難懂；70%／90% 虛線無標籤；沒有百分比數字（zh-TW.ts:949-955）。
- 建議：主文字「負荷 78%・接近上限」（tabular-nums）；細節「每 1 秒聲音要 0.78 秒辨識（小於 1 才跟得上）」；90% 線旁小字「跟不上」。

## 14. 低：淺色主題時側欄焦點框對比約 2.7:1（#2f6fe0 疊在 #22305c）→ `.rail :focus-visible { outline-color:#fff }`

## 15. 低：鍵盤與控制項細節
- radiogroup 無方向鍵（每個選項獨立 Tab 停點）→ roving tabindex 或原生 radio。
- 「本場資訊」<summary> 灰色標題樣式不像能點 → on-ai 顏色，收合時顯示摘要（「未填」或前 12 字）。
- .link-button 拉滿寬、文字置中（main.css:322-331）→ align-self:flex-start。
- 聲音來源名稱截斷、無 title（main.ts:1048-1060）→ 設 title，「預設：」前綴移到說明行。
- 「開始」letter-spacing:0.3em 讓拉丁字變「S t a r t e n」（rail-local/18-locale-de.png）→ 只對 zh／ja 加字距。
- 側欄原生淺灰捲軸突兀 → `scrollbar-color: rgb(255 255 255/.25) transparent; scrollbar-width: thin`。
- 模式列無 aria-live → #mode-text polite（每秒更新的句數排除）。

## 做得好的地方（不要弄壞）
- 模式列三重編碼（顏色＋線條圖示＋文字），邊框／選中角色／開始外框一起變色；本機 2 px 低調、遠端與主機 3 px；三色避開負荷綠黃紅。
- 白話選項文字與網路位址說明。
- 運算主機面板：大字狀態、一句說明、目前模型、兩個動作。
- 模式按鈕下直接顯示語言方向。
- #compute-hint aria-live polite；負荷長條與音量用 transform 動畫、setIfChanged 只寫變動值。
- de／ru／th 不撐破側欄；側欄 select 有 color-scheme: dark。
- 執行中鎖住模式、聲音來源、運算位置（只差說明原因）。
