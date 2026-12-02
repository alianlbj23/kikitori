# v0.5 介面審查與改版紀錄（2026-12）

v0.5.0 改版的原始紀錄：為什麼改、改了什麼、怎麼驗收。正式的設計以 `docs/specs/ui.md`、`docs/specs/hardware.md`（效能告知）與 `docs/adr/0005`～`0007` 為準；這裡保留過程，供日後追查「當初為什麼這樣決定」。

| 檔案 | 內容 |
|---|---|
| `GUIDELINES.md` | 審查準則：Vercel Web Interface Guidelines（MIT）與 frontend-design 準則摘要，加上審查方式 |
| `findings-transcript.md` | 字幕頁與一場字幕的生命週期（T1–T20） |
| `findings-rail.md` | 左側欄與頂端模式列（R1–R15） |
| `findings-models.md` | 模型頁（M1–M16） |
| `findings-settings.md` | 設定頁與配對對話框（S1–S13） |
| `findings-crosscutting.md` | 鍵盤、對比、寬度、長文字、動畫、無障礙、字幕視窗（X-01–X-18） |
| `plan-macos.md` | macOS 支援調查與計畫 |
| `PLAN.md` | 修改計畫；「修訂」一節是 Fable 5.2 審查後採納的決策（與前文衝突時以修訂為準） |
| `wp0-notes.md` | WP0 共用基礎的 API、用語、對比數值、提醒呼叫端盤點 |
| `wp5-handoff.md`、`wp6-handoff.md` | macOS 後端與效能翻譯留給介面的交接 |
| `verify-report.md` | 以正式版逐項驗收的結果（之後的最後修正見 `tasks/progress.md` 2026-12-02） |

文中的 `results/…`、`*.mjs` 指當時的暫存截圖與操作腳本，沒有放進 repo。效能與翻譯的技術調查在 `reports/效能與翻譯改進調查 2026-12.md`。
