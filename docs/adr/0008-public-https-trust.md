# ADR-0008：公開 HTTPS 共用信任來源，macOS 缺預設 CA 時使用系統檔案後備

## 狀態

已採用（Accepted）。使用者於 2026-12-02 確認 A 方案。Mac 根因與安裝版驗收仍待實機證據。

## 日期

2026-12-02

## 背景

使用者回報 macOS v0.5.0 下載 tiny／base 失敗，但介面顯示網路中斷。調查證實 TLS 例外被包裝後會誤分類，且三個公開 HTTPS 建立點各自使用標準庫預設信任來源。預設 CA 路徑失效是待驗假設，不能從 Windows 模擬推論 Mac 根因。

## 決策

- 以 `kikitori.https.create_https_context()` 統一下載、翻譯與服務探測的公開 HTTPS 信任規則，不新增依賴。
- 只有 macOS 無明確 CA 環境覆寫、預設 cafile／capath 均不存在且沒有載入 CA 時，才載入系統 `/etc/ssl/cert.pem`。有效 capath 可能延後載入，不因 CA 計數為零就替換。
- 始終驗證憑證與主機名稱；失敗保留成因，不全域修改 `ssl`。
- 遠端配對 TLS／mTLS 使用不同的信任契約，不套用此後備。
- 新增 `tls` 下載錯誤碼，跨引擎、遠端轉送與 13 語系介面傳遞。

## 理由

標準庫後備可處理預設路徑缺失，且不引入新的打包依賴。`truststore` 使用原生信任來源、涵蓋更廣，但需要新增依賴與原生打包驗證；`certifi` 則需要維護隨套件發布的 CA 包。使用者選擇本次先採 A。

## 影響

- 系統 CA 檔案不等於 macOS 鑰匙圈／原生撤銷政策；代理或原生信任需求應另行評估 truststore。
- Python 設定不控制 Rust updater 或 Ollama 行程到 registry 的連線。
- 規格、官方來源與驗收條件見 `docs/specs/https-trust.md`；Windows 測試與 UI 證據不能替代 Mac 安裝版下載成功。
