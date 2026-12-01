# ADR-0005：macOS 以 Preview 恢復發布（不公證、⌃⌥ 快速鍵、被動速度校正）

## 狀態

已採用（Accepted）。2026-12-02 使用者授權依計畫（`plan-macos.md` 與 v0.5 計畫的「修訂」一節）全部修改。

## 日期

2026-12-02

## 背景

2026-11-09 因為沒有在實機驗證過，暫停發布 macOS（`0b452c9`）。使用者要求「Mac 要跟其他版本一樣，但效能評估要先告知使用者」。CI 在 macOS runner 上的測試、打包與冒煙測試一直都有跑，但仍有幾個會讓 Mac 版直接出問題的缺口：沒有麥克風用途說明（TCC 會終止引擎）、實際最低版本是 macOS 14 卻沒有設定、`local_addresses()` 在 Mac 上每次卡約 35 秒、Apple Silicon 的辨識速度完全沒有實測。

## 決策

1. **恢復發布，標 Preview**：`release.yml` 加回 macOS、`RELEASED_PLATFORMS` 含 macos；Release 說明與 README 標「Preview：尚未在實機驗證」，寫清楚 macOS 14+、Apple Silicon、Intel 不支援、Gatekeeper 的「強制打開」與「先拖到應用程式」、8 GB／16 GB 以上的對照表。
2. **不付費簽章、不公證；hardened runtime 關閉、不加 entitlements**：ad-hoc 簽章（`signingIdentity: "-"`）＋ `hardenedRuntime: false`。沒有公證時 hardened runtime 沒有好處，開著又缺 `audio-input` entitlement 時麥克風會被拒。
3. **`minimumSystemVersion` 14.0**，`Info.plist` 放麥克風、系統聲音（預留）、區域網路的用途說明。
4. **Mac 的全域快速鍵改 ⌃⌥（Control＋Option）**，並加「關閉全域快速鍵」設定（`shortcuts.enabled`）。⌘⌥ 會從所有 App 搶走 ⌘⌥H（隱藏其他）與 Chrome 的 ⌘⌥J／⌘⌥U。
5. **效能告知用被動速度校正，不做主動測速**：每場 session 的 `rtf`／`final_busy` 依（模型, 裝置, 精度）存進設定資料夾的 `speed.json`；沒有實測就不說「順暢」，只說記憶體夠不夠；registry 的 CPU 延遲只能標「估計」。
6. **延後**：新的 CI job（macos-14 冒煙、brew／BlackHole 端到端、CI 上的速度基準）、`objc2-app-kit`（全螢幕上的字幕視窗，等實測證明需要）、`hardware.speed_probe`。

## 理由

- 實機驗證要等有 Mac 的使用者；先以 Preview 發布、清楚標示，比一直不提供更能拿到回報。
- 主動測速要先下載模型、跑 30 秒以上，而且結果受當下負載影響；實際使用的 session 本來就有 `rtf`／`final_busy`，量到的就是使用者真正的情境（含與即時路徑搶 CPU、播放影片的負載）。代價是第一次一定是「尚未實測」，所以第一次的卡片只能依記憶體下結論。
- 估計值來自一台 Ryzen，Apple Silicon 與它差多少不知道；用它說「順暢」可能誤導，用它提醒「可能很慢」則沒有壞處。

## 影響

- `docs/specs/hardware.md`「效能告知與速度校正」是介面（主線 WP3）的契約；`capture.md`「權限被拒」定義兩個新錯誤碼與系統設定頁網址；`ui.md`「全域快速鍵」定義 `shortcuts_set_enabled`。
- 舊版 B 的 `HostInfo` 沒有 `speed`、舊版介面忽略新欄位：雙向相容。
- 仍需要實機確認的項目列在 `tasks/acceptance-report.md` 的 macOS 一節。
- 長期：付費 Apple Developer ID（年費）＋公證可以一次解決 Gatekeeper、每次更新 TCC 權限可能失效、防火牆重問；由使用者決定。
