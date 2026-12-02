# WP5（macOS 後端，commit ffc9a67 於 wp5/macos，將合併進 feat/ux-perf-mac）留給介面的事

## 契約
- `docs/specs/hardware.md`「效能告知與速度校正」：原則、`speed.json`、`speed` 欄位形狀、`speed_fit` 門檻（與 load.ts 相同）、何時更新、標籤規則、四個流程（首次卡片一句結論＋一顆主要按鈕＋「詳細」、模型頁「實測速度」、開始前確認條件、執行中負荷區塊一行連結）、zh-TW／en locale 字串清單。
- 其他已更新：capture.md「權限被拒」、ui.md「全域快速鍵」、compute-capacity.md、pipeline-engine.md、ADR-0005。

## WP3（模型頁）
- 實作 hardware.md 那一節：標籤、首次卡片、模型頁、開始前確認、執行中一行連結；補 locale。
- `format.ts` STATUS_CODE 加 `screen_recording_permission_denied`、`microphone_permission_denied`＋「打開系統設定」按鈕（網址表 `MACOS_PRIVACY_SETTINGS_URLS`，opener 允許清單已加）。
- 加入 `engine.apple_low_memory`、`engine.apple_low_memory_translation` 後重跑 `app/dev/extract_message_codes.py`。
- `remote.ts` parseHostInfo 補 `speed` 欄位（A 端 Python 已驗證）。
- Mac 的「關於」頁標 Preview（尚未在實機驗證）＋「複製診斷資訊」。
- README 寫了「第一次使用後顯示實測速度」，要 WP3 做完才成真。

## WP2（設定頁）
- 「使用全域快速鍵」開關：讀到設定後呼叫一次 `shortcuts_set_enabled`；切換時 `settings.set`（`shortcuts.enabled`）再呼叫。
- `shortcuts_enabled=false` 時顯示「已關閉」，不要顯示「被其他程式占用」（OverlaySnapshot.shortcuts_enabled）。

## T6（字幕頁快捷鍵說明，WP1d）
- Mac 顯示 ⌃⌥K（keys 字串 `Control+Alt+K`）；Windows／Linux Ctrl+Alt。

## 實機未驗證清單：`tasks/acceptance-report.md`（WP5 已寫）。
