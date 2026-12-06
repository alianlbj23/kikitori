# ASR 與翻譯模型如何搭配：日文即時語音翻譯的 cascade 與完整組合（截至 2026-12）

> 調查日期：2026-12-06。標記：【官方 findings】＝IWSLT／WMT 主辦方論文；【同儕審查】；【公司官方】＝model card、release notes、官方 README（數字為自報）；【未審查】＝arXiv 預印本；【社群】＝個人或社群 repo（不符合主流來源標準，只當線索）；【專案內部】＝kikitori repo 的規格或實測；【未核對】＝本次只從搜尋摘要或記憶讀到，沒有打開原文逐字確認。
> 與既有兩份報告（`reports/VTuber 直播模型選型調查.md`、`reports/效能與翻譯改進調查 2026-12.md`）重複的內容不再展開，只寫新的或當時未定的部分。
> IWSLT 2025／2026 findings 的內容是本次把 PDF 下載後用 `pdftotext` 抽文字讀的；表格欄位對齊有部分靠推斷，已逐處註明。

---

## 1. IWSLT 2025 與 2026：cascade（ASR＋LLM）還贏 end-to-end 嗎？前段系統用什麼元件？

### Takeaway
兩年的結論一致且更強了：2025 年 offline 前三名多為 cascade，2026 年 simultaneous track「除了一個 end-to-end 提交外，所有隊伍都用 cascade」，而且 2026 年的 cascade 幾乎清一色是「Parakeet 或 Qwen3-ASR ＋ Qwen3.5（含 4B）」，和 kikitori 的架構（ASR＋Qwen3.5:4b＋LCP 重翻）同型。但**兩年都沒有任何「日文當來源語言」的賽道**，日文只當目標語（2025 simultaneous en→ja；2026 offline 與 subtitling 的 en→ja），2026 simultaneous 連 en→ja 都拿掉了。

### Cited Findings

**IWSLT 2025（2025-07，ACL Anthology 2025.iwslt-1.44）**
- Offline track（en→de／ar／zh，沒有日文）：en→de 自動指標排名 KIT 第一、NYA、NeMo 次之；原文「These top-3 systems perform better than the others by a large margin, e.g., a 0.1 COMET score, and most of them are based on the cascaded architecture rather than end-to-end.」【官方 findings】— [IWSLT 2025 Findings](https://aclanthology.org/2025.iwslt-1.44.pdf)
- KIT（offline 第一，cascade）：固定視窗切段（chunk size 25）→ 多個 ASR 的 ensemble → 用 Llama3 8B 微調的 LLM 把多份轉寫「重新合併」→ Tower 7B 翻譯 → Tower 13B 做自動後編輯（APE）。也就是「多個 ASR 假設＋LLM 融合」是冠軍系統的一環【官方 findings】— [IWSLT 2025 Findings](https://aclanthology.org/2025.iwslt-1.44.pdf)
- NYA（en→zh／ar 第一，cascade）：Whisper medium ASR；MT 是 Transformer NMT＋X-ALMA LLM，n-best 合併後用 COMET-based MBR 重排；音訊用 SHAS 切段【官方 findings】— [IWSLT 2025 Findings](https://aclanthology.org/2025.iwslt-1.44.pdf)
- End-to-end 的 offline 提交（CUNI-NL：Seamless-v2-large／Whisper-v3-large encoder＋Llama3 8B／EuroLLM 9B／Gemma3 12B；NAIST：SALMONN，或 Whisper large-v3 encoder＋DeCo projector＋Qwen2.5）排在後段；「constrained with LLMs」的提交在各領域幾乎都墊底（ITV 領域除外）【官方 findings】— [IWSLT 2025 Findings](https://aclanthology.org/2025.iwslt-1.44.pdf)
- 2025 人評結論：專為 offline 建的系統（沒有延遲、指令或字幕長度限制）比其他賽道系統高出 1 分以上的平均 DA【官方 findings】— [IWSLT 2025 Findings](https://aclanthology.org/2025.iwslt-1.44.pdf)
- Simultaneous track 2025（en→de／zh／ja、cs→en；首次改成不分段的長音訊；首次允許 LLM）：en→ja 的延遲區間定得比其他語言寬——低延遲 0–3.5 s、高延遲 3.5–5 s（en→de 是 0–2／2–4 s，en→zh 是 0–2.5／2.5–4 s）。這是主辦方對「英日語序差距大」的制度性承認【官方 findings】— [IWSLT 2025 Findings](https://aclanthology.org/2025.iwslt-1.44.pdf)
- 2025 主辦方基線：cascade 基線＝Whisper-large-v3-turbo＋M2M100，兩者都用 Local Agreement「上線化」，並把上一段的轉寫當 ASR context；direct 基線＝SeamlessM4T＋Local Agreement【官方 findings】— [IWSLT 2025 Findings](https://aclanthology.org/2025.iwslt-1.44.pdf)
- en→ja 2025 結果（Table 26；數值由 pdftotext 讀出，**列對齊為推斷**，與正文排名「高延遲：CUNI、NAIST、Baseline；低延遲：NAIST、Baseline」一致）：高延遲 CUNI BLEU 33.44／COMET 0.841（StreamLAAL test 4.23 s）；NAIST 23.99／0.787（3.25 s）；Baseline-VAD 13.76／0.667。低延遲 NAIST 23.84／0.786（2.83 s）；Baseline 11.32／0.591【官方 findings】— [IWSLT 2025 Findings](https://aclanthology.org/2025.iwslt-1.44.pdf)
- CUNI 的 en→ja 系統＝Whisper-large-v3（AlignAtt 上線化）當 ASR＋EuroLLM（Local Agreement 上線化）當 MT，並用「前一段譯文當 context」與「提示領域術語」。主辦方把它列在 direct track，但依描述實質是 ASR→LLM 兩段式【官方 findings】— [IWSLT 2025 Findings](https://aclanthology.org/2025.iwslt-1.44.pdf)；CUNI 系統論文自報比主辦基線在 en→de／zh／ja dev set 上高 13–22 BLEU【未核對，搜尋摘要】— [arXiv 2506.17077](https://arxiv.org/pdf/2506.17077)
- NAIST 的 en→ja 系統（真正的 end-to-end）＝SHAS 切段＋Whisper-large-v3 encoder＋DeCo projector＋Qwen2.5-7B-Instruct（LoRA），離線訓練後用 Local Agreement 做同步【官方 findings】— [IWSLT 2025 Findings](https://aclanthology.org/2025.iwslt-1.44.pdf)
- en→ja 人評（專業口譯員、MQM 類，兩場 ACL talk 共 91 行，Table 20；Critical 與 Major 權重 5、Minor 權重 1）：CUNI 錯誤分數 32（0 critical／3 major／17 minor）；NAIST 高延遲 123（8／12／23）；NAIST 低延遲 129（12／9／24）。兩段式的 CUNI 錯誤分數約為 end-to-end NAIST 的 1/4【官方 findings】— [IWSLT 2025 Findings](https://aclanthology.org/2025.iwslt-1.44.pdf)
- 2025 其他 cascade 提交：OSU＝Whisper-Large-V2＋Silero VAD 切段＋4-bit 量化的 Gemma3-12B-Instruct（對話式 prompt、單句滑動視窗記憶）；UPV＝Whisper-Large-V3-Turbo（改良 LCP）＋NLLB-3.3B（RALCP＋wait-k）。這兩隊在一般測試集較差，但在「口音英語」測試集明顯較好，OSU 最佳（延遲也較高）【官方 findings】— [IWSLT 2025 Findings](https://aclanthology.org/2025.iwslt-1.44.pdf)
- 2025 simultaneous 結論原文：除 CUNI 的 cs→en 外，「submissions for this year's shared task all feature large language models」【官方 findings】— [IWSLT 2025 Findings](https://aclanthology.org/2025.iwslt-1.44.pdf)

**IWSLT 2026（2026-07，ACL Anthology 2026.iwslt-1.39，pp. 336–422）**
- Simultaneous track 2026 的語言方向是 English→{German, Chinese, Italian} 與 Czech→English，**沒有日文**；延遲區間統一為低 0–2 s、高 2–4 s（LongYAAL）；主指標改為 COMET-XL；評測工具 OmniSTEval；Docker 提交在單張 H100 80 GB 上跑【官方 findings】— [IWSLT 2026 Findings](https://aclanthology.org/2026.iwslt-1.39.pdf)
- 2026 simultaneous 結論原文：「with the exception of a single end-to-end submission, all participating teams adopted cascaded approaches」「The submissions highlight a clear trend toward incorporating large language models」【官方 findings】— [IWSLT 2026 Findings](https://aclanthology.org/2026.iwslt-1.39.pdf)
- 2026 各隊元件（主辦方描述）【官方 findings】— [IWSLT 2026 Findings](https://aclanthology.org/2026.iwslt-1.39.pdf)：
  - **NeMo（各延遲區間排名第一，所有語言對都在 Pareto frontier）**：Parakeet 家族 ASR（`nvidia/parakeet-unified-en-0.6b`）＋Qwen 3.5 系 LLM 翻譯；transducer 連續吐出 end-of-utterance token 才開始翻譯；翻譯用 LCP policy。
  - **MLLP-VRAIN UPV**（高延遲很強，低延遲掉得最多）：Parakeet＋Qwen 3.5，SoftLCP（用 Ratcliff/Obershelp 找錨點、放寬 LCP）。
  - **PINCH-AST**：Parakeet-TDT-0.6B-v3（cs→en）或 **Qwen3-ASR-1.7B**（其他三個方向）＋**Qwen3.5-4B 翻譯**＋SimulStream 的「character-level、CJK-aware LCP re-translation」；ASR 每次吃「上次句界以來累積的全部音訊」，在連續假設間做字元級 LCP 找穩定前綴。**這是和 kikitori 最接近的公開系統**（同一個 4B 翻譯模型、同一種重翻＋LCP 策略）。
  - **CUNI-ALIGN**：Qwen3-ASR-1.7B＋**Gemma 4 E4B-it** 翻譯，把 AlignAtt 改到 decoder-only LLM（離線挑出翻譯專用的 attention heads），用 vLLM 加速。
  - **CUHKSZ**（end-to-end 式的 speech-LLM agent）：Qwen3-Omni-30B-A3B 多輪對話，每個音訊視窗當一個 user turn，模型自己輸出 `<wait>` token 決定 READ／WRITE，在「語法感知 chunk」上微調。
  - **CPII-HK**：Qwen3-Omni 離線模型＋測試時的 wait-k 變體＋Silero VAD 混合切段＋response prefilling＋KV cache。
  - **CUNI-POCKET（唯一被主辦方稱為 end-to-end 的提交）**：Canary 1B（`nvidia/canary-1b-v2`）＋AlignAtt，保留最近 30 秒音訊的滑動視窗。
  - **UW**：SeamlessM4T-medium＋動態 attention masking（en→zh 各測試集 COMET 0.33–0.50，遠低於其他隊）。
- en→zh 2026 結果（Table 36，ACL talks 測試集低延遲區；COMET／BLEU／LongYAAL 秒）：NeMo 0.81／46.31／4.2；CPII-HK 0.76／44.06／2.8；CUHKSZ 0.73／41.47／2.1；Baseline 0.72／40.68／2.7；PINCH-AST 0.70／36.95／2.3；CUNI-ALIGN 0.69／32.40／2.2；MLLP-VRAIN UPV 0.65／43.03／2.6（**列對齊為 pdftotext 推斷**）。Qwen3.5-4B 的 PINCH-AST 落在基線附近、比用較大 Qwen3.5 的 NeMo 低約 0.11 COMET【官方 findings】— [IWSLT 2026 Findings](https://aclanthology.org/2026.iwslt-1.39.pdf)
- 2026 的延遲現象：compute-aware 延遲平均比 compute-unaware 高約 0.3 s；1B 參數的 CUNI-POCKET 差距反而最大（>0.4 s）；**YouTube 來源的 YODAS 測試集延遲平均比其他測試集高約 1.0 s，品質也下降**，主辦方歸因於領域與聲學不匹配【官方 findings】— [IWSLT 2026 Findings](https://aclanthology.org/2026.iwslt-1.39.pdf)
- 2026 Extra Context 子賽道（提供對應的 ACL 論文 PDF）：幾乎所有提交都因額外 context 變好；MLLP-VRAIN UPV 平均 +2.75 COMET；主辦方結論是 context「對實體辨識與翻譯有正面影響」，但增益大小取決於整合方式。CUHKSZ 的做法是把「每場的專有名詞」（低延遲）或「論文摘要」（高延遲）注入 system prompt【官方 findings】— [IWSLT 2026 Findings](https://aclanthology.org/2026.iwslt-1.39.pdf)
- Offline track 2026 新增日文為**目標語**（en→ja：TV series、科學簡報、call center、YouTube、商業新聞）並新增「language-agnostic」子賽道；但 findings 寫明 en→de 與 en→zh 只有 HW-TSC 一隊參加（未見 en→ja 結果表）。HW-TSC 是 cascade：VAD→兩階段轉寫（先粗轉寫取時間戳、依時間戳重切、再辨識）→翻譯，「All components—VAD, ASR, and MT—are implemented using Qwen-family LLMs … of varying sizes (0.6M, 4B, and 8B parameters)」（「0.6M」為原文，疑為 0.6B）【官方 findings】— [IWSLT 2026 Findings](https://aclanthology.org/2026.iwslt-1.39.pdf)
- 2026 offline 的領域難度：多人互動與聲學條件差的領域（TV Series、口音對話、**YouTube 影片**）自動分數「substantially lower」；單人科學簡報分數高得多【官方 findings】— [IWSLT 2026 Findings](https://aclanthology.org/2026.iwslt-1.39.pdf)
- 2026 低資源賽道的 CATENG 隊結論：「cascaded systems continue to outperform end-to-end speech translation, with performance primarily being constrained by ASR quality over MT」【官方 findings，轉述參賽隊】— [IWSLT 2026 Findings](https://aclanthology.org/2026.iwslt-1.39.pdf)
- 2026 Subtitling 賽道有 en→ja 字幕；日文字幕的閱讀速度上限設為 4 cps（中文 9、非 CJK 21），主辦方自己指出這個門檻「extremely strict」；AppTek 的日文 ITV 官方 chrF 只有 12.19（中文 28.14），主辦方歸因於日文沒有空白分詞造成的對齊與計分問題【官方 findings】— [IWSLT 2026 Findings](https://aclanthology.org/2026.iwslt-1.39.pdf)

**跨賽事的獨立比較：「Hearing to Translate」（FBK 等，arXiv 2512.16378，v4 2026-04-25，已被 TACL 接受）**
- 6 個 SpeechLLM（Phi-4-Multimodal、Qwen2-Audio、Qwen3-Omni、DeSTA2、Voxtral、Spire）對 4 個 direct 語音基礎模型（Whisper、Seamless、Canary、OWSM）與 12 個 cascade（上述 4 個 ASR × Aya Expanse／Gemma3／Tower+），16 個 benchmark、13 個語言對、9 種困難條件。**語言對不含日文**（en↔de／fr／it／es／pt／zh 與 en→nl）【同儕審查（TACL 接受，引用的是 arXiv 版）】— [Papi et al.](https://arxiv.org/html/2512.16378v4)
- 總結原文：「cascaded systems remain the most reliable solution overall」「most recent SpeechLLMs can match or even outperform cascades in various settings」「integrating an LLM, either within the model or in a pipeline, is essential for high-quality speech translation」【同上】— [Papi et al.](https://arxiv.org/abs/2512.16378)
- 最強 SpeechLLM 是 Qwen3-Omni；最強 cascade 是 Canary 或 Whisper 搭 Aya【同上】— [Papi et al.](https://arxiv.org/html/2512.16378v4)

### Inferences
- 【推論】kikitori 的架構（VAD 切句→Whisper→Qwen3.5 4B／9B→LCP 重翻）在 2026 年已是 IWSLT simultaneous 的主流設計，不是落後的折衷；PINCH-AST 幾乎是同一張設計圖。
- 【推論】2026 年前段系統的 ASR 從 Whisper 換成 Parakeet／Qwen3-ASR，主因是英文來源與串流需求（Parakeet-unified 是英文模型），**不能**直接推到日文來源；日文來源在 IWSLT 沒有任何對照。
- 【推論】同樣是 cascade，名次差距主要來自 LLM 大小與有沒有微調（NeMo 對 PINCH-AST 約 0.11 COMET），以及 ASR 端的句界判斷；這支持「在 VRAM 允許時 9B 優先於 4B」的現行推薦。
- 【推論】YODAS（YouTube）在 2026 兩個賽道都是最難的領域，和 VTuber 直播最接近；公開排名中的科學簡報分數不能當直播品質的預期。

### Gaps
- IWSLT 2025／2026 **沒有 ja→en、ja→zh 任何賽道**；也沒有 zh-TW。日文來源的 cascade vs end-to-end 沒有任何官方 findings 等級的比較。
- 2026 offline 的 en→ja 是否有人提交、結果如何：findings 正文只提 HW-TSC 的 en→de／en→zh，本次沒有在附錄找到 en→ja 表（未逐頁核對附錄）。
- NeMo 2026 使用的 Qwen3.5 尺寸、是否微調：findings 只寫「Qwen 3.5-based LLMs」，需看 NeMo 系統論文（未讀）。
- 2025 Table 25／26 中哪些列帶星號（cascade 標記）在抽文字時遺失。

---

## 2. End-to-end／speech-LLM 選項：能吃日文音訊直接輸出譯文的模型（品質、是否免 PyTorch、VRAM、授權）

### Takeaway
在「本機、執行時不用 PyTorch、可商用、最好走 Ollama」的限制下，目前沒有一個 end-to-end 選項同時滿足「有日文來源的品質證據」與「可部署」：Whisper translate 只有 ja→en 且品質輸給 cascade；Seamless 是 CC-BY-NC；Canary 沒有日文；Voxtral、Phi-4-multimodal 沒有日文翻譯數字且主要靠 Transformers。2026 年新出現、值得列入實驗的只有兩條：**Gemma 4 E4B（Apache-2.0，原生 ASR＋語音翻譯，音訊上限 30 秒）**與 **Qwen3-ASR（Apache-2.0，已有社群 GGUF／ONNX，但只做轉寫）**。

### Cited Findings

| 模型 | 日文音訊→譯文 | 日文品質證據 | 免 PyTorch 執行 | 規模 | 授權 | 判定 |
|---|---|---|---|---|---|---|
| Whisper `task=translate` | 只有 ja→en | Kotoba 自測：輸給 cascade（見下） | 是（CT2） | 同 large-v3 | MIT | 只能當 en 目標的對照組 |
| SeamlessM4T v2／Seamless Streaming | 是 | 沒找到 ja 分項 | 否（實務上） | large | **CC-BY-NC-4.0** | 排除（非商用） |
| Canary-1b-v2 | 否（25 種歐語） | — | NeMo | 1B | CC-BY-4.0 | 排除（無日文） |
| Voxtral Mini／Small | 未驗證 | 論文無日文表 | 主要是 Transformers／MLX | 4.7B／24.3B | Apache-2.0 | 觀察 |
| Phi-4-multimodal | 是（日文在音訊語言清單） | 卡片只有圖，無 ja 數字 | 有官方 ONNX 版 | 5.6B | MIT | 需實驗；音訊建議 ≤40 s |
| Qwen3-Omni | 是 | Hearing to Translate 最強 SpeechLLM，但無日文 | llama.cpp 支援【未核對】 | IWSLT 用的是 30B-A3B | 【未核對】 | 消費級 GPU 太大 |
| Qwen3-ASR 0.6B／1.7B | 只轉寫 | 自報為主 | 社群 GGUF（transcribe.cpp／llama.cpp＋mmproj）、ONNX | 0.6B／1.7B | Apache-2.0 | ASR 候選，需自測 |
| Gemma 4 E4B | 是（ASR＋AST） | 只有總分，無日文 | Ollama 音訊輸入僅確認 MLX | 4.5B 有效參數 | Apache-2.0 | **需實驗的新候選** |
| LFM3-audio（Ollama） | 宣稱 18 種語言的 ASR／翻譯／TTS | 無 | Ollama library | 1.7B 級 | 【未核對】 | 觀察 |

- **Whisper translate 對 cascade（日文來源，唯一找到的直接對照）**：Kotoba 團隊的 `japanese-asr/ja-cascaded-s2t-translation`（kotoba-whisper ASR＋NLLB-200 翻譯）在 ja→en 上報的是**WER（越低越好，用 WER 評翻譯並不常見）**：cascade＋NLLB-200-3.3B CoVoST2 64.3／FLEURS 67.1；＋distilled-600M 68.2／72.2；end-to-end 的 `openai/whisper-large-v3` 71.0／86.1、large-v2 66.4／78.8、medium 70.3／97.2、small 97.3／132.2。cascade 在兩個資料集都優於 Whisper 直接翻譯，FLEURS 差距更大【公司官方，自報；頁面無發布日期，所屬 collection 更新於 2024-09-27】— [ja-cascaded-s2t-translation](https://huggingface.co/japanese-asr/ja-cascaded-s2t-translation)
- 同一張卡的速度（10 秒音訊的平均秒數，硬體未標）：cascade＋NLLB-600M 0.108 s、＋3.3B 0.173 s；whisper-large-v3 直接翻譯 0.061 s。即兩段式多花約 0.05–0.11 s【公司官方，自報】— [ja-cascaded-s2t-translation](https://huggingface.co/japanese-asr/ja-cascaded-s2t-translation)
- Whisper 論文：CoVoST2 X→en zero-shot 平均 29.1 BLEU；X→en 翻譯訓練資料共 125,000 小時；「翻譯資料量與 BLEU 的相關只有 R²=0.24」【同儕審查，ICML 2023】— [Whisper 論文](https://arxiv.org/abs/2212.04356)
- large-v3-turbo 是用「不含翻譯資料」的多語轉寫資料微調的，OpenAI 說明 turbo 不適合 translate 任務【公司官方；**未核對**，依先前閱讀的 turbo 公告】— [openai/whisper discussion #2363](https://github.com/openai/whisper/discussions/2363)
- **SeamlessM4T v2**：model card 授權為 `cc-by-nc-4.0`；語音輸入支援 101 種語言含日文；Seamless 論文自報 into-English 的 S2TT 比強 cascade 高 1.3 BLEU（整體平均，非日文分項）【公司官方】— [seamless-m4t-v2-large card](https://huggingface.co/facebook/seamless-m4t-v2-large/blob/main/README.md)、[SeamlessM4T 論文](https://arxiv.org/abs/2308.11596)
- IWSLT 的實測對 Seamless 不利：2025 年 direct 基線（SeamlessM4T＋Local Agreement）在各方向都排最後或接近最後；2026 年以 SeamlessM4T-medium 為底的 UW 是 en→zh 分數最低的提交（COMET 0.33–0.50）【官方 findings】— [IWSLT 2025](https://aclanthology.org/2025.iwslt-1.44.pdf)、[IWSLT 2026](https://aclanthology.org/2026.iwslt-1.39.pdf)
- **Canary-1b-v2**：1B 參數、25 種歐洲語言、CC-BY-4.0（WhisperLiveKit README 的描述）【公司官方，經第三方 README 轉述】— [WhisperLiveKit README](https://raw.githubusercontent.com/QuentinFuxa/WhisperLiveKit/main/README.md)
- **Voxtral**（Mistral，2025-07）：Mini 4.7B（語言解碼器 3.6B）、Small 24.3B，音訊 encoder 640M；32K context 可處理 40 分鐘音訊；Apache-2.0。FLEURS 語音翻譯表只有 en↔de／es／fr／it，Voxtral Small 全勝 GPT-4o mini Audio 與 Gemini 2.5 Flash（例 en→de 47.0 vs 44.5／44.6 BLEU），Whisper large-v3 只有 X→en（de→en 46.1 vs Voxtral Small 56.6）。**論文沒有任何日文的 ASR 或翻譯數字**【公司官方，未審查】— [Voxtral 論文](https://arxiv.org/html/2507.13264v1)
- Voxtral Realtime（串流 ASR，Apache-2.0）自報在 13 種語言含日文、韓文、中文上轉寫表現強【公司官方，未審查；**未核對**，搜尋摘要】— [arXiv 2602.11298](https://arxiv.org/html/2602.11298)
- Hearing to Translate 中 Voxtral 對不流暢語音最穩（Δdisfluency 3.9，Whisper+Aya 5.9，Qwen2-Audio 21.6，Seamless 44.7）；DeSTA2 與 Qwen2-Audio 在長音訊「extreme length degradation（Δlength≈91–94）」；「all SpeechLLMs except Spire show equal or greater robustness [to noise] than both SFMs and cascades」；語言對不含日文【同儕審查】— [Papi et al.](https://arxiv.org/html/2512.16378v4)
- **Phi-4-multimodal-instruct**（Microsoft，2025-02）：5.6B 參數、MIT；音訊語言含 English、Chinese、German、French、Italian、Japanese、Spanish、Portuguese；官方另有 `Phi-4-multimodal-instruct-onnx`；卡片說語音翻譯整體勝過 Whisper-v3 與 SeamlessM4T-v2-Large，但數字只在圖片裡，本次讀不到日文分項；音訊「about 40 seconds」內表現才令人滿意【公司官方】— [Phi-4-multimodal card](https://huggingface.co/microsoft/Phi-4-multimodal-instruct)
- **Qwen3-Omni**：Hearing to Translate 的最強 SpeechLLM（FLEURS xCOMET 類分數 en-x 94.4、x-en 93.5；專有名詞正確率 74.5%，高於最佳 cascade 的 65–68%）【同儕審查】— [Papi et al.](https://arxiv.org/html/2512.16378v4)；IWSLT 2026 兩隊（CUHKSZ、CPII-HK）用的是 `Qwen3-Omni-30B-A3B`【官方 findings】— [IWSLT 2026](https://aclanthology.org/2026.iwslt-1.39.pdf)
- llama.cpp 在 release b8769（4 月 12 日）加入 Qwen3-Omni 與 Qwen3-ASR 的音訊輸入支援【**未核對**，二手部落格】— [creativeainews](https://www.creativeainews.com/blog/llama-cpp-audio-qwen3-omni-multimodal/)
- **Qwen3-ASR**（Alibaba，2026-01）：技術報告稱以 Apache 2.0 釋出；支援語言含日文；社群有 transcribe.cpp 用的 GGUF（1.7B 的 Q4_K_M 檔 1.23 GB）、llama.cpp 用的 GGUF（需另帶 mmproj）、onnx-asr 用的三圖 ONNX（含 int8）。日文 CER 沒有乾淨的獨立數字：一個微調者在 17,619 段「吵雜裝置」日文資料上量到基礎模型 Micro-CER 0.343；另一個 66 段的小測試報 11.1%（bf16 與 int8 相同）——資料集不同，不能互比【公司官方＋社群，**社群數字未核對**】— [Qwen3-ASR 技術報告](https://arxiv.org/html/2601.21337)、[handy-computer GGUF](https://huggingface.co/handy-computer/Qwen3-ASR-1.7B-gguf)、[OpenVoiceOS ONNX](https://huggingface.co/OpenVoiceOS/qwen3-asr-1.7b-onnx)
- **Gemma 4 E4B-it**（Google；技術報告標 7 月 2 日）：Apache 2.0；4.5B 有效參數（含 embedding 8B）；E2B、E4B、12B 原生支援音訊；任務是「Automatic speech recognition (ASR) and speech-to-translated-text translation across multiple languages」；**音訊上限 30 秒**；卡片自報 CoVoST 35.54、FLEURS 0.08（越低越好）；語音翻譯的建議 prompt 是「Transcribe the following speech segment in {SOURCE_LANGUAGE}, then translate it into {TARGET_LANGUAGE}.」——也就是官方建議的用法本身就是「先轉寫再翻譯」的模型內 cascade。沒有日文分項【公司官方】— [gemma-4-E4B-it card](https://huggingface.co/google/gemma-4-E4B-it)
- Ollama v0.33.3（2026-09-02）release notes：「gemma4 now supports images and audio on MLX engine」（MLX＝Apple Silicon）。v0.40.12（2026-10-27）加入 Liquid AI 的 LFM3 家族，其中 `lfm3-audio`：「speech recognition, translation, and text-to-speech in 18 languages」；v0.40.13（2026-10-28）LFM3 可在 Linux 與 Windows 執行【公司官方】— [Ollama releases](https://github.com/ollama/ollama/releases)
- Gemma 4 E4B 在 IWSLT 2026 已被當**文字翻譯模型**用於 cascade（CUNI-ALIGN：Qwen3-ASR-1.7B＋Gemma 4 E4B-it），低延遲 en→zh ACL 測試集 COMET 0.69（PINCH-AST 的 Qwen3.5-4B 為 0.70）【官方 findings】— [IWSLT 2026](https://aclanthology.org/2026.iwslt-1.39.pdf)

### Inferences
- 【推論】對 kikitori，end-to-end 路線目前沒有可上線的選項；最務實的用途是把 Whisper `translate`（ja→en）當成「零額外 VRAM 的 en 字幕後備」做 A/B，但 Kotoba 的數字顯示它會輸給 cascade，而且 turbo 不能用於 translate，只能用 large-v3。
- 【推論】Gemma 4 E4B 值得做一次實驗的理由是三件事同時成立：Apache-2.0、Ollama library 有、官方把語音翻譯列為支援任務。但風險也明確：Windows／NVIDIA 上 Ollama 是否接受 gemma4 的音訊輸入未確認；30 秒上限；沒有日文數字；失去 kikitori 在兩段之間做的事（術語表、原文顯示、振假名、幻覺過濾）。
- 【推論】SpeechLLM 相對 cascade 的優勢（抗噪、專有名詞）正好是直播的痛點，所以這條線應持續觀察；但所有證據都不含日文來源，也都是 24–30B 級模型（Voxtral Small、Qwen3-Omni）的結果，小模型（Voxtral Mini、Phi-4-mm、Gemma 4 E4B）是否保有優勢沒有證據。

### Gaps
- SeamlessM4T v2、Whisper 各尺寸、Phi-4-multimodal 的 **CoVoST2 ja→en BLEU 分項**：本次都沒讀到原始表格（Whisper 論文附錄、Seamless 附錄、Phi-4 卡片圖片）。
- Qwen3-Omni、LFM3 的授權原文未核對；LFM3-audio 的 18 種語言是否含日文未核對。
- Ollama 在 Windows／Linux（llama-server 引擎）是否支援 gemma4 的音訊輸入：只找到二手鏡像說「v0.33.3 gemma4: image and audio input support，26B/31B 不支援音訊」，官方 release notes 只寫 MLX。
- 沒有任何 end-to-end 模型有 ja→zh（更不用說 zh-TW）的語音翻譯數字。

---

## 3. 錯誤傳遞：日文 ASR 錯誤與輸出風格如何傷到 LLM 翻譯，哪些技術有用

### Takeaway
最清楚的兩個結論：（1）對日文，**zero-shot 讓 LLM 修 ASR 結果沒有用，CER 已低時 N-best 修正還會變差**，有效的是「多系統假設融合」或「提供 context／術語給翻譯端」；（2）即時翻譯的主流策略已收斂到「**re-translation＋LCP／LocalAgreement 類的前綴穩定**」，日文語序問題靠放寬延遲（IWSLT 給 en↔ja 多 1–1.5 秒）與等句界，而不是固定的 wait-k。

### Cited Findings

**錯誤傳遞的量級與型態**
- 「translation quality is tightly coupled to ASR accuracy」；在噪音下「SFMs used as ASR components in cascades often hallucinate」，而 LLM「lacking access to the original audio, propagate or amplify these errors」【同儕審查，TACL】— [Papi et al.](https://arxiv.org/html/2512.16378v4)
- 同一研究：「the choice of LLM plays a central role in NE and terminology accuracy」；人評中「wrong terminology represents the second most frequent error type, attesting to 11.5-12.5% of the identified errors」；「systems that handle NEs well also handle terminology well」【同儕審查】— [Papi et al.](https://arxiv.org/html/2512.16378v4)
- WMT25 的 speech domain（Whisper-large-v3 轉寫再翻）是各語言對中最難的領域；ja→zh 參考譯文的 GEMBA 分數從 social 的 86.6 掉到 speech 的 72.6（既有報告已引）【官方 findings】— [WMT25 Findings](https://aclanthology.org/2025.wmt-1.22.pdf)
- IWSLT 2026 低資源賽道參賽隊結論：cascade 的表現「primarily being constrained by ASR quality over MT」【官方 findings，轉述參賽隊】— [IWSLT 2026](https://aclanthology.org/2026.iwslt-1.39.pdf)

**LLM 修正 ASR（日文證據）**
- 京都大學等的日文 GER benchmark（Ko、Li、Yang、Kawahara，arXiv 2408.16180v2，2024-10-11）：ASR 用 Whisper-Large-v3 等，LLM 用 ELYZA-japanese-Llama-2-7b 與 Qwen1.5-7B（**微調過**）。CER 高時有效：SPREDS-U1-ja 上 Whisper-Large-v3 12.91% → 7.77%（日文 prompt 7.63%）。CER 低時無效甚至變差：CSJ Eval1 上 Whisper-Large-v2 基線 3.4 → 單系統 N-best GER 後 3.7（Elyza）／3.9（Qwen1.5）；失敗來自 LLM 的幻覺與重複（個例到 18.8% CER）。作者提出的 multi-pass augmented GER＝輸入端合併多個 ASR 系統的假設、輸出端合併多個 LLM 的修正、再用 ROVER 重打分，才不比輸入差【未審查；CSJ 表的欄位對齊由摘要工具讀出，視為近似】— [arXiv 2408.16180](https://arxiv.org/html/2408.16180v2)
- Hitachi（Interspeech 2025）：不微調的 zero-shot LLM 修正在 CSJ 上幾乎無效（CER 15.5 → 15.4／15.7）；微調＋簡化假名讀音才降到 13.7，罕見詞召回 44.5 → 82.0；用 IPA 反而惡化到 27.3（既有報告 Q5 已引）【同儕審查】— [Yamashita et al.](https://www.isca-archive.org/interspeech_2025/yamashita25_interspeech.html)
- IWSLT 2025 offline 冠軍 KIT：多個 ASR 的 ensemble 輸出交給「task-adapted LLM（Llama3 8B）」重新合併，再翻譯，再用 Tower 13B 做 APE——**有效的 LLM 修正形式是「多假設融合＋微調」，而且是離線系統**【官方 findings】— [IWSLT 2025](https://aclanthology.org/2025.iwslt-1.44.pdf)
- 「Cascaded ST 仍有其位置」一文（arXiv 2502.00377）主張把**多個 ASR 候選**一起送給翻譯端來減輕錯誤傳遞；CoVoGER（EMNLP 2025）是涵蓋 15 種 ASR 語言與 28 個翻譯方向的 N-best LLM 改寫 benchmark【**未核對**，搜尋摘要；是否含日文未確認】— [arXiv 2502.00377](https://arxiv.org/pdf/2502.00377)、[CoVoGER](https://aclanthology.org/anthology-files/pdf/emnlp/2025.emnlp-main.320.pdf)

**在翻譯端補 context／術語（比修 ASR 更有證據）**
- IWSLT 2026 Extra Context 賽道：把相關文件給系統，幾乎所有提交都變好，最高平均 +2.75 COMET（MLLP-VRAIN UPV）；「clear benefits—particularly for resolving domain-specific vocabulary and translating specialized entities」，但增益「varied significantly depending on the system's integration strategy」（NeMo 幾乎沒差）。CUHKSZ 的整合法＝把每場的專有名詞清單（低延遲）或摘要（高延遲）放進 system prompt【官方 findings】— [IWSLT 2026](https://aclanthology.org/2026.iwslt-1.39.pdf)
- IWSLT 2025 的 CUNI（en→ja 人評最佳）：「including previous translation as context and prompting for in-domain terminology」；OSU：對話式 prompt＋「single-sentence sliding window memory bank for prior context」；UPV：訓練時隨機前置最多 10 句前文；主辦 cascade 基線：把上一段轉寫當 ASR context【官方 findings】— [IWSLT 2025](https://aclanthology.org/2025.iwslt-1.44.pdf)
- 多輪對話式翻譯（前幾輪原文＋自身譯文）ja→zh COMET 80.84 → 81.93（Qwen2.5-7B，既有報告 T3 已引）【同儕審查，Findings of EMNLP 2025】— [Hu et al.](https://aclanthology.org/2025.findings-emnlp.1289)
- 實務專案的觀察：LiveCaptions-Translator 的 README 建議用 LLM 類翻譯引擎，理由是它們較能處理不完整句子與上下文【社群 README】— [LiveCaptions-Translator](https://raw.githubusercontent.com/SakiRinn/LiveCaptions-Translator/master/README.md)

**ASR 輸出風格與切段**
- Whisper 直接跑在小片段上會「loses context, cuts words mid-syllable, and produces poor transcription」（WhisperLiveKit 以此說明為何需要串流 policy）【社群 README】— [WhisperLiveKit](https://raw.githubusercontent.com/QuentinFuxa/WhisperLiveKit/main/README.md)
- IWSLT 2025 KIT：測試多種切段法後，「fixed-window chunking with a chunk size of 25 consistently yields the best performance」（offline 長音訊）【官方 findings】— [IWSLT 2025](https://aclanthology.org/2025.iwslt-1.44.pdf)
- IWSLT 2026 HW-TSC 的兩階段轉寫：先粗轉寫取時間戳→依時間戳重新切音訊→再辨識，然後才翻譯【官方 findings】— [IWSLT 2026](https://aclanthology.org/2026.iwslt-1.39.pdf)
- Gemma 4 官方 ASR／AST prompt 明確要求輸出格式（只輸出轉寫、不換行、數字寫成阿拉伯數字）——官方把「轉寫風格正規化」當成語音翻譯 prompt 的一部分【公司官方】— [gemma-4-E4B-it card](https://huggingface.co/google/gemma-4-E4B-it)
- 日文字幕的可讀性約束：IWSLT 2026 subtitling 對日文用 4 cps 上限，主辦方稱「extremely strict」【官方 findings】— [IWSLT 2026](https://aclanthology.org/2026.iwslt-1.39.pdf)

**SOV／動詞句尾與同步策略**
- IWSLT 2025 給 en→ja 的延遲區間（低 0–3.5 s、高 3.5–5 s）比 en→de（0–2／2–4 s）寬 1–1.5 秒【官方 findings】— [IWSLT 2025](https://aclanthology.org/2025.iwslt-1.44.pdf)
- 2025–2026 前段系統實際使用的策略：Local Agreement（主辦基線、NAIST、CUNI 的 MT 端）、AlignAtt（CUNI 的 Whisper 端、CUNI-POCKET、CUNI-ALIGN）、LCP／SoftLCP／CJK-aware 字元級 LCP 重翻（NeMo、UPV、PINCH-AST）、等 end-of-utterance 才翻（NeMo）、LLM 自己輸出 `<wait>`（CUHKSZ）、測試時 wait-k 變體（CPII-HK）【官方 findings】— [IWSLT 2025](https://aclanthology.org/2025.iwslt-1.44.pdf)、[IWSLT 2026](https://aclanthology.org/2026.iwslt-1.39.pdf)
- 2026 的代價實例：等句界的 NeMo 在 en→zh context 賽道延遲高達 10.86 s，主辦方個案分析指出它「often buffers an entire Chinese sentence and emits it well after the corresponding speech has ended」；同一系統在 YODAS／Bloomberg 測試集的 LongYAAL 是數十秒（表中 36.3、52.7）【官方 findings】— [IWSLT 2026](https://aclanthology.org/2026.iwslt-1.39.pdf)
- 2026 結論：「higher latency does not always yield proportional translation quality improvements, particularly for the top-performing submissions」【官方 findings】— [IWSLT 2026](https://aclanthology.org/2026.iwslt-1.39.pdf)
- 固定 wait-k 對動詞句尾語言的問題：關鍵動詞在句尾時，k 小的 wait-k 模型「is forced to hallucinate the verb to satisfy the policy」（Sony 的 Hikari 預印本，針對 en→ja／de／ru 提出不靠外部 policy 的 end-to-end 模型，自稱優於大 38 倍的 IWSLT 2026 提交；arXiv 2603.11578，2026-03-12，v2 2026-09-10）【未審查；引句來自搜尋摘要，**未核對**】— [arXiv 2603.11578](https://arxiv.org/abs/2603.11578)
- 口譯員對遠距語言對的策略是 chunk-wise monotonic translation（CWMT，順著來源語序一塊一塊譯）；NAIST 的 LLM-SI-Corpus 依 CWMT 用 LLM 改寫語料，自報能同時改善同步翻譯的品質與延遲；EMNLP 2024 的 Simul-MuST-C 發現「monotonicity 提升與品質、延遲的改善相關」。這些都是 **en→ja 方向**【同儕審查（EMNLP 2024）；**未核對**，搜尋摘要】— [LLM-SI-Corpus](https://arxiv.org/pdf/2404.12299)、[Simul-MuST-C](https://aclanthology.org/2024.emnlp-main.1238.pdf)
- re-translation 在 normalized erasure < 0.2 時品質不輸 streaming 方法（既有報告已引）【同儕審查，IWSLT 2020】— [Arivazhagan et al.](https://arxiv.org/pdf/2004.03643)
- Self-Speculative Biased Decoding（Zoom）：把上一版譯文當 draft，從第一個不一致處重生成，Qwen3 4B Q4_K_M 自報加速 1.53 倍、erasure 1.26 → 0.82（既有報告 T4 已引）【公司官方，未審查】— [arXiv 2509.21740](https://arxiv.org/abs/2509.21740)

### Inferences
- 【推論】kikitori 的雙路徑（即時＝重翻＋LCP；完整＝等 VAD 句尾才定稿）對日文來源是合理的：日文述語在句尾，ja→en／zh 的即時譯文在動詞出現前本來就不可靠，所以「即時路徑只求穩定前綴、完整路徑才算數」和 IWSLT 的做法一致；不建議引入固定 wait-k。
- 【推論】NeMo 的教訓是「只靠 ASR 的 end-of-utterance 才翻」在 YouTube 類音訊會讓延遲失控；kikitori 以 VAD 靜音＋最長句長上限雙重切句可避免同類問題，值得在 vtuber_eval 中保留「最長等待」指標。
- 【推論】對專有名詞與同音字，證據支持的順序是：翻譯端的術語／本場資訊（IWSLT 2026 context 賽道）＞ASR prompt／hotword（官方自稱不可靠）＞LLM 自由修正（日文證據為負）。這和既有報告 Q1、Q5 的方向一致，本次補上了 IWSLT 2026 的獨立證據。
- 【推論】「把 N-best 送給翻譯 LLM」在小模型上風險高於收益：日文 GER 的失敗模式（幻覺、重複）正是 4B–9B 模型的弱點，而且 CT2 Whisper 的即時路徑是 greedy，沒有現成 N-best；若要試，只在完整路徑（beam 5）用 top-2 並以 translate_eval 驗證。

### Gaps
- **沒有找到任何量化「日文特有 ASR 錯誤類型（同音異字、助詞脫落、漢字／假名選擇、無標點）對 LLM 翻譯品質影響」的論文**。上述證據不是泛語言，就是只量 CER。這一項只能靠 kikitori 自己的「人工轉寫 vs ASR 輸出」對照實驗（既有報告的評測設計）回答。
- 日文無標點輸入對 LLM 翻譯的影響、標點復原模型（例如日文 BERT 標點）在 cascade 中的增益：沒有找到符合來源標準的日文數字。
- ja→en／ja→zh 方向（動詞句尾在**來源**端）的同步翻譯 policy 研究：近年論文幾乎全是 en→ja；ja 來源只找到 2015 年的規則重排研究（He et al.）的二手描述。
- CoVoGER、arXiv 2502.00377 是否含日文及其具體數字未核對。

---

## 4. 開源即時翻譯專案（以日文為目標或常用於日文）用什麼 ASR＋翻譯組合

### Takeaway
知名專案幾乎都是 cascade，而且翻譯端正從 NLLB／線上 API 轉向「OpenAI 相容的本機 LLM（Ollama／llama.cpp）」；但**沒有一個專案公布日文的品質或延遲實測**，它們提供的是「可選清單」而不是「推薦組合」。有量測數字的只有 Kotoba 的 cascade 模型卡。

### Cited Findings
- **WhisperLiveKit**（Apache-2.0）：ASR 後端 `faster-whisper`、`mlx-whisper`、`whisper`、`openai-api`、`funasr`（SenseVoiceSmall：zh／yue／en／ja／ko）、`voxtral`／`voxtral-mlx`（Voxtral Mini 4B）、`qwen3-vllm`／`qwen3-streaming`（Qwen3-ASR）、`canary`；串流 policy 預設 `simulstreaming`（AlignAtt，README 標為「SOTA 2025」），另有 `localagreement`（「SOTA 2023」）。翻譯：`--target-language` 啟用 NLLW（NoLanguageLeftWaiting，基於 distilled NLLB，號稱 200 種語言），`--nllb-size` 600M（預設）或 1.3B，`--nllb-backend` transformers（預設）或 ctranslate2；另有 `--translation-backend alignatt`（以 AlignAtt4LLM sidecar 接串流 LLM，append-only 提交）；`--direct-english-translation` 讓 STT 模型直接輸出英文。README 警告 Whisper 的語言自動偵測「tends to bias towards English」。沒有 VRAM 數字，benchmark 是在 H100 上以每種語言 6 分鐘 LibriVox 量的【社群／官方 README】— [WhisperLiveKit README](https://raw.githubusercontent.com/QuentinFuxa/WhisperLiveKit/main/README.md)
- WhisperLiveKit 的作者（Quentin Fuxa 與 Dominik Macháček）即 IWSLT 2026 的 CUNI-ALIGN 隊（Qwen3-ASR-1.7B＋Gemma 4 E4B＋AlignAtt4LLM），README 中的 `alignatt` 翻譯後端對應該系統【官方 findings】— [IWSLT 2026](https://aclanthology.org/2026.iwslt-1.39.pdf)
- **Kotoba `ja-cascaded-s2t-translation`**（Apache-2.0；kotoba-whisper＋NLLB-200）：唯一附日文數字的 cascade 參考實作（數字見第 2 節）；NLLB 尺寸從 distilled-600M 到 3.3B，越大越好但差距小（CoVoST2 WER 68.2 → 64.3）【公司官方，自報】— [ja-cascaded-s2t-translation](https://huggingface.co/japanese-asr/ja-cascaded-s2t-translation)
- **LiveCaptions-Translator**（Windows）：ASR 完全交給 Windows 11（22H2 以上）內建的 Live Captions；翻譯後端有 LLM 類（Ollama、OpenAI 相容 API、OpenRouter）與傳統類（Google Translate 預設、DeepL、Youdao、Baidu、MTranServer、LibreTranslate）；README 推薦 LLM 類，理由是能處理不完整句子與上下文；沒有推薦具體模型，沒有延遲數字【社群 README】— [LiveCaptions-Translator](https://raw.githubusercontent.com/SakiRinn/LiveCaptions-Translator/master/README.md)
- **VoiceTransl**（GalTransl 系的音訊／影片字幕工具，GPLv3，README 註明「不得用于商业用途」）：ASR 已改用「CrispASR 的 Qwen3-ASR 與強制對齊」產生帶時間軸字幕；翻譯支援線上（任何 OpenAI 相容介面）與本機（Sakura、GalTransl、Ollama、llama.cpp）；支援日、英、韓、俄、法；「翻譯引擎支持調整顯存占用」；沒有品質數字【社群 README】— [VoiceTransl](https://raw.githubusercontent.com/shinnpuru/VoiceTransl/main/README.md)
- **Buzz**（MIT）：多種 Whisper 後端（CUDA、Apple Silicon、whisper.cpp 的 Vulkan）、支援 Hugging Face 上的 Whisper 類模型、可即時轉寫麥克風並有簡報視窗；README 只說可離線翻譯音訊，沒說明方法，也沒有 VRAM 數字【社群 README】— [Buzz README](https://raw.githubusercontent.com/chidiwilliams/buzz/main/README.md)
- IWSLT 的開源參考實作可視為「研究界推薦的組合」：2025 基線 Whisper-large-v3-turbo＋M2M100＋Local Agreement；2026 用 SimulStream 工具組（PINCH-AST 的 CJK-aware LCP 重翻層即來自它）【官方 findings】— [IWSLT 2025](https://aclanthology.org/2025.iwslt-1.44.pdf)、[IWSLT 2026](https://aclanthology.org/2026.iwslt-1.39.pdf)

### Inferences
- 【推論】社群工具的共同趨勢有三：ASR 從 Whisper 擴到 Qwen3-ASR／Voxtral／Parakeet；翻譯從 NLLB 與線上 API 轉向本機 LLM；串流 policy 從 LocalAgreement 轉向 AlignAtt。前兩項 kikitori 已經在做或已評估；第三項受 CT2 拿不到 cross-attention 的限制（既有報告 R4）。
- 【推論】kikitori 在這群專案中的差異點是「有自己的日文直播評測集與 VRAM 分級推薦」；其他專案都沒有公布日文實測，所以無法從它們得到「哪一組最好」的答案。
- 【推論】VoiceTransl 由 Whisper 換到 Qwen3-ASR 是「日文 ACG 字幕社群認為 Qwen3-ASR 值得換」的訊號，但屬離線字幕、無數字，且該專案授權（GPLv3＋非商用聲明）與 Sakura（CC BY-NC-SA）都不能進 kikitori 的推薦。

### Gaps
- **VRCT 等 VRChat 翻譯工具**：README 抓取只回傳一個檔案路徑（實際內容在 `docs/readmes/README.en.md`），本次沒有讀到它用的 ASR／翻譯組合。
- **RealtimeSTT 系工具、Subtitle Edit**：本次沒有查。
- 所有上述專案都沒有公布日文的品質或端到端延遲數字；WhisperLiveKit 的 benchmark 結果只連結圖表，README 沒有文字數字。
- Sakura／GalTransl 用於即時音訊（非離線字幕）的實測：沒有找到。

---

## 5. VRAM 預算：8／12／16 GB 消費級 GPU 上哪些 ASR＋LLM 放得下

### Takeaway
有文件依據的結論是：8 GB 放得下「Whisper turbo＋large-v3（int8_float16）＋4B LLM（Q4_K_M，約 3.3 GB）」；12 GB 要讓 ASR 用 int8 才放得下 9B（約 6.6 GB）；16 GB 可以 ASR 全 float16＋9B。公開來源只有零散的單元件數字（faster-whisper 官方只量過 large-v2），**「ASR＋LLM 同卡」的實測只有 kikitori 自己的規格表**；外部專案與論文都沒有消費級 GPU 的組合記憶體數字（IWSLT 是在 H100／H200 80 GB 上跑）。

### Cited Findings

**ASR 單元件**
- faster-whisper 官方 README（large-v2、13 分鐘音訊、RTX 3070 Ti 8 GB、beam 5）：faster-whisper fp16 **4525 MB**、int8 **2926 MB**；fp16 batch 8 為 6090 MB、int8 batch 8 為 4500 MB；對照 openai/whisper fp16 4708 MB、whisper.cpp（Flash Attention）4127 MB、transformers（SDPA）4960 MB【公司官方，自報；官方沒有 large-v3 或 turbo 的 VRAM 表】— [faster-whisper README](https://raw.githubusercontent.com/SYSTRAN/faster-whisper/master/README.md)
- large-v3-turbo（CT2）在 RTX 2080 Ti 上約 2.5 GB（fp16）／1.5 GB（int8）【社群；**未核對**，搜尋摘要】— [deepdml turbo-ct2 discussion](https://huggingface.co/deepdml/faster-whisper-large-v3-turbo-ct2/discussions/3)
- kikitori 規格（registry 量測值，含一份約 500 MiB 的 CUDA context）：即時 turbo＋完整 large-v3 全 float16 共 **5970 MiB**；turbo f16＋v3 int8 共 3940 MiB；兩者都 int8_float16 共 **2880 MiB**；small int8＋v3 int8 共 2290 MiB；兩條路徑共用同一份 large-v3 權重時 f16 4682 MiB、int8 2652 MiB【專案內部】— `d:\workspace\kikitori\docs\specs\hardware.md`「8 GB 以上等級的組合」
- Qwen3-ASR-1.7B 的社群量化檔：transcribe.cpp 用的 Q4_K_M GGUF 檔案 1.23 GB；另一社群列表報 q8_0 RAM 峰值 5.05 GB、fp16 6.47 GB（硬體未標）【社群；**未核對**】— [handy-computer GGUF](https://huggingface.co/handy-computer/Qwen3-ASR-1.7B-gguf)、[OpenASR](https://huggingface.co/OpenASR/qwen3-asr-1.7b)

**LLM 單元件**
- Ollama library：`qwen3.5:9b`（Q4_K_M）約 6.6 GB、`qwen3.5:4b` 約 3.3 GB；MLX 版 9b-mlx 8.9 GB、4b-mlx 4.0 GB（既有報告已引）【公司官方】— [Ollama qwen3.5](https://ollama.com/library/qwen3.5)
- TranslateGemma 在 Ollama：4b 3.3 GB、12b 8.1 GB（既有報告已引）【公司官方】— [Ollama translategemma](https://ollama.com/library/translategemma)
- kikitori 預設組的權重大小：`hy-mt1.5-7b`（Q4_K_M）4.6 GB、`hy-mt1.5-1.8b`（Q8_0）1.9 GB、Sakura-GalTransl-7B-v3 IQ4_XS 4.3 GB【專案內部】— `d:\workspace\kikitori\docs\specs\translate.md`
- Ollama 在 < 24 GiB VRAM 時預設 `num_ctx` 4096（影響 KV cache 佔用；既有報告已引）【公司官方】— [Ollama context length](https://docs.ollama.com/context-length)
- 量化對日文的風險：Q4_K_M 是 4-bit 中損失最小的（Qwen3-8B en→ja COMET 85.7 → 85.6），但 Cohere 的研究指出日文在自動指標掉 1.7% 時人評掉 16.0%（既有報告已引）【未審查／同儕審查】— [Marie & Fujita](https://arxiv.org/abs/2508.20893)、[Cohere, Findings of EMNLP 2024](https://aclanthology.org/2024.findings-emnlp.935/)
- 參考尺寸：Gemma 4 E4B 4.5B 有效參數（含 embedding 8B）；Phi-4-multimodal 5.6B；Voxtral Mini 4.7B、Small 24.3B；IWSLT 2026 用的 Qwen3-Omni 是 30B-A3B【公司官方／官方 findings】— [gemma-4-E4B-it](https://huggingface.co/google/gemma-4-E4B-it)、[Phi-4-mm](https://huggingface.co/microsoft/Phi-4-multimodal-instruct)、[Voxtral](https://arxiv.org/html/2507.13264v1)、[IWSLT 2026](https://aclanthology.org/2026.iwslt-1.39.pdf)

**ASR＋LLM 同卡的組合（只有 kikitori 內部有完整表）**
- kikitori 的預算公式：翻譯預算＝VRAM − 1024 MiB（桌面保留）− ASR；≥ 7.5 GB 推薦 9B，否則 4B（門檻已含 KV cache 餘裕）。`recommend()` 的實際輸出【專案內部；規格註明實際 VRAM 以端到端驗收量測為準，推薦只在 RTX 5070 12 GB 上實測】— `d:\workspace\kikitori\docs\specs\hardware.md`：

| GPU VRAM（MiB） | 即時／完整 ASR | ASR 佔用 | 翻譯預算 | 翻譯模型 |
|---|---|---|---|---|
| 16303（16 GB） | turbo f16／v3 f16 | 5970 | 9.09 GB | qwen3.5:9b |
| 12227（12 GB，RTX 5070） | turbo int8／v3 int8（f16 時只剩 7.09 GB，放不下 9B） | 2880 | 8.13 GB | qwen3.5:9b |
| 11264（11 GB） | turbo f16／v3 f16（全 int8 也只有 7.19 GB） | 5970 | 4.17 GB | qwen3.5:4b |
| 10240（10 GB） | turbo f16／v3 int8 | 3940 | 5.15 GB | qwen3.5:4b |
| 8188（8 GB） | turbo int8／v3 int8 | 2880 | 4.18 GB | qwen3.5:4b |
| 7680（8 GB 級下限） | small int8／v3 int8 | 2290 | 4.26 GB | qwen3.5:4b |
| 6144（6 GB） | base int8／turbo int8 | 1190 | 3.84 GB | qwen3.5:4b |

- kikitori 在 RTX 5070 上的延遲實測：turbo greedy 約 0.15 s、large-v3 0.27–0.41 s、翻譯 P90 < 0.3 s；Ollama 換模型要 1.5–18 s，所以即時與完整路徑共用同一個翻譯模型【專案內部】— `d:\workspace\kikitori\docs\specs\translate.md`、`d:\workspace\kikitori\reports\效能與翻譯改進調查 2026-12.md`
- 外部對照：IWSLT 2025 的 OSU 用「4-bit 量化的 Gemma3-12B＋Whisper-Large-V2」；IWSLT 2026 的 PINCH-AST 用「Qwen3-ASR-1.7B＋Qwen3.5-4B」；主辦方的執行環境是單張 H200（2025）／H100 80 GB（2026），findings 沒有任何 VRAM 佔用數字【官方 findings】— [IWSLT 2025](https://aclanthology.org/2025.iwslt-1.44.pdf)、[IWSLT 2026](https://aclanthology.org/2026.iwslt-1.39.pdf)
- WhisperLiveKit 的 `qwen3-streaming` 文件建議「每張 GPU 只規劃一個即時 session」；README 沒有 VRAM 數字【社群 README】— [WhisperLiveKit](https://raw.githubusercontent.com/QuentinFuxa/WhisperLiveKit/main/README.md)

### Inferences
- 【推論】以單元件數字粗估可換用的組合（都**未實測**，只做加總）：
  - 8 GB：ASR int8 約 2.9 GB＋4B LLM 3.3 GB＋桌面 1 GB ≈ 7.2 GB，幾乎沒有餘裕；`translategemma:4b`（3.3 GB）或 `hy-mt1.5-1.8b`（1.9 GB）可替換 4B；9B 放不下。
  - 12 GB：ASR int8 2.9 GB＋9B 6.6 GB＋1 GB ≈ 10.5 GB；`hy-mt1.5-7b`（4.6 GB）可讓 ASR 回到 float16（5.97＋4.6＋1 ≈ 11.6 GB）；`translategemma:12b`（8.1 GB）即使 ASR 全 int8 也超出（2.9＋8.1＋1 ≈ 12.0 GB）。
  - 16 GB：ASR f16 5.97 GB＋9B 6.6 GB＋1 GB ≈ 13.6 GB，還有約 2 GB 可給較大 context、Q5／Q6 量化，或 `translategemma:12b`（需 ASR 改 int8）。
- 【推論】若把 ASR 換成 Qwen3-ASR-1.7B Q4（檔案約 1.2 GB），即時與完整兩條路徑共用一個模型，8 GB 卡理論上可多出約 1.5 GB 給 LLM；但這需要新後端（llama.cpp／transcribe.cpp 或 onnxruntime）、日文品質未驗證、而且會失去「turbo 即時＋v3 定稿」的雙路徑設計。
- 【推論】單一 speech-LLM（Gemma 4 E4B、Phi-4-mm、Voxtral Mini，約 4.5–5.6B）取代「ASR＋4B LLM」在 VRAM 上不會更省：Q4 量化後約 3–5 GB，和「ASR int8 2.9 GB＋4B 3.3 GB」同一量級，換不到明顯空間，卻沒有日文品質證據。
- 【推論】同卡時 Whisper 與 LLM 會搶算力（不只搶記憶體）；IWSLT 2026 量到 compute-aware 延遲平均多 0.3 s，是在 80 GB 的 H100 上，消費級 GPU 的額外延遲只會更高，需要自己量。

### Gaps
- faster-whisper 官方沒有 large-v3、large-v3-turbo 的 VRAM 表；turbo 的數字只有社群貼文（未核對）。
- Ollama 載入後的**實際** VRAM（權重＋KV cache＋compute buffer）在 qwen3.5 4B／9B、`num_ctx` 4096 下的官方數字：沒有；Qwen3.5 與 HY-MT1.5 的 model card 都沒有消費級 GPU 的 VRAM 或延遲數字（既有報告已列為缺口，本次仍未補上）。
- 沒有任何外部專案或論文公布「日文 ASR＋翻譯 LLM 同卡」在 8／12／16 GB 上的實測記憶體與延遲；本節的組合表全部來自 kikitori 內部規格，外部只能提供單元件數字。
- Gemma 4 E4B、Qwen3-ASR 在 Ollama／llama.cpp 上帶音訊輸入時的 VRAM：沒有找到可信數字。
