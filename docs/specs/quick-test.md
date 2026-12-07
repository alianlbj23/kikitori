# 規格：免記指令的快速測試啟動器

使用者於 2026-12-02 要求直接寫好通用測試 script；延伸前述 Mac 原始碼啟動流程，不升版、不改 CI 或應用程式介面。

## 行為

- repo 根目錄提供 `quick-test.command`（Mac／Linux shell）與 `quick-test.cmd`（Windows），進入同一個繁中互動選單 `scripts/quick_test.py`。
- 選 1：檢查工具、自動 `uv sync --locked` 與準備前端依賴，啟動真實原始碼引擎的 Tauri app。
- 選 2：同上，另執行 `packaging/engine/build.py --no-sidecar --smoke`，成功後讓 Tauri 開發介面連到剛建好的 frozen 引擎，供模型頁實際下載 tiny／base。這不是安裝到「應用程式」的完整 app 驗收。
- 選 3：只檢查開發工具與顯示缺少工具的官方安裝連結；選 0 離開。錯誤回選單、保留終端機訊息。
- 命令從腳本定位 repo，支援路徑空白。清除繼承的假引擎／引擎命令覆寫，保留代理與 CA 環境設定；測試使用獨立設定，Windows WebView2 profile 也依 source／frozen 分開。模型仍由使用者在模型頁操作，沿用既有快取。
- 不安裝系統工具、不讀秘密檔、不變更版本或鎖定依賴；準備／建置命令有期限，失敗即停止後續啟動。互動 app 有合理的最長執行時間，取消時清理此工具自己的子行程。
- Mac 入口使用 LF 及 executable bit；提供包含目前未提交修正的原始碼 ZIP，保留執行權限，不含 `.git`、虛擬環境、憑證／金鑰或測試輸出。

## 實作與驗證順序

1. 先寫測試：缺工具、準備失敗、含空白路徑、真實引擎覆寫、打包失敗／成功、選單錯誤與離開、timeout；執行確認失敗後實作。
2. 加入雙擊入口與使用說明，檢查 shell 語法、Windows 入口及 ZIP 權限。
3. 執行專案必要檢查並更新進度；Mac Finder 啟動與模型下載仍須實機驗證。

參考：[Tauri 開發環境](https://v2.tauri.app/start/prerequisites/)、[uv 獨立腳本](https://docs.astral.sh/uv/guides/scripts/)。腳本僅使用 Python 標準庫，沿用既有打包器與引擎環境變數契約。

## 驗證紀錄（2026-12-02）

- 新工具 26 個測試通過；清理失敗與 WebView2 profile 的回歸測試均先確認失敗再修正。
- Windows 從非 repo 目錄執行 `quick-test.cmd`，選 3／0 正常；Mac 入口的 shell 語法、LF／無 BOM 與 Git executable bit 已驗證。
- 實際執行兩種啟動流程：原始碼引擎 `source=dev_uv`、剛打包的引擎 `source=env`，均為 `phase=ready` 且有真實模型清單；正常退出，沒有開始錄音或模型下載。
- Windows 實測發現共用 WebView2 資料夾會造成啟動失敗，已分模式隔離並重測通過；另一個已安裝 app 的快速鍵衝突已寫入操作說明。
- 證據在 `build/quick-test/`：`source-audit.json/png`、`frozen-audit.json/png`；完整檢查結果見 `tasks/acceptance-report.md`。
- Mac Finder 雙擊、Mac frozen HTTPS 與完整安裝版仍待實機驗證。
