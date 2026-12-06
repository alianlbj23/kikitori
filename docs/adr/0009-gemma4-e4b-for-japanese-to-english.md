# ADR-0009：Gemma 4 E4B 加入已知模型，但不列入推薦

## 狀態

已採用（Accepted），同一天修訂過一次：原本的決策 2、3（只翻日 → 英時推薦 Gemma 4 E4B）在 MetricX-24 的結果出來後撤回，見「修訂」。實測：`experiments/translate_eval/README.md`「2026-12-06」；調查：`reports/日文翻譯最佳模型組合.md`。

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
2. **推薦順序不變**：每個 VRAM 等級都只推薦 Qwen3.5，不看語言方向；Gemma 4 E4B 裝了也不會被推薦，也不提示它「更適合」。
3. **Hy-MT3 7B 也加入已知模型、同樣不列入推薦**（2026-12-06 稍晚加入；第一版寫的是「不加入」）：補算 XCOMET-XL、CometKiwi 並在 kikitori 自己的辨識輸出上重比之後，它和 `qwen3.5:9b` 同級（XCOMET、CometKiwi 略偏向它，MetricX 略偏向 Qwen，LLM 盲評打平），授權是 Apache-2.0，所以讓使用者可以自選。提示詞用新的 `hunyuan_mt3` 格式（帶前文時用官方的背景信息範本），就是評測的 `hy3-7-bg`。**1.8B 不加入**：Ollama 自動產生的範本是壞的，品質也顯著低於 `qwen3.5:4b`。

## 修訂（2026-12-06）：撤回「只翻日 → 英時推薦 Gemma」

第一版的決策 2、3 是：只翻日 → 英且翻譯預算 7.5 GB 以上時，推薦順序改成 Gemma 4 E4B → `qwen3.5:9b` → `qwen3.5:4b`；已裝 Qwen 的人沿用 Qwen 並提示有更適合的模型。依據是上表：chrF、BLEU、COMET-22 在兩個日 → 英資料集方向一致。

之後照 `reports/主流研究可用技術調查 2026-12.md`（E1）加了 MetricX-24（`google/metricx-24-hybrid-xl-v2p6`，WMT24 Metrics 與人評吻合度第一群；0–25，越低越好）重新計分，同樣的輸出、同樣的 paired bootstrap：

| Gemma 4 E4B 對 `qwen3.5:9b`（Δ MetricX，負的是 Gemma 較好） | 有參考譯文 | 無參考譯文（QE） |
|---|---|---|
| 日 → 英 CoVoST 2（400 句） | −0.062（p = 0.195） | +0.022（p = 0.469） |
| 日 → 英 BSD（311 句） | +0.022（p = 0.721） | +0.100（p = 0.029，較差） |
| 日 → 中 貼文（311 句） | +0.239（p = 0.005，較差） | +0.297（p < 0.001，較差） |
| 日 → 中 語音轉寫（59 篇） | —（沒有逐片段參考譯文） | +0.271（p < 0.001，較差） |

日 → 英：MetricX-24 看不出 Gemma 較好，BSD 的 QE 還略差。原本的優勢集中在 chrF／BLEU（字面重疊），COMET-22 的差距（+0.0065、+0.0053）本來就低於 WMT24 估的人評可辨門檻（約 0.021）。和人評較吻合的指標不支持，就沒有理由讓推薦依語言方向分歧，所以撤回，程式碼的 `RecommendationTier.pair_order` 一併移除。日 → 中：MetricX-24 與 COMET-22 一致，Qwen3.5 9B 較好。

這次改動沒有出過版本，不需要設定遷移。要重新提出，條件是 `translate_eval` 選單 16 的人工評分顯示 Gemma 在日 → 英較好。

之後的 LLM 盲評（Claude，各 60 題，不是人評；實驗 README「LLM 評審」）：日 → 英 Gemma 對 `qwen3.5:9b` +3.2 分（0–100，p = 0.048），日 → 中 −0.8（p = 0.796）。方向偏向 Gemma 但差距小、評審是 LLM，維持撤回。

再之後補算 XCOMET-XL 與 CometKiwi-22，並在 kikitori 自己的辨識輸出（`zh_asr`，485 句）上重比：沒有任何一個自動指標顯示 Gemma 顯著優於 `qwen3.5:9b`，MetricX 與 CometKiwi 在日 → 中顯著較差，而且它漏翻較多。撤回的決定不變。同一批結果顯示 Hy-MT3 7B 與 `qwen3.5:9b` 同級（之後可考慮列為自選模型），HY-MT1.5 7B 則是自動指標排第一、LLM 評審排最後，要真人評分才能定案。

## 考慮過的替代方案

- **只翻日 → 英時推薦 Gemma 4 E4B**：第一版的決策，見「修訂」。
- **日 → 中也換成 Gemma 4 E4B**：貼文的 chrF／BLEU 顯著較高，但語音轉寫的 COMET-22 與兩個資料集的 MetricX-24 都顯著較差。
- **改推薦 Hy-MT3 7B（日 → 英）或 HY-MT1.5 7B（日 → 中）**：MetricX-24 下它們各自排第一（例如日 → 英 CoVoST 對 `qwen3.5:9b` Δ −0.158，p = 0.002；HY-MT1.5 7B 日 → 中貼文對 `qwen3.5:4b` Δ −0.685，p < 0.001）。不採用：它的前身 Hunyuan-MT 7B 在 WMT25 的自動排名幾乎每個語向都第一，人評卻明顯低於最前面的系統（`reports/效能與翻譯改進調查 2026-12.md`），自動指標可能高估這個系列；`docs/specs/vtuber-profile.md` 的人工檢視裡 HY-MT 的直播用語明顯較差；Hy-MT3 在語音轉寫的 COMET-22 顯著較低。這同樣要人工評分才能定。

## 後果

- 推薦仍然只看 VRAM，不看語言方向。
- 模型頁多一個已知模型；授權條款連結用 Apache-2.0 全文網址，UI 的可開啟網址白名單同步增加（`capabilities/main.json`、`combination.ts`）。
- 依據只有自動指標（每句一份參考譯文），而且指標之間不一致；人工評分有結果後要回頭看這份決策。
- **「日 → 中較差」只是指標上的結論。** `reports/主流研究可用技術調查 2026-12.md`（E1）引用 WMT24 Metrics 的 ja→zh 專業人評：COMET-22 的系統級差距約要 0.021，才有 80% 把握人評也判成顯著。Gemma 4 E4B 在語音轉寫的 −0.0163 沒有到這條線（門檻是在 WMT24 的系統數與文件數下估的，只能當量級參考）。所以日 → 中維持 Qwen3.5 的理由是「沒有證據顯示 Gemma 較好」，不是「Gemma 確定較差」；`translate_eval` 選單 16 的人工評分有結果後再回頭看。日 → 英 CoVoST 的 +0.0065 同樣低於這個量級。
- VRAM 的估計（組合檢查的 `vram_overflow`、超過預算警告、運算主機的容量）用實測的 4.6 GB（`ModelPreset.vram_gb`），不是權重檔的 6.6 GB；下載大小仍顯示 6.6 GB。其他模型沒有另外量，沿用權重檔大小。
- 只認 `gemma4:e4b-it-q4_K_M` 這個 tag。Ollama 的 `gemma4:e4b`、`gemma4:latest` 是同一份權重（2026-12-06 查 registry，model blob 相同），但名稱不同，不會被認成已安裝；這時下載推薦的 tag 不會重新傳檔。`e4b-it-qat` 是另一份量化，沒有量過。
