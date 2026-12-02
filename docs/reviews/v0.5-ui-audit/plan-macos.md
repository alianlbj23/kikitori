# 計畫：讓 macOS 版與 Windows／Linux 版一樣（含「先告知效能評估」）

> 2026-12-01 調查（只讀，沒有改 repo）。依據：`git show 0b452c9`、`.github/workflows/{release,app,test}.yml`、
> `docs/specs/{release-update,packaging-ci,hardware,capture,asr,ui,compute-capacity,remote-compute}.md`、
> `src/kikitori/{hardware,capture,remote}`、`app/src-tauri`、`packaging/engine`、`tasks/acceptance-report.md`，
> 以及 GitHub Actions 最近一次 main 的執行紀錄（run 45572034449／45572034451／45572034470，2026-11-25）。
>
> 使用者要求：「Mac 要能跟其他版本一樣，但效能評估要先告知使用者」。

---

## 0. 一頁摘要

| 問題 | 結論 |
|---|---|
| CI 在 macOS 跑了哪些 | `test.yml` 的 python（2082 個測試 OK）與 engine bundle（PyInstaller＋`--self-check`＋協定冒煙測試）、`app.yml` 的 typecheck／vitest／build／fmt／clippy／cargo test **全部在 macos-latest 通過**。只有 `release.yml` 的 build matrix 沒有 macOS。 |
| 為什麼拿掉發布 | 0b452c9（2026-11-09）：**沒有在實體 Mac 驗證過**，使用者決定先不提供安裝檔。建置、collect、macOS 冒煙測試程式都留著。 |
| 恢復發布要改哪幾行 | `release.yml` 第 108–114 行取消註解；`scripts/release.py` 第 62 行加回 `"macos"`；`tests/test_release.py` 三個測試反過來；`release-update.md` 第 98、206 行刪掉暫停說明；README 13 種語言的平台那行。**但光恢復不夠**，下面有 4 個會讓 Mac 版直接出問題的缺口。 |
| 一定要先修的（P0） | ① 沒有 `Info.plist` 的 `NSMicrophoneUsageDescription` → 口譯模式開麥克風時，TCC 可能直接終止引擎；② 引擎實際上需要 **macOS 14 以上**（onnxruntime 1.31.1 只有 `macosx_14_0_arm64` wheel），但 `minimumSystemVersion` 是預設的 10.13、文件寫 13+；③ `remote/host.py` 的 `local_addresses()` 每次都做 `getaddrinfo(gethostname())`，macOS runner 上每次約 35 秒（CI 的 macOS python job 因此要 28 分鐘，Linux 2 分鐘），遠端運算頁面在部分 Mac 上可能卡住；④ 效能告知（使用者這次的要求）。 |
| 執行時的 Mac 差異 | 系統聲音靠 ScreenCaptureKit（要「螢幕與系統錄音」權限，不需要 BlackHole；BlackHole 是備案）；ASR 只有 CPU（CTranslate2 用 Accelerate＋Ruy，沒有 Metal）；Ollama 自己用 Metal；ad-hoc 簽章 → Gatekeeper 要「強制打開」，而且**每次更新後 TCC 權限可能失效**。 |
| 效能告知 | 第一次啟動（Mac 一律跳出，**套用推薦之前**）、模型頁常駐「這台 Mac 的效能評估」、選單上每個模型標「順暢／可能跟不上／太慢」、開始前選了「太慢」的組合要再確認一次、執行中負荷圖持續紅色時建議改小模型或改用運算主機。資料：`hardware.detect`、`recommend()`、registry 的 `approx_cpu_ram_mb`＋`asr_benchmark` 的 CPU 實測延遲（新增欄位）、`compute-capacity` 的 `fit_for`，並以**第一次的實際速度測試**校正估計值。 |
| 沒有實體 Mac 怎麼驗證 | CI 的 macOS runner：既有的 codesign／DMG／更新 tarball 冒煙測試（release dry-run）、新增 `Info.plist`／entitlements／minos 檢查、在 macos-14 上跑打包好的引擎、在 runner 上跑 ASR 速度基準（3 核 M1 虛擬機 → 保守下限）、BlackHole＋`afplay` 的 CoreAudio 端到端（盡力而為）。仍需實機的項目明列並在 Release 說明中標「實機未驗證」。 |

---

## 1. 現況

### 1.1 CI（最近一次 main：2026-11-25，全部 success）

| workflow／job | macOS runner | 時間 | 內容 |
|---|---|---|---|
| `test.yml` python (macos-latest) | macos-26-arm64（macOS 26.7.2） | **28 分 40 秒**（Linux 2 分 18 秒） | `uv sync --locked` → 2082 tests OK（skipped=8）→ ruff → `sync_version.py check` |
| `test.yml` engine bundle (macos-latest) | 同上 | 38 秒 | PyInstaller onedir 141.5 MB；`--self-check` 全過（ctranslate2 4.8.5 cpu `float32/int8/int8_float32`、onnxruntime 有 CoreML／CPU provider、pyobjc ScreenCaptureKit＋soundcard.coreaudio）；假模式協定冒煙 OK（`macos/arm64`、啟動 0.31 s） |
| `app.yml` app (macos-latest) | 同上 | 2 分 6 秒 | typecheck、vitest、`npm run build`、`cargo fmt --check`、`clippy -D warnings`、`cargo test`（含以真子行程啟動引擎的端到端） |
| `release.yml` build | — | — | matrix 只有 windows、linux（macOS 註解掉） |

macOS 冒煙測試步驟（`release.yml` 第 287–313 行）仍在：對 `.app`、DMG 內的 `.app`、更新用 tarball 解開的 `.app` 各做 `codesign --verify --deep --strict`、引擎執行權限與簽章、`smoke_test.py --self-check`、授權資料夾。v0.3.0／v0.3.1 發布時它通過過（之後附件被手動撤下）。

**觀察到的異常（P0-③）**：macOS python job 的時間幾乎都花在遠端運算的測試，log 中每個遠端測試之間固定間隔約 35 秒（例如 `remote compute server listening on 127.0.0.1:49246` → 35 s → `websockets.server: server listening on 127.0.0.1:49247`）。每次 `RemoteService.status()`（`engine/remote_service.py:311`）都呼叫 `local_addresses()`，而它（`remote/host.py:118–134`）**不管 UDP 探測是否已經找到位址**都會執行 `socket.getaddrinfo(socket.gethostname(), None)`。macOS 的主機名稱是 `xxx.local`，解析走 mDNS，解析不到時要等到逾時。推測就是這裡（需要在 CI 加計時確認，見 §6）。這在使用者的 Mac 上也可能發生（主機名稱不是 `.local`、或 macOS 15 的「區域網路」權限被拒），會讓遠端運算頁面每次操作卡住數十秒。

### 1.2 0b452c9 做了什麼

- `release.yml`：build matrix 拿掉 macos，留註解說明怎麼加回（目前第 108–114 行）。
- `scripts/release.py`：新增 `RELEASED_PLATFORMS = ("windows", "linux")`（第 62 行），`REQUIRED_UPDATER_KEYS`、`released_assets()`、Release 說明的下載表與 macOS 安裝提示都由它決定（第 592 行 `if "macos" in RELEASED_PLATFORMS`）。
- `tests/test_release.py`：`test_stages_every_release_asset`（7 個檔案、不含 aarch64）、`test_macos_is_not_released_while_paused`、Release 說明 `assertNotIn("macOS")`。
- README 13 種語言的平台行、`release-update.md` 兩處暫停說明、v0.3.0 說明拿掉 macOS 快速鍵那句。

### 1.3 程式裡已經有的 Mac 支援

| 部分 | 狀態 |
|---|---|
| 硬體偵測 | `system.py`：`machdep.cpu.brand_string`（例如 "Apple M2 Pro"）、`hw.physicalcpu`／`hw.logicalcpu`、`hw.memsize`、`vm_stat`（timeout 3 s）、`macos_apple_silicon()`（含 Rosetta 判斷） |
| 推薦 | `recommend.py`：`apple_silicon` 等級固定 base／small CPU int8（**不看記憶體大小**），附 `asr_apple_silicon_untested`；翻譯預算＝min(統一記憶體×0.65, 總量−ASR−4 GiB) |
| 擷取 | `_screencapturekit_backend.py`（macOS 13+ 系統聲音，`excludesCurrentProcessAudio`、拒絕權限 −3801 → `PermissionDeniedError`）；麥克風走 soundcard CoreAudio；BlackHole 可在 media 模式當來源 |
| 打包 | `kikitori-engine.spec` macOS 加 `objc`／`AppKit`／`CoreMedia`／`ScreenCaptureKit`／`dispatch`；PyInstaller 對每個 Mach-O 做 ad-hoc 簽章；`tauri.conf.json` `signingIdentity: "-"`、`macOSPrivateApi: true`、overlay `visibleOnAllWorkspaces` |
| 快速鍵 | `overlay.rs` 全部是 `CommandOrControl+Alt+<K/J/U/R/P/H>` → Mac 是 ⌘⌥ |
| 文件 | README 的 Mac 推薦列、快速鍵表、`release-update.md` 的 Gatekeeper／`xattr` 指引（Release 說明產生器也保留了 macOS 段落） |
| 實機驗收清單 | `tasks/acceptance-report.md` 第 98–104 行（系統聲音、權限拒絕、BlackHole、Gatekeeper、全螢幕置頂、ASR 延遲、更新後重新授權）全部未勾 |

---

## 2. 缺口（依嚴重度）

### P0：不修就不該發布

1. **沒有 `Info.plist` 的用途說明字串**。`app/src-tauri/` 沒有 `Info.plist`，`tauri.conf.json` 也沒有 `bundle.macOS.infoPlist`。引擎是 kikitori.app 的子行程，TCC 把它算在 kikitori.app（responsible process）頭上；app 的 Info.plist 沒有 `NSMicrophoneUsageDescription` 時，macOS 會直接終止要存取麥克風的行程（「attempted to access privacy-sensitive data without a usage description」）。口譯模式開麥克風時可能整個引擎被終止，在介面上看起來就像引擎當掉。`capture.md` 第 101 行只寫了「權限由系統在第一次開啟時詢問」。**需在實機確認**，但加上字串沒有壞處。
2. **最低 macOS 版本不一致**。`uv.lock` 裡 onnxruntime 1.31.1 的 macOS wheel 只有 `macosx_14_0_arm64`（numpy 2.5.4 也有 14_0 版，macOS 15 以上的 runner 會選它）；CTranslate2／cryptography 是 11_0。所以打包好的引擎實際上要 **macOS 14 Sonoma 以上**，但 `capture.md`／`acceptance-report.md` 寫「macOS 13+」，而 Tauri 的 `minimumSystemVersion` 預設是 `10.13`。在 macOS 13 上 app 打得開，但引擎載入 onnxruntime 時可能失敗，使用者只會看到「引擎無法啟動」。Intel Mac 本來就不支援（onnxruntime 1.31 沒有 x86_64 macOS wheel；release 只建 aarch64），文件要寫清楚。
3. **`local_addresses()` 的名稱解析**（§1.1）。每次 `remote.*` 操作的回應都附 `status()`，在 Mac 上可能每次卡住數十秒。
4. **效能告知**（使用者這次的要求，§4）。

### P1：與 Windows／Linux 體驗不一致

5. **權限被拒的提示不夠 Mac**：`status.code.permission_denied` 只說「請在系統設定中允許 kikitori」。Mac 要分兩種（「螢幕與系統錄音」與「麥克風」），並提供按鈕打開對應的設定頁（`x-apple.systempreferences:com.apple.preference.security?Privacy_ScreenCapture`／`?Privacy_Microphone`；要加進 `capabilities/main.json` 的 opener 允許清單）。另外要提示「**更新後**若權限開著卻沒聲音：先關掉再打開、或移除後重新加入 kikitori」（ad-hoc 簽章每版 cdhash 不同，TCC 可能把新版當成另一個程式，`release-update.md` 第 218 行已列為待確認）。
6. **ScreenCaptureKit 的 NSApplication 初始化只在主執行緒做**（`_screencapturekit_backend.py:214–224`），而引擎的擷取是在 session loader 執行緒開始的，所以實際上永遠跳過。`capture.md` 第 97 行標「待 Mac 實機確認是否必要」。保險做法：引擎在 macOS 啟動時（`engine/main.py`，主執行緒）先做一次 `NSApplication.sharedApplication()`＋`Prohibited`，或在 `entry.py` 做。
7. **CPU 執行緒數沒考慮效能核心**：`cpu_threads_per_model()` 用 `hw.physicalcpu`（含效率核心）。M1／M2（4P＋4E）會給每個模型 4 執行緒，同步式的 GEMM 會被 E 核拖慢。Mac 應改用 `hw.perflevel0.physicalcpu`（P 核數）；確切分配要用基準測試決定（§6.3）。
8. **Apple Silicon 推薦不看記憶體**：8 GB 的 Mac 也推薦 base／small＋qwen3.5:4b（翻譯預算 min(5.3, 8−1.3−4)=2.7 GB < 4 GB，仍推 4B）。實際上 ASR 1.3 GB＋4B 3.3 GB＋系統＋瀏覽器播放影片，8 GB 會大量 swap。建議 8 GB 機種：ASR 改 `cpu_low` 的 tiny／base，翻譯建議用運算主機或只顯示原文（由效能告知說明，不偷偷改）。
9. **App Nap／低耗電**：主視窗被全螢幕影片蓋住時 App Nap 可能讓 WebView 的計時器變慢；引擎在 session 期間應以 `NSProcessInfo.beginActivityWithOptions_reason_(NSActivityUserInitiated | NSActivityLatencyCritical, ...)` 宣告（pyobjc-framework-cocoa 已是依賴，不需新增套件）。低耗電模式（`NSProcessInfo.isLowPowerModeEnabled`）與無風扇機種長時間降頻要在效能告知中提到。
10. **字幕視窗蓋在全螢幕影片上**：Tauri 的 `visibleOnAllWorkspaces` 只保證所有桌面空間可見；全螢幕 App 在獨立 Space，要 `NSWindowCollectionBehaviorFullScreenAuxiliary` 才會出現在上面。先實測；若不行，需要在 `overlay.rs` 以 `#[cfg(target_os = "macos")]` 用 objc2-app-kit 設定 collectionBehavior 與 window level——**這是新的 Rust 依賴，要先問使用者**。
11. **快速鍵在 Mac 的衝突與標示**：
    - ⌘⌥H 是 macOS 每個 App 的「隱藏其他」，⌘⌥J／⌘⌥U 是 Chrome 的「JavaScript 主控台」／「檢視原始碼」；全域註冊會把它們搶走。選項：(a) Mac 改用 ⌃⌥（Control＋Option，少有衝突，但 VoiceOver 開啟時是 VO 鍵）；(b) 保留 ⌘⌥ 但把 H 換掉。**需要使用者決定**。
    - 介面標示目前是把 `CommandOrControl` 換成「Ctrl（macOS 為 ⌘）」，後面仍是「+Alt+K」。Mac 應顯示「⌘⌥K」（或 ⌃⌥K）。
    - `ui.md` 第 494 行說「macOS 可能要求輔助使用權限」：`global-hotkey` 在 macOS 用 Carbon `RegisterEventHotKey`，不需要輔助使用權限；實測後更正文件。
12. **Hardened runtime 與 entitlements**：Tauri 2 的 `bundle.macOS.hardenedRuntime` 預設 `true`（schema 確認），ad-hoc 簽章時也可能加上 `--options runtime`。主程式開了 hardened runtime、又沒有 `com.apple.security.device.audio-input` entitlement 時，麥克風存取可能被拒。做法：加 `app/src-tauri/Entitlements.plist`（`com.apple.security.device.audio-input`）並在 CI 用 `codesign -d --entitlements -` 與 `codesign -dv`（看 `flags=0x10000(runtime)`）印出實際狀態；或明確設 `hardenedRuntime: false`（沒有公證時 hardened runtime 沒有好處）。兩案擇一，**實測前先兩者都在 CI 印出來**。
13. **macOS 15 的「區域網路」權限**：Mac 當用戶端（A）連區網的運算主機、或連區網上別台的 Ollama 時，系統會詢問「允許 kikitori 尋找區域網路上的裝置」；被拒時連線失敗是 `EHOSTUNREACH`。要加 `NSLocalNetworkUsageDescription`，並把這個錯誤對應到 `remote_unreachable` 加上 Mac 專用提示。Tailscale（100.x，utun 介面）是否受影響待實測。
14. **Mac 當運算主機（B）**：只有 CPU，`capacity.py` 的 `fit` 在 CPU 只看「系統記憶體的 70%」，large-v3 會顯示「跑得動」但實際 RTF 約 1.5（跟不上）。要加入速度判斷（§4.4 的 `speed_fit`），並在 Mac 的「讓別台電腦用這台處理」旁邊提示「這台 Mac 只能用 CPU 辨識，通常不適合當運算主機」。另外 macOS 應用程式防火牆會詢問是否允許 kikitori-engine 接受連入連線（ad-hoc 簽章每次更新可能再問一次）。

### P2：文件與小事

15. Gatekeeper 文字：macOS 15 起第一次開啟的對話框是「Apple 無法驗證 'kikitori' 是否包含惡意軟體」，只有「完成」「丟到垃圾桶」；然後到「隱私權與安全性」按「強制打開」。`xattr -dr com.apple.quarantine /Applications/kikitori.app` 保留給進階使用者。要強調**先拖到「應用程式」再開**：直接在 DMG 或「下載」資料夾執行會被 App Translocation 放到唯讀的隨機路徑，自動更新會失敗。
16. `capture.md`、`acceptance-report.md`、README「macOS 13+」改成 14+；`hardware.md` 第 594 行、`asr.md` 第 452 行的「未實測」在有 CI 基準數據後更新為「CI 虛擬機下限，實機未測」。
17. 長期：付費 Apple Developer ID（年費 99 美元）＋公證可以一次解決 Gatekeeper、TCC 每版失效、防火牆重問。**這是使用者的決定**，計畫只列出取捨。

---

## 3. 逐檔修改清單

> 依 CLAUDE.md：每項先寫測試（TDD）；新增 Rust／Python 依賴前要先問；CI 檔案改動前要先問。

### 3.1 恢復發布（最後一步，P0 都完成並過 dry-run 後才做）

| 檔案 | 修改 |
|---|---|
| `.github/workflows/release.yml` 第 108–114 行 | 刪掉兩行暫停說明，取消註解 `platform: macos`／`os: macos-latest`／`bundles: app,dmg`／`cargo_about: aarch64-apple-darwin`／`cargo_about_sha256: ae72f0df…cc3e`。註解更新成「macos-latest 是 Apple Silicon（arm64）」。**改 CI，要先問使用者。** |
| 同檔 macOS 冒煙測試步驟（第 287–313 行） | `check()` 加：`/usr/libexec/PlistBuddy -c 'Print :NSMicrophoneUsageDescription' "$app/Contents/Info.plist"`（還有 `LSMinimumSystemVersion` = 14.0、`NSLocalNetworkUsageDescription`）；`codesign -d --entitlements - "$app"` 與 `codesign -dv "$app"` 印出 flags；對引擎的 onnxruntime dylib 用 `vtool -show-build`（或 `otool -l` 找 `LC_BUILD_VERSION minos`）確認 minos ≤ 14.0。 |
| `scripts/release.py` 第 62 行與 docstring | `RELEASED_PLATFORMS = ("windows", "linux", "macos")`；docstring 改成說明這個常數的用途與 2026-11-09 暫停的歷史。 |
| `tests/test_release.py` | `test_stages_every_release_asset`：7 → 10 個檔案（多 dmg、`_aarch64.app.tar.gz`、`.sig`），並確認有 `aarch64`；`test_macos_is_not_released_while_paused` → `test_macos_is_released`（`darwin-aarch64` 在 `REQUIRED_UPDATER_KEYS`、manifest 有 `darwin-aarch64` 與 `darwin-aarch64-app`）；Release 說明：`assertIn` dmg 檔名、`xattr` 指令、「Open Anyway」、「macOS 14」；`test_missing_platform_fails` 加 macOS 缺檔的情況。 |
| `scripts/release.py` `release_notes()` | 下載表改「macOS 14+ Apple Silicon (M1 or later)」；安裝提示加「先拖到 Applications 再開」與「第一次使用要允許螢幕與系統錄音」；加一句「Intel Macs are not supported」。與 `release-update.md` 的「給使用者的安裝說明」同步（測試檢查兩邊都有關鍵事實）。 |
| `docs/specs/release-update.md` 第 98、206 行 | 刪掉兩段暫停說明，改成一行歷史紀錄；第 210 行的 macOS 安裝說明補上 macOS 15 對話框文字與 App Translocation。 |
| `README.md` 與 12 個翻譯（第 13 行左右） | 平台行恢復成「macOS 14+ (Apple Silicon)」，加「ASR runs on the CPU on Macs; see the performance check」。 |
| `docs/release-notes/v<下一版>.md`（英文） | macOS 回歸、最低版本、Gatekeeper 步驟、效能告知、「實機驗證狀態」一節（哪些只在 CI 驗證）。 |

### 3.2 P0 修正

| 檔案 | 修改 |
|---|---|
| `app/src-tauri/Info.plist`（新檔，Tauri 會自動合併） | `NSMicrophoneUsageDescription`、`NSLocalNetworkUsageDescription`、（預留）`NSAudioCaptureUsageDescription`。字串用英文（Info.plist 沒有 13 種語言的在地化；要在地化得加 `InfoPlist.strings`，列為之後再做）。建議文案見 §5.5。 |
| `app/src-tauri/tauri.conf.json` `bundle.macOS` | `"minimumSystemVersion": "14.0"`；`"entitlements": "Entitlements.plist"`（或 `"hardenedRuntime": false`，見 P1-12）。 |
| `app/src-tauri/Entitlements.plist`（新檔） | `com.apple.security.device.audio-input = true`。 |
| `tests/test_release.py`（設定檔測試，第 634 行附近） | 確認 `minimumSystemVersion == "14.0"`、`Info.plist` 存在且含兩個用途字串（非空、≤ 200 字）。 |
| `src/kikitori/remote/host.py` `local_addresses()` | UDP 探測找到位址時**不做**名稱解析；需要時才解析，並放到有 timeout 的背景執行緒（例如 2 秒）或快取 60 秒。測試：注入假的 `getaddrinfo`（會卡住的、丟例外的），確認 `routed` 非空時不呼叫、呼叫時有上限。 |
| `docs/specs/capture.md`、`hardware.md`、`asr.md`、`acceptance-report.md` | 13+ → 14+；Intel 不支援；麥克風用途字串。 |
| `src/kikitori/capture/devices.py` 第 68–72 行 | 「需要 macOS 13」訊息改成依實際檢查（ScreenCaptureKit 13+，但整個 app 14+，所以這條路徑實際上不會走到；保留防禦）。 |

### 3.3 效能告知（P0-④，設計見 §4）

| 檔案 | 修改 |
|---|---|
| `src/kikitori/asr/registry.py` | `ModelSpec` 新增 `approx_cpu_latency_ms: int`（`experiments/asr_benchmark/README.md` 的 CPU int8 8 執行緒中位數：tiny 230、base 450、small 1300、medium 3600、large-v3-turbo 5100、large-v3 6300；kotoba 依表）與 docstring 註明來源機器（Ryzen 7 5700X）。測試：每個 registry 模型都有值、遞增關係合理。 |
| `src/kikitori/hardware/performance.py`（新檔，純函式） | `performance_outlook(info, recommendation, *, measured: SpeedProbe | None, downloaded) -> PerformanceOutlook`（§4.3）。 |
| `src/kikitori/hardware/types.py`、`messages.py` | `PerformanceOutlook`／`ModelOutlook` 資料類別與 `to_dict()`；新訊息碼（§5）。 |
| `src/kikitori/hardware/recommend.py` | Apple Silicon 依記憶體分級（< 15 GiB → tiny／base 並附 `apple_low_memory` 訊息）；`cpu_threads_per_model` 在 Mac 用 P 核數（`CpuInfo` 新增 `performance_cores: int | None`，`system.py` 讀 `hw.perflevel0.physicalcpu`，讀不到時 None 沿用舊算法）。 |
| `src/kikitori/engine/hardware_service.py` | `hardware.detect` 回應新增 `performance` 欄位（舊介面忽略未知欄位，向後相容）；新方法 `hardware.speed_probe {model}`：載入已下載的模型、以固定 30 s 視窗做 3 次 `transcribe`（第一次當暖機丟掉），回 `{model, threads, median_ms}`，**有 timeout（例如 60 s）、session 進行中拒絕**（`session_active`）。結果存進設定的 `ui` 不透明物件（`ui.speed_probe = {app_version, model, threads, median_ms, measured_at}`），版本或執行緒數改變就失效。 |
| `src/kikitori/remote/capacity.py` | `HostInfo.models[*]` 新增 `speed_fit`（device 為 cpu 時依 `approx_cpu_latency_ms`×校正倍率判斷；cuda 時 null）；介面的「跑得動」取 `fit` 與 `speed_fit` 較差者。協定驗證（A 端 `remote.ts`、Rust）加新欄位、舊 B 沒有這欄時當 null。 |
| `app/src/lib/performance.ts`（新檔，純函式＋vitest） | 決定何時顯示（§4.2）、把 `PerformanceOutlook` 轉成畫面用的列與文案。 |
| `app/src/main/main.ts` | 第一次執行流程（`firstRunFlow`，約第 2313 行）在 Apple Silicon 時先顯示效能評估卡片再套用；模型頁「這台電腦」區塊下加「效能評估」；本機模型選單加標籤（沿用 `host-models.ts` 的「建議／跑得動／可能吃緊／超出負荷」樣式）；`toggleSession()`（約第 1096 行）在 `startSession()` 前檢查「太慢」組合並確認；執行中負荷持續 `over` 時的建議通知。 |
| `app/src/lib/types.ts`、`validate.ts` | `HardwareReport.performance` 型別與驗證（惡意值、缺欄位）。 |
| `app/src/locales/*.ts`（13 種語言） | 新字串（§5）；`locales.test.ts` 會檢查每種語言都有。 |
| `app/src/lib/format.ts`、`main.ts` 第 1532 行 | 快速鍵在 Mac 顯示 ⌘⌥（或決定後的 ⌃⌥），不再顯示「+Alt」。平台用 `engine.info.platform` 判斷。 |
| `docs/specs/hardware.md`（新章節「效能評估」）、`ui.md`（第一次執行、模型頁、開始前） | 規格先寫、使用者確認後再實作（spec-driven-development）。 |

### 3.4 P1 修正

| 檔案 | 修改 |
|---|---|
| `src/kikitori/engine/main.py`（或 `packaging/engine/entry.py`） | macOS 啟動時在主執行緒初始化 `NSApplication`（`Prohibited`）；session 期間 `beginActivityWithOptions` 防 App Nap，結束時 `endActivity`。 |
| `src/kikitori/engine/server.py` 第 144 行 | `PermissionDeniedError` 帶上「哪一種權限」（screen_recording／microphone），錯誤 detail 讓介面選對文案與設定頁連結。 |
| `app/src-tauri/capabilities/main.json` | opener 允許 `x-apple.systempreferences:com.apple.preference.security?Privacy_ScreenCapture`、`?Privacy_Microphone`、`?Privacy_LocalNetwork`。`tests`（Rust 或 TS）檢查允許清單沒有多出其他 URL。 |
| `app/src-tauri/src/overlay.rs` | 先實測；若字幕視窗在全螢幕影片上看不到，再提案加 objc2-app-kit（要先問）。快速鍵依使用者決定改 Mac 的組合（`#[cfg(target_os = "macos")]` 常數）。 |
| `src/kikitori/remote/host.py`、`engine/remote_service.py` | `EHOSTUNREACH`／`EPERM` 在 macOS 對應到 `remote_unreachable` 並帶 `hint: "local_network_permission"`。 |

---

## 4. 「效能評估要先告知使用者」的設計

### 4.1 原則

- **先說再做**：Mac 第一次啟動時，先讓使用者看到「這台 Mac 跑得動什麼」，再套用推薦；不偷偷改成較小的模型。
- **白話、可行動**：每一句都附下一步（「用建議組合」「設定遠端運算」「改成只顯示原文」）。
- **誠實標示依據**：顯示的延遲是「估計」還是「這台 Mac 實測」；Apple Silicon 沒有實機資料時明說。
- **使用者選擇優先**：與 `compute-capacity.md` 第八節一致——「太慢」只警告與確認，不擋。
- **範圍**：計算邏輯對所有「ASR 在 CPU」的機器通用，但**第一階段只在 `apple_silicon` 時主動跳出**（Windows／Linux 的 CPU 使用者行為不變，避免順手改其他平台；要不要擴大由使用者決定）。

### 4.2 何時告知

| 時機 | 形式 | 條件 | 記住的狀態 |
|---|---|---|---|
| ① 第一次啟動 | 主視窗中央的卡片（不是會自己消失的通知），在 `hardware.detect` 完成後、`settings.apply_recommendation` **之前** | `is_new` 且 `apple_silicon` | `ui.performance_notice_seen = <app 版本>`；大版本（推薦表改變）時再顯示一次 |
| ② 模型頁 | 「這台電腦」下方常駐「效能評估」區塊＋「測一下這台 Mac 的速度」按鈕 | `apple_silicon`（或任何 CPU 等級，見 4.1） | — |
| ③ 選模型時 | 即時／完整辨識選單每個模型的標籤：建議／順暢／可能跟不上／太慢；選「太慢」時選單下方顯示一行原因 | 本機模式且 device 為 cpu | — |
| ④ 按「開始」前 | 確認對話框：「這個組合在這台 Mac 上可能跟不上…」〔仍要開始〕〔改用建議組合〕〔設定遠端運算〕 | 即時或完整任一個 `speed_fit == "over"` | 「這個組合不要再問」存 `ui.performance_confirmed_combo`（組合雜湊），組合改了就再問 |
| ⑤ 執行中 | 負荷圖已有（`final_busy`、`rtf`、`backlog`）；連續 60 秒 `over` 時出現一次建議通知 | 本機、device 為 cpu | 每場最多一次 |
| ⑥ 更新後 | 推薦表或校正方法改變時，在更新說明後顯示一次 ① 的精簡版 | 版本號跨越 | 同 ① |

### 4.3 資料來源與計算（全部用既有資料，少量新增）

| 資料 | 來源（既有／新增） | 用途 |
|---|---|---|
| 晶片名稱、P／E 核、記憶體總量與可用量 | `hardware.detect`（既有：`cpu.model`、`physical_cores`、`memory`；新增：`performance_cores`） | 卡片標題「Apple M2・8 核（4 效能核）・16 GB」 |
| 推薦組合與等級 | `recommend()`（既有 `apple_silicon` tier、`translation_budget_unified`） | 「建議組合」 |
| 每個模型的記憶體需求 | registry `approx_cpu_ram_mb`（既有）＋`asr_ram_need_mb`（既有，同模型只算一次） | 記憶體判斷 |
| 每個模型的參考延遲 | registry 新增 `approx_cpu_latency_ms`（來自 `experiments/asr_benchmark` 既有的 CPU 實測） | 速度判斷 |
| 校正倍率 | `hardware.speed_probe` 實測 ÷ 同模型的 `approx_cpu_latency_ms`；沒有實測時用保守預設倍率（例如 1.0，並標「估計」；之後以 CI／實機基準修正） | 把參考延遲換成「這台 Mac」 |
| 能否負荷 | `compute-capacity.md` 的 `fit_for()`（既有：≤ 80% ok、≤ 100% tight、更多 over），記憶體用「統一記憶體 − 翻譯模型 − 4 GiB 系統保留」；速度用下表 | 標籤 |
| 翻譯模型大小 | `translate/presets.py` 的 `approx_vram_gb`（既有：qwen3.5:4b 3.3、9b 6.6） | 統一記憶體預算 |
| 實際執行狀況 | `PipelineMetrics.final_busy`／`rtf`（既有） | ⑤ 執行中建議 |

**速度判斷（`speed_fit`）**——依 `asr_benchmark` 的結論「即時路徑每 700 ms 呼叫一次」與完整路徑的即時倍率：

| 路徑 | ok（順暢） | tight（可能跟不上） | over（太慢） |
|---|---|---|---|
| 即時（fast） | 估計延遲 ≤ 560 ms（700 ms 的 80%） | ≤ 700 ms | > 700 ms |
| 完整（final） | 估計 RTF ≤ 0.4（以 5 秒句子換算：≤ 2.0 s） | ≤ 0.7 | > 0.7 |

即時與完整同時在 CPU 跑時互相搶核心：兩者都在 CPU 時延遲各乘 1.3（保守，未實測，標在規格裡，之後用基準修正）。

以參考值（倍率 1.0）推算的結果：即時 tiny／base 順暢、small 太慢；完整 tiny／base／small 順暢、medium（3.6 s，RTF≈0.72）太慢邊緣、turbo／large-v3 太慢。這和現有的 `CPU_SLOW_*_MODELS` 一致，只是改成有數字依據。

**`PerformanceOutlook`（引擎回給介面）**

```json
{
  "basis": "reference" | "measured",
  "factor": 1.0,
  "measured": {"model": "base", "threads": 2, "median_ms": 520, "measured_at": "..."} | null,
  "memory": {"total_mb": 16384, "for_asr_mb": 10000, "translation_mb": 3380},
  "models": [
    {"id": "small", "downloaded": true, "ram_fit": "ok",
     "fast": {"est_ms": 1300, "speed_fit": "over"},
     "final": {"est_rtf": 0.26, "speed_fit": "ok"}}
  ],
  "verdict": "good" | "limited" | "not_recommended",
  "suggest_remote": true,
  "notes": [{"code": "apple_low_memory", "params": {...}}, {"code": "low_power_mode"}]
}
```

`verdict`：建議組合兩條路徑都 ok 且記憶體 ok → `good`；有 tight 或記憶體 < 16 GB → `limited`；建議組合本身就 over（例如 8 GB 機種＋翻譯）→ `not_recommended`。`suggest_remote`：`verdict != good`，或使用者想用 large-v3 級的模型。

### 4.4 遠端運算的建議

- Mac 當**用戶端**是最好的組合：Mac 只負責擷取與顯示，辨識在有 NVIDIA 顯示卡的電腦上做（`remote-compute.md`）。卡片與模型頁都放「設定遠端運算」按鈕（跳到設定頁的遠端運算區塊，既有）。
- Mac 當**運算主機**：`HostInfo` 加 `speed_fit`（§3.3），A 的選單在 B 是 Mac／CPU 時顯示「太慢」；B 的「讓別台電腦用這台處理」開關旁邊提示不建議。

---

## 5. 介面與文案（zh-TW；英文同步，其他 11 種語言由翻譯流程補齊）

### 5.1 ① 第一次啟動的卡片

> **這台 Mac 的效能評估**
>
> Apple M2・8 核（4 效能核）・16 GB 記憶體
>
> 在 Mac 上，語音辨識只能用處理器（CPU）計算，不像 Windows／Linux 可以用 NVIDIA 顯示卡加速；翻譯（Ollama）則會用 Mac 的 GPU。
>
> - ✅ **跑得動**：即時字幕 base、完整字幕 small，加上翻譯 qwen3.5:9b
> - ⚠️ **可能跟不上**：medium
> - ⛔ **太慢**：large-v3-turbo、large-v3（每句要 5 秒以上）
>
> 想要更準確的辨識？可以讓另一台有 NVIDIA 顯示卡的電腦幫忙計算（遠端運算）。
>
> 這是依其他電腦的測量**估計**的；按「測一下速度」可以用這台 Mac 實測（約 30 秒，需要先下載 base 模型）。
>
> 〔使用建議組合〕　〔設定遠端運算〕　〔測一下速度〕

8 GB 機種（`verdict = not_recommended`）的版本：

> 這台 Mac 只有 8 GB 記憶體。同時辨識、翻譯和播放影片時記憶體會不夠，整台電腦可能變慢。
> 建議：用輕量的辨識模型（tiny／base），翻譯交給另一台電腦，或先只顯示原文。
> 〔使用輕量組合〕〔設定遠端運算〕〔只顯示原文〕

### 5.2 ③ 模型選單標籤與說明

- 標籤：「建議」「順暢」「可能跟不上」「太慢」「記憶體不足」。
- 選「太慢」時選單下方：「large-v3 在這台 Mac 上每句約需 6 秒（估計），即時字幕會一直延遲。建議改用 small，或使用遠端運算。」
- 實測後：「（這台 Mac 實測換算）」取代「（估計）」。

### 5.3 ④ 開始前確認

> **這個組合在這台 Mac 上可能跟不上**
> 即時字幕：large-v3-turbo（每句約 5 秒，估計）
> 字幕會明顯延遲，句子可能被跳過。
> 〔仍要開始〕〔改用建議組合〕〔設定遠端運算〕　☐ 這個組合不要再問

### 5.4 ⑤ 執行中

> 辨識跟不上（處理器滿載）。改用較小的模型或遠端運算可以改善。〔前往模型頁〕

低耗電模式附加一句：「目前開著低耗電模式，辨識會更慢。」

### 5.5 權限與 Info.plist

- `NSMicrophoneUsageDescription`（英文）：「kikitori listens to your microphone to show live subtitles and translations in interpreter mode. Audio stays on this computer unless you use remote compute.」
- `NSLocalNetworkUsageDescription`：「kikitori connects to a compute host or translation server on your local network when you set one up.」
- 擷取權限被拒（螢幕與系統錄音）：「kikitori 需要『螢幕與系統錄音』權限才能聽到影片的聲音（只錄聲音，不會錄畫面）。請到『系統設定 → 隱私權與安全性 → 螢幕與系統錄音』打開 kikitori，然後重新開始。更新 kikitori 之後，如果開關是開的卻沒有聲音，請關掉再打開一次。」〔打開系統設定〕
- 麥克風被拒：同上，改成「麥克風」。

---

## 6. 驗證方式（沒有實體 Mac）

### 6.1 每次 push（test.yml／app.yml）

1. 新增的純函式測試（效能評估、`speed_fit`、記憶體分級、`local_addresses` 不卡住、P 核偵測的 sysctl 假資料）在三平台都跑。
2. **加計時確認 P0-③**：先只在 macOS python job 用 `python -m unittest -v` 或 `--durations`（unittest 3.12 有 `--durations`）找出最慢的測試；修好後預期 macOS python job 從 28 分鐘降到幾分鐘——這本身就是驗證。
3. 引擎 bundle job 加：在 macOS 印出 onnxruntime／numpy dylib 的 `minos`（`vtool -show-build`），超過 14.0 就失敗。
4. 新增 job「engine bundle on oldest macOS」：在 macos-latest 建置、上傳 artifact，在 **macos-14** runner 下載後跑 `smoke_test.py --binary ... --self-check`（確認 macOS 14 真的能載入）。**改 CI，要先問。**

### 6.2 Release dry-run（不發布、不用 secrets）

在功能分支 push 一個 commit 訊息含 `[release-dry-run]` 的 commit（`release.yml` 第 4–7 行的既有機制），matrix 加回 macOS 後會完整跑：`tauri build --bundles app,dmg` → 既有的 codesign／DMG 掛載／更新 tarball 冒煙測試＋§3.1 新增的 Info.plist／entitlements／minos 檢查 → `collect` → assemble 驗證拋棄式金鑰的更新器簽章 → `latest.json` 含 `darwin-aarch64`／`darwin-aarch64-app` → Release 說明（job summary 可看到 macOS 段落）。下載 `bundle-macos` artifact 可以給有 Mac 的人試裝。

### 6.3 在 CI 的 Mac 上量速度（給效能告知的預設倍率）

- 新增手動觸發（`workflow_dispatch`）或 dry-run 才跑的 job：在 macos-latest（目前是 macOS 26、Apple Silicon 虛擬機，GitHub 標準 runner 約 3 核／7 GB）跑 `experiments/asr_benchmark`（tiny／base／small／medium，CPU int8，執行緒 2／3）。音訊用 macOS 內建 `say`（日文語音若 runner 沒裝就用英文）產生，或用 repo 內已授權的測試音檔，**不要用有版權的直播音訊**。
- 這是**保守下限**（虛擬機、核心少），用來設預設倍率；實機數字仍待補。結果寫進 `asr.md` 的 Apple Silicon 列，標「CI 虛擬機下限」。
- 也順便驗證 `hardware.speed_probe` 的實作在 Mac 上能跑。

### 6.4 盡力而為的擷取端到端（可能受 runner 的 TCC 限制）

- `brew install blackhole-2ch`（需要 sudo、安裝音訊驅動；GitHub macOS runner 可用 sudo）→ `SwitchAudioSource`（brew 的 switchaudio-osx）把輸出切到 BlackHole → `afplay` 播測試音 → 用 `experiments/capture_check` 以「選裝置」錄 BlackHole（走 soundcard CoreAudio 麥克風路徑）→ 檢查 RMS > 0。麥克風 TCC 在 runner 上可能被擋，所以設 `continue-on-error`，結果只當參考。
- ScreenCaptureKit 在 runner 上需要螢幕錄製權限，CI 無法可靠授權；保留在實機清單。
- 這些都是新的 CI 步驟與 brew 套件（只在 CI，不是專案依賴），**要先問使用者**。

### 6.5 單元測試能補的

- `_screencapturekit_backend` 已用假物件測試；補「拒絕權限時錯誤帶 `permission: screen_recording`」。
- `PermissionDeniedError` → 介面文案與設定頁連結（vitest）。
- 快速鍵標示：`engine.info.platform == "macos"` 時顯示 ⌘⌥（vitest）。
- Tauri 設定：`Info.plist`／`Entitlements.plist` 存在且內容正確、`minimumSystemVersion`、opener 允許清單（`tests/test_release.py` 的設定檔測試）。

### 6.6 仍需要實體 Mac 的項目（Release 說明標「實機未驗證」）

沿用 `tasks/acceptance-report.md` 第 98–104 行，再加：

- [ ] 麥克風第一次詢問會出現、文字是 Info.plist 的字串、引擎不會被終止
- [ ] 系統聲音：允許權限後 RMS > 0；拒絕時的提示與「打開系統設定」按鈕
- [ ] 更新（tarball 取代 .app）後兩種權限是否還有效
- [ ] 字幕視窗在全螢幕影片（Safari、Chrome、IINA）上是否可見；滑鼠穿透；⌘⌥ 快速鍵是否被搶／搶到別人的
- [ ] Gatekeeper 實際對話框（macOS 14、15、26 各一）與「強制打開」流程
- [ ] 效能告知的估計值 vs. 實測（M1 8 GB、M2／M3 16 GB 各一）
- [ ] 遠端運算：Mac 當用戶端連區網的 B（區域網路權限詢問）、Tailscale
- [ ] 長時間（30 分鐘）session 的溫度降頻與 App Nap

---

## 7. 風險

| 風險 | 影響 | 對策 |
|---|---|---|
| 沒有實機就發布 | 使用者遇到 CI 測不到的問題（權限、全螢幕、快速鍵） | Release 說明明確標「Preview: not yet verified on a real Mac」，並請使用者回報；或先以 prerelease（`gate` 已支援 prerelease 版本號）發布 Mac 版 |
| ad-hoc 簽章 | 每次更新 TCC 權限可能失效、防火牆再問、Gatekeeper 手動步驟 | 文案說明（§5.5）；長期考慮 Developer ID（使用者決定） |
| 估計值不準 | 告訴使用者「跑得動」但實際跟不上，或反之 | 標「估計」、提供一鍵實測、執行中用真的 `final_busy`／`rtf` 修正建議 |
| 8 GB Mac 記憶體壓力 | swap、整台變慢 | 推薦改輕量、卡片直接說明，建議遠端或只顯示原文 |
| 修改 `local_addresses` 影響 Windows／Linux | 位址清單改變 | 行為只在「UDP 探測找到位址」時跳過名稱解析，原本那時名稱解析的結果本來就不會被用到（`reachable_addresses` 有 `preferred` 就直接回傳），所以 Windows／Linux 結果不變 |
| 新 Rust 依賴（objc2-app-kit） | 授權檢查、編譯時間 | 只在實測證明需要時提案，先問使用者 |
| 快速鍵改組合 | 已習慣 ⌘⌥ 的人（目前沒有 Mac 使用者，影響小） | 現在改的成本最低；決定後同步 README 與 `ui.md` |

---

## 8. 建議順序

1. 規格：`hardware.md` 新增「效能評估」、`ui.md` 第一次執行／模型頁／開始前三處、`capture.md` 最低版本與權限 → **請使用者確認**（含 4.1 的範圍、P1-11 的快速鍵、P1-12 的 hardened runtime 二選一、是否付費簽章）。
2. P0-③ `local_addresses`（TDD；macOS CI 時間會直接反映）。
3. P0-①② Info.plist、Entitlements、`minimumSystemVersion`、文件改 14+（加設定檔測試）。
4. 效能告知：registry 欄位 → `performance.py` → `hardware.detect.performance` → `speed_probe` → 介面 ①②③④⑤ → 13 種語言。
5. P1：權限文案與設定頁連結、NSApplication／App Nap、P 核執行緒、8 GB 分級、區域網路錯誤、`speed_fit` 給運算主機。
6. CI（先問）：minos 檢查、macos-14 冒煙、速度基準、BlackHole 端到端。
7. 發 `[release-dry-run]`，看 macOS 的 build／smoke／assemble 與 Release 說明。
8. 恢復發布（§3.1，改 CI 先問）＋英文版本說明；建議以 prerelease 或在說明中標示「實機未驗證」。
