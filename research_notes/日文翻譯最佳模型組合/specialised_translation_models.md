# 翻譯專用與日文專用開放權重模型：日→繁中／英／簡中／韓（截至 2026-12-06）

> 調查日期：2026-12-06。前一份筆記（2026-11-05，`research_notes/VTuber 直播模型選型調查/translation_models.md`）已涵蓋的內容（WMT25 人評、HY-MT1.5 技術報告、TranslateGemma 技術報告、Seed-X 論文、量化研究）不重複，這裡只寫**新增或當時未定**的事項。
> 標記：**[自報]**＝開發者自己的 model card／論文／新聞稿；**[獨立]**＝第三方評測；**[二手]**＝新聞或彙整站，未對照原始來源；**[未驗證]**＝只有搜尋摘要，沒有讀到原頁。
> 重要提醒：本次所有數字都**沒有** ja→zh-Hant 的評測；沒有任何一個模型有「日文口語／直播」專門評測。

---

## Q1. 翻譯專用模型：品質、語言對、大小、GGUF／Ollama tag、prompt、授權

### Takeaway
自上次調查後最大的變化是 **Tencent 連出兩代：Hy-MT2（2026-05-21）與 Hy-MT3（2026-11-24），兩者在 Hugging Face 都標 `apache-2.0`，官方提供 GGUF，並直接支援 Japanese、Traditional Chinese、Korean**；這消除了 Hunyuan 舊授權的地區限制問題，使 Hy-MT3-7B（Q4_K_M 5.15 GB）與 Hy-MT3-1.8B（Q4_K_M 1.35 GB）成為最符合 kikitori 條件的翻譯專用候選，但其品質證據全為自報、且沒有日文單獨分數。其他新模型（PLaMo 3 Translate、CAT-Translate、LFM2-ENJP-MT）只做日英或授權有門檻；Qwen-MT 仍是 API 專用。

### Cited Findings

**Tencent Hy-MT2（2026-05-21）**
- 2026-05-21 開源 Hy-MT2-1.8B、Hy-MT2-7B、Hy-MT2-30B-A3B（MoE）與 IFMTBench；另有 FP8、GGUF、1.8B 的 2-bit 與 1.25-bit GGUF（1.25-bit 約 440 MB）[自報] — [Hy-MT2 README](https://raw.githubusercontent.com/Tencent-Hunyuan/Hy-MT2/HEAD/README.md)
- 語言表列 38 種（內文寫 33 種，數字不一致），包含 Japanese (ja)、Traditional Chinese (zh-Hant)、Korean (ko)、Cantonese (yue) — [Hy-MT2 README](https://raw.githubusercontent.com/Tencent-Hunyuan/Hy-MT2/HEAD/README.md)；[Hy-MT2-7B-GGUF card](https://huggingface.co/tencent/Hy-MT2-7B-GGUF)
- 官方 GGUF `tencent/Hy-MT2-7B-GGUF`：Q4_K_M 4.62 GB、Q6_K 6.16 GB、Q8_0 7.98 GB；頁面顯示 `ollama run hf.co/tencent/Hy-MT2-7B-GGUF:Q4_K_M`；架構標為 `hunyuan-dense`、8B params — [Hy-MT2-7B-GGUF card](https://huggingface.co/tencent/Hy-MT2-7B-GGUF)
- **注意**：Hy-MT2 的 README 與 GGUF 頁都寫 GGUF「依賴我們的 STQ kernel（llama.cpp PR #22836）」；這個要求是否只針對 2-bit／1.25-bit 檔、stock Ollama 能否載入 Q4_K_M，頁面沒有說清楚 — [Hy-MT2 README](https://raw.githubusercontent.com/Tencent-Hunyuan/Hy-MT2/HEAD/README.md)；[Hy-MT2-7B-GGUF card](https://huggingface.co/tencent/Hy-MT2-7B-GGUF)
- Ollama 上有社群上傳 `kaelri/hy-mt2:7b-q4_K_M`、`kaelri/hy-mt2:1.8b-q4_K_M`（約 2,075 次下載，非官方）— [Ollama kaelri/hy-mt2](https://ollama.com/kaelri/hy-mt2:7b-q4_K_M)
- 建議參數（1.8B／7B）：temperature 0.7、top_p 0.6、top_k 20、repetition_penalty 1.05；max_context 8192；沒有預設 system prompt — [Hy-MT2 README](https://raw.githubusercontent.com/Tencent-Hunyuan/Hy-MT2/HEAD/README.md)
- 技術報告（arXiv 2605.22064，2026-05）[自報，未經同儕審查] Table 2（XCOMET-XXL／CometKiwi／GEMBA ×100；欄位對應是抽取工具依內文推定的，請視為近似）：
  - Hy-MT2-7B：Flores ZH⇔XX 89.45/78.97/88.89、EN⇔XX 93.52/88.07/89.34、XX⇔XX 86.89/76.03/87.23、WMT25 63.86/71.21/82.24
  - Hy-MT2-1.8B：ZH⇔XX 84.26/76.43/82.71、EN⇔XX 90.00/85.46/84.05、WMT25 50.30/64.59/70.36
  - HY-MT1.5-7B：ZH⇔XX 86.90/79.24/84.35、WMT25 61.59/68.85/75.91
  - Gemini 3.1 Pro（thinking）：ZH⇔XX 90.30/78.96/92.14、WMT25 57.58/69.06/82.23
  - Tower-Plus-72B：ZH⇔XX 79.69/71.82/77.86、WMT25 41.00/55.54/54.85
  - TranslateGemma-27B 只在 Flores XX⇔XX 有分數：58.02/66.08/81.24
  - **沒有日文單獨分數、沒有繁中分數、沒有人評、沒有 MetricX**

  — [Hy-MT2 report (arXiv 2605.22064)](https://arxiv.org/html/2605.22064)
- IFMTBench（指令遵循：術語、格式、風格；7,344 筆；指令語言含日文、韓文）Total：Hy-MT2-1.8B 69.36、7B 83.14、30B-A3B 84.69 [自報] — [Hy-MT2 report](https://arxiv.org/html/2605.22064)
- **量化對指令遵循的影響**（IFMTBench Total）：Hy-MT2-7B BF16 83.14 → FP8 82.38 → **Q4_K_M 75.11**；Hy-MT2-1.8B 69.36 → 67.06 → 63.47 → 2-bit 58.99 [自報] — [Hy-MT2 report](https://arxiv.org/html/2605.22064)

**Tencent Hy-MT3（2026-11-24，目前最新）**
- 2026-11-24 開源 Hy-MT3-1.8B／7B／30B-A3B，各有 FP8 與 GGUF；語言從 38 種擴到 **102 種**；Traditional Chinese 的語言代碼寫作 `zh-TR`（繁体中文），Japanese `ja`、Korean `ko`、Cantonese `yue` 都在表中 [自報] — [Hy-MT3 README](https://raw.githubusercontent.com/Tencent-Hunyuan/Hy-MT3/main/README.md)
- `tencent/Hy-MT3-7B-GGUF`：授權標 `apache-2.0`；Q4_K_M **5.15 GB**、Q8_0 8.73 GB；`ollama run hf.co/tencent/Hy-MT3-7B-GGUF:Q4_K_M`；頁面**沒有**提到 STQ kernel 或特定 PR；上月下載 112,669 — [Hy-MT3-7B-GGUF card](https://huggingface.co/tencent/Hy-MT3-7B-GGUF)
- `tencent/Hy-MT3-1.8B-GGUF`：`apache-2.0`；Q4_K_M **1.35 GB**、Q8_0 1.91 GB；`ollama run hf.co/tencent/Hy-MT3-1.8B-GGUF:Q4_K_M`；max_context 8192 — [Hy-MT3-1.8B-GGUF card](https://huggingface.co/tencent/Hy-MT3-1.8B-GGUF)
- 30B-A3B 的 Q4_K_M 為 19.5 GB（超出 kikitori 的 VRAM 預算）[二手] — [AlphaSignal](https://alphasignal.ai/model/tencent-s-hy-mt3-beats-closed-source-giants-on-102-languages-locally)
- Prompt 模板（英文版）：預設「Translate the following text into `{target_lang}`. Note that you must ONLY output the translated result without any additional explanation:」；術語「Reference the following translations:」＋「`{src}` translates to `{tgt}`」；背景資訊用「[Background Information]」區塊＋「taking the provided background information into consideration」；另有 Style、Personalization、Delimiters、Structured Data 模板。建議參數同 Hy-MT2 — [Hy-MT3 README](https://raw.githubusercontent.com/Tencent-Hunyuan/Hy-MT3/main/README.md)；[Hy-MT3-7B-GGUF card](https://huggingface.co/tencent/Hy-MT3-7B-GGUF)
- 技術報告（arXiv 2611.27673，v1 2026-11-20、v2 2026-11-23）[自報，未經同儕審查]：對比 Hy-MT2，真實場景資料上誤譯 −43%、漏譯／增譯 −74%、指令遵循錯誤 −40% — [Hy-MT3 abstract](https://arxiv.org/abs/2611.27673)
- Table 2 一般翻譯平均（TransRubric／GEMBA；TransRubric 是 Tencent 同時發布的自家 rubric 評分工具）：**Hy-MT3-7B 86.12/80.39**、Hy-MT3-1.8B 75.05/71.66、Hy-MT3-30B-A3B 88.50/81.87；Hy-MT2-7B 67.10/67.29、Hy-MT2-1.8B 56.51/56.46；Gemma4-31B 75.87/75.66；Qwen-MT-Flash 67.00/69.56；Microsoft-Translator 71.09/69.91；Qwen3.8-Max 88.02/81.08；GPT-6.1-Sol（thinking）92.08/82.96 [自報] — [Hy-MT3 report](https://arxiv.org/html/2611.27673v2)
- Table 3：WildMTBench-202611 Hy-MT3-7B 89.09、1.8B 84.45；IFMTBench Total Hy-MT3-7B 83.66、1.8B 68.34 [自報] — [Hy-MT3 report](https://arxiv.org/html/2611.27673v2)
- **Q4_K_M 量化**（TransRubric 多個測試集＋IFMTBench）：Hy-MT3-7B BF16 → Q4_K_M 幾乎無損（例如 IFMTBench 83.66 → 83.34、WildMT 89.09 → 88.87）；Hy-MT3-1.8B 最多掉 2.55 點（IFMTBench 68.34 → 66.01）[自報；表頭對應不完全確定] — [Hy-MT3 report](https://arxiv.org/html/2611.27673v2)
- 報告**沒有**：日文／繁中／韓文單獨分數、TranslateGemma 與 PLaMo 的比較、語音／ASR／口語／字幕評測（只有一個口語個案的定性展示）、延遲／記憶體實測、人評（遊戲在地化除外）— [Hy-MT3 report](https://arxiv.org/html/2611.27673v2)
- 一位使用者的實測稱不同 prompt 下 102 種語言實際能完成 85–102 種 [二手，單一來源] — [MindStudio blog](https://www.mindstudio.ai/blog/hy-mt3-translation-model-local-test)（由搜尋摘要轉述，未讀原文）

**Tencent HY-MT1.5（2025-12-30）— 補充**
- 官方 GGUF `tencent/HY-MT1.5-7B-GGUF`：Q4_K_M 4.62 GB、Q6_K 6.16 GB、Q8_0 7.98 GB；`ollama run hf.co/tencent/HY-MT1.5-7B-GGUF:Q4_K_M`（上次筆記寫「沒有官方 GGUF」，現已有）— [HY-MT1.5-7B-GGUF card](https://huggingface.co/tencent/HY-MT1.5-7B-GGUF)
- 第三方評測中 HY-MT1.5 在日英表現異常低：CyberAgent 的 5 個日英 benchmark 平均 BLEU，HY-MT1.5-7B 10.56、HY-MT1.5-1.8B 14.49（TranslateGemma-12B 32.24）[CyberAgent 自家評測；分數低到可能是 prompt／輸出格式問題，原頁沒有說明] — [CAT-Translate-7b card](https://huggingface.co/cyberagent/CAT-Translate-7b)
- Xiaomi MiLMMT-46 論文（2026-02-12）的對照：WMT24++ XCOMET-XXL／COMETKiwi，HY-MT1.5-7B 85.77/82.01（31 語言子集）、TranslateGemma-12B 85.48/82.78（46 語言）、Seed-X-PPO-7B 87.71/80.91（26 語言）、Tower-Plus-9B 88.19/81.74（21 語言）、Gemma3-12B 79.28/75.17、Qwen3-14B 71.16/67.05；各模型語言子集不同，不能直接橫向比較；沒有日文單獨分數 [第三方但有自家模型利益，未經同儕審查] — [MiLMMT-46 (arXiv 2602.11961)](https://arxiv.org/html/2602.11961v1)

**Google TranslateGemma（2026-01）— 補充**
- HF 授權標籤是 `gemma`，下載需同意 Gemma Terms of Use — [translategemma-4b-it card](https://huggingface.co/google/translategemma-4b-it)
- Ollama 官方 library tag 與大小：`translategemma:4b`（= `4b-it-q4_K_M`）3.3 GB、`4b-it-q8_0` 4.9 GB、`translategemma:12b`（= `12b-it-q4_K_M`）**8.1 GB**、`12b-it-q8_0` 13 GB、`translategemma:27b` 17 GB；全部標示 Text+Image 輸入（查詢時顯示「10 months ago」）— [Ollama translategemma tags](https://ollama.com/library/translategemma/tags)
- 輸入格式：只有 user／assistant；user content 是一個含 `type`、`source_lang_code`、`target_lang_code`、`text` 的項目；語言碼可用 ISO 639-1 或帶地區的變體（如 `en-GB`）；**總輸入 context 只有 2K token**；沒有文件化的 context 或 glossary 欄位，其他 prompt 技巧「非官方」— [translategemma-4b-it card](https://huggingface.co/google/translategemma-4b-it)
- WMT24++ 55 語言平均 [自報]：MetricX 4B **5.32**、12B 3.60、27B 3.09；COMET 81.6／83.5／84.4（上次筆記推算的 4B ≈5.3 得到確認）— [translategemma-4b-it card](https://huggingface.co/google/translategemma-4b-it)
- ja→en 人評 MQM（越低越好）：TranslateGemma 27B 13.4、12B 15.7、Gemma 3 27B 11.6 —— 確認上次筆記對齊不明的三個數字，TranslateGemma 在 ja→en 比 Gemma 3 差 [自報；由搜尋摘要轉述] — [TranslateGemma Technical Report](https://arxiv.org/pdf/2601.09012)
- CyberAgent 的日英評測（BLEU，5 個 benchmark 平均）：translategemma-12b-it 32.24（Ja→En 35.81、En→Ja 28.68）、translategemma-4b-it 28.09（29.41／26.76）[第三方，但為競品自家評測] — [CAT-Translate-7b card](https://huggingface.co/cyberagent/CAT-Translate-7b)

**Alibaba Qwen-MT**
- Qwen-MT（qwen-mt-turbo／flash／plus）是由 Qwen3 微調的翻譯模型，只透過 Alibaba Cloud Model Studio API 提供；官方 blog 與文件沒有權重下載連結；本次沒有找到任何開放權重版本 — [Qwen-MT blog](https://qwenlm.github.io/blog/qwen-mt)；[Alibaba Cloud Qwen-MT 文件](https://help.aliyun.com/en/model-studio/machine-translation)
- 「權重不公開」的明確說法只出現在第三方目錄站 [二手] — [modelcompare.dev](https://modelcompare.dev/models/alibaba/mt-turbo)
- Hy-MT3 報告把 Qwen-MT-Flash 當閉源 API baseline：67.00/69.56（TransRubric／GEMBA），低於 Hy-MT3-1.8B 的 75.05/71.66 [Tencent 自報] — [Hy-MT3 report](https://arxiv.org/html/2611.27673v2)

**ByteDance Seed-X（7B）— 補充**
- 沒有 chat template，不可用 `apply_chat_template`；目標語言 tag（如 `<de>`、中文為 `zh`）要接在 prompt 末尾；不應使用多輪格式 — [Seed-X-PPO-7B card](https://huggingface.co/ByteDance-Seed/Seed-X-PPO-7B)
- 只有社群 GGUF：`mradermacher/Seed-X-PPO-7B-GGUF`（`ollama run hf.co/mradermacher/Seed-X-PPO-7B-GGUF:Q4_K_M`）、`laelhalawani/Seed-X-PPO-7B-GGUF`（Q2_K／Q4_K_M／Q8_0）；後者作者警告模型應搭配 **beam search**（llama.cpp 預設不支援），低量化＋greedy 會輸出品質差 [社群說法] — [laelhalawani/Seed-X-PPO-7B-GGUF](https://huggingface.co/laelhalawani/Seed-X-PPO-7B-GGUF)；[mradermacher/Seed-X-PPO-7B-GGUF](https://huggingface.co/mradermacher/Seed-X-PPO-7B-GGUF)

**Preferred Networks PLaMo Translate**
- **PLaMo 3 Translate**：PFN 於 2026-10-07 發表 plamo-3-translate（最大 31B，另有 8B），自家評測（PFTB、SaaS）稱 8B 版在日英／英日上高於 TranslateGemma 27B；31B 幾乎勝過所有比較對象；沒有給具體分數；自製 tokenizer 減少日文輸出 token 數 [自報，經窓の杜報導] — [窓の杜 2026-10-08](https://forest.watch.impress.co.jp/docs/news/2146581.html)
- 2026-11-05 以 open weight 釋出 0.8B／2B／8B／31B，支援 53 種語言（強項為日英），支援 context、glossary 與日文文體指定；授權為 PLaMo Community License [二手，未讀到官方 model card] — [innovatopia](https://innovatopia.jp/ai/ai-news/119896/)；[Hakky 新聞](https://book.st-hakky.com/en/news/plamo-3-translate-world-class-translation-llm)
- 二手來源稱 plamo-3-translate 的 Ollama／GGUF 發布「無法從官方資訊確認」[二手] — [Hakky 新聞](https://book.st-hakky.com/en/news/plamo-3-translate-frontier-translation-llm)
- **PLaMo 2 Translate**（10B，只做英日）：Ollama 有社群版 `mitmul/plamo-2-translate`（預設約 9.1 GB，另有 Q8_0、Q4_0 等 tag），以 system prompt 指定輸出語言；另有 `hf.co/mmnga/plamo-2-translate-gguf`（預設 Q4_K_M）；llama.cpp 需要 RoPE 修補否則可能無聲丟段落，mitmul 版聲稱已修 metadata [社群] — [Ollama mitmul/plamo-2-translate](https://www.ollama.com/mitmul/plamo-2-translate)；[scrapbox：PLaMo 翻訳をローカル ollama で動かす](https://scrapbox.io/ikr7/PLaMo_%E7%BF%BB%E8%A8%B3%E3%82%92%E3%83%AD%E3%83%BC%E3%82%AB%E3%83%AB_ollama_%E3%81%A7%E5%8B%95%E3%81%8B%E3%81%99)
- CyberAgent 評測中 plamo-2-translate 平均 BLEU 25.24（Ja→En 25.92、En→Ja 24.57），低於 translategemma-4b-it 的 28.09 [第三方競品評測] — [CAT-Translate-7b card](https://huggingface.co/cyberagent/CAT-Translate-7b)

**CyberAgent CAT-Translate（2026-06，新發現）**
- 家族 0.8B／1.4B／3.3B／7B，授權 **MIT**；只支援 Japanese⇄English；7B 基於 CyberAgent 自家模型（tag 含 mistral）；論文 arXiv 2606.21413（2026-06-19）— [CAT-Translate-7b card](https://huggingface.co/cyberagent/CAT-Translate-7b)
- Prompt：`Translate the following {src_lang} text into {tgt_lang}.\n\n{src_text}`，需套 chat template（7B 的 template 與其他尺寸不同）— [CAT-Translate-7b card](https://huggingface.co/cyberagent/CAT-Translate-7b)
- 自家評測（BSD 商務對話、Court Interpreter、JMedBench、pfmt-bench-fin-ja、WAT 2025 patent；BLEU 平均／Ja→En／En→Ja）[自報]：CAT-Translate-7B **37.68／41.06／34.31**、3.3B 36.16／37.51／34.80、1.4B 33.73／33.26／34.19、0.8B 30.42／29.71／30.68；Tower-Plus-9B 32.41／36.84／27.99；translategemma-12b 32.24；translategemma-4b 28.09；plamo-2-translate 25.24；Ministral-8B 24.12；shisa-v2.1-llama3.2-3b 14.27；gemma-2-2b-jpn-it 14.15；Qwen2.5-14B-Instruct 8.39（一般 LLM 的極低 BLEU 可能反映輸出格式而非翻譯能力，原頁未說明）— [CAT-Translate-7b card](https://huggingface.co/cyberagent/CAT-Translate-7b)
- CAT-Translate-7B 在 BSD（對話）Ja→En 33.75、En→Ja 16.29 [自報] — [CAT-Translate-7b card](https://huggingface.co/cyberagent/CAT-Translate-7b)
- GGUF：只有社群 `mradermacher/CAT-Translate-7b-i1-GGUF`；3.3B／1.4B 的 GGUF 本次沒有確認到 [未驗證] — [mixpeek 列表](https://mixpeek.com/model/mradermacher/CAT-Translate-7b-i1-GGUF)

**Liquid AI LFM2-350M-ENJP-MT**
- 0.4B 參數，只做 EN⇄JA；必須用 system prompt「Translate to Japanese.」或「Translate to English.」，否則「無法正常運作」；只適合單輪；建議 temperature 0.5、min_p 0.1、repetition_penalty 1.05；model card 沒有任何 benchmark 數字，只宣稱「與 10 倍以上大小的模型相當」[自報] — [LFM2-350M-ENJP-MT card](https://huggingface.co/LiquidAI/LFM2-350M-ENJP-MT)
- 官方 GGUF `LiquidAI/LFM2-350M-ENJP-MT-GGUF`：Q4_K_M 229 MB、Q5_K_M 260 MB、Q8_0 379 MB、F16 711 MB；`ollama run hf.co/LiquidAI/LFM2-350M-ENJP-MT-GGUF:Q4_K_M` — [LFM2-350M-ENJP-MT-GGUF card](https://huggingface.co/LiquidAI/LFM2-350M-ENJP-MT-GGUF)
- model card 自列的弱點：專業或依賴 context 的翻譯、新專有名詞、極長 context — [LFM2-350M-ENJP-MT card](https://huggingface.co/LiquidAI/LFM2-350M-ENJP-MT)
- 沒有找到 LFM2.5／LFM3 的新版日文翻譯專用模型；JP-TL-Bench 中通用的 LFM2-2.6B JA→EN 只有 3.06／10、LFM2-8B-A1B 3.37 [獨立於 Liquid，但為 Shisa.ai 自建 benchmark] — [JP-TL-Bench (arXiv 2601.00223)](https://arxiv.org/html/2601.00223)

**Unbabel Tower+**
- Tower-Plus-9B：基於 gemma-2-9b，context 8192；語言含 Japanese、Chinese (Simplified)、Chinese (Traditional)；prompt 例：「Translate the following English source text to Portuguese (Portugal):\nEnglish: Hello world!\nPortuguese (Portugal): 」— [Tower-Plus-9B card](https://huggingface.co/Unbabel/Tower-Plus-9B)
- 授權：頁首標籤 `cc-by-nc-sa-4.0`，內文寫 CC-BY-NC-4.0（兩者不一致，但都禁止商用）— [Tower-Plus-9B card](https://huggingface.co/Unbabel/Tower-Plus-9B)
- 日英表現（CyberAgent 評測）：Tower-Plus-9B 平均 BLEU 32.41，與 translategemma-12b 相當 — [CAT-Translate-7b card](https://huggingface.co/cyberagent/CAT-Translate-7b)

**Xiaomi MiLMMT-46（2026-02，新發現）**
- 基於 Gemma3 的 1B／4B／12B 翻譯模型，46 種語言，含 Japanese、Traditional Chinese (zht)、Simplified Chinese (zhs)、Cantonese；WMT24++ 上 MiLMMT-46-12B 86.68/82.87（XCOMET-XXL／COMETKiwi）對 TranslateGemma-12B 85.48/82.78、Gemini 3 Pro 86.52/82.85；論文沒有寫模型授權（基底是 Gemma3，預期受 Gemma Terms 約束）[自報，未經同儕審查] — [MiLMMT-46 (arXiv 2602.11961)](https://arxiv.org/html/2602.11961v1)

**NLLB-200／MADLAD-400**
- MADLAD-400 的社群 GGUF（3B、10B）標 `apache-2.0`；llama.cpp 的 T5 支援於 2024-07 合併，但使用者回報 Google 原始 GGUF 缺 metadata 需自行轉換；語言以 `<2xx>` tag 指定（如 `<2ja>`）— [google/madlad400-10b-mt discussion](https://huggingface.co/google/madlad400-10b-mt/discussions/3)；[thirteenbit/madlad400-10b-mt-gguf](https://huggingface.co/thirteenbit/madlad400-10b-mt-gguf)
- WMT25 主辦方紀錄 NLLB 有輸出失敗案例，且 NLLB-200 3.3B 未進入 ja→zh 人評（見前一份筆記）— [WMT25 Findings](https://aclanthology.org/2025.wmt-1.22.pdf)

### Inferences
- 以「翻譯專用＋可商用授權＋官方 GGUF＋直接支援 ja→zh-Hant／en／zh／ko＋塞得進 3–7 GB」五個條件同時成立的，目前只有 **Hy-MT3-7B（Q4_K_M 5.15 GB）、Hy-MT3-1.8B（1.35 GB）、Hy-MT2-7B（4.62 GB）**。TranslateGemma-4B 能塞進去但受 Gemma Terms；TranslateGemma-12B 的 Q4（8.1 GB）超出翻譯器預算。
- 「翻譯專用模型是否勝過 4B–12B 通用 LLM」：在自動指標上，自報資料一致顯示是（TranslateGemma 對 Gemma 3、Hy-MT 對 Gemma4-31B／Tower+、MiLMMT 對 Gemma3-12B／Qwen3-14B）；唯一的獨立人評仍是 WMT25 ja→zh（Hunyuan-MT-7B −6.1 MQM 對 Qwen3-235B −10.9）。但 (a) TranslateGemma 在 ja→en 人評退步；(b) 沒有任何對 Qwen3.5-4B 的直接比較；(c) Hy-MT3 的主要指標 TransRubric 是 Tencent 自家工具；所以 kikitori 仍需自建測試集 A/B。
- Hy-MT2→Hy-MT3 的自報差距很大（7B：67.10 → 86.12 TransRubric），若屬實則 Hy-MT2 不值得作為候選，直接評 Hy-MT3。
- Hy-MT2-7B 的 Q4_K_M 使 IFMTBench 掉 8 點（83.14 → 75.11），而 Hy-MT3-7B 的 Q4_K_M 幾乎無損；若要用術語表／context 指令，Hy-MT3 比 Hy-MT2 更適合量化部署。
- 日英專用模型（CAT-Translate、PLaMo、LFM2-ENJP）對 kikitori 的首要目標（繁中）沒有幫助；只有在「英文目標另掛一個模型」時才有意義，其中 CAT-Translate（MIT）授權最乾淨。

### Gaps
- Hy-MT3／Hy-MT2 沒有任何 ja→zh、ja→zh-Hant、ja→en、ja→ko 的單獨分數，也沒有獨立評測（WMT26 結果本次沒有查）。
- Hy-MT3 的 `hunyuan-dense` 架構在 stock Ollama（非 llama.cpp 原生）是否能直接載入，只有 HF 頁面自動產生的 `ollama run` 指令與社群上傳佐證，沒有找到官方 Ollama library 條目或實測報告。
- Hy-MT2 GGUF 的「STQ kernel（PR #22836）」要求是否影響 Q4_K_M，未能確認。
- Hy-MT3 指定繁中時應寫 `zh-TR`、「繁體中文」或「Traditional Chinese」，以及輸出是否為台灣用語，沒有資料。
- PLaMo 3 Translate 的官方 model card（確切 repo 名、是否支援中文、授權門檻、GGUF）沒有讀到；`pfnet/plamo-3-translate-8b` 這個 repo 名只來自搜尋摘要。
- TranslateGemma 是否接受 `zh-TW`／`zh-Hant` 語言碼，model card 沒有列出支援清單（上次筆記依技術報告記為支援）。
- Qwen-MT 沒有找到官方「不開放權重」的明文聲明，只有「僅 API 提供」的事實與第三方說法。
- NLLB-200 的授權（一般認知為 CC-BY-NC 4.0）本次沒有抓到可引用的原始頁面。

---

## Q2. 日文／ACG 專用模型：Sakura、VNTL、Shisa、ELYZA、Sarashina、Rakuten、CALM、lightblue、C3TR

### Takeaway
日文專用的通用模型（ELYZA、Sarashina、Rakuten、CyberAgent Mistral-Nemo、Swallow）在日英翻譯 benchmark 上**多半不如同尺寸的通用模型**，只有 Shisa v2.1（8B Apache-2.0、14B MIT）有明確的翻譯優勢，但只評了日英。ACG 專用模型中，Sakura-GalTransl（ja→簡中，內建術語表與上文）最貼近直播口語題材，但授權是 CC BY-NC-SA 4.0，不可商用；VNTL（ja→en）的排行榜自 2024–2025 年初後看不到新模型，領先者是 27B。

### Cited Findings

**JP-TL-Bench（Shisa.ai，arXiv 2601.00223，2026-01；Shisa 自建 benchmark，judge 為 gemini-2.5-flash，70 題、對 20 個 anchor 模型成對比較，0–10 的 LT 分數）**
- JA→EN Overall（≤14B）：Ministral-3-14B-Instruct-2512 **9.88**、shisa-v2.1-unphi4-14b 9.36、shisa-v2-unphi4-14b 9.17、shisa-v2.1-qwen3-8b 9.02、unsloth/phi-4 8.72、shisa-v2-llama3.1-8b 8.30、Qwen3-8B 7.94、Nemotron-Nano-12B-v2 7.49、Ministral-3-3B 7.29、shisa-v2.1-llama3.2-3b 7.09、Llama-3.1-Swallow-8B-v0.5 6.69、Qwen3-4B 5.34、ELYZA-Shortcut-1.0-Qwen-7B 5.01、sarashina2.2-3b-instruct 4.79、Llama-3.1-8B 4.70、LFM2-8B-A1B 3.37、LFM2-2.6B 3.06、cyberagent/Mistral-Nemo-Japanese-Instruct-2408 2.91、shisa-v2.1-lfm2-1.2b 1.37、RakutenAI-2.0-mini-instruct 0.23 — [JP-TL-Bench](https://arxiv.org/html/2601.00223)
- EN→JA Overall（≤14B）：shisa-v2.1-unphi4-14b 9.63、Ministral-3-14B 9.55、shisa-v2.1-qwen3-8b 9.21、Swallow-8B-v0.5 8.87、Qwen3-8B 6.72、Qwen3-4B 2.70 — [JP-TL-Bench](https://arxiv.org/html/2601.00223)
- 參考的大模型 JA→EN：Qwen3-235B 9.93、Qwen3-30B-A3B 9.77、gemma-3-27b-it 9.66、ELYZA-Shortcut-1.0-Qwen-32B 8.53 — [JP-TL-Bench](https://arxiv.org/html/2601.00223)
- 這個 benchmark **沒有**評 TranslateGemma、Hunyuan-MT、PLaMo Translate、CALM3；LFM2-350M-ENJP-MT 只出現在 COMET／rubric 對照中，沒有 LT 分數 — [JP-TL-Bench](https://arxiv.org/html/2601.00223)

**Shisa.ai shisa-v2／v2.1**
- Shisa V2.1 家族（授權／shisa-jp-tl-bench 分數）：lfm2-1.2b（LFM／3.425）、llama3.2-3b（Llama 3.2／7.886）、**qwen3-8b（Apache 2.0／8.917）**、**unphi4-14b（MIT／9.494）**、llama3.3-70b（Llama 3.3／9.551）；語言為日文與英文 [自報] — [shisa-v2.1-qwen3-8b card](https://huggingface.co/shisa-ai/shisa-v2.1-qwen3-8b)
- Shisa V2 家族聲明優先釋出各尺寸中 Apache 2.0／MIT 授權的模型；翻譯建議較低 temperature（0.2）；GGUF 多為社群 mradermacher 轉換 [自報／搜尋摘要] — [shisa.ai: shisa-v2](https://shisa.ai/posts/shisa-v2)；[shisa-v2 collection](https://huggingface.co/collections/shisa-ai/shisa-v2)
- `shisa-ai/chotto` 是 Shisa 翻譯 API 使用的模型，JP-TL-Bench 中 EN→JA 9.65、JA→EN 9.79；大小、授權、是否有開放權重都沒有公開資訊 — [Shisa 翻譯 API 文件](https://docs.shisa.ai/en/translation/)；[JP-TL-Bench](https://arxiv.org/html/2601.00223)

**SakuraLLM／Sakura-GalTransl（ja→簡中，ACG）**
- 最新版本仍是 Sakura-GalTransl-7B-v3.7（2025-08，GRPO 強化）與 14B-v3.8；本次沒有找到 2026 年的新版 — [SakuraLLM models](https://huggingface.co/SakuraLLM/models)；[Sakura-GalTransl-7B-v3.7 card](https://huggingface.co/SakuraLLM/Sakura-GalTransl-7B-v3.7)
- 只支援日文→簡體中文；架構 qwen2（v3.0 基於 Sakura-7B-Qwen2.5-v1.0）— [Sakura-GalTransl-7B-v3.7 card](https://huggingface.co/SakuraLLM/Sakura-GalTransl-7B-v3.7)
- GGUF 大小：IQ4_XS 4.25 GB、Q5_K_S 5.32 GB、Q6_K 6.34 GB（預設檔）；官方建議 6 GB VRAM 用 IQ4_XS／Q4_K、8 GB 以上用 Q6_K；temperature 0.3、top_p 0.8；每次 7–10 句 — [Sakura-GalTransl-7B-v3.7 card](https://huggingface.co/SakuraLLM/Sakura-GalTransl-7B-v3.7)
- 沒有任何量化 benchmark，全是定性說法；已知問題：需要補出原文省略內容時會出現事實錯誤或幻覺 [自報] — [Sakura-GalTransl-7B-v3.7 card](https://huggingface.co/SakuraLLM/Sakura-GalTransl-7B-v3.7)
- 授權 `cc-by-nc-sa-4.0`，明文禁止商用（付費翻譯 API、付費補丁、商業翻譯）— [Sakura-GalTransl-7B-v3.7 card](https://huggingface.co/SakuraLLM/Sakura-GalTransl-7B-v3.7)
- 較舊的 Sakura-13B-LNovel-v0.8-GGUF 頁面標為 `apache-2.0`（各版本授權不一）[搜尋摘要，未讀原頁] — [Sakura-13B-LNovel-v0.8-GGUF](https://huggingface.co/SakuraLLM/Sakura-13B-LNovel-v0.8-GGUF)

**VNTL（ja→en 視覺小說）**
- VNTL leaderboard：256 筆 ja→en 樣本，以 embedding cosine similarity 對人工參考譯文計「accuracy」，chrF 僅供參考；維護者自述結果為初步、樣本只涵蓋少數視覺小說；頁面沒有最後更新日期，表內最新的模型是 deepseek-v3-chat、grok-2-1212、phi-4（約 2024-12 至 2025 年初）— [VNTL leaderboard](https://huggingface.co/datasets/lmg-anon/vntl-leaderboard)
- 分數（accuracy／chrF）：gpt-4o-2024-05-13 0.752／0.520；deepseek-v3-chat 0.742／0.507；**vntl-gemma2-27b（Q5_K_M）0.707／0.458**；qwen-2.5-32b（Q5_K_M）0.707／0.451；**vntl-llama3-8b-v2（Q8_0）0.695／0.450**；phi-4（Q4_K_M）0.686／0.416；Mistral-Nemo-Instruct-2407 0.674／0.426；qwen-2.5-14b-instruct 0.665／0.414；vntl-gemma2-2b（Q8_0）0.657／0.391；qwen-2.5-7b-instruct（Q8_0）0.652／0.398；rakutenai-7b-instruct 0.627／0.382；gemma-2-9b-it 0.619／0.366；aya-expanse-8b 0.619／0.359；Llama-3-ELYZA-JP-8B 0.572／0.321；lightblue/qarasu-14b-chat-plus-unleashed 0.531／0.316 — [VNTL leaderboard](https://huggingface.co/datasets/lmg-anon/vntl-leaderboard)
- webbigdata/C3TR-Adapter（Q8_0）在榜上排第 22 名區段（確切分數未抽出）— [VNTL leaderboard](https://huggingface.co/datasets/lmg-anon/vntl-leaderboard)

**webbigdata C3TR-Adapter／gemma-2-2b-jpn-it-translate（日英）**
- C3TR-Adapter（基於 Gemma 2 的日英／英日 QLoRA）：adapter repo 標 `apache-2.0`，GGUF repo 標 `gemma`；GGUF 版 README 警告翻譯後容易接續幻覺輸出，需調參數 — [C3TR-Adapter](https://huggingface.co/webbigdata/C3TR-Adapter)；[C3TR-Adapter_gguf](https://huggingface.co/webbigdata/C3TR-Adapter_gguf)
- gemma-2-2b-jpn-it-translate-gguf：2B 的日英／英日專用 SLM；頁面未顯示授權欄位（基底是 Gemma，預期適用 Gemma Terms）— [gemma-2-2b-jpn-it-translate-gguf](https://huggingface.co/webbigdata/gemma-2-2b-jpn-it-translate-gguf)

### Inferences
- 「日文專用」不等於「翻譯好」：JP-TL-Bench 中 ELYZA-Shortcut-Qwen-7B（5.01）、Sarashina2.2-3B（4.79）、CyberAgent Mistral-Nemo-Japanese（2.91）、RakutenAI-2.0-mini（0.23）、Swallow-8B（6.69）在 JA→EN 都不如通用的 Qwen3-8B（7.94）；VNTL 榜上 ELYZA-JP-8B、qarasu-14b 也排在通用模型之後。這些模型不建議列為 kikitori 的翻譯候選。
- 日英方向在 ≤14B 的最強證據指向**通用模型 Ministral-3-14B（JA→EN 9.88）與 Shisa v2.1（8B Apache-2.0 9.02、14B MIT 9.36）**，而不是翻譯專用模型；但 14B 的 Q4 約 8–9 GB，超過 3–7 GB 預算，8B 級才可行。Shisa／Ministral 都沒有中文目標的評測。
- Qwen3-4B 在 JP-TL-Bench 的 JA→EN 只有 5.34（Qwen3-8B 7.94）。這是 kikitori 目前預設 qwen3.5:4b 的上一代同尺寸模型，暗示 4B 級通用模型在 ja→en 與 8B 級有明顯差距；但 Qwen3.5-4B 本身沒有被評測，不能直接套用。
- Sakura-GalTransl 的 prompt 設計（歷史翻譯＋術語表＋「聯繫上下文正確使用人稱代詞」）正對應直播短句、省略主語的問題，可作為 kikitori 設計自家 prompt 的範本；模型本身因 NC 授權不能作為預設，最多只能由使用者自行選用並標示「非商用」。
- VNTL 榜反映的是 2024 年的模型世代，對 2026 年選型的參考價值有限。

### Gaps
- CyberAgent CALM3（calm3-22b-chat）、lightblue suzume／karasu 的翻譯品質與授權，本次沒有抓到可引用的資料（只有 VNTL 榜上 qarasu-14b 一筆）；lightblue 是否有翻譯專用模型沒有查到。
- Sarashina、ELYZA、Rakuten AI 各模型的授權沒有逐一讀 model card。
- Sakura 系列沒有任何公開的量化 benchmark；也沒有 ja→繁中的版本。
- shisa-v2.1-qwen3-8b 的 GGUF repo 名稱與 Ollama tag 沒有確認（model card 只說有 11 個量化衍生）。
- 沒有任何 ACG／日文專用模型做過 ja→zh-Hant 或 ja→ko 的評測。

---

## Q3. 授權明細

### Takeaway
可商用且條款最單純的翻譯專用模型，現在是 **Hy-MT2／Hy-MT3（HF 標 apache-2.0）與 CAT-Translate（MIT，僅日英）**；Shisa v2.1 的 8B（Apache-2.0）與 14B（MIT）也乾淨。TranslateGemma 與所有 Gemma 衍生物受 Gemma Terms（可商用但有轉授義務與禁用政策）；LFM 授權有年營收 1,000 萬美元門檻；PLaMo 授權有營收門檻且商用要聯絡 PFN；Sakura 與 Tower+ 為非商用；Hunyuan-MT-7B 與 HY-MT1.5 仍是排除 EU／UK／南韓的舊社群授權。

### Cited Findings
- **Hy-MT2**：最初以 Tencent HY Community License 發布（含 MAU 超過 1 億需另行申請、香港法院管轄等條款，遭社群批評）；2026-05-27 Tencent 組織成員在 HF 討論串回覆「Tencent Hy-MT2 is now under Apache License 2.0」，model card metadata 為 `apache-2.0` — [Hy-MT2-1.8B discussion #1](https://huggingface.co/tencent/Hy-MT2-1.8B/discussions/1)；[Hy-MT2-7B-GGUF card](https://huggingface.co/tencent/Hy-MT2-7B-GGUF)
  - **矛盾來源**：Ollama 上的社群 Hy-MT2 封裝仍附「TENCENT HY COMMUNITY LICENSE AGREEMENT」文字，某鏡像的 Hy-MT2 授權把 Territory 定為全球但排除 EU（可能是改授權前的舊檔）[搜尋摘要] — [Ollama kaelri/hy-mt2 license blob](https://ollama.com/kaelri/hy-mt2:7b/blobs/a0bce86d6ad2)
- **Hy-MT3**：HF 上 `Hy-MT3-7B-GGUF`、`Hy-MT3-1.8B-GGUF` 的授權標籤為 `apache-2.0`；GitHub README 本身沒有授權聲明段落 — [Hy-MT3-7B-GGUF card](https://huggingface.co/tencent/Hy-MT3-7B-GGUF)；[Hy-MT3-1.8B-GGUF card](https://huggingface.co/tencent/Hy-MT3-1.8B-GGUF)；[Hy-MT3 README](https://raw.githubusercontent.com/Tencent-Hunyuan/Hy-MT3/main/README.md)
- **HY-MT1.5**：授權文字的鏡像把 Territory 定為「全球，但排除 EU、UK、南韓」，區域外使用視為未授權；HF 社群討論形容為「在 EU 完全不能用」；官方 GGUF 頁面沒有顯示授權標籤 [鏡像與搜尋摘要，未直接讀到官方 License 檔] — [awesome.ecosyste.ms 鏡像](https://awesome.ecosyste.ms/projects/github.com%2FTencent-Hunyuan%2FHY-MT)；[HY-MT1.5-7B-GGUF card](https://huggingface.co/tencent/HY-MT1.5-7B-GGUF)
- **TranslateGemma**：HF 標 `gemma`，須同意 Gemma Terms of Use；Ollama 的 license blob 即 Gemma Terms：再散布時必須把使用限制（3.2 節）作為可執行條款轉授、附上聲明檔；Prohibited Use Policy 以引用方式併入；fine-tune 與蒸餾模型都算 Model Derivatives；Google 不主張對輸出的權利 — [translategemma-4b-it card](https://huggingface.co/google/translategemma-4b-it)；[Ollama translategemma license blob](https://ollama.com/library/translategemma:latest/blobs/3e2c24001f9e)
- **LFM2-350M-ENJP-MT**：`lfm1.0`（LFM Open License v1.0）；以 Apache 2.0 為底，但年營收達 1,000 萬美元以上的公司不得依此授權商用，須向 Liquid AI 取得商業授權；研究與非營利使用不受門檻限制；Liquid 文件稱此授權不自動涵蓋下游客戶的商業使用 — [LFM2-350M-ENJP-MT card](https://huggingface.co/LiquidAI/LFM2-350M-ENJP-MT)；[Liquid AI model license 說明](https://docs.liquid.ai/lfm/help/model-license)；[LFM License](https://www.liquid.ai/lfm-license)
- **PLaMo 2／3 Translate**：PLaMo Community License；PLaMo 3 NICT base 的頁面寫商用請透過表單聯絡 PFN；PLaMo 2 Translate 的 Ollama 社群頁也寫商用須確認授權並聯絡開發者；10 億日圓營收門檻是否適用 PLaMo 3 Translate 未確認 — [pfnet/plamo-2-translate](https://huggingface.co/pfnet/plamo-2-translate)；[pfnet/plamo-3-nict-8b-base](https://huggingface.co/pfnet/plamo-3-nict-8b-base)；[Ollama mitmul/plamo-2-translate](https://www.ollama.com/mitmul/plamo-2-translate)
- **CAT-Translate（0.8B–7B）**：MIT — [CAT-Translate-7b card](https://huggingface.co/cyberagent/CAT-Translate-7b)
- **Shisa v2.1**：qwen3-8b 為 Apache 2.0、unphi4-14b 為 MIT、llama 系為 Llama 3.2／3.3 授權、lfm2-1.2b 為 LFM 授權 — [shisa-v2.1-qwen3-8b card](https://huggingface.co/shisa-ai/shisa-v2.1-qwen3-8b)
- **Sakura-GalTransl**：`cc-by-nc-sa-4.0`，禁止商用 — [Sakura-GalTransl-7B-v3.7 card](https://huggingface.co/SakuraLLM/Sakura-GalTransl-7B-v3.7)
- **Tower-Plus-9B**：`cc-by-nc-sa-4.0`（標籤）／CC-BY-NC-4.0（內文），非商用 — [Tower-Plus-9B card](https://huggingface.co/Unbabel/Tower-Plus-9B)
- **Seed-X**：OpenMDW — [Seed-X-PPO-7B card](https://huggingface.co/ByteDance-Seed/Seed-X-PPO-7B)
- **MADLAD-400**：社群 GGUF 標 `apache-2.0` — [thirteenbit/madlad400-10b-mt-gguf](https://huggingface.co/thirteenbit/madlad400-10b-mt-gguf)
- **C3TR-Adapter**：adapter 標 apache-2.0，但 GGUF（含 Gemma 基底權重）標 `gemma` — [C3TR-Adapter](https://huggingface.co/webbigdata/C3TR-Adapter)；[C3TR-Adapter_gguf](https://huggingface.co/webbigdata/C3TR-Adapter_gguf)

### Inferences
- 對「MIT app 依使用者要求下載模型」的情境，分級如下（推論，非法律意見）：
  - **可直接列為預設**：Hy-MT3／Hy-MT2（apache-2.0，以官方 HF repo 為準）、CAT-Translate（MIT）、Shisa v2.1 qwen3-8b（Apache-2.0）、Qwen3.5（Apache-2.0）、MADLAD-400（Apache-2.0）。
  - **可選用但要顯示條款提示**：TranslateGemma／MiLMMT／C3TR GGUF（Gemma Terms；app 不隨附權重、由使用者自行 pull，可降低再散布義務，但建議仍顯示連結）；Seed-X（OpenMDW，寬鬆但少見）。
  - **需標示限制**：LFM2-ENJP-MT（營收 ≥ 1,000 萬美元不可商用）、PLaMo（商用須聯絡 PFN）、HY-MT1.5 與 Hunyuan-MT-7B（EU／UK／KR 排除）。
  - **不可作為預設、只能標「非商用」**：Sakura-GalTransl、Tower+、（NLLB-200，未引用）。
- 若引用社群上傳的 Hy-MT2 Ollama 封裝，可能帶到舊授權文字；建議一律指向 `hf.co/tencent/...` 官方 GGUF repo。

### Gaps
- Hy-MT2／Hy-MT3 repo 內的 LICENSE.txt 原文沒有直接讀到（`/blob/main/LICENSE` 回 404；討論串提到的檔名是 LICENSE.txt），apache-2.0 的依據是 HF metadata 與 Tencent 成員的回覆。
- HY-MT1.5 是否也在之後改為 Apache 2.0，沒有查到；目前證據仍指向舊的地區排除條款。
- PLaMo 3 Translate 授權條文、MiLMMT-46 模型授權、NLLB-200 授權原文都沒有讀到。
- Gemma Terms 在「app 只發出 `ollama pull` 指令、不代管權重」情境下的義務範圍，需要法律判斷，沒有可引用的官方說明。

---

## Q4. 口語／短句與 context、術語表支援

### Takeaway
有官方、訓練過的 context 與術語模板的翻譯專用模型是 **Hy-MT 系列（1.5／2／3）**；Sakura-GalTransl 的 prompt 內建「歷史翻譯＋術語表」；PLaMo 3 Translate 據報支援 context、glossary 與文體。TranslateGemma（輸入上限 2K、無 context／glossary 欄位）、LFM2-ENJP-MT（單輪）、Seed-X（無 chat template、不可多輪）、CAT-Translate（未提及）都不支援或沒有文件化。沒有任何模型發表過「極短、無主語的日文口語句」的評測。

### Cited Findings
- Hy-MT3／Hy-MT2 官方模板：術語（「Reference the following translations: `{src}` translates to `{tgt}`」）、背景資訊（「[Background Information]」＋「taking the provided background information into consideration」）、風格、個人化、分隔符、結構化資料；max_context 8192 — [Hy-MT3 README](https://raw.githubusercontent.com/Tencent-Hunyuan/Hy-MT3/main/README.md)；[Hy-MT3-7B-GGUF card](https://huggingface.co/tencent/Hy-MT3-7B-GGUF)
- IFMTBench 涵蓋術語／格式／風格等約束，指令語言含日文、韓文；Total：Hy-MT3-7B 83.66、Hy-MT3-1.8B 68.34、Hy-MT2-7B 83.14、Hy-MT2-1.8B 69.36；Complex（多重約束）子集：Hy-MT3-7B 76.19、Hy-MT3-1.8B **55.56** [自報] — [Hy-MT3 report](https://arxiv.org/html/2611.27673v2)；[Hy-MT2 report](https://arxiv.org/html/2605.22064)
- Hy-MT3 報告在 WildMTBench 上的錯誤構成（30B-A3B）：漏譯／增譯占比 21.2% → 5.5%、誤譯 56.0% → 31.8%、術語 28.3% → 17.9%（相對 Hy-MT2）；遊戲在地化人評的術語錯誤率 0.08%（Gemini 3.1 Pro 0.54%）；口語只有一個定性個案 [自報] — [Hy-MT3 report](https://arxiv.org/html/2611.27673v2)
- TranslateGemma：總輸入 context 2K token；無 context／glossary 欄位，其他 prompt 做法屬非官方；model card 自述可能漏掉細微語氣、諷刺、比喻 — [translategemma-4b-it card](https://huggingface.co/google/translategemma-4b-it)
- TranslateGemma 在 ja→en 的退步源自專有名詞誤譯（見前一份筆記）— [TranslateGemma Technical Report](https://arxiv.org/pdf/2601.09012)
- LFM2-350M-ENJP-MT：僅單輪；弱點包含依賴 context 的翻譯與新專有名詞 — [LFM2-350M-ENJP-MT card](https://huggingface.co/LiquidAI/LFM2-350M-ENJP-MT)
- Seed-X：無 chat template，應避免多輪對話格式 — [Seed-X-PPO-7B card](https://huggingface.co/ByteDance-Seed/Seed-X-PPO-7B)
- Sakura-GalTransl v3.7：user prompt 含可選的「历史翻译：」（上一輪譯文）與「参考以下术语表（可为空，格式为src->dst #备注）」；system prompt 要求「联系上下文正确使用人称代词，注意不要混淆使役态和被动态的主语和宾语」；已知在需推斷原文省略內容時會出現事實錯誤或幻覺；術語表不支援「a/b」一對多 — [Sakura-GalTransl-7B-v3.7 card](https://huggingface.co/SakuraLLM/Sakura-GalTransl-7B-v3.7)
- PLaMo 3 Translate：據報可參考前後文與術語表，並可指定日文輸出文體 [二手] — [innovatopia](https://innovatopia.jp/ai/ai-news/119896/)
- CAT-Translate：BSD（商務對話、以整段對話為單位翻譯）有分數（7B Ja→En 33.75 BLEU），但 model card 沒有 context／glossary 用法 — [CAT-Translate-7b card](https://huggingface.co/cyberagent/CAT-Translate-7b)
- 社群已有針對串流修訂的 Hy-MT2 微調：`febilly/Hy-MT2-1.8B-StreamRevise-GGUF`（名稱顯示為 streaming／revise 用途，內容未讀）[未驗證] — [febilly/Hy-MT2-1.8B-StreamRevise-GGUF](https://huggingface.co/febilly/Hy-MT2-1.8B-StreamRevise-GGUF)

### Inferences
- kikitori 的「前幾句當 context＋VTuber 名詞表」需求，Hy-MT3-7B 可直接用官方模板（背景資訊區塊放前文、Reference 區塊放術語），這是專用模型中唯一有訓練依據又可商用的組合；1.8B 在多重約束時明顯變弱（Complex 55.56），若同時要 context＋術語應選 7B。
- TranslateGemma 的固定格式使它難以放 context 與術語；加上 ja→en 專有名詞退步，對充滿人名、遊戲名的直播內容不利。
- 無主語短句必須靠前文消歧；純句對句的專用模型（LFM2-ENJP、Seed-X、CAT-Translate、NLLB、MADLAD）在這點上結構性不利，通用 LLM（Qwen3.5、Shisa、Ministral）則可用自由格式的 system prompt 補足。這是推論，沒有直接量測。
- Hy-MT 建議 temperature 0.7，與前一份筆記引用的「翻譯用 temperature 0 較佳」（Marie & Fujita）衝突；字幕需要輸出穩定，建議自測 0–0.3 與官方 0.7 的差異。

### Gaps
- 沒有任何來源量測這些模型在極短（1–5 字）、無主語、含填充詞的日文口語句上的行為（例如是否亂補主語、是否輸出解釋文字）。
- Hy-MT3 的 context 模板在 Q4_K_M 下、以日文前文＋繁中目標時的實際效果沒有資料。
- `febilly/Hy-MT2-1.8B-StreamRevise-GGUF` 的訓練方式與授權沒有讀。
- PLaMo 3 Translate 的 context／glossary prompt 格式沒有讀到官方文件。

---

## Q5. 速度與 VRAM（Q4、中階 GPU）

### Takeaway
能引用的只有檔案大小與零星的二手 tok/s；**沒有任何翻譯專用模型在消費級 GPU 上的官方 tokens/s 或 VRAM 數據**。依檔案大小，3–7 GB 預算內可放：Hy-MT3-1.8B（1.35 GB）、TranslateGemma-4B（3.3 GB）、Hy-MT2-7B／HY-MT1.5-7B（4.62 GB）、Hy-MT3-7B（5.15 GB）、Sakura-GalTransl-7B IQ4_XS（4.25 GB）；TranslateGemma-12B（8.1 GB）與 PLaMo 2 Translate（約 9.1 GB）放不下。

### Cited Findings
- Q4_K_M 檔案大小：Hy-MT3-1.8B 1.35 GB（Q8_0 1.91 GB）；Hy-MT3-7B 5.15 GB（Q8_0 8.73 GB）；Hy-MT2-7B 與 HY-MT1.5-7B 4.62 GB；LFM2-350M-ENJP-MT 229 MB — [Hy-MT3-1.8B-GGUF](https://huggingface.co/tencent/Hy-MT3-1.8B-GGUF)；[Hy-MT3-7B-GGUF](https://huggingface.co/tencent/Hy-MT3-7B-GGUF)；[Hy-MT2-7B-GGUF](https://huggingface.co/tencent/Hy-MT2-7B-GGUF)；[HY-MT1.5-7B-GGUF](https://huggingface.co/tencent/HY-MT1.5-7B-GGUF)；[LFM2-350M-ENJP-MT-GGUF](https://huggingface.co/LiquidAI/LFM2-350M-ENJP-MT-GGUF)
- Ollama `translategemma:4b` 3.3 GB、`translategemma:12b` 8.1 GB、`translategemma:27b` 17 GB（含 vision，標示 Text+Image）— [Ollama translategemma tags](https://ollama.com/library/translategemma/tags)
- Sakura-GalTransl-7B：IQ4_XS 4.25 GB（建議 6 GB VRAM）、Q6_K 6.34 GB（建議 8 GB 以上）— [Sakura-GalTransl-7B-v3.7 card](https://huggingface.co/SakuraLLM/Sakura-GalTransl-7B-v3.7)
- PLaMo 2 Translate 的 Ollama 預設 tag 約 9.1 GB — [Ollama mitmul/plamo-2-translate](https://www.ollama.com/mitmul/plamo-2-translate)
- Hy-MT3-30B-A3B Q4_K_M 19.5 GB [二手] — [AlphaSignal](https://alphasignal.ai/model/tencent-s-hy-mt3-beats-closed-source-giants-on-102-languages-locally)
- Tokenizer 效率（同一段日文的 token 長度比，NLLB＝1）：Gemma3 1.21、Qwen 1.4、Seed-X 1.49、**HY-MT1.5 1.83** —— HY-MT1.5 的 tokenizer 處理日文需要較多 token [第三方論文] — [MiLMMT-46](https://arxiv.org/html/2602.11961v1)
- PFN 稱 PLaMo 3 的自製 tokenizer 減少日文輸出 token 數，提高以字元計的生成速度 [自報，無數字] — [窓の杜](https://forest.watch.impress.co.jp/docs/news/2146581.html)
- Hy-MT2 的 1.25-bit 1.8B 模型約 440 MB，在 Apple A15 上比 4-bit HY-MT1.5 快 1.5 倍（行動裝置數據，非 GPU）[自報] — [Hy-MT2 report](https://arxiv.org/html/2605.22064)
- 通用參考值（RTX 4060 8 GB，7B Q4_K_M）：彙整站與個別測試給出約 22–40 tok/s 的範圍（Mistral 7B 22.0 tok/s；Qwen2.5 7B 35.4 tok/s），來源多為彙整或估算而非可重現的 llama.cpp 實測 [二手，品質低] — [llmrun.dev RTX 4060](https://llmrun.dev/gpu/rtx-4060)；[bswen RTX 4060 benchmark](https://docs.bswen.com/blog/2026-03-27-rtx-4060-token-speed-benchmark-coding)
- HY-MT1.5 官方延遲（約 50 token 的句子：1.8B 0.18 s、7B 0.45 s，硬體未說明）見前一份筆記 — [HY-MT1.5 Technical Report](https://arxiv.org/html/2512.24092v1)

### Inferences
- 以下為估算，非引用：短句輸出 15–40 token；7B Q4 在 RTX 4060 級若有 25–40 tok/s，生成約 0.4–1.6 s，加上 prompt 處理，**7B 級落在「約一秒」目標的邊緣**；1.8B 級應有 2–3 倍速度，較有餘裕。8 GB GPU 上 Whisper（1.5–3 GB）＋Hy-MT3-7B Q4（5.15 GB＋KV cache）很緊，較穩妥的是 12 GB GPU 用 7B、8 GB GPU 用 1.8B 或 4B。
- HY-MT 系列 tokenizer 對日文較不經濟（1.83 倍）：同一句日文輸入的 prompt token 比 Gemma 系多約 50%，會拉長 prompt 處理時間；Hy-MT3 是否沿用同一個 tokenizer 未確認。
- TranslateGemma 的 Ollama 檔含 vision encoder（4B 檔 3.3 GB，比純文字 4B Q4 的約 2.5 GB 大），會多占 VRAM。

### Gaps
- Hy-MT3、Hy-MT2、TranslateGemma、CAT-Translate、Seed-X 在 RTX 3060／4060／4070 等級上的 tokens/s 與實際 VRAM 占用，沒有找到任何可信的實測；需 kikitori 自行用 `llama-bench` 或 Ollama `--verbose` 量測。
- Hy-MT3 的 `hunyuan-dense` 架構在 Ollama 的 GPU offload 是否完整、效能是否成熟，沒有資料。
- 找不到日文→中文方向、短句條件下的延遲比較。
