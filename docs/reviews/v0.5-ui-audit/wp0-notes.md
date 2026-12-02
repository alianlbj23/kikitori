# WP0 共用基礎：交接筆記（給 WP1–WP4）

分支 feat/ux-perf-mac。行號以 WP0 commit 之後的 `app/src/main/main.ts` 為準。

## 1. 用語（13 語言都已改）

| key | zh-TW 新文字 | 說明 |
|---|---|---|
| remote.legend | 這台交給別台處理 | 設定頁子標題（原「遠端運算」）；en: Hand the work to another computer |
| serve.legend | 這台幫別台處理 | 設定頁子標題（原「提供運算給其他電腦」）；en: Do the work for other computers |
| error.serveSet | 無法切換「這台幫別台處理」 | |
| compute.hintNoHost | 還沒設定運算主機（幫忙辨識的那台電腦） | 側欄選「用另一台電腦處理」時第一次看到「運算主機」 |
| remote.lede / serve.lede / hostModels.lede | …運算主機（幫忙辨識的那台電腦）… | 設定頁兩區、模型頁第一次出現處的白話註解 |
| status.code.remote_not_configured | 還沒設定運算主機（幫忙辨識的那台電腦）。請到設定頁「這台交給別台處理」… | |
| status.code.remote_unreachable | …運算主機已打開「接受其他電腦連線」。 | 指向實際的開關（serve.enable） |
| remote.loadFailed | 無法讀取和其他電腦連線的狀態：{reason} | |
| pair.doneClient | 配對完成。在左側「運算位置」選「用另一台電腦處理」，再按「開始」… | 原指向不存在的「遠端主機」 |
| hostModels.noHost | …請先到設定頁「這台交給別台處理」… | |
| **compute.openServeSettings**（新） | 查看連進來的電腦 | `remote.busyServing` 提醒的按鈕（原誤用「設定運算主機」卻打開提供運算設定，R11） |

沒有改 key 名稱（不必改 main.ts／測試）。UI 文字已無「遠端主機」「遠端運算」（`hw.serverRemote`「遠端」是翻譯伺服器的位置，與運算主機無關，保留）。
WP2 做 `<details>「多台電腦一起用」` 時直接沿用 remote.legend／serve.legend 當兩個子標題。

新字串（zh-TW、en 已寫；其餘 11 種先放英文，WP4 翻譯）：`compute.openServeSettings`、`notice.details`、`notice.engineError`、`fieldStatus.saving|saved|failed|retry|announceSaved|announceFailed`。

## 2. 提供的 API

### `lib/notices.ts`（提醒的純資料 store；WP1b 接到 DOM）

```ts
type NoticeText = { key: StringKey; params?: Record<string, NoticeParam> }
                | { plural: PluralKey; count: number; params? }
                | { raw: string }            // 引擎原文、路徑：不翻譯
                | { lazy: () => string };    // 例如 describeError(e)：重繪時重算
msg(key, params?) / raw(text)                // 簡寫
resolveText(text, tr?) : string              // 以目前語言產生文字；切換語言後重呼叫即可
sameText(a, b) : boolean                     // 取代舊的 data-text 去重

type NoticeKind = "error" | "confirm" | "suggestion";
interface NoticeInput {
  kind; text: NoticeText; key?: string;
  actions?: { id: string; label: NoticeText; run(): void }[];
  details?: NoticeText;          // 收合的「詳細資料」（引擎原文）
  autoDismiss?: boolean;         // 預設：confirm=true，其他 false；error 永遠 false
  hideOnPages?: string[];        // 例如 GPU 提醒在 "models" 不顯示；下載錯誤在 "models" 只在列內顯示
  hideWhileRunning?: boolean;    // error 忽略此旗標
  targetPage?: string;           // suggestion 的導覽圓點／頁面卡片
  tag?: string;                  // 呼叫端自用狀態（例：missing 的 "offer"/"failed"、offer 的 fingerprint）
  onClose?(): void;              // 只有使用者關閉時才呼叫
}
class NoticeStore {
  constructor({ timers?, maxBarNotices = 3, autoDismissMs = 8000 })
  add(input): id                 // 同 key 取代（reason "replaced"）；無 key 時同文字取代
  update(idOrKey, { text?, details?, tag? }): boolean   // 原地更新（進度），位置與焦點不動
  remove(id, reason = "program") / removeByKey(key, reason?) / close(id)  // close = 使用者關閉 → onClose
  removeWhere(pred, reason?)     // 例：換角色時清掉 remote-error
  hold(id) / release(id)         // pointerenter/focusin → hold；pointerleave/focusout（焦點離開整則）→ release（重新計時完整 8 秒）
  list() / get(id) / byKey(key) / subscribe(change => …) / dispose()
}
// 超過 maxBarNotices（不含 suggestion）只淘汰最舊的 confirm；error 永不被擠掉；剛加入的那則不會被淘汰。
barNotices(list, { page, running }) : Notice[]   // 提醒列要畫的（不含 suggestion）
suggestionsFor(list, page) : Notice[]            // 導覽圓點與頁面卡片
noticeView(notice, tr?) : { id, kind, role: "alert" | null, text, details, actions: {id,label}[] }
focusAfterRemoval(shownBeforeIds, removedId) : { kind: "notice", id } | { kind: "heading" }
  // 只在焦點原本在被移除的那則裡面時使用；heading = 頁面 h1（要加 tabindex="-1"）
classifyEngineLog(level, message, { isTranslationServerLog, guideShown })
  : { action: "notify" | "diagnostics", reason: "reported" | "covered_by_guide" | "warning" | "info" | "unknown_error" }
REPORTED_ENGINE_LOGS : RegExp[]   // 已由狀態碼或 download_progress 回報的 log（白名單，錨定開頭／結尾）
```

渲染規則（修訂）：容器保留 `aria-live="polite"`，只有 error 加 `role="alert"`（`noticeView().role`），不要再巢狀 `role=status`。

### `lib/busy-button.ts`

```ts
const busy = busyButton(button, { onIdle?, timers?, now? })  // 每顆按鈕建立一次並保留
                                           // onIdle：完全結束後呼叫；自己也會寫 aria-disabled 的 render（例如「開始」）在這裡重畫，
                                           // 因為 busy 寫的 "true" 和 render 寫的 "true" 分不出來
busy.start(label?)                         // aria-disabled=true + aria-busy=true，固定 min-width；200 ms 後 data-spinner
busy.stop()                                // 轉圈出現過就至少顯示 400 ms；還原文字（若期間被 render 改過就不動）
busy.busy                                  // 結束前（含最短顯示時間）為 true
isAriaDisabled(button)                     // click handler 開頭：if (isAriaDisabled(b)) return;
```
CSS：`.primary/.ghost/.danger[aria-disabled="true"]` 同 :disabled 樣式；`[aria-busy="true"]` 0.8 透明度＋progress 游標；`[data-spinner]::after` 在起始 padding 內畫轉圈（reduced-motion 時靜止）。`.start[aria-disabled="true"]:not([aria-busy="true"])` 已有停用樣式，WP1 開始按鈕可直接用。

### `lib/field-status.ts`（WP2「改了就存」）

```ts
const status = new FieldStatus(fieldStatusDom(field => slotElement, pageStatusElement))
status.saving(field)                       // 200 ms 內存好就不顯示「儲存中…」
status.saved(field, label: NoticeText)     // 欄位旁「已儲存」1.5 秒；頁面 status 區唸「已儲存「字級」」
status.failed(field, label, reason: NoticeText, retry)  // 「沒有存到［重試］」常駐，直到下次存好或 clear；
                                           // retry 應呼叫 saving()：重試中「重試」按鈕消失（不會重複送出），超過 200 ms 顯示「儲存中…」
status.clear(field); status.redraw()       // redraw：切換語言後
```
slot 建議 `<span class="field-status" data-field-status="<id>">`；頁面只放一個 `role="status"` 元素。樣式（`.field-status[data-state=...]`）WP2 補。

### `lib/focus-return.ts`

```ts
const memory = rememberFocus(document, () => [fallback1, pageH1])  // 開啟時呼叫（fallbacks 在還原時才讀）
memory.restore(closedContainer?)          // 焦點在 body／已移除元素／關掉的容器內時，還給觸發元素，否則第一個可用的 fallback
canTakeFocus(el) / firstFocusable([...]) / focusIsLost(active, body, closed?)
```
配對對話框（S7/X-05）：showModal 前 `rememberFocus`，`close` 事件裡 `restore(dialog)`；觸發按鈕被重繪時 fallback 給 h1。

### `lib/radio-group.ts`（已套用在模式與運算位置）

```ts
const group = wireRadioGroup(radios, { onSelect(radio), selectOnArrow?: boolean /* 預設 true */ })
group.sync()                               // 每次 render 設完 aria-checked 後呼叫（roving tabindex）
setRadioDisabled(radio, locked)            // aria-disabled，不是 disabled：鎖住時焦點不掉
isRadioUnavailable(radio); radioKeyTarget(key, i, n, canFocus); tabStopIndex(radios)
```
main.ts：`radioGroups.modes`（方向鍵即選取）、`radioGroups.compute`（`selectOnArrow: false`：切角色會開／關伺服器，方向鍵只移焦點，Space／Enter 才選）。renderStatus／renderComputeRail 已改用 `setRadioDisabled` 並呼叫 `sync()`。挑位址的按鈕（`#compute-addresses` 內的 `.compute-choice`）不在 radiogroup 裡，仍用原生 disabled；R8 若改成縮排 radio 清單，可再用一次 `wireRadioGroup`。

## 3. 視覺 tokens 與對比（tokens.test.ts 會檢查，數值為 WCAG 對比）

| token | 淺色 | 對 --usuai／--paper | 深色 | 對 --usuai／--paper |
|---|---|---|---|---|
| --primary-bg（.primary、開關開、accent-color） | #22305c | 11.27／12.33；白字 12.76 | #4263eb | 3.55／3.24；白字 4.98 |
| --primary-bg-hover | #3a4a7f | 白字 8.52 | #3b5bdb | 白字 5.67 |
| --control-border（input、select、textarea、.ghost、匯出 summary、開關關） | #7a849c | 3.31／3.62；白圓鈕 3.74 | #66739a | 3.77／3.45；白圓鈕 4.68 |
| --focus-on-indigo（.rail、.serve-panel 的焦點框） | #9cc0ff | 對 --ai #22305c 6.93、--ai-deep 8.34 | #9cc0ff | 對 #1b2547 8.13、#0f1630 9.68 |
| --focus（其他地方，未改） | #2f6fe0 | 4.15／4.54 | #79a4ff | 7.21／6.59 |
| 參考：舊值 | --rule #d6dce7 1.22／1.33；側欄焦點 #2f6fe0 對 #22305c 2.72 | | --ai #1b2547 1.18；--rule #2a3452 1.44／1.32 | |

- --rule 只剩分隔線、表格線、標籤、清單外框、進度條底（不是控制項）。
- X-07：h1、.empty-title 的明朝體只給 `:lang(zh)`／`:lang(ja)`；其他語言用介面字型。
- R15：「開始」0.3em 字距只給 `:lang(zh)`／`:lang(ja)`，其他 0.02em。
- `body[data-mode] .start:focus-visible { outline-color: #fff }` 保留（特異性較高）。

## 4. notify() 呼叫端盤點（給 WP1b）

核心：`notify()` 816（回傳 DOM 元素；以 `data-text` 去重；`options.key` 取代；`querySelector("p")` 進度更新靠第一個 `<p>`；最多 3 則刪最舊 854）、`noticeFor()` 863、`reportError()` 868（`common.withReason` = `msg("common.withReason", { context: msg(context, params), reason: { lazy: () => describeError(e) } })`，kind error）、`keepContentBelowNotices()` 5660（ResizeObserver 設 `--notices-h`；提醒列改成固定列後可刪）、`onLocaleChanged` 5400（目前不重繪提醒 → 改成 store 全部 `noticeView` 重畫）。

| 行 | 內容（key） | 現在 | 建議 kind／處理 |
|---|---|---|---|
| 907 | RECONNECT_NOTICE 移除（session 結束） | noticeFor().remove | `removeByKey` |
| 1011–1024 | metrics 警告 backlog／no_audio／bgm（`metrics-*` key），backlog 有「前往模型頁」，onClose → dismissMetricsWarning | info | 修訂：無聲音改字幕區（WP1a）、跟不上改負荷區；暫時 confirm + autoDismiss:false |
| 1139 | remote.busyServing＋compute.openServeSettings | bad | error |
| 1452–1482 | notifySaved：export.saved／export.savedAuto（完整路徑）＋export.openFolder，key EXPORT_NOTICE | info 不自動消失 | confirm（T14：只顯示檔名） |
| 1833／2088 | furigana／speakers.downloadFailed（p.error 原文） | bad | error，原文放 details |
| 1839／2094 | furigana／speakers.ready | autoDismiss | confirm |
| 1852／2107／2760 | furigana／speakers／asr.deleted | autoDismiss | confirm，hideOnPages:["models"]（M2、M15：列內顯示） |
| 2267 | rec.applied／rec.appliedWhileRunning | info | confirm（M5 加「復原」） |
| 2312、2452、2471 | OFFER_NOTICE 移除 | | `removeByKey` |
| 2457 | offerText(preview)＋offer.apply／offer.dismiss，onClose closedOffers，`dataset.fingerprint` | update | suggestion，targetPage "models"，tag = fingerprint |
| 2337／2343 | FIRST_RUN_NOTICE：`outcome.notice` 是 lib/fresh.ts 組好的字串＋firstRun.review | info／bad | fresh.ts 要改回傳 NoticeText；修訂：準備清單取代首次啟動堆疊提醒（WP1d） |
| 2405、2408、2409、2437 | GPU_NOTICE：gpuReminder.text＋gpuReminder.open／offer.dismiss，onClose gpuReminderClosed | update | suggestion，targetPage "models"（M2：模型頁不顯示） |
| 2504、2538、2542–2560、3945 | MISSING_NOTICE：進度以 `querySelector("p")`＋`dataset.text`＋`dataset.state` 原地更新；missing.download／common.redownload；onClose state.missing=null | update／bad | `update(key,{text,tag})`；WP1d 準備清單可能取代 |
| 2678、2998 | `notify(describeError(e))`（download_in_progress） | info | confirm，text `{lazy}` |
| 2694 | gpu.installedRestarting | info | confirm |
| 2698 | gpu.installedBusy＋engine.restart | update | confirm autoDismiss:false |
| 2932、2936、2948 | GUIDE_NOTICE（guide.local／guide.remote＋guide.install／guide.originalOnly）；同時移除 TRANSLATION_LOG_NOTICE | info | error（翻譯不能用）或 confirm autoDismiss:false |
| 3657 | glossary.exported＋openFolder，key EXPORT_NOTICE | info | confirm |
| 4093–4095 | RECONNECT_NOTICE remote.reconnecting | info | confirm autoDismiss:false（R7 可能移到模式列） |
| 4101–4114 | notifyStatusError：describeStatusError＋remote.useLocal（自己 `notice.remove()`）或 compute.openSettings | bad，回傳值被閉包使用 | error，key "remote-error"；afterComputeChange 時 removeByKey（R9） |
| 4722、4764 | error.setHostModels／error.hostDownload＋hostManageErrorText | bad | error |
| 4779 | hostModels.downloadDone | autoDismiss | confirm |
| 4789 | HOST_CHANGED_NOTICE hostChangedText | info keyed | confirm |
| 5048／5050 | serve.identityResetDone／serve.identityResetBusy | autoDismiss／bad | confirm／error |
| 5488 | notice.settingsFieldsUnreadable（tp） | bad | error，`{plural}` |
| 5560 | engine.failedNotice＋engine.restart | bad | error，key "engine-failed" |
| 5605–5633 | 更新：update.available（detail = 更新說明 DOM）＋update.install；install 時 remove 再 notify update.downloading；progress 用 `notice.querySelector("p")`；update.installed＋update.restartNow；failed(message) | update／bad | 需要 `details` 以外的自訂內容（更新說明）：渲染器對 key "update" 特別處理，或 store 加 render hook；進度用 `update()` |
| 5840 | describeStatusError（找不到要下載的模型時的後備） | bad | error |
| 5843 | notifyStatusError | | 同上 |
| 5882 | download.done（startFlow 追蹤時 quiet） | autoDismiss | confirm，hideOnPages:["models"] |
| 5887 | download.failed（downloadErrorText(p.error)） | bad | error，hideOnPages:["models"]，原文 details（M3） |
| 5899 | 引擎 log → `engine.log` | bad／info，翻譯 log 用 TRANSLATION_LOG_NOTICE | `classifyEngineLog`：notify → error `msg("notice.engineError")`＋details raw(message)；其餘只進 recentLog |
| 5967 | notice.initFailed | bad | error |

reportError 呼叫端（全部 kind error）：1089 saveMode、1099 saveDevice、1125 stop、1142 start、1180 saveSessionInfo、1466 export、1484 autoSave、1492 openFolder、1523 applyObs、1588 sayAgain、1597 resetOverlay、1606 show/hideOverlay、1636／1643／1656 setTranslation、1769 readModels、1782／1822 setFurigana、1854 deleteFurigana、1879／2040／2076 setSpeakers、2112 deleteSpeakers、2276 applyRecommendation、2363 readSettings、2442／2478 saveDismissal、2497／2518／2771／2968／2983 readModels、2660 openEula、2682 downloadGpuRuntime、2764 deleteModel、2955 openOllama、2981 detectHardware、3004 downloadModel、3383 applyStyle、3661 exportGlossary、3677 importGlossary、3873 readLanguages、4056 serveSet／saveCompute、4075 readSettings、4253 unpair、4304 saveRemote、4989 serveSet、5051 identityReset、5065 disconnect、5150 pairCancel、5312 openLicenses、5371 saveUiLocale、5395 setOverlayLocale、5508 readSettings、5514 listDevices、5571 restartEngine、5685 toggleClickThrough、5952 readOverlayState、5957 readBridge。
WP2「改了就存」之後，設定欄位的 reportError 應改成 `FieldStatus.failed`（貼欄位）而不是提醒。

## 5. 驗證

commit e83ae09。tsc、vitest（49 檔 1654 測試）、npm run build、cargo fmt --check／clippy -D warnings／cargo test（116）、unittest（2082，skip 1）、ruff 全過；`tauri build --no-bundle` 後以 `wp0-check.mjs`（port 9450）截圖在 `results/wp0/`：
- 模式：方向鍵移動並選取，tabindex [0,-1] 跟著換；運算位置：方向鍵只移焦點（aria-checked 不變），Space 才選，選完焦點留在按鈕上（不掉到 body）。
- 計算後顏色：深色 primary rgb(66,99,235)、input／ghost 邊框 rgb(102,115,154)；淺色 primary rgb(34,48,92)、邊框與開關關 rgb(122,132,156)；淺色側欄焦點框 rgb(156,192,255)。
- 字型：zh-TW／ja 的 h1 為 Yu Mincho、「開始」字距 6.9px；de／ru 的 h1 為介面字型、字距 0.46px。console 無錯誤。
- 已知（不屬 WP0）：切換語言後既有提醒仍是舊語言（X-04，WP1b 接 store 後解決）。
