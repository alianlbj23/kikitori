# 聯合 ASR + 說話者區分（Speaker-attributed ASR，「誰說了什麼」）方法調查（截至 2026-12）

> 調查範圍：用 ASR 輸出（詞、時間戳、文字）搭配聲學特徵改善說話者標記的方法，重點放在與 Whisper 相容的做法。對象情境：kikitori（日→中即時字幕，2–6 位 VTuber 同時說話，有遊戲音與 BGM、大量短促插話、偶有重疊；faster-whisper / CTranslate2；GB10 128 GB、CUDA 13、aarch64；最終字幕須在句尾後約 1–2 s 內附上說話者標籤）。
> 指標說明：cpWER = 以最佳說話者排列計算的串接 WER；tcpWER = 加上時間限制（通常 collar 5 s）的 cpWER，標錯人的詞即使辨識正確也會被扣分；WDER = 被標錯說話者的詞所佔比例（不計插入與刪除）；DER = 幀級 diarization 錯誤率。日文通常改用 tcpCER。

## 1. Diarization-conditioned Whisper（DiCoW、SE-DiCoW 及其變體）

### Takeaway
DiCoW 系列（BUT Speech@FIT）是目前最成熟、最貼近 Whisper 的 speaker-attributed ASR：以 diarization 給出的幀級說話者活動遮罩（STNO：silence / target / non-target / overlap）在編碼器內調變 Whisper large-v3-turbo，每位說話者各解碼一次；在 MLC-SLM 2025 日文開發集上把 tcpCER 從基線 71.3% 降到 23.3%。不過它是 PyTorch / Transformers 的自訂架構，目前沒有 CTranslate2 版本，論文設定也是離線（整段錄音），要用在串流情境得自己改。

### Cited Findings
- DiCoW 把 diarization 輸出當作 Whisper 的條件輸入，而非依賴 speaker embedding，因此不需要說話者專屬的 embedding 與大量說話者訓練資料；評估資料集包含 AMI、CHiME-8 NOTSOFAR-1、Libri2Mix、LibriCSS，並宣稱能保留 Whisper 在單人語音上的準確度 — [DiCoW, arXiv 2501.00114](https://arxiv.org/html/2501.00114)
- 後續論文所列的原始 DiCoW NOTSOFAR cpWER 為 18.0%；同一篇提出的「SA」聯合解碼 Whisper 版本在 NOTSOFAR 上是 21.0%（較差），但在 3 人 LibriMix 上是 17.2%，優於 DiCoW 的 32.1%（數字來自搜尋摘要，未從全文逐一核對）— [Kocour et al., arXiv 2510.03723](https://arxiv.org/pdf/2510.03723)
- 2510.03723（Kocour、Karafiát、Polok、Klement、Burget、Černocký；v1 2025-10-04，v2 2026-02-03）：以 DiCoW 編碼器抽出各目標說話者表示，串接後送進共用解碼器，輸出帶說話者標記與時間戳的序列化串流，對所有說話者做聯合解碼；摘要宣稱在 LibriMix 這類多人混音上優於 DiCoW，但摘要頁沒有程式碼連結，也沒提到是否支援串流 — [arXiv 2510.03723 abs](https://arxiv.org/abs/2510.03723)
- SE-DiCoW（Polok、Klement、Cornell、Wiesner、Černocký、Khudanpur、Burget；2026-01-27；ICASSP 2026）：利用 diarization 結果找出目標說話者最活躍的片段作為自我註冊（self-enrollment），在每層編碼器透過 cross-attention 加入這個固定條件；在 EMMA MT-ASR benchmark 上，macro-average tcpWER 比原始 DiCoW 相對下降 52.4%。論文以 CC BY 4.0 授權 — [SE-DiCoW, arXiv 2601.19194](https://arxiv.org/abs/2601.19194)
- SE-DiCoW 論文的 tcpWER（collar 5 s），依序為 DiCoW* → DiCoW v3.3 → SE-DiCoW：
  - **Oracle diarization**：NOTSOFAR-1 Small-SDM 19.6 → 16.0 → 15.8；AMI SDM 17.5 → 14.5 → 14.3；AMI IHM-Mix 13.7 → 11.0 → 11.0；Libri2Mix（both）15.9 → 9.7 → 7.7；Libri3Mix（both）49.1 → 27.7 → 19.9
  - **實際 diarization（DiariZen）**：NOTSOFAR-1 29.8 → 26.6 → 26.1；AMI SDM 21.4 → 18.6 → 18.5；AMI IHM-Mix 17.0 → 15.2 → 15.3；Libri2Mix 21.6 → 9.7 → 8.7；Libri3Mix 52.4 → 38.6 → 35.6

  — [SE-DiCoW HTML](https://arxiv.org/html/2601.19194)
- SE-DiCoW 的基底是 openai/whisper-large-v3-turbo。程式碼：訓練在 github.com/BUTSpeechFIT/TS-ASR-Whisper，推論在 github.com/BUTSpeechFIT/DiCoW；模型放在 HF 的 BUT-FIT/SE_DiCoW、BUT-FIT/DiCoW_v3_3；另有公開的 EMMA leaderboard（huggingface.co/spaces/BUT-FIT/EMMA_leaderboard）— [SE-DiCoW HTML](https://arxiv.org/html/2601.19194)
- SE-DiCoW 自述的限制：改用實際 diarization 後效能明顯下滑；DiariZen 最多只建模 2 位同時說話者，所以超過 2 人重疊時退化最嚴重（Libri3Mix 幾乎總是漏掉一人）；註冊片段完全重疊時，4–5 人情境的準確度會下降。未來方向是把 diarization 與 TS-ASR 聯合微調 — [SE-DiCoW HTML](https://arxiv.org/html/2601.19194)
- 一篇 2026 年論文提醒：SE-DiCoW 公布的 NOTSOFAR 數字是 challenge 子集上、collar 5 s 的 tcpWER，不能直接拿來和 corpus-global 的 cpWER 比較 — [arXiv 2609.39344（搜尋結果）](https://arxiv.org/pdf/2609.39344)
- 原始 DiCoW 論文中，NOTSOFAR-1 eval-small 搭配實際 diarization 時 tcpWER 為 33.5%、DER 為 22.0%，作者指出此情境下主要錯誤是漏字（來自搜尋摘要）— [DiCoW, arXiv 2501.00114](https://arxiv.org/html/2501.00114)
- DiCoW_v3_2 模型卡：基底為 Whisper large-v3-turbo；授權 **CC BY 4.0**（基底模型 MIT、訓練資料 CC BY 4.0）；以 Transformers 載入，需 `trust_remote_code=True`（自訂程式碼），權重為 F32、約 1.0B 參數；訓練資料為 NOTSOFAR-1、AMI、Libri2Mix；模型卡沒有提到 CTranslate2 或 ONNX 匯出 — [HF BUT-FIT/DiCoW_v3_2](https://huggingface.co/BUT-FIT/DiCoW_v3_2)
- v3 的改動：FDDT（frame-level diarization-dependent transformation）、較寬鬆的 suppressive initialization、帶 fallback seeking 的序列解碼、微調時凍結解碼器；資料增強包括 STNO 雜訊注入與類別翻轉、SpecAugment、MUSAN — [HF BUT-FIT/DiCoW_v3_2](https://huggingface.co/BUT-FIT/DiCoW_v3_2)
- 多人 ASR 的另一條路線是 NVIDIA 的 self-speaker adaptation，同樣不靠 speaker embedding，而是依每位說話者的語音活動來調適（arXiv 2506.22646，詳見第 2 節）— [HF multitalker-parakeet 模型卡](https://huggingface.co/nvidia/multitalker-parakeet-streaming-0.6b-v1)

### Inferences
- CTranslate2 的 Whisper converter 只支援標準 Whisper 架構；DiCoW 在每層編碼器加入 FDDT / cross-attention 條件，推測**無法直接轉成 CT2**，要在 GB10 上跑就得用 PyTorch / Transformers（可用 FP16/BF16 加速）。這是依架構推論，沒有找到官方說明。
- DiCoW 對每位說話者各跑一次解碼。5–6 人連動時，一句話要解碼 N 次；不過大多數片段只有 1–2 人在說話，只解碼該時段有活動的說話者應可壓低成本（推論）。
- 依論文設定（30 s 長音訊序列解碼、enrollment 需掃描整段錄音）推測屬於離線方法。kikitori 若採用，可行做法是「句尾後重跑 final」：拿最近數秒到 30 s 的視窗，搭配串流 diarizer 的活動遮罩，在 final pass 用 DiCoW 取代 large-v3，同時取得每位說話者的文字。延遲取決於 GPU 上 N 次 turbo 解碼的耗時，須實測。
- DiCoW 的條件來源（DiariZen）最多只處理 2 人重疊；VTuber 連動大多是 2 人交錯加上短插話，這點影響有限，但 3 人以上同時說話時仍會漏掉一人。

### Gaps
- 原始 DiCoW 論文的完整表格（AMI、Libri2Mix 的 cpWER）沒有直接讀到全文；18.0% / 33.5% / 22.0% 來自搜尋摘要。
- 沒有找到任何 DiCoW 的 CTranslate2 / ONNX 移植、串流化版本或推論耗時（RTF）數據。
- SE-DiCoW 與 DiCoW_v3_3 的模型卡授權沒有逐一確認；僅確認 v3_2 是 CC BY 4.0。
- 沒有找到 DiCoW 在 aarch64 / GB10 上執行的報告。

## 2. NVIDIA NeMo（Sortformer + 多說話者 Parakeet）、Microsoft SA-ASR / t-SOT、Google 的做法

### Takeaway
NVIDIA 的 `multitalker-parakeet-streaming-0.6b-v1` 是目前唯一以開放權重提供、真正串流（chunk 0.08–1.12 s）的 speaker-attributed ASR：由 Streaming Sortformer（4 人）提供說話者活動，以 speaker kernel 注入 FastConformer。但它只支援英文、最多約 4 位說話者，對日文 VTuber 無法直接使用；架構思路（以 diarizer 活動條件化 ASR）和 DiCoW 相同。Microsoft 的 t-SOT / t-vector 是 2022 年的串流 SA-ASR 經典作，沒有公開權重。Google 的路線是 USM + turn-to-diarize，再加上 DiarizationLM 後處理。

### Cited Findings
- `nvidia/multitalker-parakeet-streaming-0.6b-v1`：FastConformer-Transformer，600M 參數，編碼器為 NEST；在 pre-encode 層注入可學習的 speaker kernel；依說話者的語音活動預測做動態調適，不使用 speaker embedding；**每位說話者需要一個模型實例**；授權為 **NVIDIA Open Model License**；執行環境為 NeMo（PyTorch）— [HF 模型卡](https://huggingface.co/nvidia/multitalker-parakeet-streaming-0.6b-v1)
- 延遲設定（`att_context_size`，每幀 80 ms）：[70,0] 0.08 s、[70,1] 0.16 s、[70,6] 0.56 s、[70,13] 1.12 s — [HF 模型卡](https://huggingface.co/nvidia/multitalker-parakeet-streaming-0.6b-v1)
- cpWER（搭配 Streaming Sortformer v2 diarizer、1.12 s 延遲）：AMI IHM（3–4 人）21.26、AMI SDM 37.44、CH109（2 人）15.81、Mixer 6（2 人）23.81。單人模式在 HF Open ASR Leaderboard 平均 WER 為 7.44（基底 Nemotron Speech Streaming 為 7.16）— [HF 模型卡](https://huggingface.co/nvidia/multitalker-parakeet-streaming-0.6b-v1)
- 需搭配的 diarizer 是 `diar_streaming_sortformer_4spk-v2`（模型卡把 v2 和 v2.1 都連到 v2.1，版本有點模糊）；模型卡上的 DER（Sortformer）：CALLHOME part2 2 人 6.57、3 人 10.05、4 人 12.44、5 人 21.68、6 人 28.74；DIHARD III 1–4 人 13.24、5–9 人 42.56 — [HF 模型卡](https://huggingface.co/nvidia/multitalker-parakeet-streaming-0.6b-v1)
- 相關論文：2506.22646（Speaker Targeting via Self-Speaker Adaptation for Multi-talker ASR）、2507.18446（Streaming Sortformer）、2409.06656（Sortformer）— [HF 模型卡](https://huggingface.co/nvidia/multitalker-parakeet-streaming-0.6b-v1)
- NeMo 官方文件把 multispeaker ASR 定義為「不只轉錄，還要把逐字稿的每個部分標上正確的說話者」；Streaming Sortformer 以小段重疊 chunk 處理即時音訊；範例腳本為 `speech_to_text_multitalker_streaming_infer.py`，由 `SpeakerTaggedASR` 管理串流快取 — [NeMo speaker diarization models docs](https://docs.nvidia.com/nemo/speech/latest/asr/speaker_diarization/models.html)；[HF 模型卡 README](https://huggingface.co/nvidia/multitalker-parakeet-streaming-0.6b-v1/blob/main/README.md)
- 社群移植：GGUF 版（transcribe.cpp）只提供單人模式，沒有多人與說話者歸屬功能；Rust crate `parakeet-rs` 有 multitalker pipeline，最多支援 4 個說話者槽位 — [HF GGUF port](https://huggingface.co/handy-computer/multitalker-parakeet-streaming-0.6b-v1-gguf)；[parakeet-rs](https://docs.rs/crate/parakeet-rs/0.3.5/source/src/multitalker.rs)
- Microsoft t-SOT（Kanda 等，Interspeech 2022，**較舊**）：單一輸出分支依發聲時間順序輸出所有說話者的 token，以特殊 token 表示切換「虛擬輸出通道」；在 LibriSpeechMix / LibriCSS 上達到 SOTA，在無重疊語音上與單人 ASR 相當 — [Microsoft Research: t-SOT](https://www.microsoft.com/en-us/research/publication/streaming-multi-talker-asr-with-token-level-serialized-output-training/)；[arXiv 2202.00842](https://arxiv.org/pdf/2202.00842v2)
- Microsoft t-vector（Interspeech 2022，**較舊**）：與 t-SOT ASR 同步抽取 token 級 speaker embedding，重疊與非重疊語音都能估計，讓說話者識別 / diarization 與多人轉錄以低延遲聯合執行；準確度明顯優於先前的串流模型，與離線 SOTA SA-ASR 相當，有時更好 — [Microsoft Research: Streaming SA-ASR with t-vector](https://www.microsoft.com/en-us/research/publication/streaming-speaker-attributed-asr-with-token-level-speaker-embeddings/)；[arXiv 2203.16685](https://arxiv.org/pdf/2203.16685)
- 早期的 SOT 只能離線推論，t-SOT 正是為了解決這點 — [arXiv 2203.16685](https://arxiv.org/pdf/2203.16685)
- Google：DiarizationLM 的基線是 USM ASR + turn-to-diarize（Fisher WDER 5.32%、Callhome 7.72%），再由 LLM 後處理（見第 4 節）— [HF google/DiarizationLM-8b-Fisher-v2](https://huggingface.co/google/DiarizationLM-8b-Fisher-v2)

### Inferences
- 多說話者 Parakeet 只支援英文，對 kikitori 的日文用途**不能直接用**；但 Streaming Sortformer 本身是聲學 diarizer、與語言無關，可以拿來取代「每句一個 CAM++ embedding + 線上 cosine 分群」，提供幀級（80 ms）說話者活動，再把 faster-whisper 的詞級時間戳對齊到這些活動（見第 3 節）。缺點是 4 人上限（這個 checkpoint），且 5–6 人時 DER 會升到 21–29%。
- t-SOT / t-vector 沒有公開權重，要用得自行在日文多人資料上重新訓練，對 kikitori 不切實際。

### Gaps
- 沒有找到 NVIDIA 是否發布日文或多語版的多說話者 Parakeet / Canary（截至 2026-12）。
- 沒有找到 Google 在 2025–2026 年公開的串流 SA-ASR 模型或權重。
- 沒有找到 Streaming Sortformer 在日文或 VTuber 類資料上的 DER，也沒有 aarch64 上的執行實測。
- 沒有確認 Streaming Sortformer checkpoint 的授權（推測同為 NVIDIA Open Model License，未核實）。

## 3. WhisperX 式詞級對齊 + diarization 融合（逐詞指派說話者）

### Takeaway
WhisperX 的做法（faster-whisper 轉錄 → wav2vec2 強制對齊取得詞級時間 → 依 pyannote diarization 片段的重疊度，以 `assign_word_speakers` 為每個詞指派說話者）是最便宜、可直接沿用 CTranslate2 的升級路線，能處理「一句話中途換人」。但作者自己也承認重疊語音處理不佳、diarization 遠非完美，而且「word-level diarization」至今仍列在 TODO。

### Cited Findings
- WhisperX 以 `whisperx.assign_word_speakers(diarize_segments, result)` 把 pyannote diarization 片段（`speaker-diarization-community-1`，需 HF token 並同意使用條款）的說話者 ID 掛到詞上；README 的 TODO 仍列著「word-level diarization」，並註記「Harder than first thought...」— [WhisperX GitHub](https://github.com/m-bain/whisperX)
- 對齊使用語言專屬的 wav2vec2 phoneme 模型做強制對齊；預設提供 en/fr/de/es/it（torchaudio），其他語言透過 HF（清單在 `alignment.py` 的 `DEFAULT_ALIGN_MODELS_HF`）；README 頁面沒有提到日文 — [WhisperX GitHub](https://github.com/m-bain/whisperX)
- 授權 BSD-2-Clause；後端為 faster-whisper（CTranslate2），large-v2 約 70× 即時、beam 5 時 GPU 記憶體 < 8 GB；需要 CUDA 12.8 — [WhisperX GitHub](https://github.com/m-bain/whisperX)
- 已知限制：字典外的字元（如「2014.」「£13.60」）無法對齊、沒有時間；「Overlapping speech is not handled particularly well by whisper nor whisperx」；「Diarization is far from perfect」；README 沒有提到串流 — [WhisperX GitHub](https://github.com/m-bain/whisperX)
- NeMo 的做法同樣是把逐字稿的每個部分標上 diarizer 給出的說話者，而 Streaming Sortformer 以 80 ms 為單位輸出幀級說話者活動 — [NeMo docs](https://docs.nvidia.com/nemo/speech/latest/asr/speaker_diarization/models.html)；[HF multitalker-parakeet 模型卡](https://huggingface.co/nvidia/multitalker-parakeet-streaming-0.6b-v1)
- 詞級說話者錯誤主要集中在說話者交界處的詞，因此有專門只在 speaker change point 做修正的第二階段模型（見第 4 節）— [Kirakosyan & Karamyan, arXiv 2409.00151](https://arxiv.org/abs/2409.00151)

### Inferences
- 對 kikitori 而言，這是**成本最低、與現有 faster-whisper / CT2 管線最相容**的改善：faster-whisper 本身就能輸出 `word_timestamps`（以 cross-attention 對齊，不必另外載入 wav2vec2，日文也適用；精度不如強制對齊，此為一般知識，未在本次來源中核實），再把每個詞（日文為 token 或字詞片段）的時間區間對到幀級 diarization（Streaming Sortformer 或 DiariZen / pyannote 的 segmentation 輸出）上，以重疊最多者決定說話者，就能把一個 VAD 句子拆成多個說話者片段。
- 短促插話（「うん」「えー」「草」）常常只有 1–2 個詞，詞級時間戳誤差約數十到數百 ms 就可能讓它被併入主說話者。建議門檻：片段至少要有約 2 個詞或 300 ms 以上才切換說話者，否則沿用鄰近標籤，或交給第 4 節的 LLM / 規則修正（推論，未驗證）。
- 這條路線改善的是「句內換人」，不是「重疊」。重疊段落的文字本身就只會被 Whisper 轉出其中一人，這是 DiCoW 類方法存在的理由。

### Gaps
- 沒有找到 WhisperX 式逐詞指派在日文多人資料上的 WDER / cpWER 實測數字。
- 沒有確認 WhisperX 預設的日文 wav2vec2 對齊模型名稱與品質。
- 沒有找到「word-level speaker change detection」在 2025–2026 年的專門 benchmark 數字。

## 4. LLM 後處理修正說話者標籤（DiarizationLM、SEAL 及 2025–2026 後續）

### Takeaway
把「ASR 文字 + diarization 標籤」寫成緊湊文字送進 LLM 修正說話者，在英文電話對話（Fisher / Callhome）上 WDER 相對下降約 14–55%（依模型與版本而異）。SEAL 加入聲學分數以抑制過度修正與幻覺，報告說話者錯誤減少 24–43%；NVIDIA 系的非自迴歸修正器只在換人點修正，計算量更小。但所有公開結果都是英文兩人電話語料，沒有日文或多人遊戲直播的證據；DiarizationLM-8B 的 prompt 上限為 6,000 字元，在 GB10 上跑 8B LLM 做一次修正大約要數百 ms 到 1 s 以上，與 1–2 s 的延遲預算相比會很緊。

### Cited Findings
- DiarizationLM（Google，Interspeech 2024）：把 ASR 與 diarization 輸出轉成緊湊文字格式放進 prompt，交給（可選擇微調的）LLM 修正，不需重新訓練上游系統。arXiv v1 報告微調後的 PaLM 2-S 讓 Fisher WDER 相對下降 25.9%、Callhome 31% — [arXiv 2401.03506v1](https://arxiv.org/abs/2401.03506v1)；**數字有衝突**：Google Research 頁面寫的是 Fisher 55.5%、Callhome English 44.9% 相對下降（可能是後續版本修訂，未證實）— [Google Research](https://research.google/pubs/diarizationlm-speaker-diarization-post-processing-with-large-language-models/)
- 公開的 `google/DiarizationLM-8b-Fisher-v2`：以 Llama 3 8B（unsloth 4-bit 版）LoRA（rank 256）在 Fisher 訓練集上微調（51,063 組 prompt-completion）；授權為 **llama3**；Fisher WDER 5.32% → 3.28%、cpWER 21.19% → 18.37%；Callhome WDER 7.72% → 6.66%、cpWER 24.39% → 23.57%；輸入是帶 `<speaker:1>` 標籤的文字加上 " --> " 後綴，prompt 上限 6,000 字元、最大序列 4,096 token；需透過 `diarizationlm.utils.transfer_llm_completion` 把輸出映射回原始假設（以避免 LLM 改字）；並註明「not an officially supported Google product」— [HF 模型卡](https://huggingface.co/google/DiarizationLM-8b-Fisher-v2)
- SEAL（Kumar、Paturi、Afshan、Srinivasan；AWS AI Labs / OSU；ICASSP 2025）：純文字的 LLM 修正器看不到聲學資訊，容易過度或不足修正，也會幻覺出不存在的詞；SEAL 把第一階段 diarizer（偏好可處理重疊、能輸出 soft speaker score 的 EEND）的聲學說話者分數放進 LLM 條件，並以受限解碼減少幻覺；在 Fisher、Callhome、RT03-CTS 上說話者錯誤率比第一階段聲學 SD 相對下降 24–43% — [SEAL, arXiv 2501.08421](https://arxiv.org/html/2501.08421v1)
- 非自迴歸說話者標籤修正（Kirakosyan & Karamyan，2024）：只用文字訓練（模擬詞錯與換人點的說話者錯誤），不需要成對的語音文字資料；Fisher WDER 2.8% → 2.42%，在 GenSEC Track-2（Post-ASR Speaker Tagging Correction）的 dev / eval 上 cpWER 都有改善；套用越頻繁效果越差，所以只在換人點套用 — [arXiv 2409.00151](https://arxiv.org/abs/2409.00151)
- 更早的相關工作：Lexical Speaker Error Correction（arXiv 2306.09313，**2023，較舊**）、NVIDIA 以 LLM 做 contextual beam search，在解碼時結合聲學與詞彙分數（arXiv 2309.05248，**2023，較舊**）— [搜尋結果列表：SEAL 相關工作](https://arxiv.org/html/2501.08421v1)
- 2025–2026 後續：「From Who Said What to Who They Are」（Chen 等；2025-09，v2 2026-08）提出免訓練、模組化的 SD + ASR + LLM 結構化提示，修正低信心標籤、指派角色身分、合併被切開的說話者；在真實醫病對話資料上比基線相對下降 29.7% 錯誤（摘要頁沒寫明是哪個指標，也沒寫使用哪個 LLM）— [arXiv 2509.15082](https://arxiv.org/abs/2509.15082)

### Inferences
- kikitori 若要嘗試，比較合理的是**輕量、局部**的 LLM 修正：只在 diarization 低信心或詞級切換點附近，取最近 2–3 句加上候選說話者送進本機 LLM（例如 Qwen 系列），而且只允許改標籤、不允許改字（比照 DiarizationLM 的 transfer 步驟，或 SEAL 的受限解碼）。全文重寫式的修正不適合即時字幕。
- 現成的 DiarizationLM-8B 是英文 Fisher 微調版，用在日文效果未知，而且 Llama 3 授權須遵守；使用者表示學術用途不排除非商業授權，但仍需標明授權。
- 純文字 LLM 看不到誰的聲音，VTuber 連動又常互相模仿口吻、說話者之間語氣相近，因此聲學分數（SEAL 思路：Sortformer / EEND 的 soft score）應作為主要依據，LLM 只處理聲學模稜兩可的情況（推論）。
- 延遲：GB10 跑 7–8B LLM 產生數十個標籤 token，粗估數百 ms 等級（未實測，GB10 記憶體頻寬約 273 GB/s 這點未在本次來源中核實），加上 final ASR 後可能逼近 2 s 上限。也可以用非自迴歸分類器（2409.00151 思路）大幅降低延遲。

### Gaps
- 沒有找到任何 LLM 說話者修正方法在日文或 3 人以上多方對話上的 WDER 結果。
- DiarizationLM 版本間（v1 和 Research 頁面）相對改善幅度的衝突沒有釐清。
- 沒有找到 SEAL 的程式碼或模型釋出資訊與授權。
- 沒有找到 LLM 說話者修正的線上 / 串流延遲數據。

## 5. 日文的文字式換人 / 輪替偵測（終助詞、敬語、稱呼）

### Takeaway
沒有找到專門以日文文字（終助詞、敬語、名字稱呼）做說話者換人偵測，並報告 WDER / DER 增益的主流論文。相關證據只有：日文輪替研究指出某些終助詞較常出現在讓出話輪之前（偏韻律研究）；SIGDIAL 2025 指出 TRP（轉換相關點）不等於一定換人；ACL 2026 指出語言模型在輪替與保留話輪上表現不佳，部分原因是預訓練資料中缺少附和語（backchannel）與填充詞（filler）。

### Cited Findings
- Ward 的日文輪替研究：某些終助詞較常出現在說話者讓出話輪之前（以韻律為主的研究，**較舊**）— [Ward, Japanese turn-taking](https://www.cs.utep.edu/nigel/jtt/jtt.pdf)
- SIGDIAL 2025 的日文 TRP 偵測研究（以音訊為主）：TRP 不保證換人，目前的說話者可能繼續說，聽者也可能只是附和 — [SIGDIAL 2025](https://aclanthology.org/2025.sigdial-1.21.pdf)
- ACL 2026 / arXiv 2509.20237：LM 不擅長輪替與保留話輪，而這些主要由附和語與填充詞標示，部分原因是這類語料在預訓練資料中稀少 — [ACL 2026 long.241](https://aclanthology.org/2026.acl-long.241.pdf)；[arXiv 2509.20237](https://arxiv.org/html/2509.20237v1)
- LREC 2010 的日文發話單位標註方案以句末標記、接續助詞與換人作為單位邊界（**較舊**）— [LREC 2010 paper 391](https://lexitron.nectec.or.th/public/LREC-2010_Malta/pdf/391_Paper.pdf)
- 只用文字訓練的說話者標籤修正器（2409.00151）證明換人點的詞彙線索可以從純文字學習，但只在英文上驗證 — [arXiv 2409.00151](https://arxiv.org/abs/2409.00151)

### Inferences
- 對 kikitori 而言，日文的文字線索只適合當**弱特徵**，例如：句中出現對話者的名字或暱稱（「〇〇ちゃん」），代表發話者不是該人；終助詞「ね / よ / な」後接短附和，可能是換人；第一人稱（ぼく / わたし / うち）與自稱詞是 VTuber 角色固定的特徵。適合作為 LLM 修正 prompt 的上下文，或規則型 tie-breaker，不宜單獨決定標籤。
- VTuber 角色常有固定的自稱與口癖（語尾），若事先登錄每位參與者的自稱與口癖，可以當作說話者識別的文字先驗；這屬於專案特有的設計推論，沒有文獻支持。

### Gaps
- 沒有找到以日文文字做說話者換人偵測的定量研究（WDER / F1 等）。
- 沒有找到 VTuber 或直播類日文多人資料集的說話者歸屬研究。

## 6. CHiME-8 / NOTSOFAR-1 / MISP 2025 / MLC-SLM 2025 優勝系統的說話者歸屬做法（含日文數字）

### Takeaway
各挑戰賽的頂尖系統仍以 cascade 為主：VAD → speaker embedding（CAM++ / ERes2Net / ResNet）→ 分群 → ASR，或是 diarization + 分離 + 強化版 Whisper。NOTSOFAR-1 的冠軍 USTC 靠 CSS / 分離與 ASR 取勝，並沒有用 LLM 修正；BUT 的 DiariZen + DiCoW 在 MLC-SLM 2025 Task 2 排第 2（tcpMER 16.75%），而且是**唯一公開日文分項數字**的：日文開發集 tcpCER 從基線 71.3% 降到 23.3%（oracle segmentation 為 13.7%），DiariZen 微調後日文 DER 為 17.8%。MLC-SLM 的日文是約 20 分鐘的兩人對話，與 kikitori 的 2–6 人直播差距大。

### Cited Findings
- MLC-SLM 2025 Task 2（diarization + 辨識，評估時不給 oracle 資訊）：日 / 韓 / 泰語用 tcpCER，其他語言用 tcpWER，總排名用 tcpMER；基線 dev 76.12、Eval-2 60.39；共 78 隊、來自 13 國 — [MLC-SLM Summary, arXiv 2509.13785](https://arxiv.org/html/2509.13785v1)
- Task 2 Eval-2 前幾名（tcpMER）：MegaAIS 16.53（FSMN VAD + CAM++，cascade）、TENP 17.49（FSMN + ERes2Net-large）、Seewo 17.67（FSMN + ResNet-101）、DKU 18.08（S2SND VAD + ResNet-34，「semi-combination」：diarization-aware SLLM 加上說話者註冊三元組）、Sixteen-years 19.27（FSMN + CAM++）、ST-ShinozakiLab 27.25（端到端 SLLM 同時預測標籤、時間與文字）。後處理常見做法：限制片段長度、合併相鄰同說話者片段 — [MLC-SLM Summary](https://arxiv.org/html/2509.13785v1)
- **排名衝突**：BUT 論文自稱 Task 2 第 2、tcpMER 16.75%，但 Summary 的前 6 名表格沒有列出 BUT（Summary 僅在方法段描述 DiariZen + DiCoW）；TEA-ASLP 自稱 tcpWER 17.49%，且「取得兩項任務的第一與第二」— [BUT System, arXiv 2506.13414](https://arxiv.org/html/2506.13414v1)；[TEA-ASLP, arXiv 2507.18051](https://arxiv.org/html/2507.18051v1)；[MLC-SLM Summary](https://arxiv.org/html/2509.13785v1)
- MLC-SLM 日文資料：訓練 100.44 h、Dev 2.08 h、Eval-1 2.19 h、Eval-2 2.18 h；整體為約 20 分鐘的兩人對話 — [MLC-SLM Summary](https://arxiv.org/html/2509.13785v1)
- BUT 系統（MLC-SLM）：DiariZen（以 pyannote 為基礎，WavLM Large 剪枝 80% + Conformer，2 人 powerset loss；embedding 用 ResNet34-LM + 階層式分群）+ DiCoW（Whisper large-v3-turbo，以 FDDT 幀級 diarization 遮罩條件化，整段錄音處理）— [arXiv 2506.13414](https://arxiv.org/html/2506.13414v1)
- BUT 的**日文**開發集數字：DER — Pyannote OOD 42.0 / FT 26.5、DiariZen OOD 34.7 / FT 17.8（全部語言：27.2 / 16.4 / 21.8 / 12.7）；tcpCER — oracle segmentation 下基線 21.6、DiCoW OOD 19.2、DiCoW FT 13.7；實際 diarization 下基線 71.3、DiCoW OOD 25.8、DiCoW FT 23.3。全部語言的實際 diarization dev：76.1 → 28.4 → 20.8 — [arXiv 2506.13414](https://arxiv.org/html/2506.13414v1)
- BUT 指出日文是 Pyannote OOD DER 最高的語言（42.0%）；另有基於 VAD 的修正把 test tcpWER 從 28.6% 降到 17.4%（與摘要的 16.75% 不一致，論文未解釋）；模型已釋出：HF `BUT-FIT/DiCoW_v3_MLC`、`BUT-FIT/diarizen-wavlm-large-s80-mlc` — [arXiv 2506.13414](https://arxiv.org/html/2506.13414v1)
- NOTSOFAR-1（CHiME-8）冠軍 USTC-NERCSLIP 兩軌都第一：多通道 tcpWER 10.8%（基線 28.3%）、單通道 22.2%（基線 41.4%）。技術：Conformer 重疊偵測 + CSS 分離以取得較乾淨的 embedding；先做分群式 diarization，再交替進行 NSD 與分群，搭配 cACGMM 修正與 GSS；單通道用 JDS 遮罩；ASR 為「Enhanced Whisper」（WavLM 特徵 + ConvNeXt 分支 + MoE）；**沒有用 LM / LLM 修正，也沒有用 target-speaker ASR** — [NOTSOFAR-1 Summary, arXiv 2501.17304](https://arxiv.org/html/2501.17304v2)
- NOTSOFAR-1 Summary 指出「lower DER does not necessarily translate to lower tcpWER」：USTC 在頂尖隊伍中 DER 最高，卻有最佳 tcpWER，勝因主要歸於 ASR — [NOTSOFAR-1 Summary](https://arxiv.org/html/2501.17304v2)
- CHiME-8 DASR（geometry-agnostic 軌）：STCON 整體最佳、NTT 緊追在後；STCON 的流程是 diarization → 分離 → ASR，並以大型 LM 重新評分後融合成最終的說話者歸屬逐字稿。STCON 與 NTT 因使用額外的 DASR 訓練資料，被排除在 NOTSOFAR-1 官方排名之外 — [CHiME-7/8 DASR Review, arXiv 2507.18161](https://arxiv.org/pdf/2507.18161)；[NOTSOFAR-1 Summary](https://arxiv.org/html/2501.17304v1)

### Inferences
- 挑戰賽證據支持：**diarization 品質（尤其領域內微調）是 speaker-attributed 錯誤的最大來源**（日文 DER 34.7 → 17.8，tcpCER 跟著改善）；而以 diarization 條件化的 Whisper（DiCoW）比「依 diarization 切段再各自跑 Whisper」好很多（日文 71.3 → 25.8，連 OOD 也是）。
- 對 kikitori：MLC-SLM 頂尖隊伍的 cascade（FSMN VAD + CAM++ 分群）和 kikitori 現行做法屬同一類；它們能得到好分數的關鍵在於領域內微調與後處理（合併相鄰同說話者片段、限制片段長度），而不是逐句單一 embedding。
- 日文 VTuber 情境的人數（2–6）、BGM 與遊戲音，都比 MLC-SLM 的兩人對話更難，所以上述數字只能當作上限參考。

### Gaps
- 沒有找到 MISP 2025 的優勝系統說話者歸屬做法與數字（本次未能檢索，時間預算不足）。
- MLC-SLM Summary 沒有各語言分項；日文數字只有 BUT（dev 集）公開。MegaAIS、TENP 的日文分項沒有找到。
- BUT 在 Summary 前 6 名表格中的位置與自稱「第 2 名」的矛盾沒有釐清。
