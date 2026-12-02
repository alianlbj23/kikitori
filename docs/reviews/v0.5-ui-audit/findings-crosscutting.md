# findings-crosscutting：跨頁面品質

正式版＋假引擎 port 9415；腳本 xcut-01-tab.mjs～xcut-12-primary.mjs、xcut-common.mjs（`enter()` 帶 text:"\r"；lib 的 page.key("Enter") 不觸發按鈕是工具問題）、xcut-contrast.js、xcut-pairs.mjs、xcut-overflow.js；截圖 results/xcut-*。全部執行無未捕捉例外，只有兩則 console.error 印「Object」（X-17）。

## X-01（高）鍵盤按開始／停止後焦點掉到 body
- main.ts:927 busy 時 `el.start.disabled = !ready || state.busy || …`；main.ts:933-935 執行中停用 .mode、936 停用 #device。按 Enter 0 ms 即 {busy, disabled, BODY}；停止後也 BODY；要再 Tab 9 次。
- 建議：busy 改 aria-disabled="true"，toggleSession 開頭擋重複（已有 state.busy）；按鈕顯示「啟動中…／停止中…」＋aria-busy；`.start[aria-disabled=true]` 沿用 :disabled 樣式。範圍：約 10 行＋1 選擇器

## X-02（高）長語言 900–1100 px：提醒撐出橫向捲軸、「關閉」被切、提醒佔大半畫面
- results/xcut-overlay/01-de-900-export-open.png、xcut-overlay2/01…（德文 900×760）：三按鈕不換行、Schließen 推出視窗；.content scrollWidth−clientWidth=120；GPU 提醒文字欄約 200 px 排 12 行。高度：繁中 900 px 兩則 240 px（32%）、1100 px 22%、德文 900 px 約 460 px（60%）；捲動時 sticky 提醒蓋住工具列。
- 原因：main.css:408-414 `.primary, .ghost { white-space: nowrap }`；.notice-actions（553-556）無 flex-wrap；.notice（528-537）單列 flex。
- 建議：`.notice { flex-wrap: wrap }`、`.notice-actions { flex-wrap: wrap; margin-left: auto }`，窄時按鈕整排移到文字下；文字欄 min-width: 16em；同時最多 1 則建議類提醒，其他收「還有 N 則提醒」（notify() main.ts:811-856）。

## X-03（高）非中文介面連 1920×1040 都看不到「開始」
- 影片翻譯模式 #start top–bottom：zh-TW 906–971（1400×925 看不到、1920 看得到）、th 983–1048、en 1047–1112、de 1143–1208、ru 1172–1236（1920 都看不到）；側欄 scrollHeight 1158～1424。1920 寬時開始只露一半、導覽被切（results/xcut-w-zh-TW/03-zh-TW-1920-transcript.png）。
- 建議：側欄三段 grid（上固定、中捲動、下固定 #start 與 .nav），#speakers-help（繁中 6 行）收進 details。與 findings-rail 2 合併。

## X-04（中）切換介面語言時已顯示的提醒不換語言
- onLocaleChanged（main.ts:5391-5419）沒重建 #notices；notify() 建立時寫死 t()（829-844）。畫面同時德文與中文。
- 建議：提醒存 key、params、labelKey，onLocaleChanged 重產文字；至少有 key 的提醒（GPU_NOTICE、推薦組合）由各自 render 重繪。範圍：約 40 行

## X-05（中）配對對話框開啟焦點在 body、關閉不回觸發按鈕
- renderPairDialog（main.ts:5113-5124）每次 replace() 換掉所有按鈕，showModal 剛放上的焦點被刪；觸發按鈕被重繪／停用無法還原。
- 建議：動作按鈕建一次重用，只切 hidden／disabled；重繪後焦點不在對話框內就移到第一顆可用按鈕或數字輸入框；開啟時記觸發元素，close 事件（main.ts:5225）還焦點。伺服器端「還沒選擇監聽位址。」只有「關閉」→加「前往選擇位址」。

## X-06（中）兩組 role="radio" 不支援方向鍵，每個選項各一個 Tab 停點
- index.html:43-52（模式）、66-70（運算位置）；ArrowDown／Right 不變。
- 建議：wireRadioGroup()：只有已選 tabindex=0，方向鍵移焦點並選取；兩組共用＋測試。範圍：約 25 行

## X-07（中）俄文標題用明朝體，字母撐成全形間距（「Р а с ш и ф р о в к а」）
- main.css:358-364 h1、833-838 .empty-title 用 --font-mincho（Yu Mincho）。
- 建議：`:lang(zh) h1, :lang(ja) h1 { font-family: var(--font-mincho) }`，其他語言用 latin／serif。

## X-08（中）非文字元件對比不足（WCAG 1.4.11 要 3:1）
- .primary 背景 #1b2547 對頁面 #121829 無框線：深色 1.18（main.css:416-420、tokens.css:58）；.ghost 背景／框線 1.09／1.44（426-429）；開關關閉軌道 #d6dce7 對 #eef1f6：淺色 1.22（471-481）；圓鈕對軌道 1.38（483-493）；input／select 框線 --rule：1.33／1.32（503-510）。截圖 results/xcut-primary/clip-dark-languages-save.png、clip-dark-glossary-actions.png、results/xcut-lightfocus/clip-light-switches.png。
- 建議：深色 .primary 用 --ai-soft 或新 --primary-bg（例如 #3b5bdb）對背景 ≥3:1；新增 --control-border（淺 #8a93ab、深 #5a6788）給 input、select、ghost、開關軌道；--rule 只留分隔線。

## X-09（中）淺色主題焦點框在左側欄只有 2.72:1（--focus #2f6fe0 對 #22305c）
- 建議：`.rail :focus-visible { outline-color: #9cc0ff }`（main.css:1953-1956 已對 Start 用白色，可套整個側欄）。

## X-10（中）aria-live 太吵
- #notices aria-live="assertive"（index.html:137），裡面每則又 role=status／alert（巢狀）；footer.engine aria-live polite（124-131）內有每秒更新 #latency 與音量 meter（main.ts:987-990）。
- 建議：#notices 拿掉 aria-live，交給每則自己的 role（資訊 status、錯誤 alert）；live 只設在 .engine-status，#metrics 不 live。

## X-11（中）匯出面板窄寬時往左超出被裁、Esc 關不掉
- 德文 900 px .export-panel left=91、內容區 left=268，177 px 被左側欄蓋；main.css:689-701 right:0; width:min(320px,80vw)；Esc 後 open 仍 true（index.html:164）。
- 建議：面板改從左起或超出時換對齊；Esc 關閉並焦點回 summary；點外面關閉。

## X-12（中）關閉提醒或「不要再提醒」後焦點掉到 body（main.ts:850-854 直接 notice.remove()）
- 建議：共用 removeNotice()：焦點移到下一則提醒的第一顆按鈕，沒有就移到頁面 h1（h1 tabindex="-1"）。

## X-13（低）聲音來源選單截斷：需 248 px、可用 171 px，無 title（側欄寬固定 268 px main.css:48）→ #device 設 title；「預設：」前綴改到 #device-hint。
## X-14（低）換頁焦點不移動也不宣告（showPage main.ts:5425-5431）→ 鍵盤換頁（event.detail===0）時焦點到新頁 h1（tabindex=-1）。
## X-15（低）「辨識中」只靠淡化＋黃邊條：淺色未定稿譯文 2.45、原文 3.11；深色 3.41／4.45（main.css:772-786）→ 淺色 unstable 用約 .65；.is-partial 加 visually-hidden「辨識中」。
## X-16（低）淺色主題左側欄是白色系統捲軸（.rail 計算 color-scheme light）；1920 寬 .page max-width 920 但提醒撐滿約 1570 px → `.rail { color-scheme: dark; scrollbar-width: thin; scrollbar-color: rgb(255 255 255/.25) transparent }`、`.notices { max-width: 920px }`。
## X-17（低）console.error 只印 Object（main.ts:5073、4373）→ `console.error(msg, describeError(e), e)`。
## X-18（低）其他：本場資訊 summary 213×21、進階 summary 39×21 小於 24 px → padding-block 4px；.startdl-items（main.css:632-638）、.progress（921-927）無 tabular-nums；字幕視窗原文預設 32×0.62≈20 px、較早句 opacity .78（overlay.css:153-158、208-210）對有注音的日文偏小 → 預設約 72%；把手「拖曳移動」只有 1 px 陰影（overlay.css:77-80）→ 半透明底色。

## 做得好的（不要弄壞）
- reduced-motion 全域處理（main.css:1275-1282、overlay.css:252-259、279-283）；無 transition: all；音量與負荷條用 transform: scaleX。
- 全域 :focus-visible；深色焦點框 ≥6:1；45 個 Tab 停點都有焦點框且在畫面內。
- tokens 依系統主題切換、color-scheme、select 明確背景色。
- 文字對比：除停用元件與預覽漸層外 ≥4.5:1；模式列 ≥9.8:1。
- 狀態不只靠顏色（模式列圖示＋文字；連線點實心／空心／虛線＋文字；負荷文字；說話者晶片文字）。
- 13 locale 用「…」。900–1920 無頁面層級橫向捲軸（X-02 例外）；980 px 以下表單單欄。
- 字幕視窗八方向描邊＋可調底板；辨識中白字、定稿黃字；#lines polite、主視窗紀錄 off。
- 刪除模型、重建身分的確認焦點在「取消」（main.ts:1743、2741、5026）——X-05、X-12 照此修。
