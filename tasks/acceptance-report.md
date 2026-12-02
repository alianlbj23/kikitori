# 驗收報告：feat/full-app

> 分支 `feat/full-app`（未合併到 main）。日期：2026-11-05。
> 系統怎麼運作請看 `docs/learning/`；各模組細節看 `docs/specs/`。

## 端到端驗收（2026-11-05，最終程式碼 `e5d3f68`）

| 驗收項目 | 結果 | 證據 |
|---|---|---|
| 從 GitHub 乾淨 clone 重建 | PASS | `uv sync --locked`、unittest、ruff、`npm ci`、vitest、build、`cargo test --locked`、clippy 全過 |
| Windows 引擎：真實擷取＋GPU 辨識＋Ollama 翻譯 | PASS | 影片翻譯 12/12 段、先即時後完整、0 簡體、靜音與純配樂 0 誤觸發；完整字幕在說完後 0.69 s（中位數）；口譯中↔英各 4 句正確 — `experiments/e2e_acceptance/README.md` |
| Windows 桌面程式（正式版建置，WebDriver 自動操作） | PASS | 啟動、模型頁、設定驗證與儲存、開始→字幕紀錄 8 列即時→完整、字幕視窗透明可讀、滑鼠穿透、停止；截圖逐張檢查 |
| 「關於」頁授權資料夾 | PASS | 兩個資料夾存在、按鈕開啟檔案總管 |
| Windows 安裝與自動更新（以 `e5d3f68` 重跑） | PASS | 安裝 0.1.0 → 偵測 0.1.1 → 更新前先關閉引擎（40 ms，結束碼 0）→ 安裝 → 重開為 0.1.1、設定保留；壞簽章被拒；同版本顯示「目前已是最新版本」；解除安裝乾淨 — `experiments/update_acceptance/README.md` |
| Linux（Docker：Ubuntu 22.04／24.04、Debian 12） | PASS | PulseAudio 與 PipeWire 擷取、引擎端到端（CPU）、deb 安裝、AppImage、Xvfb 下 WebDriver 操作正式版 GUI — `experiments/linux_acceptance/README.md` |
| 依電腦配置自動推薦（第一次啟動自動套用、更適合的組合提示、缺少模型一鍵下載） | PASS | 正式版建置、空設定資料夾：第一次啟動不按按鈕就套用 GPU 組合並顯示「已依這台電腦（NVIDIA GeForce RTX 5070，12 GB）套用建議組合：即時 small、完整 large-v3-turbo（GPU），翻譯 qwen3.5:9b。」；再啟動不重複套用、設定檔不變 — `experiments/e2e_acceptance/README.md` B2（`gui_acceptance.py --batch first-run`）；unittest／vitest／cargo test 涵蓋 `is_new`、`only_if_new`、`settings.preview_recommendation`、提示與缺少模型的規則 |
| CI 建置的 Windows 安裝檔（release 演練 run 42007759032，`6fb4647`）與自動推薦的兩條 UI 路徑 | PASS | 靜默安裝 0.1.0 → 引擎從安裝目錄啟動、第一次啟動自動套用 GPU 組合、影片翻譯 9 列先即時後完整、日文原文、正體譯文、字幕視窗雙語 → 靜默解除安裝乾淨（安裝目錄、HKCU、捷徑、行程）；缺少模型：建議組合缺 base 時提示「還需要下載 base（共約 148 MB）」，一鍵下載在同一則訊息顯示 0–99% 進度，完成後開始可用（使用者的模型快取未動）；更適合的組合：CPU 設定下提示 GPU 組合，「套用」寫入並收起，「不要再提醒」把指紋寫入 `settings.ui.dismissed_recommendations`，再啟動與重新偵測都不再提示 — `experiments/e2e_acceptance/README.md` B3（`gui_acceptance.py --batch installed`） |
| CI（`e5d3f68`） | PASS | test 41997011398、app 41997011314、release 演練 41997011477（三平台打包、安裝後自我檢查、簽章驗證）；deb 含 `Recommends: fonts-noto-cjk` |

### 驗收中找到並修正的問題（每項先寫重現測試）

| 問題 | commit |
|---|---|
| 每次 session 後顯示記憶體多佔約 2.6 GB，第二個 session 起即時字幕延遲 0.4 → 2 s 以上 | 0aebe58 |
| 以錯誤結束的 session 不釋放 GPU 上的模型 | d73aa31 |
| 引擎日誌與 CLI 選單的裝置名稱亂碼；Git Bash 下 `kikitori` 一啟動就當掉（cp932） | c1e8e15、9a4d6a0 |
| Ollama 冷啟動時前 5 句字幕晚 8–16 s；預熱與 ASR 同時載入造成 llama-server CUDA 錯誤 | 3738325、9a7fe9a |
| 長時間沒有對白後 Ollama 卸載模型，第一句逾時 → session 中保溫 | e5d3f68 |
| 口譯時中文原文顯示為簡體 | c052905 |
| Linux：拔掉 USB 耳機後默默改錄麥克風；無 PulseAudio 時錯誤類型不對 | e36c9c1 |
| session 中裝置消失只顯示籠統錯誤，改回報 `device_lost` | b8b6254 |
| Linux：聲音來源選單文字看不見；沒有 CJK 字型時介面全是方塊（deb 建議安裝 Noto CJK） | b3d9a96 |
| 「關於」路徑顯示 `\\?\` 前綴 | 12695c4 |
| Windows 更新時沒有先關閉引擎 | 7a6c12b |
| Release 說明缺各平台安裝提示（SmartScreen、Gatekeeper、Linux fuse3／字型） | 4104cea |
| 文件：AppImage 需要 `fuse3` 而非 libfuse2 | cd1a7ba |

## 總結

9 個里程碑都已完成並 commit。最後一次 CI（`dde4c88`）三個 workflow 全部通過：
- `test`（run 41982621380）
- `app`（run 41982621398）
- `release` 演練（run 41982621345，三平台打包、安裝後自我檢查、簽章驗證全過，依設計不發布）

| 測試 | 數量 | 結果 |
|---|---|---|
| Python unittest（Windows 本機與 CI 三平台） | 966 | 全過 |
| 前端 vitest | 106 | 全過 |
| Rust cargo test | 54 | 全過 |
| ruff、cargo fmt、clippy -D warnings、cargo-deny、版本一致檢查 | — | 全過 |

## 各里程碑

| # | 內容 | 主要數據 | commit |
|---|---|---|---|
| 1 | VAD 切句：Silero v6.2.3 ONNX 打包進套件，不用 pipecat／PyTorch | 動漫／VTuber 12/12 段抓到；純噪音 0 句；0.18 ms／視窗；84 條音軌評測後預設重置策略「長時間非人聲後重置」（漏抓 42/504，次佳 43） | 50f0e3e、1e46a79 |
| 2 | 語音辨識：CTranslate2 + Whisper（MIT），不用 faster-whisper（PyAV 內附 GPL 編碼器） | RTX 5070 CUDA fp16：turbo 0.15 s／句；CPU 只有 tiny／base 跟得上即時字幕 | 5e3477d |
| 3 | 翻譯：OpenAI 相容 API，預設本機 Ollama | qwen3.5:9b 首字 0.10 s、整句 0.23 s（中位數），簡體 0/33 | b98b0d9 |
| 4 | 協調器（即時＋完整雙路徑）、設定、stdio 引擎 | CPU（base／small）即時字幕 0.85 s、完整字幕 2.85 s | df069b6、380566c |
| 5 | 聲音擷取：三平台系統聲音與麥克風 | Windows loopback 與麥克風本機實錄成功 | bdcb1fa |
| 6 | 硬體偵測與模型組合 | 本機推薦 small／large-v3-turbo CUDA fp16 + qwen3.5:9b；cuBLAS 下載安裝並以 CUDA 載入成功 | ac9760f、541fdc6 |
| 7 | Tauri 介面：主視窗、模型頁、設定頁、透明置頂字幕視窗、兩種模式 | 依 frontend-design 指南設計 | 2d5305e、91ca0c8 |
| 8 | CI/CD：三平台測試；main 上版本號為新才打包發布 | 安裝檔：Windows 40 MB、Linux AppImage 157 MB／deb 124 MB、macOS 48 MB | 6341d0e、59f8c1c、8c99135 |
| 9 | 自動更新：Tauri updater + 簽章過的 `latest.json` | 演練時 minisign 驗簽全過 | 59f8c1c |

## 需要你處理

### 1. GitHub Secrets（第一次發布前）

到 repo 的 Settings → Secrets and variables → Actions 新增兩個 secret：

| 名稱 | 內容 |
|---|---|
| `TAURI_SIGNING_PRIVATE_KEY` | `C:\Users\alianlbj23\.tauri\kikitori-updater.key` 的完整內容 |
| `TAURI_SIGNING_PRIVATE_KEY_PASSWORD` | `C:\Users\alianlbj23\.tauri\kikitori-updater.key.password` 的內容（結尾不要多換行） |

設定指令見 `docs/specs/release-update.md`。這兩個檔案請另外備份；遺失私鑰後，已安裝的使用者將無法再自動更新。

### 2. 要不要刪除的本機檔案（我沒有刪）

| 項目 | 大小 | 說明 |
|---|---|---|
| `experiments/silero_reset/data/musan.tar.gz` | 11.09 GB | 已解壓出 `music/`、`noise/`，壓縮檔不再需要 |
| `experiments/silero_reset/data/musan_partial/` | — | 下載未完成時的暫存解壓 |
| Docker 容器 `kikitori-ci`、`kikitori-u26` 與 volume `kikitori-uv-cache` | — | 修 CI 時的 Linux 測試環境 |
| `app/src-tauri/target/debug/kikitori-engine/` | 約 163 MB | 建置驗證留下的引擎副本（已被 git 忽略） |
| Docker 映像 `kikitori-la-audio:local`、`kikitori-la-gui:local`、`ubuntu:22.04`、`ubuntu:24.04`、`debian:12` | — | Linux 驗收用（`experiments/linux_acceptance/run.sh` 會重用） |
| 暫存目錄的驗收建置（`%TEMP%\claude\…\scratchpad\upd`、`e2e-build`、`clean-clone` 等） | 數 GB | 驗收用的建置與工具（tauri-driver、msedgedriver、minisign），可整個刪除 |

### 3. 合併到 main

我沒有 push 或合併到 main。合併後如果版本號比既有的 tag 新，就會觸發第一次正式發布 `v0.1.0`，所以請先設好 Secrets。

## 要在 macOS 與 Linux 真機驗證

Windows 已在本機完整驗收（見上方）；Linux 已在 Docker 驗證擷取、引擎、安裝檔與 Xvfb 下的 GUI；macOS 只有 CI 的打包、ad-hoc 簽章與引擎自我檢查。下面這些仍需要真實桌面與硬體：

**macOS 實機驗證（2026-12-02，Apple M1、8 GB、macOS 27.0.1、Ollama 0.40.19；分支 `fix/macos-https-quick-test`）**

| 項目 | 結果 | 證據 |
|---|---|---|
| 完成前必跑 | PASS | Python 2293（略過 3）、ruff、format、版本一致；tsc、vitest 1979、build；cargo fmt、clippy `-D warnings`（含 macOS 選單程式碼）、cargo test 133 |
| 快速測試入口 | PASS | 以 Finder 式最小環境（`PATH=/usr/bin:/bin`、不讀 shell rc）執行 `quick-test.command` 選 3：uv、node、npm、cargo、rustc、xcode-select 都找到。啟動器補上 Homebrew keg-only 的 rustup 與 node@24 路徑 |
| 打包引擎（選 2 的建置步驟） | PASS | `build.py --smoke`：CoreML provider、pyobjc ScreenCaptureKit、protocol ok |
| 正式版 kikitori.app（`tauri build --bundles app`，sidecar 引擎） | PASS | 144 MB、ad-hoc 簽章；Info.plist 合併三個用途說明與 `LSMinimumSystemVersion 14.0`；啟動後主視窗正常（截圖）、準備清單全綠、引擎是子行程、結束 app 時引擎一起結束。本機建置未含第三方授權資料夾（缺 cargo-about）與 updater 產物 |
| 系統聲音（ScreenCaptureKit） | PASS | 未授權時拋 `ScreenRecordingPermissionError`（附系統設定說明），不卡住；授權後播放已知日文語音同時擷取：穩定 15975 樣本/s、RMS 1522；**靜音時仍持續送樣本**（尾段 RMS 0、樣本數不缺），不需要補零；擷取內容經 Whisper base 辨識出同一句（只有同音字差異），音高與速度正常 |
| 麥克風（CoreAudio） | **修正後 PASS** | 原本一開就 `TypeError: blocksize must be between 15.0 and 512`：20 ms（960 frames）超過 AudioUnit 的 MaximumFramesPerSlice，**口譯模式在 Mac 上完全無法開始**。改為 10 ms 區塊後 16 kHz、說話時 RMS 668 |
| 麥克風權限 | **修正後 PASS（部分）** | 尚未詢問時 CoreAudio 開啟會卡到使用者回答，原本 5 秒後只報籠統的 `capture_error`。現在先查 AVFoundation 權限：被拒／受限制直接 `microphone_permission_denied`；尚未詢問時等 120 秒讓使用者回答，按「不允許」或逾時也是 `microphone_permission_denied`；等待期間按停止會立刻中斷（原本整個引擎卡住）。kikitori.app 自己跳出的詢問文字仍要使用者實際確認 |
| 引擎端到端（stdio 協定，真實擷取＋ASR＋Ollama 翻譯） | PASS | 影片翻譯：3/3 句、繁中譯文正確、完整字幕在句尾後 2.9–3.3 s（tiny／base CPU 各 2 執行緒、qwen3.5:4b）；口譯（喇叭→麥克風）：原始碼引擎與 app 內打包引擎都 3/3 句 |
| Ollama 下載進度 | PASS | 隔離的 `ollama serve` 下載 `qwen3.5:0.8b`（1.24 GB）：一開始就有正確總量、到 100% 並收到 success；細節見 `docs/specs/hardware.md` |
| ASR 速度（M1 8 GB） | 已量測 | tiny／base CPU int8 RTF 0.05–0.13；4 執行緒最快（等於效能核數），8 執行緒反而慢 20–40%；`mps` 單獨跑只比 CPU int8 快 0–10%。目前自動值是每個模型 2 執行緒，即時與完整同時跑時完整路徑中位 670 ms（4＋4 為 470 ms，但即時路徑 P90 變差）——是否調整見交接文件 |

**macOS 仍待驗證（Apple Silicon，macOS 14 以上；v0.5 起以 Preview 發布）**
- [x] 系統聲音擷取（ScreenCaptureKit）：第一次要允許螢幕錄製權限；播放時 RMS > 0；暫停播放時樣本是否持續送出（2026-12-02 M1 實測，見上表）（`experiments/capture_check/README.md` 有逐步說明）
- [ ] 引擎啟動時在主執行緒建立 NSApplication（`engine.main.prepare_platform`）是否必要、是否讓 ScreenCaptureKit 在 session 執行緒正常運作；引擎不出現在 Dock
- [ ] 拒絕「螢幕與系統錄音」時錯誤碼是 `screen_recording_permission_denied`、「打開系統設定」開到正確的頁面；麥克風被拒時是靜音還是錯誤（`microphone_permission_denied`）；用 BlackHole 當替代來源
- [ ] 麥克風第一次詢問會出現、文字是 Info.plist 的 `NSMicrophoneUsageDescription`、引擎不會被終止（hardened runtime 已關閉、沒有 entitlements）
- [ ] 安裝：先拖到「應用程式」；macOS 14／15／26 的 Gatekeeper 對話框實際文字與「強制打開」流程；直接在 DMG 執行時自動更新是否失敗（App Translocation）
- [ ] 字幕視窗在全螢幕影片（Safari、Chrome、IINA）上是否仍在最上層；滑鼠穿透；⌃⌥ 快速鍵能註冊、不需要輔助使用權限、與 VoiceOver 的衝突；設定關掉全域快速鍵後放掉按鍵
- [ ] ASR 在 Apple Silicon 的實際延遲（推薦表那一列目前是估計值）：M1 8 GB 與 M2／M3 16 GB 各一，看被動速度校正存下的 `speed.json` 與模型頁的「實測」標籤；只用效能核的執行緒分配是否較快
- [ ] 8 GB 機種的 tiny／base＋qwen3.5:4b 是否大量 swap
- [ ] 自動更新後是否需要重新授權螢幕錄製與麥克風（ad-hoc 簽章每版不同）
- [ ] 遠端運算：Mac 當用戶端連區網的運算主機（macOS 15「區域網路」權限詢問、`NSLocalNetworkUsageDescription`）、Tailscale；`remote.status` 不再卡住（`local_addresses` 不解析 `.local`）
- [ ] 30 分鐘 session 的溫度降頻與 App Nap
- [ ] 關閉保護（v0.5 延後項目，Windows 已以 WM_CLOSE 實測）：設定頁有未存內容（例如服務網址存檔失敗、本場資訊剛打完字、運算主機位址沒送出）時按 ⌘Q，應出現與按 ✕ 相同的詢問而不是直接結束；沒有未存內容時 ⌘Q 立即結束；App 選單裡的「Quit kikitori」與 ⌘Q 快捷鍵顯示正常（Rust 以一般選單項目取代預設的 Quit，其餘選單同 Tauri 預設）；⌘W 關主視窗同樣會詢問；Dock 選單「結束」與登出時不經過保護（已知限制）
- [ ] 自動更新「立即重新啟動」前有未存內容時先詢問，選「留下」不重啟
- [ ] 關掉全域快速鍵後重開 App：啟動期間 ⌃⌥ 組合不被佔用（Windows 已實測 Ctrl+Alt+K）

**Linux（建議 Ubuntu 或 Fedora，X11 與 Wayland 各一）**
- [ ] PulseAudio／PipeWire monitor 擷取；換預設輸出後預設來源是否跟著改；拔除 USB 裝置時的錯誤
- [ ] 透明字幕視窗（沒有合成器時可能是黑底）、置頂、滑鼠穿透、全域快捷鍵（Wayland 可能失敗，介面有提示）
- [ ] AppImage 在沒有 libfuse2 的發行版能不能執行；deb 安裝
- [ ] 有 NVIDIA 顯示卡時，下載的 cuBLAS 能否讓 CUDA 正常運作

**Windows**
- [x] 實際打開 GUI 確認外觀與操作（WebDriver 自動操作正式版建置＋截圖檢查）
- [x] 播放中錄 loopback，確認內容正確（虛擬喇叭 Steam Streaming Speakers，辨識與翻譯正確）
- [x] 「關於」頁的兩個授權資料夾按鈕能開啟
- [x] 完整自動更新流程（本機 HTTP 端點＋拋棄式金鑰）
- [ ] 錄音中拔掉實體 USB 耳機；關閉麥克風隱私權後的提示
- [ ] 從 GitHub Release 下載時的 SmartScreen 警告與 https 下載

**三平台共同**
- [ ] macOS、Linux 的自動更新流程，以及正式 Release（GitHub 端點、正式金鑰）下的更新
- [ ] 即時口譯模式用電腦麥克風實際對話（目前沒有麥克風對話素材，Smart Turn 也還沒測）

## 已知限制

- **歌聲**：沒有任何串流 VAD 能把歌聲排除，動漫插入曲可能被當成台詞送去辨識；目前靠幻覺清單過濾。
- **large-v3-turbo** 的非語音機率永遠是 0，靠幻覺清單和即時模型的機率補救。
- **CPU 模式**：句子很密集時完整字幕的佇列會累積（實測曾到 16.7 s）。推薦組合會依核心數選較小的模型。
- **英文與中文**的辨識正確率沒有量測（本機沒有授權明確的素材）。
- **翻譯**：只有「字是繁體、用語是大陸用法」的譯文（例如「視頻」）不會被轉換。
- **cuBLAS** 只檢查檔案是否存在，不實際載入；同一個引擎行程中 CUDA 失敗過一次後就不再嘗試，需要重新啟動引擎。
- **假模式**的 GPU 元件裝在暫存目錄，重新啟動後會變回未安裝（只影響開發）。
- **Rust 依賴的授權聲明**：沒附授權檔的 crate 由 cargo-about 填入 SPDX 標準全文，MIT 的著作權行是佔位文字。

## 與原始規格不同的決定

| 原本 | 實際 | 理由 |
|---|---|---|
| ASR 用 faster-whisper | 直接用 CTranslate2 | faster-whisper 必要依賴 PyAV 內附 GPL 的 libx264／libx265 |
| Windows 擷取用 soundcard | PyAudioWPatch | soundcard 在本機麥克風上 assert 失敗 |
| 引擎用 Tauri externalBin | one-folder 打包放 resources | externalBin 只能帶單一檔案；one-file 啟動 1.28 s 對 0.30 s，且被強制結束時會殘留約 170 MB |
| 前端與 Rust 檢查放在 `test.yml` | 獨立的 `app.yml` | 兩條 CI 分開維護，`release.yml` 都能重用 |
| 先測試再打包 | 測試與打包平行，全部通過才發布 | 使用者看到的結果相同，省下約 20 分鐘 |
| 用 tauri-action 發布 | 自行產生 `latest.json` 並由單一 job 發布 | 只讓一個 job 有寫入權限，某個平台失敗時不會留下不完整的 Release |

## 依賴與授權重點

- **新增的 Python 執行依賴**：onnxruntime、numpy、ctranslate2、opencc、pyaudiowpatch（Windows）、soundcard（非 Windows）、pyobjc 系列（macOS），全部是寬鬆授權。開發依賴新增 pyinstaller（GPL 附 bootloader 例外，允許以任何授權散布打包出來的程式）。
- **需要注意、但已處理的授權**：
  - CTranslate2 的 wheel 內附 Intel MKL 與 OpenMP（Intel 授權，允許再散布）。「關於」頁已加上「不得逆向工程」的聲明。
  - cuDNN 已從打包中排除。
  - cuBLAS 由使用者同意 NVIDIA EULA 後才從 PyPI 下載，不隨安裝檔散布。
- **Rust 依賴**：5 個 MPL-2.0 的 crate（Tauri 的依賴）個別放行，並附上原始碼取得方式。
- **翻譯模型**：都是你自己用 Ollama 安裝的，我們不散布。
  - HY-MT：不適用於歐盟、英國、南韓，預設不推薦。
  - Sakura：非商用授權，不推薦。
- **第三方授權聲明**：Python、Rust、npm 三類都隨安裝檔散布，「關於」頁可以開啟。

## 建議的後續工作

- 開啟 updater 的 `requireSignedVersion`，拒絕版本號被竄改的 manifest。
- 情境 A：在 ASR 之後加上標點或句尾模型，透過 `request_end()` 提早切句。
- 情境 B：用麥克風錄製對話，實測 Smart Turn v3。
- 想讓 macOS 使用者不用手動繞過 Gatekeeper，就需要付費的 Apple Developer 簽章與公證。

## 2026-12-02：公開 HTTPS 信任來源與 TLS 錯誤提示

**範圍與結果**：依使用者核准的 A 方案完成程式修復；本輪只在 Windows 驗證，未將任何 Mac 實機項目標為通過。版本保持 0.5.0，未新增依賴或修改 CI，未 commit／push。

- 共用 `kikitori.https.create_https_context()`：僅 macOS 沒有有效預設 CA 路徑、沒有已載入 CA、也未明確設定 CA 環境變數時，使用系統 `/etc/ssl/cert.pem` 後備；保留憑證、主機名稱驗證與 HTTP/1.1 ALPN。
- 模型／辭典／GPU 元件下載，以及公開 HTTPS 翻譯與 Ollama 連線共用此設定；遠端配對的私有 TLS 信任設定不變。
- 新增 `tls` 錯誤碼，包含包裝例外與遠端轉送；13 種語言顯示安全連線提示，原始錯誤保留在詳細資料。
- 先新增失敗測試，再修正；覆蓋 CA 路徑／覆寫／載入失敗、連線建立失敗、例外成因、舊版文字後備與 DNS 誤判。

| 必要檢查 | 結果 |
|---|---|
| `uv run python -m unittest discover -s tests` | 2247 個，OK（skipped=1）；唯一略過為既有 `test_private_key_is_readable_only_by_the_owner`，原因 `POSIX file modes` |
| `uv run ruff check` | 通過 |
| `uv run ruff format --check src tests scripts` | 通過，210 檔 |
| `uv run python scripts/sync_version.py check` | 通過，全部 0.5.0 |
| `npx tsc --noEmit` | 通過 |
| `npx vitest run`（PowerShell） | 65 檔／1978 個通過 |
| `npm run build` | 通過，最終 Tauri 建置的 beforeBuild 再次通過 |
| `cargo fmt --check` | 通過 |
| `cargo clippy --all-targets -- -D warnings` | 通過 |
| `cargo test` | 133 個通過 |
| `npx tauri build --no-bundle` | 通過，最終執行檔 `app/src-tauri/target/release/kikitori-app.exe` |

**正式版 UI 驗證**：使用 `experiments/ui-audit/lib.mjs`，獨立設定與 WebView profile，`KIKITORI_ENGINE_FAKE=1`。向假模型 `fake-broken` 注入合成 TLS 失敗事件，在繁中、日文、英文各檢查提示與詳細資料收合／展開；正文不混入原始例外，展開後保留完整原文，無橫向溢出、無 JavaScript 錯誤。實際啟動正式版並操作截圖，不使用 GPU，也沒有真實下載模型。

證據在 `experiments/ui-audit/results/tls-20261202-v5/`（本機忽略檔案）：

- `check.json`：三語檢查全部通過、`errors: []`。
- `01-zh-TW-tls-message.png`、`02-zh-TW-tls-details.png`：繁中收合／展開。
- `03-ja-tls-message.png`、`04-ja-tls-details.png`：日文收合／展開。
- `05-en-tls-message.png`、`06-en-tls-details.png`：英文收合／展開。
- `python-tests/python-full.log`：完整 Python 測試紀錄。

上述截圖已目視檢查；驗證腳本在 `experiments/ui-audit/results/tls-20261202/verify.mjs`。建置產生的 autogenerated permissions 純換行差異已依專案規則還原。

**仍待 Mac 驗收**：目前沒有可操作的 Mac，也沒有 v0.5.0 下載失敗「詳細資料」原文，因此尚未證實實際根因。後續須記錄 macOS 版本與安裝位置，重新打包含新 Python 引擎的完整 app、安裝到「應用程式」，再實際下載 tiny、base。未完成前，不宣稱 Mac 下載已恢復，也不開始 0.5.1 發布準備。Mac 全面驗收及日文直播翻譯研究依原定順序接續。

## 2026-12-02：通用快速測試啟動器

使用者改採原始碼測試，要求免記指令的通用 script。新增根目錄 `quick-test.command`／`quick-test.cmd` 與標準庫互動選單 `scripts/quick_test.py`，操作方式在 `QUICK-TEST.md`。選 1 啟動真實原始碼引擎，選 2 重新打包並冒煙測試後啟動 frozen 引擎，選 3 檢查開發工具；均不需升版。

**實際驗證**

- Windows 入口從其他資料夾啟動，選 3／0 成功；未因工作目錄錯誤而找不到專案。
- 選 1 的完整流程通過：`uv sync --locked`、`npm ci`、Tauri 開發介面；引擎 `phase=ready`、`source=dev_uv`、真實模型清單。
- 選 2 的完整流程通過：Python 引擎重新打包（189.7 MB）、self-check 與協定冒煙測試、Tauri 開發介面；引擎 `phase=ready`、`source=env`，命令指向本次 `dist/kikitori-engine/kikitori-engine.exe`，真實模型清單。
- 兩個測試 app 均正常結束；未開始錄音、推論或模型下載。證據：`build/quick-test/source-audit.json/png`、`frozen-audit.json/png`。
- 首次 Windows 實測遇到 WebView2 資料夾與已開啟 app 衝突；新增失敗測試後改用各模式專屬 profile，重測通過。全域快速鍵仍會與另一個已開啟 app 衝突，操作說明建議先關閉既有 app，不強制關閉使用者行程。
- 新工具 26 個測試通過，涵蓋缺工具、準備／建置失敗、含空白路徑、假模式與 CA／代理環境、菜單返回、真實子行程退出／逾時、清理失敗與 profile 隔離。
- 最後兩個清理回歸修正後重跑完整 Python：2273 個，OK（既有 POSIX 權限測試在 Windows 略過 1 個）；紀錄在 `build/quick-test/python-final.log`。
- TypeScript、Vitest（65 檔／1978 個）、前端 build、Rust fmt／Clippy／133 個測試通過；Ruff 與 212 檔格式檢查通過，版本一致性維持 0.5.0。

**交付**：`dist/kikitori-quick-test-20261202.zip` 由工作區當前內容建立，包含未提交的 HTTPS 修正與啟動器；排除環境、秘密檔與本機輸出，Mac 入口保存 Unix `100755`。ZIP 可直接傳到 Mac 解壓後選 2；它是原始碼測試包，仍需 uv、Node、Rust 與平台編譯工具，缺少時提供官方安裝連結。

ZIP 完整性、入口與工作區內容一致、LF 與 `100755` metadata 均驗證通過；941 個檔案、約 12.2 MB。另外實際解壓到含空白的路徑並執行 Windows 入口，環境檢查與離開均通過。彙整在 `build/quick-test/source-archive.json`。

**限制**：Mac Finder 與 Mac 真實下載尚未實測；選 2 是開發介面＋frozen 引擎，不能替代完整 `.app` 安裝驗收。版本未改，未 commit／push，未新增依賴或修改 CI。
