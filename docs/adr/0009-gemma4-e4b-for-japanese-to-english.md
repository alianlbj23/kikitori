# ADR-0009：只翻日 → 英時推薦 Gemma 4 E4B，其他方向維持 Qwen3.5

## 狀態

已採用（Accepted）。實測：`experiments/translate_eval/README.md`「2026-12-06」；調查：`reports/日文翻譯最佳模型組合.md`。

## 日期

2026-12-06

## 背景

翻譯模型的推薦順序原本只看 VRAM：可給翻譯的預算 7.5 GB 以上是 `qwen3.5:9b`，其他是 `qwen3.5:4b`，不看語言方向。2026-12 的調查找出三個新候選（Gemma 4 E4B、Hy-MT3 7B、Hy-MT3 1.8B），在 `translate_eval` 的四個資料集上和現行設定比過（RTX 5070、溫度 0、帶前文）：

| 對 `qwen3.5:9b` | 日 → 中 語音轉寫 | 日 → 中 貼文 | 日 → 英 CoVoST 2 | 日 → 英 BSD |
|---|---|---|---|---|
| Gemma 4 E4B：Δ chrF | +0.34（p = 0.123） | +3.05（p < 0.001） | +1.89（p = 0.006） | +2.90（p < 0.001） |
| Gemma 4 E4B：Δ COMET | −0.0163（p < 0.001） | +0.0004（p = 0.901） | +0.0065（p = 0.015） | +0.0053（p = 0.092） |

Hy-MT3 7B 在語音轉寫的 COMET 低 0.033（p < 0.001），1.8B 比 `qwen3.5:4b` 低 0.037（p < 0.001）。

Gemma 4 E4B 的權重檔是 6.6 GB（含音訊與視覺 encoder），純文字載入後實測佔約 4.6 GB VRAM（`num_ctx` 4096；同條件 `qwen3.5:9b` 是 6.2 GB）。thinking 預設開啟，`reasoning_effort: "none"` 可以完全關掉。

## 決策

1. **`gemma4:e4b-it-q4_K_M` 加入已知模型**（`translate/presets.py`）：提示詞格式與 Qwen 相同（generic），溫度 0、帶前文、`reasoning_effort="none"`、不送 `presence_penalty`，也就是評測的 `g4e-ctx` 設定。使用者在任何方向都可以自選。
2. **只翻「日 → 英」一個方向，且翻譯預算 7.5 GB 以上時，推薦順序改成 Gemma 4 E4B → `qwen3.5:9b` → `qwen3.5:4b`**（`RecommendationTier.pair_order`）。
3. **已經裝了 Qwen、沒裝 Gemma 的人沿用 Qwen**，只在推薦原因裡說明有更適合的模型（既有的 `translation_better_model_available`），不當成缺模型、不要求下載。兩個都沒裝時建議下載 Gemma。
4. **其他情況一律不變**：日 → 中（語音轉寫的 COMET 顯著較低）、其他語言方向（沒有量過）、口譯（兩個方向只有一個有證據）、收聽語言自動、預算不到 7.5 GB。
5. **Hy-MT3 不加入**：沒有贏過現行模型，1.8B 的 Ollama 自動範本還是壞的。

## 考慮過的替代方案

- **Gemma 4 E4B 只當自選、不改推薦**：最保守，但英文字幕的使用者拿不到實測較好的模型；推薦只在「還沒裝任何模型」或「兩個都裝了」時才改變結果，風險有限。
- **日 → 中也換成 Gemma 4 E4B**：貼文的 chrF／BLEU 顯著較高，但最接近實際用途的語音轉寫 COMET 顯著較低，兩種指標方向相反，沒有人工評分前不換。
- **預算 4.6–7.5 GB 也推薦 Gemma**：實測佔用放得下，但這個級距沒有和 `qwen3.5:4b` 直接比過延遲與 VRAM 餘裕，先不開新等級。
- **口譯的日 ↔ 英也換**：英 → 日沒有量過。

## 後果

- 推薦第一次會依語言方向不同；`recommend_translation_models()` 的 `pairs` 只有一個方向時才可能改順序。
- 字幕語言在英文與中文之間切換的人，兩個模型都裝了的話會換模型（Ollama 換模型實測 1.5–18 秒），只發生在重新開始字幕時。
- 模型頁多一個已知模型；授權條款連結用 Apache-2.0 全文網址，UI 的可開啟網址白名單同步增加（`capabilities/main.json`、`combination.ts`）。
- 依據只有自動指標（每句一份參考譯文），BSD 的 COMET 不顯著；之後的人工評分若不支持，要回頭改這份決策。
- **「日 → 中較差」只是指標上的結論。** `reports/主流研究可用技術調查 2026-12.md`（E1）引用 WMT24 Metrics 的 ja→zh 專業人評：COMET-22 的系統級差距約要 0.021，才有 80% 把握人評也判成顯著。Gemma 4 E4B 在語音轉寫的 −0.0163 沒有到這條線（門檻是在 WMT24 的系統數與文件數下估的，只能當量級參考）。所以日 → 中維持 Qwen3.5 的理由是「沒有證據顯示 Gemma 較好」，不是「Gemma 確定較差」；`translate_eval` 選單 16 的人工評分有結果後再回頭看。日 → 英 CoVoST 的 +0.0065 同樣低於這個量級，推薦它靠的是 chrF、BLEU、COMET 三個指標在兩個資料集方向一致。
- VRAM 的估計（組合檢查的 `vram_overflow`、超過預算警告、運算主機的容量）用實測的 4.6 GB（`ModelPreset.vram_gb`），不是權重檔的 6.6 GB；下載大小仍顯示 6.6 GB。其他模型沒有另外量，沿用權重檔大小。
- 只認 `gemma4:e4b-it-q4_K_M` 這個 tag。Ollama 的 `gemma4:e4b`、`gemma4:latest` 是同一份權重（2026-12-06 查 registry，model blob 相同），但名稱不同，不會被認成已安裝；這時下載推薦的 tag 不會重新傳檔。`e4b-it-qat` 是另一份量化，沒有量過。
