# 快速測試 kikitori

不必記指令，也不必升版。取得**包含這次修正的完整原始碼資料夾**後，先解壓縮，再開啟：

| 平台 | 開啟檔案 |
|---|---|
| Mac | 雙擊根目錄的 `quick-test.command` |
| Windows | 雙擊根目錄的 `quick-test.cmd` |
| Linux | 終端機執行 `sh quick-test.command`；是否能雙擊取決於檔案管理員 |

## 選單怎麼選

- **1：原始碼版**。自動準備專案依賴並開啟 app，使用真實引擎。
- **2：打包引擎版**。先重新打包 Python 引擎並做冒煙測試，再開啟 app。要驗證這次 Mac 憑證／模型下載問題，優先選這個。
- **3：檢查環境**。列出缺少的開發工具與官方安裝說明。
- **0：離開**。

第一次會下載既有的 Python／前端依賴並編譯；請保留終端機視窗。每次選 1／2 都會同步依賴並重建 `app/node_modules`，請先關閉其他開發測試。也建議先關閉已安裝的 kikitori，避免兩個 app 同時註冊全域快速鍵。關閉測試 app 後會回到選單；失敗訊息也會留在視窗裡。

## 測試語音辨識模型下載

1. 選 2，等待 app 開啟。
2. 進入「模型」，下載 **tiny**、**base**。
3. 記錄是否下載完成；失敗時展開「詳細資料」，複製原文回報。

兩種模式各使用 `build/quick-test/` 下的獨立設定；Windows 的 WebView2 資料夾也分開。模型沿用電腦原本的快取。若已顯示「已下載」，代表命中快取，不能當作本次網路下載成功；工具不會自動刪除既有模型。測試下載不需要先安裝 Ollama，也不需要開始錄音。

選 2 是**開發介面＋重新打包的真實引擎**，可測打包 Python 的 HTTPS 行為；完整安裝版的權限、Gatekeeper、更新等仍須另外驗收。

## 測試 Ollama 翻譯模型下載

先確認 Mac 的 Ollama 正在執行，再到 kikitori 的「模型」下載 Qwen。最新版測試分支包含 Ollama 整體進度格式的修正（`7942412`）；觀察已下載容量／百分比是否增加，以及最後是否完成。若仍卡住，記錄完整模型名稱、Ollama 版本與畫面狀態／錯誤詳細資料。

平時修改程式可選 1 反覆測試；要確認修正已進入打包引擎，更新原始碼後再選 2。

## 第一次缺少開發工具

工具會檢查環境並顯示缺少的項目，不會自行安裝系統工具或修改系統設定。依畫面提供的官方連結完成安裝後，重新雙擊入口即可：

- [uv 安裝說明](https://docs.astral.sh/uv/getting-started/installation/)：管理 Python 與專案依賴；不必另外記住 Python 啟動指令。
- [Node.js](https://nodejs.org/en/download)：包含 npm；建議使用 Node 24 LTS。
- [Rust](https://www.rust-lang.org/tools/install)：包含 cargo 與 rustc。
- [Tauri 平台需求](https://v2.tauri.app/start/prerequisites/)：Mac 需要 Xcode Command Line Tools；Windows 需要 C++ 建置工具；Linux 需要 WebKitGTK 等系統套件。

Mac 使用 Apple Silicon（M1 以上）、macOS 14 以上。若 macOS 阻擋下載的腳本，依「系統設定 → 隱私權與安全性」顯示的選項允許開啟；工具不會關閉系統安全檢查。

## 原始碼來源

本次修正與啟動器的測試分支是 **`fix/macos-https-quick-test`**；在 GitHub 或 GitHub Desktop 選取此分支。使用 Git 時只需第一次 clone：

```bash
git clone --branch fix/macos-https-quick-test https://github.com/alianlbj23/kikitori.git
```

之後有新修正時，在 GitHub Desktop 的此分支按 Fetch／Pull，再雙擊 repo 根目錄的啟動檔；腳本不會自動更新 Git 原始碼。尚未合併前，直接 clone 預設 `main` 不會取得本次修正。

先前提供的 `kikitori-quick-test-20261202.zip` 不含後續的 Ollama 進度修正，請改用最新測試分支。請不要只複製啟動腳本，也不要從壓縮檔內直接執行。Mac 接續優化的交接資訊在 `docs/handoff/codex-2026-12.md`。

Mac `.command` 必須保有執行權限。Git 分支與測試 ZIP 都保留 `100755`。若某個解壓工具遺失權限，可在 Terminal 的「Shell → 新增指令」輸入 `/bin/sh `，將 `quick-test.command` 拖入後按 Return；之後的操作仍由選單處理。
