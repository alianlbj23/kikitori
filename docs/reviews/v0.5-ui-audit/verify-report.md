# kikitori v0.5 驗收報告（feat/ux-perf-mac @ 89e31db）

- 建置：`npx tauri build --no-bundle` 成功（exit 0，kikitori-app.exe 2026/12/02 10:05）。
- 工具：lib.mjs＋verify-common.mjs；腳本 verify-layout / verify-run / verify-transcript / verify-settings / verify-settings-misc / verify-contrast / verify-models / verify-extra / verify-remote-run / verify-spot（.mjs）。輸出在 verify-out-*.txt，截圖在 results/verify-*/，console 紀錄在 results/verify-console.txt。
- Port：9460–9470，第二台 9564／9567／9569。結束時已確認沒有殘留的 kikitori-app.exe 或引擎 python 程序。
- 涵蓋範圍：zh-TW／de／ru 在 1120×740、1400×925、900×700；深淺主題；鍵盤；開始→執行→停止；執行中殺掉引擎；兩台 app 實際配對（設定頁流程、模型頁遠端、遠端一場字幕中途關掉運算主機）；KIKITORI_ENGINE_FAKE_HARDWARE=broken-runtime／slow-runtime／apple、KIKITORI_ENGINE_FAKE_TRANSLATION=offline；ru 最長按鈕在 900 px。
- 注意：transcript-util.mjs 的 hookAndReload 假設 9 個 listener，現在 subscribe() 有 10 個（多了 closeRequested），所以改用 verify-common.mjs 的 hook()（用一句字幕驗證對應關係）。

## 結論

高與中嚴重度共 46 項：**已修 43、部分 3（R3、M5、T2）、未修 0、退步 0**。另外有 12 個新問題，都是中低或低：中低 2 個、低 10 個。全部情境都沒有 JS 例外。console.error 只有一種：預期中的遠端狀態（未配對、連不上）也被印成錯誤。

## 逐項結果

### findings-transcript
| 編號 | 結果 | 證據 |
|---|---|---|
| T1 高 | 已修 | 提醒列在捲動區外：verify-run-scrolled/01-running-bottom-error.png，提醒 46–119 px，內容區從 119 px 開始，捲到底時提醒仍在畫面上；角色 role=alert、容器 aria-live=polite |
| T2 高 | 部分 | 空狀態有跟著狀態變（「正在載入模型…」→「正在聆聽… 聽到說話就會出現在這裡」→ 11 s 後出現「沒有聽到聲音」卡片：verify-run-run/05-no-audio.png）。但沒有做載入步驟或進度（例如 1/2＋進度條）：validate.ts 沒有保留 data.step。假模式載入只要 215 ms，畫面上看不到載入狀態 |
| T3 高 | 已修 | 按鈕改名「清除整份紀錄」；按下後空狀態顯示「已清除 41 句［復原］」，焦點移到「復原」，復原後 41→41 句：verify-tr-clear/01-cleared.png。按鈕仍緊鄰「匯出」（間距 16 px，中間有分隔線），但已經可以復原 |
| T4 高 | 已修 | 錯誤提醒「字幕引擎意外停止，已自動重新啟動。按「開始」繼續。［開始］」；字幕列有「— 字幕中斷 —」；字幕視窗狀態列顯示「字幕中斷（回主視窗按「開始」）」；按提醒裡的「開始」可以重新開始：verify-run-crash/01–03 |
| T5 高 | 已修 | de 900×700、三則提醒：overflow 0，「Schließen」右緣 847 px（視窗 900 px）：verify-tr-de900/01-de-900-notices.png |
| T6 中 | 已修 | 收成一行（25 px），只顯示 Ctrl |
| T7 中 | 已修 | 26 s 追蹤：6 ms busy→215 ms running，之後沒有退回載入中（verify-out-run-run.txt） |
| T8 中 | 已修 | 「↓ 有 3 句新字幕」，scrollTop 維持 300，頁首固定在 119 px：verify-run-scrolled/02 |
| T9 中 | 已修 | 錯誤是白話一句＋「詳細資料」；「download of X failed」這類 log 不再變成提醒 |
| T10 中 | 已修 | h1 改成「運算主機」，頁首工具與快捷鍵說明隱藏，面板 top 136：verify-tr-roles/03-serve-panel.png |
| T11 中 | 已修 | 到設定頁時沒有紅字（invalid 0），焦點在「第 1 列的譯文」；回字幕頁 scrollTop 800→800 |
| T12 中 | 已修 | 引擎重啟中 start-note 顯示「正在啟動辨識引擎…」，「開始」一直在畫面內 |
| T13–T20 低（抽查） | 全部已修 | 匯出面板 Esc 與點外面都會關，焦點回 summary；提醒只顯示檔名，10 s 內自動消失；.utt-voice min-height 24px；淺色暫定字幕 #646d86 對 #eef1f6 約 4.7:1，並有 visually-hidden「辨識中」；de 下「加入術語表」說明為什麼停用；穿透時字幕視窗提示顯示 3 s；容器 polite；只有一種語言時加上 one-language |

### findings-rail
| 編號 | 結果 | 證據 |
|---|---|---|
| R1 高 | 已修 | 同 T7；遠端一場 153 ms 就到 running、模式列顯示「已連線」（verify-out-remote-run.txt） |
| R2 高 | 已修 | zh-TW／de／ru × 1120×740、1400×925、900×700：「開始」底部 695／881／655 px 都在畫面內，導覽全部可見（verify-out-layout-*.txt、verify-layout-*/） |
| R3 中 | **部分** | 負荷區塊不再把按鈕往下推 180 px，但開始後「停止」往上移 68 px：1120×740 時 630–695 → 562–627，1400×925 時 816→748。新舊位置完全不重疊，滑鼠停在原處再按一下按不到「停止」（verify-run-run/01-idle 對 05-no-audio） |
| R4 中 | 已修 | 停用改成 aria-disabled＋start-note；執行中側欄摘要寫「停止字幕後才能更改。」 |
| R5 中 | 已修 | 沒設定運算主機時：aria-disabled、note「還沒設定要用哪一台電腦處理。［去設定］」，按下會打開「多台電腦」區並聚焦 f-remote-host；按「開始」不會跳提醒：verify-run-nohost/01 |
| R6 中 | 已修 | 未配對時有「配對／重新整理」；連不上時有「重新整理／改用這台電腦處理／去設定」 |
| R7 中 | 已修 | 待命「開始時連線」→ running「已連線」→ 運算主機消失時「重新連線中」（connecting 太快，沒觀察到） |
| R8 中 | 已修（照修訂縮小範圍） | 「還差一步：選網路」與防火牆提示都有（verify-tr-roles/02-serve-step.png）；位址仍是按鈕，屬於延後項目 |
| R9 中 | 已修 | 切回本機後沒有殘留的遠端提醒 |
| R10 中 | 已修 | 見 S5／S7 |
| R11 中 | 已修 | zh-TW 已沒有「遠端主機」「遠端運算」；只剩 serve.stop「停止提供運算」一處舊說法（低） |
| R12 中 | 已修 | 說話者說明縮成一行「多人連動時標出誰在說話」 |
| R13–R15 低（抽查） | 已修 | 負荷文字改成「負荷 {percent}%・{level}」並有白話細節；淺色側欄焦點 #9cc0ff；「開始」字距 de／ru 0.46px、zh 6.9px；聲音來源有 title；.link-button 用 flex-start；捲軸改細；radio 可用方向鍵 |

### findings-models
| 編號 | 結果 | 證據 |
|---|---|---|
| M1 高 | 已修 | 頁首「目前使用」卡＋「套用建議組合／自己選…」，硬體收進「硬體資訊」：verify-layout-zh-TW/02-1120-models.png |
| M2 高 | 已修 | 在模型頁時，下載失敗只在該列顯示，提醒列沒有；GPU 提醒改成模型頁頂端的建議卡（但文字有問題，見新問題 N2） |
| M3 高 | 已修 | 列內白話「網路中斷，下載沒有完成…」／「下載的檔案不完整…已自動刪除」，原文收在「詳細資料」 |
| M4 高 | 已修 | 主文白話；停用時說明「勾選上面的同意後才能下載。」；失敗後仍保留勾選，按鈕叫「重新下載」；下載中可以取消並說明之後會重啟引擎；Apple 時隱藏（verify-models-broken、-slow、-apple） |
| M5 中 | **部分** | 只列出會變的項目，套用後有「復原」，復原有效。但「運算」顯示時已經是 CPU，卡片仍提醒「有更適合…：運算：自動 → CPU；其餘不變。［套用］」，實際上沒有改變；也和下方「套用建議組合」重複 |
| M6 中 | 已修 | 「NVIDIA 8 GB（顯示卡還不能用，先用 CPU）」；理由收進「為什麼這樣建議？」 |
| M7 中 | 已修 | 每列有白話與記憶體、速度標籤；zh／de 表頭單行（33 px）；aria-label「下載 fake-missing」 |
| M8 中 | 已修 | 「25%，1.0 MB／4.2 MB［取消］」→「已取消下載。」 |
| M9 中 | 已修 | 「下載到 Ollama（約 x GB）」、使用中、授權條款連結；套用後提示「還需要下載…［現在下載］」；離線時區塊內有三顆按鈕 |
| M10 中 | 已修 | 沒動欄位時不顯示檢查；改了才在欄位下顯示，並附「下載 GPU 加速元件」 |
| M11 中 | 已修 | 「打開振假名（下載約 4.2 MB）」、「在左側選擇說話者標籤」 |
| M12 中 | 已修 | 運算主機消失後：選單停用並標「上次的資訊」，有「重新整理／改用這台電腦處理／去設定」 |
| M13–M16 低（抽查） | M13、M15、M16 已修；M14 未觀察到 | 側欄標「完整辨識模型」、只標「（建議）」；刪除後焦點回「下載 fake-missing」；提醒容器 polite。M14：程式有 busyButton，但 60 ms 時沒有 aria-busy（可能是延遲顯示），實測無法確認 |

### findings-settings
| 編號 | 結果 | 證據 |
|---|---|---|
| S1 高 | 已修 | 字級 60 立刻存檔，字幕視窗 --fs 32→60px，重開後仍是 60；錯誤的 URL 不影響其他欄位存檔（verify-set-save/*） |
| S2 高 | 已修（設計改變） | 欄位一 commit 就在旁邊顯示錯誤，不再有集中的「儲存設定」 |
| S3 高 | 已修 | 沒選網路時開關維持關閉、在地化錯誤、焦點移到 f-serve-host；選項有「這個網路（家裡或公司）／Tailscale」 |
| S4 中 | 已修 | 「允許新的電腦配對」用 aria-disabled＋說明；按下會帶到缺的那一步 |
| S5 中 | 已修 | 三步說明＋位址與埠大字並可複製＋倒數「剩下 4:59」：verify-set-pairA/04-A-waiting.png |
| S6 中 | 已修 | 失敗時 B 有「重試＊／修改位址／關閉」、A 有「重試＊／關閉」；完成時「改用這台運算主機」，按下後角色變成 remote |
| S7 中 | 已修 | 用鍵盤開啟時焦點在「取消」；Tab 到「複製」；Esc 關閉後焦點回到 serve-pair-open |
| S8 中 | 已修（照修訂只做錨點列） | 錨點列在 de 900 px 換成兩行、不溢出；角色是 remote 時「多台電腦」預設展開 |
| S9 中 | 已修 | 設定檔路徑移到關於›技術資訊＋「開啟設定資料夾」；「連接埠（一般不用改）」收進進階；「重設配對（所有電腦要重新配對）」 |
| S10 中 | 已修 | 錨點跳轉後區塊 top 92，錨點列底 80 |
| S11 中 | 已修 | 語言、術語表、自訂組合保留「套用」與「尚未套用」；離開頁面與關閉視窗會先問（verify-set-leave／close）；打到一半的 URL 在關閉時會補存 |
| S12–S13 低（抽查） | 已修 | 未配對時是灰字「配對後，這裡會顯示…」；語言篩選找不到時有提示；術語表「還原」先確認；身分確認吃 Esc；切換語言後說話者選單會重建；埠範圍統一為 1024–65534；兩邊名稱一致 |

### findings-crosscutting
| 編號 | 結果 | 證據 |
|---|---|---|
| X-01 高 | 已修 | 按 Enter 後焦點留在 #start，aria-busy、「啟動中…」，停止後焦點仍在 #start |
| X-02 高 | 已修 | 900 px de 沒有橫向捲動；提醒列限高 238 px（700 px 視窗、三則錯誤時約 34%），列內可捲 |
| X-03 高 | 已修 | 同 R2（含 ru 1120×740） |
| X-04 中 | 已修 | 切換語言時三則提醒都重繪成英文 |
| X-05 中 | 已修 | 同 S7 |
| X-06 中 | 已修 | roving tabindex（media:0 interpret:-1；local:0 其餘 -1），ArrowDown 會移動並選取 |
| X-07 中 | 已修 | ru／de 的 h1 用 JhengHei UI，不是明朝體；zh 仍用 Yu Mincho |
| X-08 中 | 大致已修 | 設定頁 input／select 框線 3.77:1（深）／3.31:1（淺），ghost 3.45／3.62，primary 底 3.55（深）。側欄 #device 框線仍是 rgba(255,255,255,.18)，只有 1.77:1（低） |
| X-09 中 | 已修 | 淺色側欄焦點框 rgb(156,192,255) |
| X-10 中 | 已修 | #notices polite、每則 role=alert；live 只放在 engine-status，#metrics 沒有 live |
| X-11 中 | 已修 | de 900 px 面板 532–852，在內容區 268–900 內；Esc 與點外面都會關 |
| X-12 中 | 已修 | 關閉提醒後焦點到下一則的關閉鈕，全部關完後到 h1 |
| X-13–X-18 低（抽查） | 已修 | 聲音來源有 title；鍵盤換頁後焦點在 h1；暫定字幕對比；1920 px 時提醒列與頁面同寬（308–1228）；console.error 改成「訊息＋Object」；summary ≥25 px；新安裝的原文 --orig-scale 0.72 |

### 做得好的地方（抽查，沒有弄壞）
- 刪除模型的就地確認焦點在「取消」；術語表還原、重設配對的確認也是。
- 6 位數配對碼分組大字，輸入框自動聚焦；Esc 會取消配對。
- 有 reduced-motion 規則；900–1920 px 三頁都沒有頁面層級橫向捲動。
- 引擎崩潰後紀錄保留（8 句還在），約 2 s 內恢復。
- 開始前下載面板有進度、取消與重試；翻譯服務離線時有白話說明與三顆按鈕。
- 語言預覽與「尚未套用」；檢查更新與關於頁正常。

## ru 最長按鈕「Применить рекомендуемую настройку」
- 模型頁 #apply-recommendation 在 900 px：寬 322 px，scrollWidth＝clientWidth＝322，右緣 635（卡片右緣 840），nowrap，沒被切：verify-layout-rubutton/01-ru-900-apply.png。
- 首次卡片 #perf-card-apply（假 Apple）在 900 px：322 px，右緣 636（容器 842），沒有溢出。
- 開始前確認 #perf-confirm-recommended 在 900 px：寬 324 px，scrollWidth 322、clientWidth 322，對話框 440 px（230–670），放得下。
- **結論：放得下。**

## 新發現的問題
| # | 嚴重度 | 問題 | 重現 |
|---|---|---|---|
| N1 | 中低 | 「開始／停止」在開始後上移 68 px（就是 R3 剩下的部分），停止鈕和開始鈕的位置完全不重疊 | 1120×740，本機，按開始；#start 630–695 → 562–627（負荷那一行插在按鈕下方） |
| N2 | 中低 | 模型頁頂端的 GPU 建議卡寫「到「模型」頁同意…」，按鈕叫「前往模型頁」，但人已經在模型頁（按下會捲到 GPU 區塊並聚焦同意勾選，功能正常，只是文字錯）；同一張卡也和「套用建議組合」重複 | 假 NVIDIA、沒有 cuBLAS → 模型頁（verify-layout-zh-TW/02-1120-models.png、verify-extra-gpucard/01） |
| N3 | 低 | 下載錯誤文字叫人按「重新下載」，但開始前下載面板的按鈕叫「重試」，其他頁的下載失敗提醒也沒有下載按鈕（只有詳細資料／關閉） | fake-broken 模型按開始（verify-tr-missing/03）；或在字幕頁收到下載失敗（verify-tr-de900/01） |
| N4 | 低 | 即時口譯（麥克風）模式的「沒有聽到聲音」寫「確認影片正在播放」，是影片模式的說法 | 即時口譯＋Fake silence，開始後約 11 s（verify-run-run/05-no-audio.png） |
| N5 | 低 | 遠端一場中運算主機消失：20 s 內狀態一直是「正在聆聽」，主畫面顯示的是「沒有聽到聲音」卡片而不是主機問題；連線中斷提醒屬於 confirm 類；摘要仍寫「延遲 1 ms」 | verify-remote-run.mjs：B 開始後關掉 A（verify-rr-B/03-B-host-gone.png） |
| N6 | 低 | 開始前確認（太慢）開啟時焦點在「仍要開始」，與其他確認預設聚焦安全選項不一致 | speed.json 標 small 太慢 → 按開始（verify-models-confirm、verify-extra-ruconfirm） |
| N7 | 低 | 模型「刪除」的就地確認按 Esc 不會關（重設配對、術語表還原都會） | 模型頁 → 刪除 base → Esc（verify-out-spot.txt） |
| N8 | 低 | 預期中的遠端狀態（未配對、連不上）每次查主機資訊都會 console.error | 角色 remote 且未配對（results/verify-console.txt） |
| N9 | 低 | zh-TW 下載失敗提醒缺空格：「large-v3下載失敗」 | 同 N3 |
| N10 | 低 | 側欄聲音來源選單框線對比 1.77:1（X-08 剩下的部分） | verify-out-contrast.txt |
| N11 | 低 | 舊用語殘留：serve.stop「停止提供運算」 | 運算主機面板按鈕 |
| N12 | 低 | 已捲到最新一句時跳出提醒，提醒列把內容區縮短 73 px，最新一句被推到視窗外約 38 px（直到下一句字幕進來） | verify-run-scrolled：捲到底後送一則錯誤 log；最後一列底 778 > 視窗 740 |

## console 錯誤
- 所有情境都沒有 `exception`。
- `error: remote_host_info failed: 引擎回報錯誤（remote_not_paired）。 Object`：出現在 tr-roles、set-pair B、misc-settings（2 次）、models-remote B、remote-run B。
- `error: remote_host_info failed: 引擎回報錯誤（remote_unreachable）。 Object`：出現在 models-remote B。
- 其他都是 `warning: engine error/warning: …`，是刻意注入或預期中的引擎 log（例如 download of X failed、lost the compute host），只進診斷紀錄，不是 app 錯誤。
- 完整清單：results/verify-console.txt。
