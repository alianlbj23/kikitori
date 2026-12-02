# UI 審查：模型頁（findings-models）

範圍：硬體偵測、建議組合與套用、GPU 加速元件、辨識模型清單、振假名辭典、說話者模型、翻譯模型、自訂組合；遠端模式「運算主機的模型」。正式版＋假引擎 port 9413（遠端另開 9414 當運算主機並實際配對）。截圖 results/models-*；腳本 models-1.mjs…models-8.mjs。錯誤狀態用 KIKITORI_ENGINE_FAKE_HARDWARE=broken-runtime／slow-runtime／apple、KIKITORI_ENGINE_FAKE_TRANSLATION=offline 觸發。
假模式限制（不列為問題）：GPU 元件裝好後引擎重啟假硬體忘記已安裝；首次執行自動套用沒跑到；假運算主機 8 GB 全「跑得動」觸發不了超出負荷確認（只看程式）。

## 高
1. 模型頁約 2900 px、8 區塊，「我現在用什麼、該選哪個」埋在最底（models-first/03-models-full.png；index.html:223-376）。順序「這台電腦→建議組合→GPU→辨識模型表→振假名→說話者→翻譯模型→自訂組合」；目前用哪個散在三處；硬體規格（驅動、運算能力）排第一。
   建議：頁首「目前使用」摘要卡（「即時字幕：base・完整：small・翻譯：qwen3.5:4b・用 CPU（顯示卡還沒啟用）」）＋「套用建議組合」（主）＋「自己選…」（展開自訂組合）；「這台電腦」收合為「硬體資訊」；辨識模型表改名「已下載與可下載的模型」往後；振假名＋說話者合併收合「其他元件」。範圍：中
2. 頂端提醒蓋住模型頁內容，下載失敗疊 3–4 條同一件事（models-ops-nvidia/07、09；models-gpu-broken-runtime/02；main.ts:5878-5897；main.css:519 .notices sticky）。下載失敗同時：列內紅字、「X 下載失敗」提醒、「引擎提醒：download of X failed」；人在模型頁 GPU 提醒照顯示；德文 1000 px 提醒按鈕列撐出橫向捲軸（scrollWidth 753 > 717）。
   建議：在模型頁時下載／刪除成敗只在該列顯示不 notify；已由 download_progress 回報的 "download of X failed" log 不轉成引擎提醒；page==="models" 時不顯示 GPU 提醒；.notice-actions flex-wrap: wrap、.notice 子元素 min-width:0。範圍：小
3. 下載失敗只顯示原始英文例外，沒有下一步（「RuntimeError: simulated network failure」；ModelIntegrityError＋SHA-256 雜湊顯示三次；app/src/lib/download-error.ts 只處理 Ollama 太舊）。
   建議：downloadErrorText 依類別給一句＋下一步，原文只進診斷資訊；引擎最好回傳錯誤代碼（network／integrity／disk_full）。網路：「網路中斷，下載沒有完成。確認網路後按『重新下載』。」完整性：「下載的檔案不完整（通常是網路不穩），已自動刪除，請按『重新下載』。」磁碟：「硬碟空間不足，還需要約 X。」其他：「下載失敗，可按『重新下載』；一直失敗請到『設定 › 關於』複製診斷資訊回報。」範圍：中（13 locale）
4. GPU 加速元件：按鈕灰掉不說原因、失敗後勾選被清（main.ts:2664）、下載中只剩細進度條無取消、沒說完成後重啟引擎、文字滿是 PyPI／nvidia-cublas-cu12 12.8.4.1／EULA 英文全名與不能點的網址、Mac／無 NVIDIA 也顯示（main.ts:2569-2648；zh-TW.ts:367,386,388）。
   建議：主文「讓 NVIDIA 顯示卡幫忙辨識，字幕會更快。需要下載 NVIDIA 提供的元件（約 570 MB），下載前請先同意 NVIDIA 的授權條款。」技術細節進 <details>；停用時下方「勾選上面的同意後才能下載」（aria-describedby）；失敗後保留勾選或按鈕叫「同意並重新下載」；下載中保留說明＋「取消」；不支援或無 NVIDIA 時隱藏整個 section。範圍：中

## 中
5. 「有更適合這台電腦的組合」看不出會改什麼（models-first/01；lib/recommend.ts:102,187）：列出的模型跟目前一樣，只差裝置自動→CPU、精度、執行緒；套用覆蓋自訂組合不能復原。建議：只列會變的項目（「運算裝置：自動 → CPU，其餘不變」）；只差精度／執行緒時不提醒；套用後提醒加「復原」。
6. 建議組合／這台電腦資訊過多、術語多、看似矛盾（models-first/02；main.ts:2126-2253；zh-TW.ts:264,296-305）：有 8 GB NVIDIA「硬體等級」卻寫 CPU；「base（CPU，int8，4 個執行緒）」＋六條理由；驅動、運算能力、cuBLAS。建議：一句話建議＋前往 GPU 區塊按鈕；理由與 int8／執行緒收進「為什麼這樣建議？」；硬體等級寫實際情況「NVIDIA 8 GB（顯示卡還不能用，先用 CPU）」；cuBLAS 列改「GPU 加速元件：未安裝（下載）」；rec.applyNote 改「會換掉目前的辨識與翻譯模型設定」。
7. 辨識模型表看不出哪個適合我（main.ts:2825-2853；lib/format.ts:36）：只有代號；記憶體欄「CPU 348 MB／GPU 600 MB」；授權欄每列相同；「不判斷非人聲」要 hover；本機沒有「跑得動」標籤；表頭「速度」斷兩行、「4.2 MB」斷行；下載／刪除按鈕無障礙名稱沒有模型名。建議：每列白話說明（base「最快、準確度普通」、large-v3-turbo「很準，建議有顯示卡」）＋本機 fit 標籤；授權收進說明；formatBytes 用  ；.models th white-space: nowrap；aria-label「下載 large-v3」。
8. 下載不能取消、看不到總大小（main.ts:2771-2781、2582-2605）：進度只有「{percent}%，{done}」；開始前面板有 startdl.cancel，模型頁沒有。建議：「40%，1.2 GB／3.1 GB」＋「取消」，共用取消指令。
9. 翻譯模型清單不能操作（main.ts:2856-2894）：「未安裝」沒有安裝按鈕、沒標「使用中」、網址純文字；自訂組合存了未安裝 6.6 GB 只說「已儲存組合。」按開始才突然下載；連不上翻譯服務英文錯誤、區塊內沒有「安裝 Ollama／只顯示原文」；Ollama 太舊說明只在開始流程。建議：每列「下載到 Ollama（約 6.6 GB）」（models.pull_translation 已有）與「使用中」；網址改「授權條款」連結；存檔後若未安裝提示「還需要下載 qwen3.5:9b（約 6.6 GB）」＋按鈕；區塊內直接放 guide 的兩個按鈕。
10. 自訂組合：警告太早、說明太技術、錯誤沒指到欄位（models-extras/05；zh-TW.ts:447,451,456-458）：什麼都沒改就顯示兩條「選自動時實際會用 CPU」；「兩條路徑共用同一個裝置：GPU 在同一次執行中失敗過一次…」看不懂；選 CUDA 時「請先下載 GPU 加速元件」沒按鈕；檢查結果集中在底部。建議：使用者主動選才提示一次並附「下載 GPU 加速元件」（openGpuRuntime()）；裝置說明白話；警告用 combinationFieldForEnginePath 放到對應欄位下。
11. 振假名／說話者區塊是死路、遠端模式說錯（main.ts:1692-1751,1970-2019；zh-TW.ts:775,801,798）：「在設定頁打開時會下載」沒按鈕；說話者其實在左側欄；遠端模式標籤由運算主機產生卻仍描述本機下載。建議：未下載時「打開振假名（下載約 4.2 MB）」（changeFurigana(true)）；說話者連到左側選單；遠端時隱藏說話者區塊或顯示 speakers.remoteHelp。
12. 遠端：運算主機連不上只剩紅字、舊「已套用」還留著、沒下一步（models-client/03-remote-host-gone.png；main.ts:4364-4380 失敗沒清 hostModelStatus、4577-4580）。建議：失敗清 hostModelStatus；加「開啟遠端運算設定」（openRemoteSettings()）與「改用這台電腦處理」；保留最後一次選單、停用並標「上次的資訊」。

## 低
13. 遠端選單標記太吵（lib/host-models.ts:66-84）：每個都寫「（跑得動）」；翻譯模型無法在運算主機安裝；左側欄與模型頁各一份「辨識模型」選單（左側只有完整）。建議：不寫「跑得動」，只標「建議」與「⚠ 可能吃緊／超出負荷」；翻譯區提示「請在運算主機上安裝」；左側標籤改「完整辨識模型」。
14. 「重新偵測」「套用建議組合」按下沒有處理中狀態（main.ts:2968-2983、2255-2274）→ 「偵測中…」／「套用中…」＋轉圈，保留寬度。
15. 刪除後焦點遺失（main.ts:2748-2769 renderModels 整列重建）→ 焦點放回同一列「下載」。
16. 提醒區 aria-live="assertive"（index.html:137）→ polite，錯誤提醒個別 role="alert"。

## 做得好的（不要弄壞）
- 刪除是頁內確認、焦點在「取消」、說明可釋放空間與用途（lib/model-delete.ts）；執行中／下載中不能刪且 title 說明原因。
- 刪除說話者模型說明標籤會一併關閉並同步左側。
- 遠端改模型「正在套用到運算主機…」→「已套用…下一次開始字幕時生效。」，套用中選單停用；運算主機顯示誰改的。
- 遠端錯誤有白話（hostManageErrorText）；超出負荷是警告不是禁止、再確認一次、選項前加 ⚠。
- GPU 授權每次下載都問、有「閱讀授權條款」；下載中隱藏 GPU 提醒。
- 自訂組合即時檢查 debounce、丟棄過期回應；進階欄位出錯自動展開；未存修改不被蓋掉。
- 振假名／說話者打開時自動下載再啟用並提醒。
- 900 px、淺色、德文下模型頁無橫向捲軸；「Ollama 太舊」已有專門說明。
