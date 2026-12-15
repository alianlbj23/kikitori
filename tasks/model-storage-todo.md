# 任務清單：選擇模型的存放位置

規格：`docs/specs/model-storage-location.md`。計畫：`tasks/model-storage-plan.md`。

## 階段 1：根目錄（引擎）

- [x] 任務 1：`kikitori.storage` 與設定欄位 `storage.data_dir`
  - 驗收：空字串＝現在的預設位置；自訂時根目錄是 `<dir>/kikitori`；相對路徑、控制字元、超過 1024 字元被拒。
  - 驗證：`uv run python -m unittest tests.test_storage tests.test_config_settings`
  - 檔案：`src/kikitori/storage.py`（新）、`src/kikitori/config/settings.py`、`tests/test_storage.py`（新）
- [x] 任務 2：四種下載改用 `storage.data_root()`
  - 驗收：辨識模型、說話者、振假名、GPU 元件在自訂根目錄下讀寫；沒設定時路徑與現在完全相同。
  - 驗證：相關測試＋全套 Python 測試
  - 檔案：`asr/cache.py`、`speakers/model.py`、`furigana/dictionary.py`、`hardware/gpu_runtime.py`、測試
- [x] 任務 3：根目錄不見時回報 `storage_unavailable`，不改用預設位置
  - 驗收：開始與下載回錯誤碼；`status` 帶出狀態；資料夾回來後恢復。
  - 驗證：引擎測試
  - 檔案：`storage.py`、`engine/server.py`、`hardware/messages.py`、測試

## 階段 2：檢查與搬移（引擎）

- [x] 任務 4：`storage.check`（問題碼、需要／剩餘空間、同一顆磁碟、目標已有 `kikitori`）
- [x] 任務 5：搬移工作（同磁碟改名、跨磁碟複製＋核對＋改名、寫設定後才刪舊檔、取消與失敗時完好、殘留清理）
- [x] 任務 6：引擎協定 `storage.info/check/move/cancel/reset`、事件、搬移中擋住開始與下載、錯誤碼與 13 語系引擎訊息

### 檢查點 A
- [x] 全套 Python 測試與 ruff 通過；用暫存資料夾實際搬一次真的模型檔

## 階段 3：介面

- [x] 任務 7：`tauri-plugin-dialog`（固定版本）＋權限＋`api.ts` 包裝與結果驗證
- [x] 任務 8：設定頁「儲存位置」區塊（目前位置與大小、變更、進度、改回預設、開啟資料夾、Ollama 說明）、13 語系

### 檢查點 B
- [x] app 的 typecheck／test／build、Rust fmt／clippy／test 通過；實機從 C 槽搬到另一顆磁碟後開始一場字幕
  （2026-12-15：release 版 app＋真的引擎，32 項自動檢查＋開始字幕；選資料夾對話框只驗證「打開、取消」，在對話框裡選一個資料夾留給實機手動確認）

## 階段 4：運算主機與收尾

- [x] 任務 9：主機選單「變更模型存放位置」
- [x] 任務 10：確認 NSIS 安裝資料夾頁；README（13 語系）、規格、release notes
