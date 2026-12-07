# 日語 ASR 模型比較（2026-12，本機即時字幕用）

> 調查日期：2026-12-06。前一份調查：`research_notes/VTuber 直播模型選型調查/asr_models.md`（2026-11-05）；這份只寫**新增或不同**的部分，舊數字（kotoba model card、parakeet-ja model card、anime-whisper、Barański ICASSP 2025 等）不重複，需要時請回查舊檔。
> 標記：[self-reported] = 模型作者自己的卡片/論文；[獨立] = 第三方量測；[部落格] = 公司技術部落格或個人文章，未經同儕審查。
> 重要提醒：本次找到的 2026 年日語比較**幾乎全是部落格等級**，測試集很小（10 分鐘上下），各家正規化與平均方式不同，**不同來源的 CER 不能互相比較**，只能看同一張表內的相對順序。

## Q1. 哪些模型在公開日語基準上的 CER 最低？

### Takeaway
沒有單一模型在所有基準上都贏。朗讀語音（JSUT / FLEURS）上 Whisper large-v3、parakeet-tdt_ctc-0.6b-ja、kotoba-whisper-v2.0、Qwen3-ASR-1.7B 彼此差距只有 1–2 個百分點；真正拉開差距的是**自然對話/綜藝/動漫**類音訊，在唯一一份這類測試（Neosophie，20 段、約 10 分鐘）裡 Qwen3-ASR-1.7B（CER 14.0%）與 Whisper large-v3-turbo（18.4%）明顯領先，kotoba-whisper-v2.0（49.5%）與 ReazonSpeech 系列（32.9–44.5%）墊底。2026 年新出現的候選是 Cohere Transcribe（03-2026）、Qwen3-ASR、Haas-ja-v1.0、Nemotron 3.5 ASR Streaming、Fun-ASR-Nano；沒有任何一個在「對話類日語」上有可信證據顯示穩定贏過 Whisper large-v3 / turbo，只有 Qwen3-ASR-1.7B 有部落格等級的證據。

### Cited Findings

**A. HEROZ Tech Blog，2026-08-18 [獨立][部落格]** — 11 個模型，每個資料集抽約 10 分鐘（FLEURS ja 46 句、Common Voice ja 26.0 127 句、JSUT basic5000 132 句），NVIDIA A100，逐句推論，CER 為**逐句計算後取 macro 平均**（對單一離群值非常敏感），正規化：NFKC、去空白/標點/符號 — [HEROZ Tech Blog](https://techblog.heroz.jp/entry/2026/08/18/120000)

| 模型 | FLEURS | Common Voice 26 | JSUT | RTF (A100) | VRAM (MB，載入前後差) |
|---|---|---|---|---|---|
| openai/whisper-large-v3 | 4.24% | 28.61% | 7.01% | 0.15–0.23 | 3,611 |
| openai/whisper-large-v3-turbo | 3.88% | 75.55%※ | 7.22% | 0.04–0.09 | 1,658 |
| kotoba-tech/kotoba-whisper-v2.0 | 5.88% | 26.62% | 7.36% | 0.03–0.08 | 1,550 |
| Qwen/Qwen3-ASR-0.6B-hf | 8.44% | 34.12% | 11.90% | 0.10–0.17 | 1,492 |
| Qwen/Qwen3-ASR-1.7B-hf | 5.28% | 26.33% | 8.42% | 0.10–0.17 | 3,886 |
| reazon-research/japanese-zipformer-base-k2-rs35kh | 12.31% | 28.32% | 9.54% | 0.01–0.02 | 816 |
| CohereLabs/cohere-transcribe-03-2026 | 2.89% | 20.22% | 8.59% | 0.04–0.09 | 4,266 |
| nvidia/parakeet-tdt_ctc-0.6b-ja | 5.56% | 21.53% | 6.60% | 0.01–0.03 | 5,328 |
| gpt-transcribe (API) | 4.38% | 23.26% | 6.54% | – | – |
| gpt-4o-transcribe (API) | 2.26% | 26.25% | 5.14% | – | – |
| gpt-4o-mini-transcribe (API) | 4.11% | 27.16% | 6.57% | – | – |

  - ※ turbo 在 Common Voice 的 75.55% 來自**單一句子的重複迴圈**（該句 CER 5,525%），作者保留未剔除；這是 turbo 重複型 hallucination 的實例，不代表整體辨識率 — [HEROZ Tech Blog](https://techblog.heroz.jp/entry/2026/08/18/120000)
  - 這些模型都用 Transformers（PyTorch）跑，不是 CT2/ONNX；VRAM 是載入前後 `nvidia-smi` 差值，不是推論峰值 — [HEROZ Tech Blog](https://techblog.heroz.jp/entry/2026/08/18/120000)
  - HEROZ 結論：既有 Whisper 系統不必只為了精度而更換；parakeet-ja 是速度優先時的候選；公開基準排名不應直接拿來做選型，要用接近目標情境（多人、口吃、重疊、噪音、專有名詞）的音訊自己測 — [HEROZ Tech Blog](https://techblog.heroz.jp/entry/2026/08/18/120000)

**B. Neosophie，2026-05-01（網址 slug 為 2026-02-26，之後多次更新）[獨立][部落格，作者同時販售自家 Qwen3-ASR 微調模型，有利益關係]** — 20 段各約 29 秒、共 580 秒的**真實媒體音訊**（新聞旁白、搞笑/綜藝、戲劇/動漫、商業/實境節目含多人重疊），RTX 5090，temperature 0，corpus-level CER，NFKC + 去標點 — [Neosophie benchmark](https://neosophie.com/en/blog/20260226-japanese-asr-benchmark)

| 模型 | WER | CER | RTF (RTX 5090) |
|---|---|---|---|
| Qwen3-ASR-1.7B | 0.185 | 0.140 | 0.036 |
| Whisper large-v3-turbo（文中稱 "whisper"） | 0.218 | 0.184 | 0.013 |
| mistralai/Voxtral-Mini-4B-Realtime-2602 | 0.239 | 0.212 | 0.209 |
| ibm-granite/granite-speech-4.1-2b | 0.281 | 0.262 | 0.051 |
| CohereLabs/cohere-transcribe-03-2026 | 0.327 | 0.297 | 0.063 |
| nvidia/parakeet-tdt-0.6b-v3（見下方警語） | 0.344 | 0.321 | 0.003 |
| reazonspeech-nemo-v2 | 0.348 | 0.329 | 0.020 |
| ibm/granite-4.0-1b-speech | 0.378 | 0.337 | 0.046 |
| reazonspeech-k2-v2 | 0.461 | 0.445 | 0.027 |
| kotoba-whisper-v2.0 | 0.534 | 0.495 | 0.008 |

  - 文章內部數字不完全一致（例如 Qwen WER 表格 0.185、內文 0.1899；摘要說 9 個模型、表格有 10 列），VRAM 沒有報告 — [Neosophie benchmark](https://neosophie.com/en/blog/20260226-japanese-asr-benchmark)
  - 警語：這份表把 Parakeet 寫成 `parakeet-tdt-0.6b-v3`，但 NVIDIA 官方卡片寫 v3 只支援 25 種歐洲語言，**不含日語** — [nvidia/parakeet-tdt-0.6b-v3](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3)。所以這一列若不是筆誤（實際測的是 `parakeet-tdt_ctc-0.6b-ja`），就是不該被引用的結果；無法判定是哪一種。
  - Cohere Transcribe 在這份對話類測試只排中段（CER 0.297），和它在 HEROZ 朗讀語音測試的第一名（FLEURS 2.89%）方向相反 — [Neosophie benchmark](https://neosophie.com/en/blog/20260226-japanese-asr-benchmark)；[HEROZ Tech Blog](https://techblog.heroz.jp/entry/2026/08/18/120000)

**C. Classmethod（DevelopersIO），2026-09-01 [獨立][部落格]** — FLEURS ja_jp test 全量 650 句（8,511 秒），NVIDIA L40S，批次推論 — [Classmethod](https://dev.classmethod.jp/articles/japanese-asr-l40s-fleurs-benchmark/)

| 模型 | Normalized CER | Raw CER | RTF | 峰值 VRAM（最佳 batch） |
|---|---|---|---|---|
| Whisper large-v3 | 4.49% | 7.51% | 0.0077 | 20.13 GiB |
| Whisper large-v3-turbo（faster-whisper/CT2 FP16） | 4.81% | 8.15% | 0.0048 | 11.10 GiB |
| Parakeet TDT 0.6B Japanese | 5.94% | 9.41% | 0.0004 | 5.50 GiB |
| Kotoba-Whisper v2.2 | 6.92% | 12.27% | 0.0022 | 6.50 GiB |
| ReazonSpeech K2 v2 | 9.40% | 15.01% | 0.0032 | 22.13 GiB |
| Nemotron 3.5（offline） | 13.31% | 16.41% | 0.0011 | 18.03 GiB |
| Nemotron 3.5（NeMo streaming，參考） | 13.46% | 16.42% | 0.0017 | 7.13 GiB |

  - VRAM 是大 batch 下的峰值，**不代表**單串流即時字幕的佔用；作者也註明 FLEURS 是乾淨朗讀語音，不反映噪音或對話 — [Classmethod](https://dev.classmethod.jp/articles/japanese-asr-l40s-fleurs-benchmark/)
  - large-v3 與 turbo 在日語 FLEURS 上只差 0.32 個百分點（4.49 vs 4.81），turbo 快約 1.6 倍 — [Classmethod](https://dev.classmethod.jp/articles/japanese-asr-l40s-fleurs-benchmark/)

**D. ADLIB benchmark（Zenn 個人文章，2026-04-14）[獨立][部落格，作者同時是 lilfugu 模型作者]** — Common Voice ja / JSUT 各 300 句，CER 幾乎不正規化（只做 NFC），另有日英混雜技術用語的 ADLIB 測試集 — [Zenn: ADLIB](https://zenn.dev/holotherapper/articles/adlib-asr-bench)

| 模型 | Common Voice | JSUT | ADLIB CER | ADLIB 用語正確率 |
|---|---|---|---|---|
| Qwen3-ASR-1.7B | 16.6% | 11.1% | 41.7% | 28.9% |
| Whisper large-v3-turbo | 19.0% | 12.0% | 41.9% | 26.8% |
| SenseVoice Small | 23.1% | 16.2% | 56.8% | 6.0% |
| kotoba-whisper-v2.0 | 21.8% | 15.7% | 61.3% | 11.9% |

  - 這是本次找到唯一含 **SenseVoice Small 日語數字**的來源：三項都比 turbo 差 4 個百分點以上 — [Zenn: ADLIB](https://zenn.dev/holotherapper/articles/adlib-asr-bench)

**E. Haas-ja-v1.0（Third Intelligence，2026-10 下旬；GIGAZINE 2026-11-02 報導）[self-reported]** — 以 Parakeet-TDT 為基礎的日語專用模型，615.8M 參數，訓練資料約 46,000 小時（ReazonSpeech、Common Voice 26.0、YODAS、內部資料）。在作者自訂的 asr-ja-bench v1.1（JSUT basic5000、JVNV、TEDxJP-10K、FLEURS、SpeechBSD，共 18,318 句、23.38 小時）上加權 CER strict **6.12%**，宣稱為受測開放模型中最佳，與 GPT-Transcribe（6.07%）相當，比 Parakeet（日語版）低約 1.1 個百分點；各資料集分項數字只在圖片裡，沒有文字 — [HF model card (mirror)](https://huggingface.co/0x3/Haas-ja-v1.0)；[GIGAZINE](https://gigazine.net/news/20261102-haas-ja-v1-asr/)
  - 同一張卡片說 MAI-Transcribe 2、Scribe v2、Gemini 3.1 Pro 等商用模型仍更準 — [HF model card (mirror)](https://huggingface.co/0x3/Haas-ja-v1.0)
  - GIGAZINE 試用時的錯誤例：「くまみね先生」→「くまみ先生」、「邪神ちゃん」→「写真ちゃん」（專有名詞仍會錯） — [GIGAZINE](https://gigazine.net/news/20261102-haas-ja-v1-asr/)

**F. Reazon 新一代 Zipformer（japanese-zipformer-base-k2-rs35kh）[self-reported]** — 96.5M 參數 CTC 模型，ReazonSpeech v2.0 微調，Apache-2.0。CER：JSUT-BASIC5000 9.71%、Common Voice 11.00%、TEDxJP-10K 13.07%（平均 11.26%）；長音訊（JSUT-BOOK）不加 Silero VAD 會失敗，加了之後 20.80% — [HF model card](https://huggingface.co/reazon-research/japanese-zipformer-base-k2-rs35kh)
  - 本次沒有找到 ReazonSpeech v3 或 reazonspeech-k2-v3 存在的證據（搜尋無結果） — [搜尋結果中最接近的是 arXiv 2412.10705](https://arxiv.org/pdf/2412.10705)

**G. Nemotron 3.5 ASR Streaming 0.6B（NVIDIA，2026-06-04）[self-reported]** — 日語（ja-JP）屬於「Transcription-ready」等級；FLEURS ja CER（指定語言）：80 ms chunk 13.87、160 ms 12.90、320 ms 12.22、560 ms 11.91、1.12 s 11.48 — [HF model card](https://huggingface.co/nvidia/nemotron-3.5-asr-streaming-0.6b)。Classmethod 的獨立量測得到 13.3–13.5%，同一測試中 large-v3-turbo 為 4.81% — [Classmethod](https://dev.classmethod.jp/articles/japanese-asr-l40s-fleurs-benchmark/)

**H. Qwen3-ASR 微調/衍生**
  - Ruby-ASR（arXiv 2609.27289，2026-09-23，未經同儕審查）：以 Qwen3-ASR 為 backbone，同時輸出表記與讀音，宣稱在五個日語基準上評估並釋出 checkpoint；摘要頁沒有 CER 數字與授權 — [arXiv 2609.27289](https://arxiv.org/abs/2609.27289)

### Inferences
- 把四份獨立部落格合起來看：**朗讀語音**上 large-v3 ≈ turbo ≈ parakeet-ja ≈ kotoba-v2.0 ≈ Qwen3-ASR-1.7B（差距在量測雜訊內）；**對話/媒體語音**上 Qwen3-ASR-1.7B > Whisper turbo > 其餘，kotoba-whisper-v2.0 與 ReazonSpeech 系列明顯較差。這和前一份調查中 anime-whisper 卡片的方向一致（large-v3/turbo 在 Galgame 語音上贏 kotoba 與 ReazonSpeech），和 kikitori 內部 6 段動畫片段的結果仍然相反。
- 就「是否有東西在日語上贏過現行的 turbo + large-v3 組合」：唯一有跡象的是 **Qwen3-ASR-1.7B**（Neosophie：CER 14.0% vs turbo 18.4%，但只有 10 分鐘、單一來源、作者有利益關係；HEROZ 朗讀語音上反而略輸 large-v3）。證據不足以直接替換，值得列入自家測試集的對照組。
- Cohere Transcribe 是朗讀語音最強的開放模型，但對話類表現不突出，且 2B 參數、VRAM 約 4.3 GB，對「與翻譯 LLM 共用 8–12 GB」不利。
- Haas-ja-v1.0 的 6.12% 是自訂基準加權值，測試集以朗讀/演講/商務對話為主，沒有綜藝、動漫或噪音資料；不能推論到 VTuber 直播。
- Nemotron 3.5 Streaming 是唯一真正低延遲串流的日語候選，但日語 CER 約為 turbo 的 2.5–3 倍，精度不夠當主力。

### Gaps
- **沒有找到任何 2026 年的同儕審查論文**（Interspeech/ICASSP）對這些新模型做日語橫向比較；上面全部是部落格或模型卡。
- CSJ（自發性語音）eval1–3：本次沒有找到任何新模型的數字（前一份調查中 Whale 論文的 Whisper large-v3 16.5–18.4% 仍是唯一線索，且未逐字確認）。
- TEDxJP-10K：只有 Reazon zipformer（13.07%）與前一份的 parakeet-ja（9.0%）有文字數字；Haas-ja 的分項在圖片中未讀到。
- ReazonSpeech test set 上 2026 新模型的數字：沒找到。
- Open ASR Leaderboard（Hugging Face）是否有日語分榜：本次沒有確認。
- Fun-ASR-Nano-2512、SenseVoice 的官方日語 CER：沒找到文字數字（SenseVoice 只有 ADLIB 個人文章）。
- Haas-ja 官方部落格（third-intelligence.com）內文抓不到，發布日與分項數字未直接確認。

## Q2. 各日語候選模型的現況（2026-12）

### Takeaway
相較 11 月的調查，候選名單多了五個值得記錄的模型：Qwen3-ASR（現在有 sherpa-onnx 官方 int8 套件）、Cohere Transcribe 03-2026（有 sherpa-onnx 版）、Haas-ja-v1.0（只能 NeMo + Linux + NVIDIA）、Nemotron 3.5 ASR Streaming（NeMo 或 GGUF）、Fun-ASR-Nano-2512（sherpa-onnx int8，中英日）。kotoba-whisper 沒有新版本的跡象；Parakeet v3 不支援日語。

### Cited Findings
- **kotoba-whisper**：本次搜尋沒有找到 v2.2 之後的新版本；Classmethod 測的 v2.2 與 HEROZ / Neosophie 測的 v2.0 是同一組權重加上後處理（見前一份調查） — [Classmethod](https://dev.classmethod.jp/articles/japanese-asr-l40s-fleurs-benchmark/)；[HEROZ Tech Blog](https://techblog.heroz.jp/entry/2026/08/18/120000)
- **Parakeet-TDT-0.6b-v3**（2025-08-14）：25 種歐洲語言，**沒有日語**，CC-BY-4.0，0.6B — [HF model card](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3)。日語仍要用 `parakeet-tdt_ctc-0.6b-ja`。
- **Haas-ja-v1.0**：FastConformer 24 層 encoder（608.9M）+ TDT decoder，預測網路把 LSTM 換成 Kimi Delta Attention；16 kHz、128-bin log-mel；SentencePiece BPE 3,072 token；greedy 解碼。RTFx 3,236（Parakeet 3,407；單張 H200、batch 512）。支援以讀音為基礎的自訂詞彙 boosting（解碼時間約 1.3 倍）。Apache-2.0 — [HF model card (mirror)](https://huggingface.co/0x3/Haas-ja-v1.0)
- **Cohere Transcribe（cohere-transcribe-03-2026，2026-03-26）**：約 2B 參數，Conformer encoder + 輕量 Transformer decoder，14 種語言含日語，Apache-2.0；要指定語言（無自動語言偵測）、無時間戳、無說話者分離；卡片自述 RTFx 524.88 — [HF model card](https://huggingface.co/CohereLabs/cohere-transcribe-03-2026)
- **Nemotron 3.5 ASR Streaming 0.6B（2026-06-04）**：cache-aware FastConformer（24 層）+ RNN-T，語言 ID prompt；chunk 80/160/320/560/1120 ms；40 個語言地區（約 36 種語言）單一 checkpoint — [HF model card](https://huggingface.co/nvidia/nemotron-3.5-asr-streaming-0.6b)
- **Nemotron 3.5 Transcribe**（非串流、Speech LLM，名稱帶 30B-A4B）：第三方整理說日語屬 production-ready，但不適合即時字幕；本次只有二手來源 — [NVIDIA 研究頁](https://research.nvidia.com/labs/nemotron/NVIDIA-Nemotron-3.5-Transcribe/)。Haas-ja 卡片說它與 Whisper large-v3 一樣比 Haas-ja 慢約 15–17 倍 — [HF model card (mirror)](https://huggingface.co/0x3/Haas-ja-v1.0)
- **Qwen3-ASR**：官方 repo 提供 Transformers 與 vLLM 後端（含串流推論、時間戳）；另有 Qwen3-ForcedAligner-0.6B 支援日語對齊 — [QwenLM/Qwen3-ASR](https://github.com/QwenLM/Qwen3-ASR)
- **Fun-ASR-Nano-2512**（FunAudioLLM）：sherpa-onnx 文件列為支援中文、英文、日文，套件 `sherpa-onnx-funasr-nano-int8-2025-12-30` — [sherpa-onnx FunASR Nano](https://k2-fsa.github.io/sherpa/onnx/funasr-nano/index.html)
- **SenseVoice Small**：沒有新版本的跡象；日語數字見 Q1-D — [Zenn: ADLIB](https://zenn.dev/holotherapper/articles/adlib-asr-bench)
- **其他 2026 模型（日語表現不佳或不適用）**：Voxtral-Mini-4B-Realtime-2602（Neosophie CER 0.212，但 RTF 0.209、會改寫用字、有一個檔案輸出阿拉伯文）；granite-speech-4.1-2b（CER 0.262）；granite-4.0-1b-speech（CER 0.337，噪音/多人片段 CER 70–90%，靜音/BGM/笑聲會觸發「はいはいはい…」迴圈） — [Neosophie benchmark](https://neosophie.com/en/blog/20260226-japanese-asr-benchmark)
- **anime-whisper**：本次沒有找到新版本或新的獨立評測（沿用前一份調查）。

### Inferences
- 「日語專用」模型（kotoba、ReazonSpeech、parakeet-ja、Haas-ja）全部以 ReazonSpeech 為主要訓練資料，共同特性是電視字幕風格輸出、會省略填充詞、對重疊語音較弱；通用大模型（Whisper、Qwen3-ASR）在雜亂音訊上反而較穩。
- Haas-ja 是 parakeet-ja 的直接改良版，若之後有人做出 ONNX/sherpa 匯出才有實用性；目前的 KDA 預測網路依賴 flash-linear-attention（Triton/CUDA），匯出難度比標準 Parakeet 高（這是推論）。

### Gaps
- kotoba-tech 是否在 2026 發布新模型：只憑搜尋無結果判斷，未直接檢視其 HF 組織頁。
- NVIDIA Canary 系列是否新增日語：本次沒有查證。
- Fun-ASR-Nano 的參數量、日語精度、授權：未取得。
- sherpa-onnx Qwen3-ASR 文件頁上另列的 `sherpa-onnx-rumble-2-flash(-int8)-2026-12-04` 是什麼模型：未查證。

## Q3. 能否不靠 PyTorch 執行？串流/部分結果？VRAM 與即時倍率？

### Takeaway
不需 PyTorch 就能跑的日語模型現在有：CT2（Whisper large-v3 / turbo / kotoba-v2.0-faster）、sherpa-onnx（ReazonSpeech zipformer、parakeet-ja CTC、SenseVoice、**Qwen3-ASR-0.6B int8**、**Cohere Transcribe**、**Fun-ASR-Nano**）、以及社群 ONNX 匯出（Qwen3-ASR-1.7B）。Haas-ja 與 Nemotron 3.5（NeMo 路徑）需要 PyTorch。除了 Nemotron 3.5 Streaming 之外全部是離線模型，部分結果都要靠「VAD 切段 + 重複轉寫」模擬；現行 turbo（fp16 約 1.7–2.5 GB）仍是 VRAM 與速度上最划算的選擇。

### Cited Findings

| 模型 | 無 PyTorch 執行路徑 | 串流 | VRAM / 速度（出處與硬體） |
|---|---|---|---|
| Whisper large-v3 | CT2 / faster-whisper（現用） | 否（離線，靠切段） | 3,611 MB、RTF 0.15–0.23（Transformers，A100）[HEROZ](https://techblog.heroz.jp/entry/2026/08/18/120000) |
| Whisper large-v3-turbo | CT2 / faster-whisper（現用） | 否 | 1,658 MB、RTF 0.04–0.09（Transformers，A100）[HEROZ](https://techblog.heroz.jp/entry/2026/08/18/120000)；faster-whisper fp16 約 2.5 GB、int8 約 1.5 GB（英語測試、GPU 未註明，搜尋摘要層級）[faster-whisper issue #1030](https://github.com/SYSTRAN/faster-whisper/issues/1030)；RTF 0.013（RTX 5090）[Neosophie](https://neosophie.com/en/blog/20260226-japanese-asr-benchmark) |
| kotoba-whisper-v2.0 | CT2（官方 `-faster`） | 否 | 1,550 MB、RTF 0.03–0.08（A100）[HEROZ](https://techblog.heroz.jp/entry/2026/08/18/120000)；RTF 0.008（RTX 5090）[Neosophie](https://neosophie.com/en/blog/20260226-japanese-asr-benchmark) |
| Qwen3-ASR-0.6B | **sherpa-onnx 官方套件** `sherpa-onnx-qwen3-asr-0.6B-int8-2026-03-25`，語言列表含 Japanese (ja) | 文件示範為 VAD + 麥克風的模擬串流 | 1,492 MB、RTF 0.10–0.17（Transformers，A100）[HEROZ](https://techblog.heroz.jp/entry/2026/08/18/120000)；[sherpa-onnx Qwen3-ASR](https://k2-fsa.github.io/sherpa/onnx/qwen3-asr/index.html) |
| Qwen3-ASR-1.7B | 社群 ONNX（OpenVoiceOS，fp32/int8，經 `onnx-asr` 載入，需要尚未合併的 speech-llm 補丁 PR #3）；官方只有 Transformers / vLLM | 官方框架支援串流（PyTorch/vLLM 路徑） | 3,886 MB、RTF 0.10–0.17（A100）[HEROZ](https://techblog.heroz.jp/entry/2026/08/18/120000)；RTF 0.036（RTX 5090）[Neosophie](https://neosophie.com/en/blog/20260226-japanese-asr-benchmark)；[OpenVoiceOS ONNX](https://huggingface.co/OpenVoiceOS/qwen3-asr-1.7b-onnx) |
| Cohere Transcribe 03-2026 | sherpa-onnx（1.12.39 起，離線、需指定語言）；另有 GGUF（transcribe.cpp）、transformers.js/WebGPU、mlx-audio | 否（sherpa 文件明寫 offline non-streaming） | 4,266 MB、RTF 0.04–0.09（A100）[HEROZ](https://techblog.heroz.jp/entry/2026/08/18/120000)；[sherpa-onnx Cohere Transcribe](https://csukuangfj.github.io/sherpa/onnx/cohere_transcribe/index.html)；[HF model card](https://huggingface.co/CohereLabs/cohere-transcribe-03-2026) |
| parakeet-tdt_ctc-0.6b-ja | sherpa-onnx（CTC 分支 int8，見前一份調查） | 否 | 5,328 MB（NeMo 載入，A100）、RTF 0.01–0.03 [HEROZ](https://techblog.heroz.jp/entry/2026/08/18/120000)；峰值 5.50 GiB、RTF 0.0004（L40S 批次）[Classmethod](https://dev.classmethod.jp/articles/japanese-asr-l40s-fleurs-benchmark/) |
| Reazon japanese-zipformer-base-k2-rs35kh | 卡片範例用 Transformers + torch（`trust_remote_code`）；卡片未提 ONNX | 否；長音訊必須配 Silero VAD | 816 MB、RTF 0.01–0.02（A100）[HEROZ](https://techblog.heroz.jp/entry/2026/08/18/120000)；[HF model card](https://huggingface.co/reazon-research/japanese-zipformer-base-k2-rs35kh) |
| reazonspeech-k2-v2 | sherpa-onnx（見前一份調查） | 否 | RTF 0.027（RTX 5090）[Neosophie](https://neosophie.com/en/blog/20260226-japanese-asr-benchmark)；批次峰值 22.13 GiB（VRAM 隨 batch 急增）[Classmethod](https://dev.classmethod.jp/articles/japanese-asr-l40s-fleurs-benchmark/) |
| Haas-ja-v1.0 | **無**。需要 Linux + NVIDIA GPU、Python 3.11+、NeMo 2.7、Triton、CUDA；不支援 CPU 與 macOS；卡片未提 ONNX | 非原生串流（示範以重複轉寫目前片語做即時字幕） | VRAM 未公布；RTFx 3,236（H200，batch 512）[HF model card (mirror)](https://huggingface.co/0x3/Haas-ja-v1.0) |
| Nemotron 3.5 ASR Streaming 0.6B | NeMo（PyTorch）或 **NeMo-Speech.cpp + GGUF（q8_0）**；卡片列的支援 OS 只有 Linux；未提 ONNX | **是**（cache-aware，80 ms–1.12 s chunk） | 串流模式峰值 7.13 GiB（L40S 批次）[Classmethod](https://dev.classmethod.jp/articles/japanese-asr-l40s-fleurs-benchmark/)；[HF model card](https://huggingface.co/nvidia/nemotron-3.5-asr-streaming-0.6b) |
| Fun-ASR-Nano-2512 | sherpa-onnx int8（Windows/Linux/macOS） | 文件未說明 | 未公布 [sherpa-onnx FunASR Nano](https://k2-fsa.github.io/sherpa/onnx/funasr-nano/index.html) |
| SenseVoice Small | sherpa-onnx（見前一份調查）；另有 OpenVoiceOS ONNX | 否 | 見前一份調查 |

- sherpa-onnx 的 changelog 顯示近期版本為 Qwen3-ASR 加入 hotwords 支援（#3434）與多語言 API 綁定 — [sherpa_onnx changelog](https://pub.dev/packages/sherpa_onnx/changelog)
- OpenVoiceOS 的 Qwen3-ASR-1.7B ONNX：三個計算圖（encoder、embed_tokens、合併 prefill+decode 的 decoder，28 層 KV cache）；**int8 decoder 在較長語句會失敗**（有 16 秒片段輸出空字串），建議 15 秒以上用 fp32；驗證只做了 FLEURS 英語與葡語，沒有日語 — [OpenVoiceOS ONNX](https://huggingface.co/OpenVoiceOS/qwen3-asr-1.7b-onnx)
- Cohere Transcribe 官方路徑需要 transformers ≥ 5.4.0 + torch — [HF model card](https://huggingface.co/CohereLabs/cohere-transcribe-03-2026)

### Inferences
- 對 kikitori（CT2 引擎、無 PyTorch、與翻譯 LLM 共用 8–12 GB）：現行 turbo（約 1.7–2.5 GB）+ large-v3（約 3.6 GB，fp16）的組合在 VRAM 上已經是同級最省；Qwen3-ASR-1.7B 的 VRAM 與 large-v3 相當（約 3.9 GB，fp16/bf16 Transformers 量測），RTF 介於 turbo 與 large-v3 之間，理論上可以取代「定稿」那一段，但無 PyTorch 的路徑只有社群 ONNX（需未合併補丁）—— 風險高。
- **最務實的 Qwen3-ASR 試驗路徑**是 sherpa-onnx 的 0.6B int8 套件；但 0.6B 的日語精度在 HEROZ 的三個資料集上都輸給 turbo（FLEURS 8.44 vs 3.88、JSUT 11.90 vs 7.22），沒有理由取代 turbo。
- sherpa-onnx 的預編譯套件主要是 CPU；GPU（CUDA execution provider）需要另外的建置，各模型頁都沒寫 GPU RTF。LLM-decoder 類模型（Qwen3-ASR、Cohere、Fun-ASR-Nano）在 CPU 上能否達到即時，沒有數字。
- 真串流只有 Nemotron 3.5 Streaming，但精度不足、Windows/macOS 支援不明（卡片只列 Linux；GGUF runtime 是否跨平台未確認）。「turbo 重複轉寫當部分結果」仍是目前最好的做法。

### Gaps
- 任何模型在 **RTX 3060/4060/4070 等 8–12 GB 消費級 GPU** 上的 RTF 與 VRAM：沒有找到，所有數字來自 A100 / L40S / H200 / RTX 5090。
- sherpa-onnx Qwen3-ASR-0.6B int8、Cohere Transcribe、Fun-ASR-Nano 的檔案大小、CPU/GPU RTF、日語精度（量化後）：文件沒寫。
- sherpa-onnx 是否有 Qwen3-ASR-**1.7B** 套件：文件頁只看到 0.6B。
- kotoba-whisper-v2.0-faster 與 faster-whisper large-v3 的 CT2 int8_float16 日語 CER 損失：沒找到。
- NeMo-Speech.cpp 是否支援 Windows/macOS 與 GPU：未確認。

## Q4. 授權（權重可否商用、能否與 MIT app 一起散布）

### Takeaway
新候選的權重授權大多寬鬆：Qwen3-ASR、Cohere Transcribe、Haas-ja、Reazon zipformer 都是 Apache-2.0；Nemotron 3.5 Streaming 是 OpenMDW-1.1（卡片自稱可商用）。需要注意的仍是 parakeet 的 CC-BY-4.0（要署名）、SenseVoice / Fun-ASR 的 FunASR 自訂授權（非 OSI、有終止條款），以及所有 ReazonSpeech 衍生模型的訓練資料條款（見前一份調查 Q4，本次無新資訊）。本次沒有發現 CC-BY-NC 或 research-only 的候選。

### Cited Findings

| 模型 | 權重授權 | 備註 | 來源 |
|---|---|---|---|
| Whisper large-v3 / turbo | MIT（Classmethod 表列 turbo faster-whisper FP16 為 MIT） | 現用 | [Classmethod](https://dev.classmethod.jp/articles/japanese-asr-l40s-fleurs-benchmark/) |
| Qwen3-ASR 0.6B / 1.7B | Apache-2.0 | 社群 ONNX 也繼承 Apache-2.0 | [OpenVoiceOS ONNX](https://huggingface.co/OpenVoiceOS/qwen3-asr-1.7b-onnx) |
| Cohere Transcribe 03-2026 | Apache-2.0 | | [HF model card](https://huggingface.co/CohereLabs/cohere-transcribe-03-2026) |
| Haas-ja-v1.0 | Apache-2.0（權重與推論程式；第三方元件各自授權） | 訓練資料含 ReazonSpeech、YODAS、內部資料 | [HF model card (mirror)](https://huggingface.co/0x3/Haas-ja-v1.0) |
| Reazon japanese-zipformer-base-k2-rs35kh | Apache-2.0 | ReazonSpeech v2.0 訓練 | [HF model card](https://huggingface.co/reazon-research/japanese-zipformer-base-k2-rs35kh) |
| Nemotron 3.5 ASR Streaming 0.6B | OpenMDW-1.1，卡片寫「ready for commercial use」 | NIM 頁面另寫 NVIDIA Open Model License Agreement，兩處不一致 | [HF model card](https://huggingface.co/nvidia/nemotron-3.5-asr-streaming-0.6b)；[build.nvidia.com](https://build.nvidia.com/nvidia/nemotron-asr-streaming/modelcard) |
| Parakeet-TDT-0.6b-v3（無日語） | CC-BY-4.0 | | [HF model card](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3) |
| SenseVoice Small | FunASR Model License（「model-license」，非 SPDX） | 二手整理：v1.1 允許商用但需署名；非 OSI 授權；有針對「無端詆毀/惡意抹黑」的終止條款；Alibaba 可隨時修訂條款。兩個來源都沒有引用授權原文 | [OpenASR repackaging](https://huggingface.co/OpenASR/sensevoice-small)；[OpenVoiceOS SenseVoice ONNX](https://huggingface.co/OpenVoiceOS/sensevoice-small-onnx) |
| kotoba-whisper、reazonspeech-*-v2、parakeet-ja、anime-whisper | 見前一份調查（Apache-2.0 / MIT / CC-BY-4.0 / MIT） | 無變化 | 前一份調查 Q4 |

### Inferences
- 以「可商用、可與 MIT app 一起提供下載」而言，Apache-2.0 的 Qwen3-ASR 與 Cohere Transcribe 是新候選中最乾淨的，且**不依賴 ReazonSpeech**，沒有 30 條之 4 的疑慮（它們自己的訓練資料不公開，屬另一類風險）。
- SenseVoice / Fun-ASR-Nano 因為條款可單方面修訂且含行為性終止條款，不適合打包散布；若要用，維持「使用者自行下載」並顯示授權。
- OpenMDW-1.1 是較新的模型授權，本次沒有讀全文；採用前要確認署名與再散布條件。

### Gaps
- FunASR MODEL_LICENSE 原文、Fun-ASR-Nano-2512 的授權：未取得。
- OpenMDW-1.1 全文：未讀。
- ReazonSpeech 資料條款對衍生模型使用者的效力：無新資訊（仍是前一份調查的 Gap）。
- Haas-ja 的官方 repo（third-intelligence/Haas-ja-v1.0）授權是否與鏡像卡片一致：只讀到 0x3 的複製卡片。

## Q5. 已知弱點（靜音/音樂幻覺、專有名詞、口語、重疊說話者）

### Takeaway
2026 年的獨立測試再次顯示：Whisper 系（含 turbo、kotoba）的主要風險是**重複迴圈與無語音時的捏造**，ReazonSpeech/Parakeet 系的主要風險是**漏字**（重疊時丟句尾或句中、TDT 跳 token、填充詞全消失），LLM-decoder 系（Qwen3-ASR）則是**把聽不清的專有名詞「創意改寫」**。在真實媒體音訊上最穩的是 Whisper turbo 與 Qwen3-ASR-1.7B。

### Cited Findings
- **Whisper large-v3-turbo**：HEROZ 在 Common Voice 一句上觀察到同一片語重複多次（該句 CER 5,525%） — [HEROZ Tech Blog](https://techblog.heroz.jp/entry/2026/08/18/120000)。Neosophie 觀察到在無語音處多輸出「私」，但迴圈「罕見」，且在噪音與重疊語音下穩定 — [Neosophie benchmark](https://neosophie.com/en/blog/20260226-japanese-asr-benchmark)
- **Qwen3-ASR-1.7B**：噪音與重疊下穩定，但偶爾把網路用語與專有名詞「聽錯並改寫」 — [Neosophie benchmark](https://neosophie.com/en/blog/20260226-japanese-asr-benchmark)。Nishika 的電話對話測試（單一 4 分鐘檔，2026-05-07）中，它保留 78.1% 的填充詞（25/32），但有內容語嚴重走樣的例子，整體 CER 0.577 反而比 parakeet-ja（0.328）差 — [Nishika Tech Blog](https://zenn.dev/team_nishika/articles/9dae64f1b2ad20)
- **kotoba-whisper-v2.0**：聽不清時會重複片語；自然對話、情緒化語氣、多人時表現差；有時丟掉填充詞後面的詞 — [Neosophie benchmark](https://neosophie.com/en/blog/20260226-japanese-asr-benchmark)。ADLIB 的範例中輸出缺了句子後半（遺漏而非幻覺） — [Zenn: ADLIB](https://zenn.dev/holotherapper/articles/adlib-asr-bench)
- **ReazonSpeech**：說話者重疊時 nemo-v2 丟句尾、k2-v2 丟句中；espnet-v2 會強力移除填充詞；nemo-v2 能把俗語「マル暴」轉成正確漢字 — [Neosophie benchmark](https://neosophie.com/en/blog/20260226-japanese-asr-benchmark)
- **Parakeet（日語）**：Neosophie 認為 TDT 的積極跳 token 傷害對話精度（注意該文的 checkpoint 名稱有疑問，見 Q1-B） — [Neosophie benchmark](https://neosophie.com/en/blog/20260226-japanese-asr-benchmark)。Nishika 測試中 parakeet-tdt_ctc-0.6b-ja 內容語精度最高（CER 0.328），但填充詞幾乎全消失（回收率 9.4%） — [Nishika Tech Blog](https://zenn.dev/team_nishika/articles/9dae64f1b2ad20)
- **填充詞回收率（Nishika，32 個填充詞）**：Qwen3-ASR-1.7B 78.1%、cohere-transcribe-03 21.9%、owsm-ctc-v4-1b 15.6%、parakeet-ja 9.4%、granite-4.0-1b-speech 9.4%、reazonspeech-nemo-v2 6.3%、kotoba-whisper v2.0/v2.2 6.3%、whisper-large-v3 3.1% — [Nishika Tech Blog](https://zenn.dev/team_nishika/articles/9dae64f1b2ad20)
- **Cohere Transcribe**：官方卡片自述「和多數 AED 語音模型一樣，會把非語音聲音轉寫出來」，建議加 noise gate 或 VAD；對語碼轉換（code-switching）不穩定 — [HF model card](https://huggingface.co/CohereLabs/cohere-transcribe-03-2026)
- **Haas-ja-v1.0**：傾向省略填充詞且無法控制輸出風格；漢字/假名/數字寫法跟著訓練資料；串流需要額外調整；專有名詞錯誤例見 Q1-E — [HF model card (mirror)](https://huggingface.co/0x3/Haas-ja-v1.0)；[GIGAZINE](https://gigazine.net/news/20261102-haas-ja-v1-asr/)
- **Reazon zipformer（rs35kh）**：長音訊不經 Silero VAD 直接失敗；建議推論前補 0.5 秒靜音 — [HF model card](https://huggingface.co/reazon-research/japanese-zipformer-base-k2-rs35kh)
- **技術用語/日英混雜（ADLIB）**：所有通用模型的用語正確率都低（Qwen3-ASR-1.7B 28.9%、turbo 26.8%、kotoba 11.9%、SenseVoice 6.0%） — [Zenn: ADLIB](https://zenn.dev/holotherapper/articles/adlib-asr-bench)
- **granite-4.0-1b-speech**：靜音、BGM、笑聲會觸發重複迴圈 — [Neosophie benchmark](https://neosophie.com/en/blog/20260226-japanese-asr-benchmark)

### Inferences
- 對即時字幕＋翻譯而言，「漏掉內容」與「捏造內容」都會傳到翻譯端；Whisper 的幻覺可以用 VAD + 重複偵測 + 黑名單事後攔截（見前一份調查 Q3），但 ReazonSpeech 系在重疊語音上漏掉的字無法事後補回。這是支持繼續用 Whisper 系的理由之一。
- 字幕用途不需要填充詞，Whisper / kotoba / parakeet 省略填充詞是優點；Qwen3-ASR 保留填充詞（「えー」會寫成「ええ」）可能讓翻譯 LLM 輸出多餘的語氣詞，需要過濾。
- 專有名詞（VTuber 名、作品名）沒有任何模型可靠；Qwen3-ASR（sherpa-onnx hotwords、官方 context 功能）與 Haas-ja（讀音式 boosting）提供了比 Whisper prompt 更直接的偏置機制，但日語效果沒有量化證據。

### Gaps
- 沒有找到 2026 年針對**日語**靜音/音樂/歌聲幻覺率的定量研究（Whisper turbo、Qwen3-ASR、Cohere 都沒有）。
- 沒有找到 VTuber/遊戲實況（BGM + 音效 + 連動多人）的公開評測；Neosophie 的 20 段媒體片段是最接近的，但只有 10 分鐘。
- Qwen3-ASR hotwords/context 在日語專有名詞上的效果：沒有數字。

## 綜合（推論，供報告撰寫者參考）
- **結論：目前沒有足夠證據顯示有模型在「日語對話/直播」上穩定贏過現行的 turbo（即時）+ large-v3（定稿）組合，同時又滿足無 PyTorch、8–12 GB、可商用。** 現行組合在 2026 年的獨立測試中仍是朗讀語音第一梯隊、媒體語音第二名。
- **唯一值得實測的挑戰者是 Qwen3-ASR-1.7B**（Apache-2.0、不依賴 ReazonSpeech、對話類 CER 可能更低、VRAM 約 3.9 GB 可取代 large-v3 的位置），障礙是無 PyTorch 的 1.7B 路徑只有社群 ONNX；sherpa-onnx 官方套件是 0.6B，精度不如 turbo。
- kotoba-whisper-v2.0（前一份調查的 GPU 主推薦）在 2026 年三份獨立測試的對話/非朗讀資料上都是末段班，建議降級為「需自家測試集證明才採用」。
- Haas-ja-v1.0、Nemotron 3.5 Streaming、Cohere Transcribe 分別卡在執行環境（NeMo/Linux）、精度（FLEURS CER 約 12–14%）、VRAM 與對話精度，現階段不建議。
- 所有數字的硬體都不是消費級 8–12 GB GPU；任何替換都應該先在自家 VTuber 測試集與目標硬體上重測。
