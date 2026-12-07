# HTTPS 信任來源修復：實作計畫與任務

> 2026-12-02：使用者確認「照你建議的做」，採 `docs/specs/https-trust.md` 的 A 方案。不新增依賴、不升版；Mac 實機證據仍待取得。既有 `plan.md`／`todo.md` 保存其他工作的歷史，本次獨立追蹤。

## 依賴與分工

共用 `kikitori.https.create_https_context()` → 三處公開 HTTPS 接線。`tls` 事件契約已在規格定義，Python 分類／轉送與前端可平行開發，完成後一起驗證。

| 任務 | 驗收條件 | 驗證 | 主要檔案 |
|---|---|---|---|
| T1 共用 context | 只有 macOS 缺預設 CA 且無明確覆寫時使用後備；保留驗證、ALPN與錯誤 | `uv run python -m unittest discover -s tests -p test_https.py`，先 RED 後 GREEN | `src/kikitori/https.py`、`tests/test_https.py` |
| T2 下載器接線 | 四種檔案下載共用後備；HTTP、轉址、取消與續傳不變 | `uv run python -m unittest discover -s tests -p test_asr_download.py` | `asr/download.py`、對應測試 |
| T3 翻譯與 Ollama | 探測與翻譯使用同一 context；建立／握手錯誤按原契約回報且保留成因 | `uv run python -m unittest discover -s tests -p test_hardware_*.py`、`uv run python -m unittest discover -s tests -p test_translate_client.py` | `hardware/translation_server.py`、`hardware/ollama.py`、`translate/client.py`、各測試 |
| T4 TLS 分類 | 直接與包裝 TLS 可辨識；循環有界、優先序不變 | `uv run python -m unittest discover -s tests -p test_engine_download_errors.py` | `engine/download_errors.py`、對應測試 |
| T5 遠端轉送 | tls 不被降為 other；協定格式不變 | `uv run python -m unittest discover -s tests -p test_remote_*.py` | `remote/protocol.py`、遠端測試、Rust 協定註解 |
| T6 前端提示 | 明確碼／舊版後備、兩種 parser 正常；正文不顯示 raw error | app 下 `npx vitest run src/lib/download-error.test.ts src/lib/validate.test.ts src/lib/remote.test.ts` | `download-error.ts`、三份測試 |
| T7 語系 | 13 種語言自然翻譯同一說明，鍵與佔位符一致 | app 下 `npx vitest run src/locales/locales.test.ts` | locales（依語系分批，各批不超過五檔） |
| T8 驗證與文件 | 必要檢查、正式版 UI 截圖；Mac 未驗不標通過 | AGENTS.md 全部指令、ui-audit | specs、進度、驗收報告 |

## 狀態

- [x] T1 共用 context（RED／GREEN）
- [x] T2 下載器接線（RED／GREEN）
- [x] T3 翻譯與 Ollama（RED／GREEN）
- [x] T4 TLS 分類（RED／GREEN）
- [x] T5 遠端轉送（RED／GREEN）
- [x] T6 前端提示（RED／GREEN）
- [x] T7 全部語系
- [x] 檢查點：各部分整合與程式審查
- [x] T8 Windows 全部必要檢查及正式版 UI 驗證、規格同步
- [ ] Mac 安裝版 tiny／base 下載驗收（需要 Mac）

## 驗證結果（2026-12-02）

- Python 2247 個測試通過（既有 Windows 不適用的 POSIX 權限測試略過 1 個）；Ruff、格式、版本一致性通過。
- TypeScript 通過；Vitest 65 檔／1978 個通過；前端正式版建置通過。
- Rust fmt、Clippy 通過；133 個測試通過；`npx tauri build --no-bundle` 通過。
- 正式版 UI 使用假引擎；繁中、日文、英文的 TLS 提示與詳細資料操作通過，六張截圖、無 JavaScript 錯誤。證據：`experiments/ui-audit/results/tls-20261202-v5/`。
- 審查發現舊版文字後備會將 DNS 錯誤中的 `tls:443`／`ssl:443` 誤判為 TLS；已先新增失敗測試，再縮小比對範圍，完整前端檢查與正式版建置重跑通過。
- 規格與 ADR 0008、進度及驗收報告已同步；版本維持 0.5.0。

## 風險與界線

- 模擬預設 CA 缺失可驗證程式行為，不能取代 Mac 根因與實機驗收。
- 配對 TLS／mTLS 保持原信任來源；不全域注入 SSL。
- 測試暫存目錄存取問題已透過工作區暫存位置與核准的沙箱外執行解決；沒有新增略過或刪除外部殘留檔。本輪暫存與完整 Python 測試紀錄保存在上述證據目錄的 `python-tests/`。
- 不修改 CI、依賴、版本。使用者後續要求可直接 clone，授權提交並推送到測試分支 `fix/macos-https-quick-test`；不合併 main 或發布版本。0.5.1 仍等使用者確認。
