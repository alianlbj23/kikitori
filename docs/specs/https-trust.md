# 規格：macOS 下載失敗與公開 HTTPS 信任來源

> 狀態：使用者於 2026-12-02 確認採 A 方案；實作、Windows 全部必要檢查與正式版 UI 驗證完成，Mac 安裝版下載仍待驗。計畫與驗證狀態見 `tasks/https-trust.md`。
> 基準：`main`，`958e2c7`，v0.5.0。本輪實際環境是 Windows、Python 3.12.15；沒有可操作的 Mac，也尚未取得 Mac 錯誤原文。
> 本規格只處理交接的工作一。Mac 全面驗收接續進行；0.5.1 與日文直播翻譯研究仍依使用者指定順序與確認條件啟動。

## 目標與待證實條件

修復已安裝 macOS app 無法下載模型的問題，並使 TLS／憑證錯誤有正確的白話提示。完成標準包含重新打包、安裝到「應用程式」後，真實下載 tiny、base 成功。

目前只能確認錯誤分類缺口，不能宣稱 Mac 的實際根因已找到。先取得 v0.5.0 下載失敗的「詳細資料」、macOS 版本與 app 安裝位置；若原文不是 TLS 錯誤，應依證據修訂本草案。即使出現 `CERTIFICATE_VERIFY_FAILED`，仍需區分 CA 缺失、系統時間、代理憑證或伺服器憑證問題。

## 修正前已確認的證據

| 項目 | 證據與限制 |
|---|---|
| ASR 下載依賴預設 TLS context | `src/kikitori/asr/download.py` 的 `UrllibFetcher` 沒有指定 `HTTPSHandler(context=...)`；振假名、說話者模型與 GPU 元件也使用此下載器 |
| TLS 被誤分成網路或其他錯誤 | 記憶體內重現：直接 `SSLCertVerificationError`／`SSLError` → `other`；`URLError(cert_error)` 及外包 `ModelDownloadError` → `network` |
| 例外遍歷有缺口 | `engine/download_errors.py` 只走 `__cause__`／`__context__`，沒有走型別為例外的 `URLError.reason` |
| HTTPS Ollama 遺失成因 | `hardware/ollama.py` 的 `_connect()` 把最後一個例外轉為文字；假的連線拋憑證錯誤時，最後的 `OllamaUnreachableError` 沒有 cause/context，分類為 `network` |
| context 建立成功不等於 CA 可用 | 在 Windows 將 `load_default_certs()` 替換成不載入憑證的假函式，`create_default_context()` 仍成功，CA 數為 0，驗證與主機名稱檢查仍開啟；這是模擬，並非 Mac 量測 |
| 現有冒煙測試不足以驗證下載 | `packaging/engine/entry.py` 的 self-check 沒有真實 HTTPS 檢查；打包引擎也不是 Python CLI，不接受 `-c` |

Python 官方說明：[`URLError.reason` 可為另一個例外](https://docs.python.org/3.12/library/urllib.error.html#urllib.error.URLError)；[預設憑證搜尋找不到憑證時不一定回報錯誤](https://docs.python.org/3.12/library/ssl.html#ssl.SSLContext.set_default_verify_paths)。因此不能只在 `create_default_context()` 拋錯時啟用後備。

## 修法選擇

### A：不新增依賴，限定 macOS 的 CA 檔案後備（已採用）

使用者已批准先實作下列共用的公開 HTTPS context 建立函式；Mac 根因與安裝版下載驗收仍待實機證據：

1. 先建立標準庫預設 context，保留 `CERT_REQUIRED` 與主機名稱驗證。
2. 僅 macOS 考慮後備。若明確設定 `SSL_CERT_FILE`／`SSL_CERT_DIR`，尊重該設定，不偷偷改用別的信任來源；不記錄環境變數值。
3. 以 `ssl.get_default_verify_paths()` 判斷有效 `cafile`／`capath`。兩者都不存在、且沒有已載入 CA 時，才考慮系統 `/etc/ssl/cert.pem`。有有效 `capath` 時不能因載入數為 0 就判定失效，因為目錄中的憑證可能延後載入。
4. 系統 CA 檔存在時，交給 `SSLContext.load_verify_locations()` 載入。不存在時保留原有驗證，讓連線失敗並回報；載入錯誤必須保留成因並經既有錯誤通道回報，不吞例外、不改成略過驗證。
5. 自訂 context 設定 ALPN `http/1.1`，保留標準 HTTP 用戶端的協商行為。

這只修復公開 CA 檔案的尋找問題，不能視為完整使用 macOS 鑰匙圈或原生撤銷檢查。系統 CA 檔的內容與更新狀況仍影響驗證；若實際問題涉及企業代理、原生信任政策或憑證撤銷需求，改評估 B。

依據：Python 的 [預設路徑](https://docs.python.org/3.12/library/ssl.html#ssl.get_default_verify_paths)、[載入憑證與延後載入目錄](https://docs.python.org/3.12/library/ssl.html#ssl.SSLContext.load_verify_locations)、[HTTPS 自訂 context 與 ALPN](https://docs.python.org/3.12/library/http.client.html#http.client.HTTPSConnection)。

### B：新增 truststore，使用原生信任來源

需使用者另外批准正式執行依賴；候選固定版本為 `truststore==0.10.5`，授權 MIT。核准後才用 `uv add truststore==0.10.5`，並驗證 PyInstaller 打包與第三方授權收集。lock 中存在傳遞依賴不代表已批准作為直接執行依賴。

在共用函式明確建立 `truststore.SSLContext`，不全域注入 `ssl`，避免影響遠端配對憑證。macOS 透過 Security framework 使用原生信任來源；這比 A 涵蓋更廣，但增加依賴與打包驗證範圍。另一路 `certifi` 是隨套件更新的靜態 CA 包，無法等同原生信任來源，本草案不建議同時引入多套後備。

依據：[truststore 官方使用說明](https://truststore.readthedocs.io/en/latest/)、[0.10.5 版本與授權](https://pypi.org/project/truststore/0.10.5/)。

## 共用範圍與邊界

| 接入點 | 涵蓋行為 |
|---|---|
| `asr/download.py` 的 `UrllibFetcher` | ASR、振假名辭典、說話者模型、GPU 元件下載與 HTTPS 轉址 |
| `hardware/translation_server.py` 的 `default_connection()` | 翻譯服務探測與 Ollama 原生 API 的 HTTPS 連線 |
| `translate/client.py` 的 `_connect()` | HTTPS Chat Completions，包括串流／非串流 |

- 三處都使用同一個建立函式，不依賴全域 monkey patch。需涵蓋 context／connection 建立本身失敗的回報路徑。
- 保持 timeout、Range 續傳、雜湊、取消、轉址驗證與既有 HTTP localhost 行為。
- `remote/client.py`、`remote/server.py`、`remote/pair_net.py` 的配對 TLS／mTLS 信任不套入公開 CA 後備。
- Rust updater 使用另一套 TLS；Ollama 行程向 registry 下載模型也不是 Python context 能控制的連線。
- 不新增診斷命令或修改 CI；若 UI 原文不足以確認 frozen runtime 的 CA 路徑，另提出最小診斷方案。

## 錯誤事件與介面契約

- `download_progress.code` 增加 `tls`；事件形狀不變，非錯誤狀態仍為 null。
- 分類順序：`cancelled → disk_full → integrity → tls → network → other`。`SSLError` 與子類別屬 `tls`。
- 例外遍歷包含 `URLError.reason` 的例外物件，保留 cause 優先、抑制 context、循環檢查與總數上限；引擎不靠英文訊息猜測 TLS。
- Ollama 連線失敗保留原始 cause，仍關閉失敗連線，維持 timeout 與 localhost 後備。
- Python 遠端協定的允許代碼同步增加 `tls`，避免新代碼被降成 `other`；Rust 保持既有識別字格式驗證，更新契約註解。
- 前端 `DownloadErrorCode`、代碼清單、兩種進度 parser 與文字映射一併驗證。舊引擎沒有 code 時才從文字做後備，TLS 特徵先於一般網路特徵；有明確 code 時仍優先採信。
- 13 種語言新增 `download.error.tls`。繁中建議：「無法與下載網站建立安全連線。請確認電腦的日期與時間；仍失敗時，請複製『詳細資料』回報。」原文保留在詳細資料，不塞進正文。
- 舊用戶端遇到未知代碼的既有後備應維持可用；不宣稱舊用戶端也能顯示新 TLS 文案。

## 檔案位置與風格

共用函式建議放 `src/kikitori/https.py`；單元測試放 `tests/test_https.py`。下載、翻譯與 Ollama 沿用既有模組和測試，不順手重構。Python 全面型別標註與對外 docstring；例如現有連線工廠的簽章：

```python
def default_connection(
    scheme: str, host: str, port: int, timeout: float
) -> http.client.HTTPConnection:
    """建立（尚未連線的）HTTP 或 HTTPS 連線；HTTPS 驗證憑證。"""
```

實作時同步 `docs/specs/asr.md`、`translate.md`、`hardware.md`、`pipeline-engine.md`、`remote-compute.md`、`ui.md` 的相關契約。

## 測試與驗收

先新增失敗測試，再修正並驗證：

1. A 的平台／路徑矩陣：macOS 缺 CA、已有 cafile、已有 capath、明確環境覆寫、後備檔不存在／載入失敗、Windows／Linux 維持預設；驗證與主機名稱檢查不能關閉。
2. 三個真實接入點使用共用函式；測試 context 建立失敗仍符合各呼叫端的錯誤契約。不能只測 helper。
3. 直接 TLS、`URLError.reason`、ASR 包裝、Ollama 包裝、cause/context、循環、取消／磁碟不足優先；字串 reason 不誤判成 TLS。
4. 引擎事件、遠端轉送、前端兩種 parser、舊版後備、13 語系 key／佔位符。
5. 原有續傳、取消、雜湊、轉址、timeout 與 HTTP 行為回歸。
6. Windows 正式版使用假引擎注入 TLS 失敗並截圖，核對白話提示與詳細資料；不能用它替代 Mac 下載驗收。
7. Mac 重新打包引擎與完整 app，安裝到「應用程式」後下載 tiny／base。記錄系統版本、安裝路徑、錯誤／成功事件與證據，再更新 `tasks/acceptance-report.md`。

實作完成前的必要指令：

```powershell
# repo 根
uv run python -m unittest discover -s tests
uv run ruff check
uv run ruff format --check src tests scripts
uv run python scripts/sync_version.py check
# app/，Windows 使用 PowerShell
npx tsc --noEmit
npx vitest run
npm run build
npx tauri build --no-bundle
# app/src-tauri/
cargo fmt --check
cargo clippy --all-targets -- -D warnings
cargo test
```

Mac 完整 app 必須帶入新引擎與授權資源，依 `docs/specs/release-update.md` 的既有建置流程：根目錄 `uv run python packaging/engine/build.py --smoke`、準備授權資源後，在 `app/` 執行 `npx tauri build --config src-tauri/tauri.sidecar.conf.json --bundles app,dmg`。單跑未帶 sidecar config 的 `npx tauri build` 不能當作完整安裝包驗收。

2026-12-02 實作驗證：Python 2247 個測試通過（既有 POSIX 權限測試在 Windows 略過 1 個）、Vitest 65 檔／1978 個通過、Rust 133 個通過；上述型別、lint、格式、版本一致性與正式版建置全部通過。測試暫存限制在工作區，沙箱的暫存目錄權限問題改以核准的沙箱外測試執行解決，沒有刪除或跳過失敗測試。

Windows 正式版以假引擎與注入的 `tls` 事件驗證繁中、日文、英文：提示正確、詳細資料預設收合且可展開讀取原文，沒有橫向溢出或 JavaScript 錯誤。已目視檢查截圖；證據在 `experiments/ui-audit/results/tls-20261202-v5/`，完整結果見 `tasks/acceptance-report.md`。這不是 Mac 實際下載驗收；Mac 根因、重新打包及安裝後 tiny／base 下載仍未驗證。

## 執行界線與待確認事項

- 必做：依證據定根因、TDD、保留驗證與例外成因、13 語系、完整檢查、Mac 安裝版實測。
- 已確認 A；Mac 取證／操作方式仍待提供。新增依賴、診斷入口、CI 或系統變更另依使用者規則確認。
- 禁止：略過 TLS 驗證、讀出憑證或金鑰內容、讀 `.env`、擅自發布／commit／push、以模擬結果宣稱 Mac 通過。
- 仍缺：Mac「詳細資料」完整原文，以及可操作 Mac 的方式。未取得前，下載根因保持「待確認」。
- 工作一驗收回報後，等待使用者確認才準備 0.5.1；本輪不升版。
