# WP6（效能與翻譯，wp6/perf-translation，7 個 commit d0b53fc…7969b82）留給介面與收尾的事

## 設定值（介面要加）
- `asr.device` 新增 `"mps"`（Apple Metal，實驗性，只在 Apple Silicon 顯示）→ WP3 模型頁自訂組合的裝置選單。
- `translation.multi_turn`（布林，預設 false）：「多輪對話式翻譯（完整字幕）」→ WP2 設定頁翻譯區塊的進階。
- `translation.partial_prefill`（布林，預設 false）：「即時譯文沿用已穩定的開頭（僅本機 Ollama）」→ WP2 同上。
- 實測：兩者在最接近直播的 zh_speech 上沒有變好（T4 在英文完整句時品質下降），所以預設關；介面說明寫「實驗性，可能讓譯文變好或變差」。

## 新訊息碼（各語系文字；英文備援在 hardware/messages.py 與 hardware.md）→ WP3
- `asr_mps_not_apple_silicon`（error，參數 path）
- `asr_mps_experimental`（warning，參數 path）
- `asr_mps_compute_type_fallback`（warning，參數 path、compute_type）
- 既有 `asr_device_invalid` 英文改成「auto, cpu, cuda or mps」，語系同步更新；之後重跑 `app/dev/extract_message_codes.py`。

## 收尾
- `packaging/engine/license_overrides/ctranslate2/SOURCE.md` 仍寫 4.8.5 的 submodule，要依 4.9.1 重新核對並更新。
- `remove_superseded()`：新舊兩版 kikitori 輪流用會互刪衍生快取（每次重新量化）——在 release notes 或文件註明。
