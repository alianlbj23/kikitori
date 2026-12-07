# 通用開放權重 LLM（Ollama 可用，約 1B–14B）的日文翻譯能力比較

> 調查日期：2026-12-06。承接 `research_notes/VTuber 直播模型選型調查/translation_models.md`（2026-11-05）與 `reports/效能與翻譯改進調查 2026-12.md`（2026-12-02），只寫新的或當時沒定案的部分。
> 標記：**[獨立評測]**＝WMT 主辦方人評；**[自報]**＝開發者 model card／論文；**[社群]**＝部落格、排行榜、計算器；**[未查證]**＝本次沒有讀到原始來源。
> 方法備註：WMT26、WMT24 findings 的 PDF 是下載後用 `pdftotext -layout` 抽字再讀。排名表的「名次欄」在多欄排版下會錯位，下文只採用「系統名＋分數」（同一列，可靠），名次區間只在單欄清楚時引用。Ollama 的 tag 與檔案大小是 2026-12-06 當天抓的 library 頁面。

---

## Q1. WMT24／WMT25／WMT26 對開放模型在日文語向上說了什麼？

### Takeaway
**最大的新證據是 WMT26 General MT findings（EMNLP 2026）**：主辦方把 **Qwen 3.5-9B、Gemma 4-4B、Gemma 4-31B、Ministral 3-14B、GLM 4-9B、GPT-OSS 20B、Tower+ 9B、Tiny Aya** 當成未微調的 baseline 做了人評。在 en→ja，**Qwen 3.5-9B 是全部 31 個系統的最後一名（57.4），Gemma 4-4B 是 77.3**；zh→ja、en→ko、en→簡中也都是 Gemma 4-4B 高於 Qwen 3.5-9B。但 WMT26 **沒有任何以日文為來源的語向**（來源語言只有中、捷、英），所以 ja→zh／ja→en 最新的獨立人評仍停在 WMT25（ja→zh）與 WMT24（ja→zh），而這兩屆都沒有 ≤14B 通用模型在 ja→zh 被人評。

### Cited Findings

**WMT26（2026，獨立人評；contrastive ESA，0–100，越高越好）**
- 23 個語言對，與日文有關的只有 **English→Japanese** 與 **Simplified Chinese→Japanese**；來源語言只有 Chinese、Czech、English，共六個 domain（news、social、speech、software、education、fact-checking）[獨立評測] — [WMT26 Findings](https://aclanthology.org/2026.wmt-main.48/)
- 評測設定：開放權重 LLM 用 vLLM／Transformers 跑（非量化 GGUF），整份文件一次翻完（document-level），溫度用各模型文件建議值，並帶有 formality／格式等「instruction following」指示。主辦方原本想開 thinking，但模型「unable to generate translations within the practical constraints of our hardware resources (80 GB of GPU memory)」，所以**除了 DeepSeek 與 Command A+ 以外全部關閉 thinking** — [WMT26 Findings](https://aclanthology.org/2026.wmt-main.48/)
- WMT26 不再公布自動指標分數，理由是無法阻止參賽系統對指標 hill-climbing — [WMT26 Findings](https://aclanthology.org/2026.wmt-main.48/)
- **en→ja 全系統分數**（依分數排序）：Lumen 90.6、Wayfinder 90.6、SCIR-TG-MT 90.4、Gemini 3.1 Pro 90.3、TRIVE 88.3、HW-TSC 86.2、GPT 5.5 86.1、UvA-MT 86.1、Human（post-editing）86.0、Dubformer 85.4、**Qingqiu-MT-9B 85.2**、MakotoAI 83.4、DeepSeek V4 Pro 83.2、Cohere CAT+ 83.2、SRPOL 81.7、Command A+ 81.4、RFMT 81.2、**Gemma 4-31B 80.5**、SalamandraTA 80.2、PseudoRef 79.6、GPT OSS 120B 78.2、Tiny Aya Global 77.7、**Gemma 4-4B 77.3**、Mistral Medium 3.5 74.1、GPT OSS 20B 72.4、Tower+ 9B 69.9、GoogleTranslate 69.4、Qwen 3.6-27b 68.7、**Ministral 3-14B 68.6**、**GLM 4-9B 65.0**、**Qwen 3.5-9b 57.4（最後一名，rank 31-31）** [獨立評測] — [WMT26 Findings](https://aclanthology.org/2026.wmt-main.48/)
- **zh（簡）→ja 全系統分數**：Human（post-editing）79.6、Wayfinder 78.1、Gemini 3.1 Pro 75.7、GPT 5.5 75.3、UvA-MT 74.9、TRIVE 74.2、**Qingqiu-MT-9B 73.7**、Lumen 73.7、Dubformer 73.4、DeepSeek V4 Pro 72.8、PseudoRef 72.2、Gemma 4-31B 72.2、Cohere CAT+ 72.0、HW-TSC 71.5、TransCore 71.4、MakotoAI 70.2、SRPOL 67.0、Command A+ 66.9、RFMT 65.8、GPT OSS 120B 64.9、**Gemma 4-4B 61.4**、SalamandraTA 57.7、Mistral Medium 3.5 56.5、Qwen 3.6-27b 55.7、GPT OSS 20B 55.1、Tower+ 9B 55.0、**Qwen 3.5-9b 53.1**、GLM 4-9B 50.0、Ministral 3-14B 46.8、GoogleTranslate 40.6 [獨立評測] — [WMT26 Findings](https://aclanthology.org/2026.wmt-main.48/)
- **受限組（≤20B、開放權重）en→ja 名次**：Lumen 90.6（1）、Qingqiu-MT-9B 85.2（2）、RFMT 81.2（3-4）、SalamandraTA 80.2（3-4）、Tiny Aya Global 77.7（5-6）、Gemma 4-4B 77.3（5-6）、GPT OSS 20B 72.4（7）、Tower+ 9B 69.9（8-9）、Ministral 3-14B 68.6（8-9）、GLM 4-9B 65.0（10）、Qwen 3.5-9b 57.4（11）[獨立評測] — [WMT26 Findings](https://aclanthology.org/2026.wmt-main.48/)
- **受限組 zh→ja 名次**：Qingqiu-MT-9B 73.7（1-2）、Lumen 73.7（1-2）、TransCore 71.4（3）、RFMT 65.8（4）、Gemma 4-4B 61.4（5）、SalamandraTA 57.7（6）、GPT OSS 20B 55.1／Tower+ 9B 55.0／Qwen 3.5-9b 53.1（7-9）、GLM 4-9B 50.0（10）、Ministral 3-14B 46.8（11）[獨立評測] — [WMT26 Findings](https://aclanthology.org/2026.wmt-main.48/)
- **其他與 kikitori 目標語有關的語向（同一批 baseline）**：
  - en→ko：Lumen 82.5、Gemma 4-31B 76.2、Qingqiu-MT-9B 69.3、**Gemma 4-4B 60.9**、GPT OSS 20B 52.0、Tower+ 9B 48.2、Tiny Aya 45.2、Ministral 3-14B 39.1、GLM 4-9B 26.5、**Qwen 3.5-9b 18.9**（文件數少，23–105 份）
  - en→簡中：Lumen 78.6、Qingqiu-MT-9B 75.6、Gemma 4-31B 72.3、**Gemma 4-4B 64.4**、Qwen 3.6-27b 63.8、GLM 4-9B 57.4、**Qwen 3.5-9b 55.4**、GPT OSS 20B 51.7、Tiny Aya 50.9、Tower+ 9B 50.5
  - en→繁中（台灣）見 Q3

  [獨立評測] — [WMT26 Findings](https://aclanthology.org/2026.wmt-main.48/)
- 全語向總表第一欄（看起來是平均名次，越低越好；欄位名稱在抽字結果中看不到）：Lumen 6.8、Qingqiu-MT-9B 16.5、Gemma 4-31B 22.0、Qwen 3.6-27b 35.1、Gemma 4-4B 35.6、GPT OSS 20B 39.8、Tower+ 9B 41.2、Ministral 3-14B 41.4、Qwen 3.5-9b 41.5、GLM 4-9B 43.0 [獨立評測] — [WMT26 Findings](https://aclanthology.org/2026.wmt-main.48/)
- Findings 的結論：受限組第一是 **Lumen**（23 個語言對有 20 個在受限組頭名集群），其次 **Qingqiu-MT-9B**；social domain 最難，speech 第二難（去年最難）。分 domain 的最佳系統分數：en→ja 96.7／93.7／88.2／87.2（各欄對應的 domain 在抽字後對不齊，只能確定最低兩欄是 speech／social），zh→ja 92.1／82.6／67.3 — [WMT26 Findings](https://aclanthology.org/2026.wmt-main.48/)
- **Qingqiu-MT-9B**（金山辦公 WPS）：以 **Qwen3.5-9B** 為底，兩階段全參數 SFT＋GRPO；權重公開 — [WMT26 Findings 附錄 B.16](https://aclanthology.org/2026.wmt-main.48/)；[系統論文](https://aclanthology.org/2026.wmt-main.83/)
- **Lumen**（Qwen-MT-Lumen）：四階段（CPT＋SFT → 線上 preference optimization → 由大模型 on-policy 蒸餾到 **Qwen3-14B** student → 結構化後處理），權重在 Hugging Face — [WMT26 Findings 附錄 B.13](https://aclanthology.org/2026.wmt-main.48/)；[系統論文](https://aclanthology.org/2026.wmt-main.81/)
- **RFMT**：以 WMT25 的 Marco-MT-Algharb 為底，專做 en→ja、zh→ja 的日文自然度（DPO＋MBR decoding＋FIM 後編輯）；MBR 不適合即時 — [WMT26 Findings 附錄 B.18](https://aclanthology.org/2026.wmt-main.48/)
- **TransCore**：以 Qwen3-8B 為底、兩階段 SFT，zh→ja 71.4；模型放在 ModelScope — [WMT26 Findings 附錄 B.23](https://aclanthology.org/2026.wmt-main.48/)
- 主辦方建議受限組可用的底模清單：Aya Expanse 8B、Aya 101、Command R7B、Gemma 3 12B、GPT-OSS 20B、Llama 3.1 8B、Qwen 2.5 7B、Ministral 3 14B、Mistral 7B、EuroLLM、NLLB — [WMT26 Findings](https://aclanthology.org/2026.wmt-main.48/)

**WMT25（2025，獨立人評）— 已在舊筆記，只列結論**
- ja→zh 有人評的開放模型只有 Shy-hunyuan-MT（7B，−6.1 MQM）、Qwen3-235B（−10.9）、TowerPlus-9B（−13.3）、DeepSeek-V3（−8.1）；≤14B 的通用模型（Gemma 3、Qwen 小模型、Llama、Aya 8B）在 ja→zh 都沒有人評；WMT25 沒有 ja→en — [WMT25 Findings](https://aclanthology.org/2025.wmt-1.22.pdf)

**WMT24（2024，獨立人評）— 補上舊筆記的缺口**
- ja→zh 是 WMT24 新增語向，人評用 MQM（越接近 0 越好）：Claude-3.5 −1.4、HUMAN-A −1.5、GPT-4 −1.7、DLUT-GTCOM −1.7、Unbabel-Tower70B −1.9、Gemini-1.5-Pro −2.1、CommandR-plus −2.2、IOL-Research −2.4、**Llama3-70B −3.4**、**Aya23 −3.5**、Team-J −4.5、NTTSU −5.1、ONLINE-B −5.8、IKUN-C −7.7、MSLC −10.7。Phi-3-Medium、Mistral-Large 在 ja→zh 沒有進人評 [獨立評測] — [WMT24 Findings](https://aclanthology.org/2024.wmt-1.1.pdf)
- ja→zh 分 domain：各系統 speech 都明顯比 news 差（例：Claude-3.5 news −0.8／speech −3.0；Llama3-70B −2.2／−6.2；Aya23 −1.9／−6.4）[獨立評測] — [WMT24 Findings](https://aclanthology.org/2024.wmt-1.1.pdf)
- en→ja 人評（ESA）：HUMAN-A 91.8、ONLINE-B 91.1、CommandR-plus 91.0、GPT-4 90.8、Claude-3.5 90.8、Gemini-1.5-Pro 90.0、Unbabel-Tower70B 89.7、IOL-Research 89.7、Aya23 89.7、NTTSU 89.4、Team-J 88.5、Llama3-70B 86.8、IKUN-C 81.7 [獨立評測] — [WMT24 Findings](https://aclanthology.org/2024.wmt-1.1.pdf)
- WMT24 的開放／受限組最佳是 IOL-Research（10 個語言對第一）；Tower70B 自動排名全語向第一但人評沒有全勝，主辦方歸因於自動排名與系統選擇用了同一個指標（COMET）— [WMT24 Findings](https://aclanthology.org/2024.wmt-1.1.pdf)

### Inferences
- **Qwen 3.5-9B 在 WMT26 的低分不等於它在 kikitori 的表現。** WMT26 是整份文件一次翻、帶格式與 formality 指示、溫度用官方建議值（Qwen 非思考模式 0.7 以上）；kikitori 是單句、temperature 0、固定提示。以 Qwen3.5-9B 為底的 Qingqiu-MT-9B 能拿到 en→ja 85.2，表示底模本身的日文能力足夠，baseline 的落差有相當部分可能來自 instruction following／長文件穩定度。但這仍是目前唯一的獨立人評，方向一致地指出：**未微調時，Gemma 4-4B 的日／韓／中輸出品質高於 Qwen 3.5-9B**。
- WMT26 的日文語向都是「翻成日文」，測的是日文**生成**；kikitori 需要的是日文**理解**＋中／英生成。en→簡中（Gemma 4-4B 64.4 對 Qwen 3.5-9b 55.4）與 en→ko（60.9 對 18.9）比較接近 kikitori 的目標端，方向相同。
- 「Gemma 4-4B」推測是 E4B（Table 7 寫 4B；Gemma 4 沒有其他 4B 級模型），但 findings 沒有明講 tag。
- Ministral 3-14B 與 GLM 4-9B 在所有東亞語向都排在 Gemma 4-4B 之後，沒有理由列為候選。

### Gaps
- **WMT26 沒有 ja→X**；2026 年沒有任何 ja→zh／ja→en 的獨立人評。
- WMT26 沒有測 Qwen 3.5-4B（kikitori 的預設）、Gemma 4-12B、Gemma 4-E2B、Phi、Llama、Granite、MiniCPM、DeepSeek 蒸餾版。
- WMT26 Table 7（主辦方 baseline 的尺寸欄）抽字後錯位，無法確認「Gemma 4-4B」的確切型號與各 baseline 的取樣參數。
- WMT24 的 Aya23 尺寸（8B 或 35B）本次沒有在抽字結果中確認。

---

## Q2. 各模型家族的日→英／日→中公開或社群 benchmark

### Takeaway
針對 2026 年新模型（Qwen3.5、Gemma 4）在 **ja→en／ja→zh** 的公開量化評測，本次**一個都沒找到**。能引用的只有：(a) WMT26 的 en→ja／zh→ja 人評（見 Q1）；(b) Shisa.AI 的 JP-TL-Bench（2025-12，ja↔en，只到 Qwen3／Phi-4 世代）；(c) VNTL 排行榜（ja→en 視覺小說，資料停在 2024–2025 年初的模型）；(d) Qingqiu-MT-9B model card 自報的對照（Gemma4-12B 與 HY-MT2-7B 都明顯勝過 Qwen3.5-9B）。

### Cited Findings

**Qwen3.5（Alibaba，2026-02）**
- Qwen3.5-4B model card 自報 **WMT24++（XCOMET-XXL，55 語平均）66.6**，9B 是 **72.6**；0.8B／2B 沒有數字；沒有日文單獨分數 [自報] — [Qwen3.5-4B card](https://huggingface.co/Qwen/Qwen3.5-4B)
- Qwen 3.5-9B 在 WMT26 人評：en→ja 57.4、zh→ja 53.1、en→ko 18.9、en→簡中 55.4、en→繁中 51.3（細節見 Q1、Q3）[獨立評測] — [WMT26 Findings](https://aclanthology.org/2026.wmt-main.48/)
- Qingqiu-MT-9B card 的 LLM-judge（GLM-5）成對比較，Qingqiu 對各 baseline 的勝負差（gap，越大代表 baseline 越弱）：IF-WMT25 上對 **Qwen3.5-9B +69.5**、對 **HY-MT2-7B +11.6**、對 **Gemma4-12B +14.0**、對 DeepSeek-v4-flash −13.7；IFMTBench 多重約束上對 Qwen3.5-9B +25.9、HY-MT2-7B +17.4、**Gemma4-12B +1.1**、DeepSeek-v4-flash −10.5 [自報，LLM judge，不分語言] — [Qingqiu-MT-9B card](https://huggingface.co/WPS-Qingqiu/Qingqiu-MT-9B)
- Qwen3（上一代）：JP-TL-Bench 上 Qwen3-30B-A3B-Instruct-2507 LT 9.63（第 3，僅次於 Gemini 2.5 Pro／Flash），**Qwen3-4B LT 4.11**（20 個模型中第 12）[社群，LLM judge] — [JP-TL-Bench](https://blog.shisa.ai/posts/jp-tl-bench)
- Qwen 3.6-27b（WMT26 baseline）：en→ja 68.7、zh→ja 55.7，比 Gemma 4-4B 還低；Ollama library 上有 qwen3.6，但本次沒有查到 ≤14B 的尺寸 [獨立評測] — [WMT26 Findings](https://aclanthology.org/2026.wmt-main.48/)

**Gemma 4（Google，2026-04-02；E2B、E4B、12B、26B-A4B、31B）**
- 官方 model card **沒有任何文字翻譯 benchmark**（只有 CoVoST／FLEURS 語音類）；宣稱預訓練涵蓋 140+ 語言、開箱支援 35+ 語言 [自報] — [gemma-4-E4B-it card](https://huggingface.co/google/gemma-4-E4B-it)
- WMT26 人評：Gemma 4-4B en→ja 77.3、zh→ja 61.4、en→ko 60.9、en→簡中 64.4、en→繁中 53.0；Gemma 4-31B en→ja 80.5、zh→ja 72.2、en→ko 76.2、en→繁中 74.3 [獨立評測] — [WMT26 Findings](https://aclanthology.org/2026.wmt-main.48/)
- WMT26 的人工參考譯文有一部分是從 **Qwen3.5-397B-A17B 與 Gemma-4-31B-IT** 的輸出做 post-editing（en→ja、zh→ja 的起點是「Gemma/Qwen」），代表主辦方認為這兩個是當時最強的開放權重翻譯起點 — [WMT26 Findings](https://aclanthology.org/2026.wmt-main.48/)
- Gemma 4-12B 沒有 WMT26 人評；唯一的數字是上面 Qingqiu card 的自報對照（Gemma4-12B 遠優於 Qwen3.5-9B）[自報] — [Qingqiu-MT-9B card](https://huggingface.co/WPS-Qingqiu/Qingqiu-MT-9B)
- 日文社群（Classmethod）在 DGX Spark 上測了 Gemma 4 四個尺寸與 12B 的日文能力（JCommonsenseQA、語音輸入），但**沒有翻譯數字** [社群] — [Classmethod: Gemma 4 benchmark](https://dev.classmethod.jp/en/articles/dgx-spark-gemma4-benchmark/)；[Classmethod: Gemma 4 12B](https://dev.classmethod.jp/en/articles/dgx-spark-gemma4-12b-allround/)

**JP-TL-Bench（Shisa.AI，2025-12-31；ja↔en 各半，70 題，LLM 成對評審對 20 個 anchor，LT 0–10）**
- 排名（LT）：Gemini 2.5 Pro 9.94、Gemini 2.5 Flash 9.89、Qwen3-30B-A3B-Instruct-2507 9.63、shisa-v2-llama3.1-405b 9.49、GPT-4o 9.12、**shisa-v2-unphi4-14b 8.83**、**Llama-3.1-Swallow-8B-Instruct-v0.5 7.45（EN→JA 8.80／JA→EN 5.96）**、NVIDIA-Nemotron-Nano-12B-v2 7.07、Llama-3.3-70B 6.74、**phi-4 5.13**、cyberagent/Mistral-Nemo-Japanese-Instruct-2408 4.69、**Qwen3-4B 4.11**、LFM2-2.6B 3.92、**Llama-3.1-8B 2.95（EN→JA 1.40／JA→EN 4.52）**、Phi-4-mini 0.98、shisa-7b-v1 0.68、Llama-3.2-3B 0.54、RakutenAI-2.0-mini 0.29、LFM2-350M 0.13、TinySwallow-1.5B 0.03 [社群，LLM judge；文章沒寫評審模型] — [JP-TL-Bench](https://blog.shisa.ai/posts/jp-tl-bench)；[arXiv 2601.00223](https://arxiv.org/html/2601.00223v1)
- 文章主張 COMET 在譯文已經不錯時解析度不夠：JP-TL-Bench 分數差很多的模型會擠在同一個 COMET 值 [社群] — [JP-TL-Bench](https://blog.shisa.ai/posts/jp-tl-bench)
- 榜上**沒有** Gemma 3／4、Qwen3.5、Aya、TranslateGemma、Hunyuan-MT、PLaMo — [JP-TL-Bench](https://blog.shisa.ai/posts/jp-tl-bench)

**VNTL 排行榜（lmg-anon；ja→en 視覺小說 256 句；accuracy＝譯文與人工參考的 embedding cosine 相似度，chrF 為輔）**
- README 最後一次修改已超過兩年，榜上都是 2024 年到 2025 年初的模型，**沒有 Gemma 3／4、Qwen3／3.5** [社群] — [VNTL leaderboard README](https://huggingface.co/datasets/lmg-anon/vntl-leaderboard/blob/main/README.md)
- ≤14B 的通用模型（accuracy／量化）：phi-4 14B 0.6860（Q4_K_M）、Mistral-Nemo-Instruct-2407 0.6738（5BPW EXL2）、Qwen2.5-14B-Instruct 0.6648（Q5_K_M）、Qwen2.5-7B-Instruct 0.6518（Q8_0）、Ministral-8B-2410 0.6325（Q8_0）、gemma-2-9b-it 0.6194（Q8_0）、**aya-expanse-8b 0.6191（Q8_0）**、Llama-3-8B-Instruct 0.6019（Q8_0）、mistral-7b-instruct-v0.3 0.5603（Q8_0）。對照：GPT-4o 0.7516、vntl-llama3-8b-v2（專用微調）0.6952、Sugoi Translator 0.6093、Google Translate 0.5395 [社群] — [VNTL leaderboard.jsonl](https://huggingface.co/datasets/lmg-anon/vntl-leaderboard/raw/main/leaderboard.jsonl)

**其他家族**
- **Phi-4（14B，MIT，2024-12-12）**：model card 明寫「`phi-4` is not intended to support multilingual use」，多語資料約佔訓練資料 8% [自報] — [phi-4 card](https://huggingface.co/microsoft/phi-4)
- **Aya Expanse 8B**：涵蓋 23 種語言，含日文與簡／繁中文；model card 沒有翻譯分數 [自報] — [aya-expanse-8b card](https://huggingface.co/CohereLabs/aya-expanse-8b)
- **Tiny Aya Global**（WMT26 baseline）：en→ja 77.7（與 Gemma 4-4B 同一群），但 en→ko 45.2、en→簡中 50.9；WMT26 是透過 API 取得譯文，而且它不支援全部語言 [獨立評測] — [WMT26 Findings](https://aclanthology.org/2026.wmt-main.48/)
- **Ministral 3-14B**：en→ja 68.6、zh→ja 46.8（zh→ja 受限組最後）、en→ko 39.1 [獨立評測] — [WMT26 Findings](https://aclanthology.org/2026.wmt-main.48/)
- **GLM 4-9B**：en→ja 65.0、zh→ja 50.0、en→ko 26.5、en→簡中 57.4 [獨立評測] — [WMT26 Findings](https://aclanthology.org/2026.wmt-main.48/)
- **GPT-OSS 20B**：en→ja 72.4、zh→ja 55.1、en→ko 52.0、en→簡中 51.7（超過 3–7 GB 預算，只當對照）[獨立評測] — [WMT26 Findings](https://aclanthology.org/2026.wmt-main.48/)
- **Hy-MT2（Tencent，2026-05-21；1.8B／7B／30B-A3B，33 語）**：HY-MT1.5 的後繼；官方有 GGUF（`hf.co/tencent/Hy-MT2-1.8B-GGUF:Q4_K_M` 可直接用 Ollama 跑），Ollama 上另有社群包裝 `kaelri/hy-mt2`（預設 Q6_K，另有 7b／1.8b 的 q4_K_M、q8_0），該頁警告偶爾會輸出多餘或畸形的 HY 控制 token [自報／社群] — [tencent/Hy-MT2-7B](https://huggingface.co/tencent/Hy-MT2-7B)；[kaelri/hy-mt2](https://ollama.com/kaelri/hy-mt2)；[Hy-MT2-1.8B-GGUF](https://huggingface.co/tencent/Hy-MT2-1.8B-GGUF)
- WMT26 的 HW-TSC 用「HY-MT2 7B＋DeepSeek-V4＋Qwen」做 agent，en→ja 86.2；這不是單一小模型的成績 — [WMT26 Findings](https://aclanthology.org/2026.wmt-main.48/)

### Inferences
- 以「未微調通用模型、能放進 3–7 GB」為條件，**有獨立人評支持的第一候選是 Gemma 4 E4B**；Qwen3.5 的優勢是體積（4B Q4 只要 3.3 GB）與 kikitori 既有的實測，而不是公開評測。
- Qwen 的世代內規律（JP-TL-Bench：Qwen3-30B-A3B 9.63 對 Qwen3-4B 4.11；model card：Qwen3.5-9B 72.6 對 4B 66.6）顯示 4B 級與 9B 以上有明顯落差，所以「fast 用 4B、final 用更大的模型」在品質上有依據。
- Phi-4、Ministral 3、GLM 4-9B、Llama 3.x 8B 都沒有理由取代現有預設：Phi-4 官方不支援多語，其餘在 WMT26 或 JP-TL-Bench 都排在後段。
- 以 Qwen3.5-9B 為底的 **Qingqiu-MT-9B（Apache-2.0）** 是「同體積、同架構、但 WMT26 人評高出近 28 分（en→ja 85.2 對 57.4）」的直接升級候選；它的 card 把 ja→zh、ja→en 列在 IFMTBench 評測語向中，但本次沒有讀到這兩個方向的單獨分數。

### Gaps
- **沒有找到** Qwen3.5-4B／9B、Gemma 4 E2B／E4B／12B 在 ja→en 或 ja→zh 的任何公開 COMET／XCOMET／MetricX／chrF 數字。
- Llama 4、Granite 4.x、MiniCPM、DeepSeek 蒸餾模型、Mistral Small／Nemo（2026 版本）、Gemma 3n：本次沒有找到日文翻譯的可引用評測，也沒有確認它們在 Ollama 上是否有 ≤14B 的 tag。
- lightblue 的日文評測、Swallow leaderboard 是否含翻譯任務與 2026 年模型，沒有查。
- 一篇 Towards AI 文章的搜尋摘要提到文學翻譯測試 TranslateGemma 41.76、Qwen3 40.06、Qwen3.5 34.62，但語言對與方法不明，沒有讀原文，不採用。
- Hy-MT2 的日文分數、技術報告沒有讀到。

---

## Q3. 哪些模型能把繁體中文（台灣用語）翻好？

### Takeaway
WMT26 首次有 **English→Traditional Chinese（zh-Hant-TW）的獨立人評**：**Gemma 4-31B（74.3）排第 2–5 名**，與 Wayfinder、Lumen 同群，還高於 Gemini 3.1 Pro（70.1）；小模型中 Gemma 4-4B（53.0）與 Qwen 3.5-9b（51.3）、GPT OSS 20B（53.3）統計上分不開。受限組最佳是 Lumen（74.0）與 Qingqiu-MT-9B（66.2），兩者都把 zh-Hant 列為正式目標語。**ja→繁中仍然沒有任何公開評測。**

### Cited Findings
- **en→繁中（台灣）WMT26 人評**（文件數 23–50，區間很寬）：TRIVE 80.5（1）、**Gemma 4-31B 74.3（2-5）**、Wayfinder 74.1、**Lumen 74.0**、Dubformer 72.4、Gemini 3.1 Pro 70.1、GPT 5.5 68.6、HW-TSC 66.7、**Qingqiu-MT-9B 66.2（8-11）**、PseudoRef 65.3、DeepSeek V4 Pro 64.2、Command A+ 61.9、UvA-MT 61.6、Cohere CAT+ 61.3、MakotoAI 60.8、Qwen 3.6-27b 59.4、GPT OSS 120B 58.1、Mistral Medium 3.5 55.5、GPT OSS 20B 53.3、**Gemma 4-4B 53.0（17-23）**、GoogleTranslate 51.7、**Qwen 3.5-9b 51.3（20-25）**、Tower+ 9B 49.1、GLM 4-9B 47.9 [獨立評測] — [WMT26 Findings](https://aclanthology.org/2026.wmt-main.48/)
- 受限組 en→繁中：Lumen 74.0（1）、Qingqiu-MT-9B 66.2（2）、GPT OSS 20B 53.3、Gemma 4-4B 53.0、Qwen 3.5-9b 51.3、Tower+ 9B 49.1、GLM 4-9B 47.9（後四者同一群）[獨立評測] — [WMT26 Findings](https://aclanthology.org/2026.wmt-main.48/)
- 分 domain 的最佳系統分數，en→繁中是 98.2／88.4／75.9／66.9，是所有語向中最低分 domain 落差最大的之一（en→簡中是 91.5／81.3／81.2／82.0）[獨立評測] — [WMT26 Findings](https://aclanthology.org/2026.wmt-main.48/)
- en→繁中第一名 TRIVE 是多模型 ensemble／agent（HY-MT1.5／MT2、Hunyuan、Qwen3.5／3.6、Tower+、TranslateGemma、Gemini-3.5-Flash 等），不是單一本地模型 — [WMT26 Findings](https://aclanthology.org/2026.wmt-main.48/)
- Qingqiu-MT-9B 的語言清單含 Japanese、Korean、**Traditional Chinese（zh-Hant）**，正式方向含 en→zh-Hant、zh→ja；ja→zh、ja→en、ko→en、ko→zh 出現在 IFMTBench 評測表 [自報] — [Qingqiu-MT-9B card](https://huggingface.co/WPS-Qingqiu/Qingqiu-MT-9B)
- Aya Expanse 8B 宣稱支援「Chinese (simplified & traditional)」，沒有分數 [自報] — [aya-expanse-8b card](https://huggingface.co/CohereLabs/aya-expanse-8b)
- 台灣知識題（不是翻譯）：一篇個人部落格在 TMMLU+ 類題目上測得 Qwen 3.6 35B-A3B 75.07、Gemma 4 26B-A4B 46.30，作者原本預期 Gemma 較懂台灣內容但結果相反 [社群，單一作者，只看搜尋摘要] — [ai-muninn: TMMLU+ Qwen vs Gemma](https://ai-muninn.com/zh-TW/blog/tmmluplus-qwen-vs-gemma-traditional-chinese)
- 舊筆記已記錄：HY-MT1.5 與 TranslateGemma 把 zh-Hant／zh-TW 列為目標語，TranslateGemma 有 en→zh_TW 的自報 MetricX；WMT25 ja→zh 是簡中 — [translation_models.md 引用的 TranslateGemma 報告](https://arxiv.org/pdf/2601.09012)

### Inferences
- 在 4–9B 級距，**沒有證據顯示 Gemma 4-4B 的台灣繁中比 Qwen 3.5-9B 好或差**（53.0 對 51.3，區間重疊）；Gemma 家族到了 31B 才明顯領先。因此繁中輸出的品質差異，在小模型上更可能取決於提示詞與後處理（OpenCC `s2twp`、術語表），而不是換模型。
- 想在同體積下實質改善繁中，證據指向微調模型：Qingqiu-MT-9B（66.2）比它的底模 Qwen 3.5-9B（51.3）高 15 分左右，而且授權同為 Apache-2.0。
- WMT26 測的是 en→繁中，不是 ja→繁中；日文來源時「漢字直接沿用成日式用詞」（例如 勉強、手紙）的問題不在這個評測範圍內，需要自建測試集。
- TMMLU+ 部落格的結果（Qwen 的台灣知識較強）與 WMT26 的翻譯結果（Gemma 31B 繁中翻譯較強）不矛盾：一個測知識問答，一個測翻譯。

### Gaps
- **ja→zh-TW 沒有任何公開 benchmark**（與 2026-11 的結論相同）。
- 沒有找到量化「台灣用語 vs. 簡轉繁」的評測（例如 視頻／影片、軟件／軟體 的命中率）套用在 Gemma 4／Qwen3.5 上。
- Breeze、TAIDE、Taiwan-LLM 在 2026 年的新版本與日文能力沒有查。

---

## Q4. 量化（Q4_K_M 對 Q8）與關閉 thinking 對品質、延遲的影響

### Takeaway
**關閉 thinking 是對的，而且現在有主辦方等級的佐證**：WMT26 主辦方因為開 thinking 的模型在 80 GB GPU 上都翻不完，把所有開放模型的 thinking 關掉；兩篇 2025–2026 的 arXiv 研究也沒有在高資源語向上看到 thinking 的穩定增益。量化方面本次**沒有新的 MT 量測**；新的變數是 Gemma 4 在 Ollama 有 **QAT** tag 與 Qwen3.5 有 Q8 tag，可以直接 A/B。

### Cited Findings
**Thinking**
- WMT26：「Although we initially evaluated models in thinking mode when available, these models were unable to generate translations within the practical constraints of our hardware resources (80 GB of GPU memory). Consequently, thinking mode was disabled for all models except for DeepSeek and Command A+」[獨立評測的實驗設定] — [WMT26 Findings](https://aclanthology.org/2026.wmt-main.48/)
- Zebaze、Bawden、Sagot（2025-10，未經同儕審查）：「The thinking mode of LRMs does not results in better MT outputs… across ten language directions and find no significant benefit from prior thinking」；蒸餾 thinking trace 也沒有勝過一般微調 — [arXiv 2510.11919](https://arxiv.org/html/2510.11919v1)
- 2026-05 的 arXiv 研究（15 個模型、22 個語言對，**不含日文**）比較 Qwen3-4B／30B-A3B 的 Instruct-2507 與 Thinking-2507：thinking 的增益與目標語的資源多寡相關（低資源目標語才比較有幫助）；耗時方面，instruct 模型每個語言對（3,000 筆）約 10 分鐘，reasoning 模型約 18 分鐘（4 張 GH200）[未經同儕審查] — [arXiv 2605.07533](https://arxiv.org/html/2605.07533)
- Qwen3.5 預設開 thinking，要用 `enable_thinking: false` 關閉，不支援 `/think`、`/nothink`；非思考模式一般任務建議 temperature 0.7、top_p 0.8、top_k 20、presence_penalty 1.5 [自報] — [Qwen3.5-4B card](https://huggingface.co/Qwen/Qwen3.5-4B)
- Gemma 4 的 thinking 由 system prompt 開頭的 `<|think|>` token 控制（程式上是 `enable_thinking`）；E2B／E4B 以外的尺寸在關閉時仍會輸出空的 thought block；建議取樣 temperature 1.0、top_p 0.95、top_k 64 [自報] — [gemma-4-E4B-it card](https://huggingface.co/google/gemma-4-E4B-it)；[Ollama gemma4](https://ollama.com/library/gemma4)
- 社群回報 Gemma 4 12B 在 LM Studio（RTX 5060 Ti 16GB、65K context）下關不掉推理：短題目有 96% 的輸出是隱藏的 reasoning，有效速度約 8.7–12 tok/s，300 字回覆要 64.8 秒 [社群，單一作者；沒有測 Ollama] — [dev.to: Gemma 4 12B hidden reasoning tax](https://dev.to/lanternproton/gemma-4-12b-the-hidden-reasoning-tax-5goo)
- 翻譯微調模型也都以非思考模式發布：Qingqiu-MT-9B 的範例用 `enable_thinking=False`，建議 temperature 0.3、top_p 0.90、top_k 20、repetition_penalty 1.05 [自報] — [Qingqiu-MT-9B card](https://huggingface.co/WPS-Qingqiu/Qingqiu-MT-9B)

**量化**
- Ollama 上可直接比較的 tag（2026-12-06）：`qwen3.5:4b-q4_K_M` 3.3 GB 對 `4b-q8_0` 5.2 GB；`qwen3.5:9b-q4_K_M` 6.6 GB 對 `9b-q8_0` 10 GB；`gemma4:e4b-it-q4_K_M` 6.6 GB、`e4b-it-qat` 6.1 GB、`e4b-it-q8_0` 9.0 GB；`gemma4:e2b-it-q4_K_M` 4.6 GB、`e2b-it-qat` 4.3 GB、`e2b-it-q8_0` 6.0 GB — [Ollama qwen3.5 tags](https://ollama.com/library/qwen3.5/tags)；[Ollama gemma4 tags](https://ollama.com/library/gemma4/tags)
- 既有證據（舊筆記／上一份報告，未變）：GGUF Q4_K_M 在 Qwen3-8B en→ja 只掉 0.1 COMET，1.7B 掉 0.7（[arXiv 2508.20893](https://arxiv.org/abs/2508.20893)）；Cohere 的研究指出日文在自動指標上掉 1.7% 對應人評掉 16.0%（[Findings of EMNLP 2024](https://aclanthology.org/2024.findings-emnlp.935/)）

### Inferences
- kikitori 目前的 `reasoning_effort: none` 有三層支持：WMT26 的實務設定、兩篇 arXiv、以及延遲預算（thinking 會讓輸出 token 數倍增，不可能維持 1 秒內）。
- 換用 Gemma 4 時要特別驗證「thinking 真的關掉」：12B 有社群回報關不掉（LM Studio），而且非 E 系列關閉時仍會吐空的 thought block，kikitori 的輸出清理要能處理。Ollama 的 renderer 是否正確處理，需要實測。
- 在同樣 6.6 GB 的預算下，可以選「Qwen3.5-9B Q4_K_M」或「Gemma 4 E4B Q4_K_M」；在 5.2 GB 則是「Qwen3.5-4B Q8_0」。哪個好沒有公開數字，只能用 translate_eval＋ESA 抽查決定。

### Gaps
- **沒有找到** Q4_K_M 對 Q8_0（或 QAT）在 2026 年模型上的任何 MT 量測；Gemma 4 QAT 版本的品質宣稱沒有讀到原文。
- 沒有找到 thinking 開／關在 ja→zh、ja→en、且 ≤14B 模型上的直接對照數字。
- 搜尋結果提到一篇 2026-01 的 test-time scaling 研究（「TTS provides limited and inconsistent benefits for direct machine translation」，12 個 reasoning 模型），但沒有確認 arXiv 編號與原文，不列入 Cited Findings。
- Ollama 對 Gemma 4 的 `think: false`／`reasoning_effort: none` 是否完全不產生 reasoning token，沒有官方文件佐證。

---

## Q5. Ollama tag、下載大小、VRAM、tokens/s、授權

### Takeaway
能放進 3–7 GB 的主流選項只有三個家族：**Qwen3.5（2B／4B／9B，Apache-2.0）**、**Gemma 4（E2B／E4B，Apache-2.0——Gemma 4 起不再是 Gemma Terms）**、以及翻譯專用的 Hy-MT2／TranslateGemma（授權各有條件）。**Gemma 4 E4B 的 Q4_K_M 檔案是 6.6 GB，與 Qwen3.5-9B Q4_K_M 一樣大**（它含 embedding 共 8B 參數，還帶音訊與視覺 encoder），所以它對位的是 9B 而不是 4B。可靠的 tokens/s 數字本次沒有找到。

### Cited Findings

**Ollama tag 與下載大小（2026-12-06 抓取）**

| 模型 | Ollama tag | 下載大小 | context | 備註 |
|---|---|---|---|---|
| Qwen3.5 0.8B | `qwen3.5:0.8b-q8_0` | 1.0 GB | 256K | 沒有 Q4 tag |
| Qwen3.5 2B | `qwen3.5:2b-q4_K_M`／`2b-q8_0` | 1.9／2.7 GB | 256K | |
| Qwen3.5 4B | `qwen3.5:4b-q4_K_M`／`4b-q8_0`／`4b-mtp-q4_K_M` | 3.3／5.2／4.1 GB | 256K | 現行預設；mtp 版帶 MTP head |
| Qwen3.5 9B | `qwen3.5:9b-q4_K_M`／`9b-q8_0`／`9b-mtp-q4_K_M` | 6.6／10／9.0 GB | 256K | |
| Gemma 4 E2B | `gemma4:e2b-it-q4_K_M`／`e2b-it-qat`／`e2b-it-q8_0` | 4.6／4.3／6.0 GB | 128K | 2.3B effective（含 embedding 5.1B） |
| Gemma 4 E4B | `gemma4:e4b-it-q4_K_M`／`e4b-it-qat`／`e4b-it-q8_0` | 6.6／6.1／9.0 GB | 128K | 4.5B effective（含 embedding 8B）；`gemma4:latest` 指向這個尺寸級距 |
| Gemma 4 12B | `gemma4:12b-it-q4_K_M`／`12b-it-qat`／`12b-it-q8_0` | 8.0／7.2／13 GB | 256K | 11.95B；超出 3–7 GB 預算 |
| Ministral 3 14B | `ministral-3:14b`（另有 `14b-instruct-2512-q4_K_M`） | 本次未抓 | — | Apache-2.0 |
| Hy-MT2 7B／1.8B | `kaelri/hy-mt2:7b-q4_K_M`、`:7b-q8_0`、`:1.8b-q4_K_M`、`:1.8b-q8_0`（社群）；或 `hf.co/tencent/Hy-MT2-1.8B-GGUF:Q4_K_M`（官方 GGUF） | 本次未抓 | — | 翻譯專用，不是通用 LLM |
| TranslateGemma | `translategemma:4b`／`:12b` | 3.3／8.1 GB（上一份報告） | — | 基於 Gemma 3，Gemma Terms |

出處：[Ollama qwen3.5 tags](https://ollama.com/library/qwen3.5/tags)；[Ollama gemma4 tags](https://ollama.com/library/gemma4/tags)；[Ollama gemma4](https://ollama.com/library/gemma4)；[gemma-4-E4B-it card](https://huggingface.co/google/gemma-4-E4B-it)；[Ollama ministral-3:14b](https://ollama.com/library/ministral-3:14b)；[kaelri/hy-mt2](https://ollama.com/kaelri/hy-mt2)；[Ollama translategemma](https://ollama.com/library/translategemma)

- Gemma 4 E2B／E4B 的輸入含 text、image、audio，音訊 encoder 約 300M、視覺 encoder 約 150M 參數；Ollama 頁面沒有解釋檔案大小的範圍 — [Ollama gemma4](https://ollama.com/library/gemma4)
- Qwen3.5 全部 tag 都是 text＋image 輸入、256K context — [Ollama qwen3.5 tags](https://ollama.com/library/qwen3.5/tags)
- Ollama 最新上架清單（2026-12-06）中 1B–14B 的通用新模型只有 `lfm3:1.7b`、`mimo-v2.6:9b` 等，沒有新的 Qwen／Gemma／Phi／Llama 小模型 — [Ollama search (newest)](https://ollama.com/search?q=&o=newest)

**VRAM 與速度（全部是社群數字或估算，可靠度低）**
- 第三方指南的估算表：Gemma 4 E2B 約 3 GB（Q4_K_M）／5 GB（Q8）；E4B 約 5 GB／8 GB；文章大多數值沒有標明是實測 [社群，估算] — [runaihome／dev.to: Gemma 4 GPU guide](https://dev.to/jovan_chan_9500711396d4e6/google-gemma-4-for-local-ai-which-size-fits-your-gpu-2026-guide-4l4b)
- 另一個計算器網站估 Gemma 4 E4B Q4_K_M 在 RTX 4060 8GB 上約 31.5 tok/s、需要約 8.2 GB VRAM（會部分 offload）[社群，估算；**與上一條的 5 GB 矛盾**] — [willitrunai](https://willitrunai.com/es/can-run/gemma-4-e4b-on-rtx-4060-8gb)
- 一支影片的摘要回報 Gemma 4 E4B 44 tok/s、Qwen 3.5 4B 41 tok/s，GPU 不明 [社群，二手摘要] — [magica 影片摘要](https://magica.com/youtube-summarizer/comparing-gemma-4-and-qwen-3536-models-speed-and-memory-usage-across-different-hardware-tfRa9H7MNfE)
- kikitori 自己的實測（RTX 5070、qwen3.5）：翻譯 P90 < 0.3 s — `d:\workspace\kikitori\reports\效能與翻譯改進調查 2026-12.md`（專案內部文件，無外部 URL）

**授權**

| 模型 | 授權 | 商用 | 轉散布限制 | 出處 |
|---|---|---|---|---|
| Qwen3.5（4B／9B） | Apache-2.0 | 可 | 無額外限制 | [Qwen3.5-4B card](https://huggingface.co/Qwen/Qwen3.5-4B) |
| **Gemma 4（全尺寸）** | **Apache-2.0**（Gemma 3 及 TranslateGemma 仍是 Gemma Terms of Use） | 可 | 無額外限制 | [Google blog: Gemma 4](https://blog.google/innovation-and-ai/technology/developers-tools/gemma-4/)；[gemma-4-E4B-it card](https://huggingface.co/google/gemma-4-E4B-it)；[TNW](https://thenextweb.com/news/google-gemma-4-open-models-apache-2-launch) |
| Qingqiu-MT-9B | Apache-2.0 | 可 | 無額外限制 | [Qingqiu-MT-9B card](https://huggingface.co/WPS-Qingqiu/Qingqiu-MT-9B) |
| Ministral 3（3B／8B／14B） | Apache-2.0 | 可 | 無額外限制 | [Mistral docs](https://docs.mistral.ai/models/ministral-3-14b-25-12.md)；[arXiv 2601.08584](https://arxiv.org/html/2601.08584v1) |
| Phi-4（14B） | MIT | 可 | 無額外限制 | [phi-4 card](https://huggingface.co/microsoft/phi-4) |
| Aya Expanse 8B | CC-BY-NC-4.0＋Cohere Labs AUP | **不可** | 僅非商用 | [aya-expanse-8b card](https://huggingface.co/CohereLabs/aya-expanse-8b) |
| Hy-MT2（1.8B／7B） | Tencent HY Community License | 有條件 | 授權文字寫明不適用於歐盟；月活超過 1 億的服務要另外取得授權。第三方 FlagOS 重新包裝頁標成 Apache-2.0，與 Tencent 原授權矛盾，不可依賴 | [tencent/Hy-MT2-7B](https://huggingface.co/tencent/Hy-MT2-7B)（本次只看到搜尋摘要，沒有讀 LICENSE 原文） |
| Lumen（Qwen-MT-Lumen，14.8B） | 二手來源稱 Apache-2.0 | 待確認 | 待確認 | [llmreference](https://www.llmreference.com/model/qwen-mt-lumen)；[HF ATH-MaaS/Lumen_wmt26](https://huggingface.co/ATH-MaaS/Lumen_wmt26) |

- WMT26 受限組的規則是 ≤20B 參數，且提交時要以某種開源授權釋出權重 — [WMT26 translation task](https://www2.statmt.org/wmt26/translation-task.html)
- Qingqiu-MT-9B 的 model tree 列出 4 個量化衍生模型，但頁面沒寫格式；搜尋沒有找到 WPS 官方的 GGUF，也沒有找到 Ollama 上的 tag — [Qingqiu-MT-9B card](https://huggingface.co/WPS-Qingqiu/Qingqiu-MT-9B)
- Lumen 的架構是 Qwen3-14B 的尺寸，但 vocab_size 152064（原版 151936）、rope_theta 10000（原版 1000000），二手來源稱 context 上限 4096 [二手來源] — [HF ATH-MaaS/Lumen_wmt26](https://huggingface.co/ATH-MaaS/Lumen_wmt26)；[llmreference](https://www.llmreference.com/model/qwen-mt-lumen)

### Inferences
- **VRAM 分級的實際組合**（檔案大小＋約 0.5–1 GB runtime，屬估算）：
  - 3–4 GB：`qwen3.5:4b-q4_K_M`（3.3 GB）是唯一有證據的選項；`qwen3.5:2b-q8_0`（2.7 GB）沒有任何翻譯評測。
  - 5–6 GB：`qwen3.5:4b-q8_0`（5.2 GB）或 `gemma4:e2b-it-q4_K_M`（4.6 GB）；E2B 沒有任何翻譯評測。
  - 6.5–7.5 GB：`gemma4:e4b-it-q4_K_M`（6.6 GB）、`gemma4:e4b-it-qat`（6.1 GB）或 `qwen3.5:9b-q4_K_M`（6.6 GB）。WMT26 的人評偏向 Gemma 4-4B；Qingqiu-MT-9B 若有 GGUF 也落在這一級。
  - `gemma4:12b`（7.2–8.0 GB）在 12 GB 顯卡上與 Whisper turbo 並存勉強可行，8 GB 顯卡不行。
- Gemma 4 E4B 的語言模型本體只有 4.5B「effective」參數，生成速度應該接近 4B 級而不是 9B 級（影片摘要的 44 對 41 tok/s 方向一致），但 VRAM 佔用接近 9B。也就是說它是「用 9B 的記憶體換 4B 的速度與（WMT26 上）較好的品質」。這需要在 RTX 5070 上實測 tokens/s 與載入後的實際 VRAM。
- Ollama 載入 Gemma 4 E4B 時是否一定會把音訊／視覺 encoder 放進 VRAM，沒有文件說明；兩個第三方 VRAM 估算（5 GB 對 8.2 GB）互相矛盾，可能就是差在這裡。
- 授權面，Gemma 4 改成 Apache-2.0 之後，「Qwen3.5 是唯一授權乾淨的選項」這個舊結論不再成立；Gemma 4、Qingqiu-MT-9B、Ministral 3、Phi-4 都可以商用且沒有轉散布限制。kikitori 本身不打包模型（由 Ollama 下載），所以授權主要影響「能不能列為預設推薦」。

### Gaps
- **沒有找到任何可靠的實測 tokens/s**（RTX 4060／5070、Ollama、Q4_K_M）給 Qwen3.5 4B／9B 或 Gemma 4 E2B／E4B／12B；現有數字都是計算器估算或硬體不明的影片摘要。
- Gemma 4 E4B 在 Ollama 的實際 VRAM 佔用（含／不含 encoder）沒有可靠來源。
- 本次**沒有查證授權**的家族：Tiny Aya、GLM-4-9B、Granite 4.x、Llama 4／3.3（Llama Community License 的 7 億 MAU 條款）、GPT-OSS、Mistral Small／Nemo、DeepSeek 蒸餾模型、MiniCPM。
- Hy-MT2 的 LICENSE 原文（是否仍排除 UK、南韓，或只排除 EU）沒有讀到；搜尋摘要只提到 EU。
- Lumen 的授權與 GGUF 是否存在，沒有在官方 card 上確認。
- `ministral-3` 各 tag 的檔案大小、`qwen3.6` 是否有 ≤14B 的 tag，沒有抓。
