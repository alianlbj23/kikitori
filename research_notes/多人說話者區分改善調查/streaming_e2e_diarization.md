# 串流／線上與端到端神經說話者區分（Streaming / Online E2E Speaker Diarization）現況調查（截至 2026-12）

> 用途：評估能否取代或補強 kikitori 目前「每句一個 CAM++ embedding + 線上 cosine 分群」的做法。
> 情境：日語 VTuber 連動直播，2–6 人、有遊戲音與 BGM、動漫/變聲風格嗓音、短插話多、偶有重疊；標籤需在句尾後約 1–2 s 內產生；運算主機為 DGX Spark / GB10（aarch64、CUDA 13、128 GB 統一記憶體）。
> DER 的單位都是 %。除非另外註明，數字皆為原論文或模型卡的自報值（vendor/self-reported）。

## Q1. NVIDIA NeMo Sortformer / Streaming Sortformer / Nemotron-3-Diarization

### Takeaway
NVIDIA 的 Streaming Sortformer 是目前開源串流 E2E 區分的標竿。它用 Arrival-Order Speaker Cache（AOSC）讓說話者槽位依「出場順序」固定，所以不需要事後分群就能維持跨 chunk 的一致 ID；1.04 s 延遲下的 DER 和 30 s 準離線幾乎一樣。4spk-v2 / v2.1 最多只能處理 4 人。2026-09 推出的後繼模型 Nemotron-3-Diarization 支援 8 人，DER 也大幅下降：DIHARD III 從約 19.6 降到 13.2（1.04 s），AMI SDM 從 21.7 降到 12.8；授權為寬鬆的 OpenMDW-1.1，模型卡也明列支援 DGX Spark。以 kikitori 2–6 人的情境來看，它是最直接的候選。

### Cited Findings
**架構與機制**
- Streaming Sortformer（Medennikov, Park, Wang, Huang, Dhawan, Wang, Balam, Ginsburg；NVIDIA；Interspeech 2025）以 AOSC 延伸 Sortformer 做串流。AOSC 存放先前說話者的 frame-level 聲學 embedding。原文：「Unlike conventional speaker-tracing buffers, AOSC orders embeddings by speaker index corresponding to their arrival time order」。cache 依模型過去的預測挑選分數最高的 frame 來更新，每位說話者保留的 embedding 數量是動態的 — [arXiv 2507.18446](https://arxiv.org/abs/2507.18446)
- 4spk-v2 的架構：17 層 NEST encoder（基於 Fast-Conformer，L-size）+ 18 層 Transformer（hidden 192），輸出 4 個 sigmoid。共 117M 參數，frame 為 0.08 s，輸入 16 kHz 單聲道；5 人以上時效能下降 — [HF: diar_streaming_sortformer_4spk-v2](https://huggingface.co/nvidia/diar_streaming_sortformer_4spk-v2)
- 訓練時 speaker cache 為 188 frames（15 s）。論文說明模型設計上最多 4 人，在 >4 人的資料上能「accurately and robustly track the four most dominant speakers」 — [arXiv 2507.18446 HTML](https://arxiv.org/html/2507.18446v1)

**延遲設定（4spk-v2，frame = 80 ms，SPEAKER_CACHE = 188；RTF 是在 RTX 6000 Ada、batch 1 量測）** — [HF 4spk-v2](https://huggingface.co/nvidia/diar_streaming_sortformer_4spk-v2)

| 設定 | 延遲 | RTF | CHUNK | RIGHT_CTX | FIFO | UPDATE_PERIOD |
|---|---|---|---|---|---|---|
| very high | 30.4 s | 0.002 | 340 | 40 | 40 | 300 |
| high | 10.0 s | 0.005 | 124 | 1 | 124 | 124 |
| low | 1.04 s | 0.093 | 6 | 7 | 188 | 144 |
| ultra low | 0.32 s | 0.180 | 3 | 1 | 188 | 144 |

**DER：4spk-v2，無後處理 / 有後處理（PP）。DIHARD III collar 0；CALLHOME 與 CH109 collar 0.25 s** — [HF 4spk-v2](https://huggingface.co/nvidia/diar_streaming_sortformer_4spk-v2)

| 延遲 | DIHARD III ≤4 | DIHARD III ≥5 | DIHARD III full | CALLHOME 2/3/4/5/6 spk | CALLHOME full |
|---|---|---|---|---|---|
| 30.4 s | 14.63 / 13.45 | 40.74 / 41.40 | 19.68 / 18.85 | 6.27 / 10.27 / 12.30 / 19.08 / 28.09（無 PP） | 10.50 / 9.54 |
| 1.04 s | 14.49 / 13.24 | 42.22 / 42.56 | 19.85 / 18.91 | 7.51 / 11.45 / 13.75 / 23.22 / 29.22（無 PP） | 11.89 / 10.70 |
| 0.32 s | 14.64 / 13.44 | 43.47 / 43.73 | 20.19 / 19.28 | 8.63 / 12.91 / 16.19 / 29.40 / 30.60（無 PP） | 13.57 / 11.38 |

- 4spk-v2 模型卡**沒有** AMI、AliMeeting、VoxConverse 的 DER，這三者只出現在訓練資料清單中。訓練資料：真實對話 2,445 h（Fisher、AMI、VoxConverse-v0.3、ICSI、AISHELL-4、DIHARD III dev、NIST SRE 2000、DiPCo、AliMeeting）+ 模擬混音 5,150 h — [HF 4spk-v2](https://huggingface.co/nvidia/diar_streaming_sortformer_4spk-v2)
- 4spk-v2.1 與 v2 的比較（30.4 s / 1.04 s）。會議資料大幅改善：AliMeeting far 從 22.09 降到 15.60（1.04 s）、AMI SDM 從 31.34 降到 20.57、NOTSOFAR1 full 從 34.52 降到 28.75、NOTSOFAR1 ≥5spk 從 41.55 降到 36.76。CALLHOME 6spk（1.04 s）從 29.22 降到 24.51。DIHARD III full（1.04 s）則略差，從 19.85 升到 20.21 — [HF 4spk-v2.1](https://huggingface.co/nvidia/diar_streaming_sortformer_4spk-v2.1)

**Nemotron-3-Diarization（2026-09-23 發布；論文 arXiv 2611.12246，投稿 ICASSP 2027）**
- 改用純 Transformer encoder（31 層，RoPE），約 100M 參數。以 learned upsampling 把 80 ms 表徵升到 10 ms 輸出解析度，並新增 activity 與 phantom-speaker loss。最多 8 位說話者，依出場順序排列；同一個模型可切換離線到超低延遲等多種 profile。宣稱訓練記憶體降為原本的 1/2.8、推論吞吐量最多 6.4 倍 — [arXiv 2611.12246](https://arxiv.org/abs/2611.12246); [HF Nemotron-3-Diarization](https://huggingface.co/nvidia/Nemotron-3-Diarization)
- 延遲設定（SPKCACHE 264）：1.04 s = CHUNK 9 + RC 4、FIFO 264；0.64 s = CHUNK 6 + RC 2；0.32 s = CHUNK 3 + RC 1；離線 30.4 s。RTFx（eager / torch.compile，batch 1，RTX PRO 5000 Blackwell，BF16）：1.04 s 為 38 / 164，0.64 s 為 25 / 113，0.32 s 為 12.5 / 54，30.4 s 為 1340 / 4385 — [HF Nemotron-3-Diarization](https://huggingface.co/nvidia/Nemotron-3-Diarization)
- DER，同頁比較 baseline 4spk-v2.1 與 Nemotron-3（各欄為 30.4 s / 1.04 s / 0.32 s）— [HF Nemotron-3-Diarization](https://huggingface.co/nvidia/Nemotron-3-Diarization)

| 資料集 | 4spk-v2.1 | Nemotron-3 |
|---|---|---|
| DIHARD III | 19.09 / 19.60 / 19.85 | 12.73 / 13.18 / 13.55 |
| CALLHOME-p2 | 10.32 / 11.31 / 12.67 | 9.10 / 10.29 / 11.32 |
| AliMeeting near | 11.57 / 12.47 / 13.68 | 6.40 / 6.59 / 7.19 |
| AliMeeting far | 13.69 / 15.58 / 16.85 | 10.47 / 10.80 / 11.60 |
| AMI MHM | 15.81 / 16.36 / 17.77 | 9.25 / 9.48 / 10.05 |
| AMI SDM | 21.42 / 21.73 / 23.89 | 11.14 / 12.80 / 12.95 |
| NOTSOFAR1 MHM | 21.77 / 22.12 / 23.37 | 6.77 / 7.70 / 8.65 |
| NOTSOFAR1 SC | 30.49 / 31.81 / 32.95 | 11.00 / 12.77 / 14.53 |

- Nemotron-3 在 0.64 s 的 DER：DIHARD III 13.28、AMI SDM 13.06、NOTSOFAR1 SC 13.35。說話者人數計數準確率（30.4 s）：DIHARD III 81.47%、CALLHOME 91.60% — [HF Nemotron-3-Diarization](https://huggingface.co/nvidia/Nemotron-3-Diarization)
- Nemotron-3 訓練資料：真實對話約 10,000 h（含 DISPLACE、NOTSOFAR1，以及 5,000 h 偽標註的 YODAS-v2 子集），模擬混音約 82,611 h。語言列出英語、中文、印地語、坎納達語等，**沒有特別列出日語** — [HF Nemotron-3-Diarization](https://huggingface.co/nvidia/Nemotron-3-Diarization)
- 數據衝突：同樣是 4spk-v2.1 的 AMI SDM（30.4 s），v2.1 自己的模型卡寫 17.80，Nemotron-3 模型卡的 baseline 欄寫 21.42。AliMeeting far 也不同（13.55 vs 13.69），推測是評估設定（collar、資料子集）不同，兩邊都沒有說明 — [HF 4spk-v2.1](https://huggingface.co/nvidia/diar_streaming_sortformer_4spk-v2.1) vs [HF Nemotron-3](https://huggingface.co/nvidia/Nemotron-3-Diarization)

**授權**
- 4spk-v2：CC-BY-4.0 — [HF 4spk-v2](https://huggingface.co/nvidia/diar_streaming_sortformer_4spk-v2)
- 4spk-v2.1：NVIDIA Open Model License Agreement（`nvidia-open-model-license`）— [HF 4spk-v2.1](https://huggingface.co/nvidia/diar_streaming_sortformer_4spk-v2.1)
- Nemotron-3-Diarization：OpenMDW License 1.1（論文稱 permissive），訓練程式碼開源 — [HF Nemotron-3](https://huggingface.co/nvidia/Nemotron-3-Diarization); [arXiv 2611.12246](https://arxiv.org/abs/2611.12246)

**Runtime / ONNX / aarch64**
- 4spk-v2 的官方 runtime 是 NeMo（PyTorch）；另有 NeMo-Speech.cpp（GGUF q8_0，147 MB）與 Riva。模型卡沒有提到 ONNX 或 TensorRT — [HF 4spk-v2](https://huggingface.co/nvidia/diar_streaming_sortformer_4spk-v2)
- Nemotron-3 的 runtime 有三種：NeMo Framework v3.0、Hugging Face Transformers（需從原始碼安裝）、NeMo-Speech.cpp。支援硬體明列 **DGX Spark**、GB200/GB300、GH200；作業系統以 Linux 為主。模型卡沒有提到 ONNX、TensorRT、NIM — [HF Nemotron-3](https://huggingface.co/nvidia/Nemotron-3-Diarization)
- NeMo 的 `SortformerEncLabelModel` 提供 `forward_for_export`（ONNX 匯出用）與 `forward_streaming` — [NeMo Speaker Diarization API docs](https://docs.nvidia.com/nemo/speech/latest/asr/speaker_diarization/api.html)
- 社群有 4spk v2/v2.1 的 ONNX 匯出（非官方）：
  - soniqo：把每個串流步驟折成一張靜態 shape 的圖；與 NeMo 串流輸出的 MAE 為 0.0149、決策一致率 98.5%。
  - Scrybl：用 NeMo ONNX 路徑匯出，opset 17。
  - Recogment：提供動態 axis 與靜態 axis 兩種圖。
  - Rust crate parakeet-rs 也有 Sortformer ONNX 推論。

  以上都沒有找到 TensorRT 的指引 — [soniqo ONNX](https://huggingface.co/soniqo/Sortformer-Diarization-4spk-ONNX); [Scrybl ONNX](https://huggingface.co/Scrybl/diar_streaming_sortformer_4spk-v2.1); [Recogment ONNX](https://huggingface.co/Recogment/sortformer-4spk-v2-onnx); [parakeet-rs](https://docs.rs/crate/parakeet-rs/0.3.5/source/src/sortformer.rs)

### Inferences
- 1.04 s 設定的演算法延遲（chunk + right context）正好落在 kikitori「句尾後 1–2 s」的預算內。RTF 0.09（Ada）或 RTFx 38–164（Blackwell）表示 GB10 的計算延遲應該可以忽略。實際在 GB10 上的數字仍需實測，因為 GB10 的記憶體頻寬比 RTX PRO 5000 低。
- AOSC 會在整場串流中維持固定的槽位 ID，所以可以直接取代「每句 embedding + 線上分群」。句內換人和重疊會以 frame 級（80 ms，Nemotron-3 為 10 ms）的機率輸出呈現，可以把句子切成子段後再對齊字幕。
- 以 kikitori 2–6 人的情境來看，4spk 版本在 5–6 人時會出錯：CALLHOME 5–6spk 的 DER 為 22–29，DIHARD ≥5spk 超過 40。Nemotron-3（8 槽）才能涵蓋。
- 訓練資料沒有日語，也沒有動漫嗓音、遊戲 BGM，屬於 domain mismatch，需要在實際直播錄音上評估。是否需要 fine-tune 目前無資料可判斷。
- NeMo 是純 PyTorch，模型卡又明列 DGX Spark，因此在 aarch64 + CUDA 上應可執行。ONNX 只有社群版而且限 4spk；Nemotron-3 是否能匯出 ONNX 不明。

### Gaps
- Nemotron-3 論文的完整表格（與 DiariZen、pyannote、LS-EEND 的直接比較，以及 VoxConverse 數字）沒有在摘要頁取得；HTML 全文未讀。
- 任何 Sortformer 系列在 VoxConverse 上的串流 DER 都沒有找到。
- 沒有找到官方 TensorRT 路徑，也沒有 GB10 上的實測 RTF。
- 沒有找到日語或 VTuber 情境的評估。

## Q2. EEND 家族的線上變體與 2025–2026 新作（LS-EEND、DiariZen、Mamba/Conformer EEND 等）

### Takeaway
在 Streaming Sortformer 論文的同條件比較中，1 s 延遲的線上 EEND 依序為 EEND-EDA+FW-STB（DIHARD III 25.09）、EEND-GLA-Large+BW-STB（20.73）、LS-EEND（19.61）、Streaming Sortformer（約 19.9）。LS-EEND（TASLP）是學界最強的純串流 EEND，支援最多 8 人、約 1 小時長音檔。DiariZen（BUT）是 2025 年離線 SOTA 的開源系統（WavLM + EEND + 分群），但官方不支援串流，而且權重是 CC BY-NC。

### Cited Findings
- **Streaming Sortformer 論文 Table 1 的 1 s 延遲線上系統**（DIHARD III ≤4 / ≥5 / all；CALLHOME all）— [arXiv 2507.18446 HTML](https://arxiv.org/html/2507.18446v1)：
  - EEND-EDA + FW-STB：19.00 / 50.21 / 25.09；CALLHOME 14.93（較舊方法，約 2021 年）
  - EEND-GLA-Large + BW-STB：14.81 / 45.17 / 20.73；CALLHOME 14.29（較舊，約 2022–2023 年）
  - LS-EEND：13.96 / 42.98 / 19.61；CALLHOME 12.11
  - Streaming Sortformer-AOSC（1.04 s，無 PP / 有 PP）：14.57 / 13.32、42.12 / 42.61、19.89 / 18.97；CALLHOME 12.00 / 10.79
  - 表中另列 BW-EDA-EEND（10 s 延遲）與 FS-EEND+VCT（1 s），但抽取的表格欄位是空白，無法引用數字。
  - 該表抽取時欄位有錯位風險（研究者自注）。
- **LS-EEND**（Di Liang & Xiaofei Li，Westlake University；IEEE TASLP；arXiv v1 2024-10，v2 2025-09）— [arXiv 2410.06670](https://arxiv.org/abs/2410.06670)
  - 架構：causal embedding encoder 加上 online attractor decoder，decoder 同時在時間軸與說話者軸上做 self-attention，並以 retention mechanism 達到線性時間複雜度。
  - 推論方式為 frame-in-frame-out；論文宣稱 RTF 比其他線上模型低數倍。
  - 最多 8 人，可處理約 1 小時的音檔。
  - DER（無 oracle SAD）：CALLHOME 12.11、DIHARD II 27.58、DIHARD III 19.61、AMI 20.76，宣稱在所有資料集上都是線上 SOTA。
- **DiariZen**（BUT Speech@FIT）— [GitHub BUTSpeechFIT/DiariZen](https://github.com/BUTSpeechFIT/DiariZen)
  - 以 AudioZen + pyannote 3.1 為基礎的工具包，模型為 WavLM（可結構化剪枝）。
  - DER（無 collar，各資料集共用相同分群設定，無 domain 調適）：

    | 資料集 | pyannote 3.1 | Large-s80-v2 |
    |---|---|---|
    | AMI-SDM | 22.4 | 13.9 |
    | AISHELL-4 | 12.2 | 10.1 |
    | AliMeeting far | 24.4 | 10.8 |
    | NOTSOFAR-1 | – | 16.7 |
    | MSDWild | 25.3 | 15.8 |
    | DIHARD3 full | 21.7 | 14.5 |
    | RAMC | 22.2 | 11.0 |
    | VoxConverse | 11.3 | 9.1 |

  - 授權：程式碼 MIT；權重 CC BY-NC 4.0（只限研究/學術用途）。README 未提及串流，範例都是整檔處理。
  - 相關論文：Han et al., ICASSP 2025 "Leveraging self-supervised learning for speaker diarization"；arXiv 2505.24111、2506.18623（結構化剪枝）。
- **MISP 2025 的 Seq2Seq 類 E2E**：Multi-Channel Sequence-to-Sequence Neural Diarization（MC-S2SND，Wuhan Univ. / Duke Kunshan）在 MISP 2025 eval set 達到 DER 8.09，宣稱 diarization 賽道第一 — [arXiv 2505.16387](https://arxiv.org/pdf/2505.16387)

### Inferences
- 純線上 EEND 在 1 s 延遲的 DER 已經和 Streaming Sortformer 4spk 相當（DIHARD III 約 19.6–19.9），但 Nemotron-3 把這條線推進到約 13.2。開源程度與工具鏈成熟度也是 NVIDIA 系較好。LS-EEND 支援 8 人，是 Nemotron-3 之外的另一個學界選項。
- DiariZen 的離線精度很高，但要用在串流需要自己包 sliding window 加線上分群（例如 diart 那種框架）。以下兩點我沒有找到任何資料可驗證：一是它的 WavLM-Large 能否在 1–2 s 內反覆推論，二是它的 ID 在串流下是否穩定。

### Gaps
- 以下系統都沒有取得 2024–2026 的數字：EEND-VC 的線上版本、BW-EDA-EEND 與 FS-EEND 的具體 DER、Mamba-based EEND。這次也沒有搜尋到 Mamba diarization 的主流論文。
- LS-EEND 是否釋出權重、授權為何，都沒有查證。
- DiariZen 是否有官方串流支援，GitHub 頁面未提及，判定為無。

## Q3. pyannote（3.1、community-1、precision-2）與串流能力（diart）

### Takeaway
pyannote 的官方 pipeline 都是離線整檔處理，沒有串流功能。community-1 授權 CC-BY-4.0，DER 比 3.1 小幅改善；precision-2 是商用 pyannoteAI 模型，DER 明顯更好但不是開放權重。串流要靠 diart（Coria et al., ASRU 2021，MIT）：它用 rolling buffer 跑 pyannote segmentation，再做增量分群，延遲可調 0.5–5 s、每 0.5 s 更新一次。不過 diart 已偏舊，建議搭配 pyannote.audio<3.1 才能重現論文結果。

### Cited Findings
- community-1：授權 CC-BY-4.0，相容 pyannote.audio 4.x，需 HF token 並接受使用條款。輸出另含 `exclusive_speaker_diarization`（每個時刻只指派一位說話者，方便對齊 ASR 時間戳），這個功能是從商用 precision-2 backport 而來 — [HF pyannote/speaker-diarization-community-1](https://huggingface.co/pyannote/speaker-diarization-community-1)
- DER 比較（無 collar、不跳過重疊；表格更新於 2025-09）。各欄為 3.1 / community-1 / precision-2 — [HF community-1](https://huggingface.co/pyannote/speaker-diarization-community-1)

  | 資料集 | 3.1 | community-1 | precision-2 |
  |---|---|---|---|
  | AISHELL-4 | 12.2 | 11.7 | 11.4 |
  | AliMeeting ch1 | 24.5 | 20.3 | 15.2 |
  | AMI IHM | 18.8 | 17.0 | 12.9 |
  | AMI SDM | 22.7 | 19.9 | 15.6 |
  | AVA-AVD | 49.7 | 44.6 | 37.1 |
  | CALLHOME p2 | 28.5 | 26.7 | 16.6 |
  | DIHARD 3 full | 21.4 | 20.2 | 14.7 |
  | Ego4D dev | 51.2 | 46.8 | 39.0 |
  | MSDWild | 25.4 | 22.8 | 17.3 |
  | RAMC | 22.2 | 20.8 | 10.5 |
  | REPERE | 7.9 | 8.9 | 7.4 |
  | VoxConverse v0.3 | 11.2 | 11.2 | 8.5 |

- community-1 模型卡沒有提到串流，也沒有 RTF — [HF community-1](https://huggingface.co/pyannote/speaker-diarization-community-1)
- diart：
  - segmentation 可用 pyannote/segmentation 或 segmentation-3.0。
  - embedding 可用 pyannote/embedding、WeSpeaker ResNet34（有 ONNX 版）、SpeechBrain ECAPA、NVIDIA TitaNet-L 等，並支援 `EmbeddingModel.from_onnx()`。
  - 延遲 0.5–5 s，step 0.5 s。
  - 授權 MIT。repo 約 2.0k stars，Releases 是空的；README 建議用 pyannote.audio<3.1 重現論文結果。
  - DER 表格在 README 中是圖片，無法抽取。

  — [GitHub juanmc2005/diart](https://github.com/juanmc2005/diart)
- diart 論文（Coria, Bredin, Ghannay, Rosset, "Overlap-Aware Low-Latency Online Speaker Diarization Based on End-to-End Local Segmentation", ASRU 2021，較舊）：在 rolling buffer 上做 local diarization，每 500 ms 更新並增量分群；在 AMI、DIHARD、VoxConverse 上評估了延遲對效能的影響 — [arXiv 2109.06483](https://arxiv.org/abs/2109.06483)

### Inferences
- 如果想維持「embedding + 線上分群」的架構，又要能處理重疊和句內換人，diart（segmentation-3.0 + 較強的 embedding）是最小改動的升級路徑。但它的長期 ID 穩定度仍取決於分群閾值，和現行方法有同樣的弱點。
- precision-2 不是開放權重，不適合本地 GB10 部署。這是根據模型卡「commercial model」的描述推論，precision-2 的實際授權條款未查證。

### Gaps
- diart 論文的具體 DER 數字（例如 DIHARD III 在 5 s 延遲下的值）在抓取的頁面中拿不到，數字在 PDF 表格裡。
- pyannote 4.x、community-1 在串流框架下的官方支援：沒找到。
- pyannote 的 RTF 沒有官方數字。

## Q4. 混合式做法（窗內局部 EEND + 全域分群）與其線上行為

### Takeaway
「局部 EEND/segmentation + 全域分群」是目前離線系統的主流，包括 pyannote 3.x/community-1、DiariZen、EEND-VC（NTT），MISP 2025 也有 WavLM E2E 與分群的混合系統。轉成線上做法就是 diart 式的 rolling buffer 加增量分群。另一條路是 2026 年出現的「凍結串流 E2E 模型 + 外掛 speaker linking」：當人數超過槽位上限時，用 embedding 庫把槽位重新對應到真實說話者，在 4 槽模型上把「超過上限」的 DER 從 36.8 降到 22.6。

### Cited Findings
- NTT 的 CHiME-8 DASR 系統：EEND-VC（以多通道做說話者計數）接 TS-VAD refinement；宣稱在 NOTSOFAR-1 上、與幾何無關的系統中，最強系統超越挑戰賽最佳結果 — [arXiv 2502.09859](https://arxiv.org/html/2502.09859v1)
- MISP 2025（Fosafer 團隊）：WavLM E2E segmentation 與傳統多模組分群依重疊程度自適應切換（Overlap-Adaptive Hybrid）。Track 1 DER 8.88；Track 2 CER 9.48；Track 3 cpCER 11.56 — [arXiv 2505.22013](https://arxiv.org/pdf/2505.22013)
- DiariZen 以 pyannote 3.1 的框架（局部 EEND + 分群）為基礎，換成 WavLM-conformer 類的 segmentation，DER 大幅改善（見 Q2）— [GitHub DiariZen](https://github.com/BUTSpeechFIT/DiariZen)
- "Slots Are Not Speakers: Training-Free Speaker Linking for Frozen Streaming Diarizers"（Menon, Nethil, Manohar；投稿 ICASSP 2027）— [arXiv 2610.28053](https://arxiv.org/abs/2610.28053)
  - 問題：固定 N 槽的串流 E2E 模型在人數 > N 時會重用槽位，造成 speaker confusion。
  - 方法：只用宿主模型的槽位後驗與音訊。保留只有單一槽位活躍的 frame，在換人處把槽位切開，再用現成的 speaker encoder 取 embedding，和已知說話者庫比對後重新標籤。
  - 結果：4 槽宿主「超過上限」的 DER 從 36.8 降到 22.6，低於上限時幾乎不變；同一組常數可直接用在 8 槽後繼模型與其他 EEND 宿主。法庭錄音（最多 23 人）的 cpWER 從 82.7 降到 24.4。
  - 方法是 causal，但沒有給具體延遲數字。
- 另有 "eDIAR: Training-Free Open-Speaker Streaming Diarization for Long Meetings and Large Archives via e-means"（arXiv 2611.18529），只在搜尋結果中看到標題，內容未讀 — [arXiv 2611.18529](https://arxiv.org/pdf/2611.18529)

### Inferences
- 對 kikitori 來說，「Streaming Sortformer/Nemotron-3 + 現有 CAM++ embedding 庫做 slot→speaker linking」是兼顧兩者的架構：E2E 負責重疊、句內換人與短期一致性，embedding 庫負責長期 ID，或在人數超過槽位、有人離場又回來時處理。這正好可以沿用現有的 CAM++ 和 centroid 程式碼。
- 純 diart 式的線上分群在 VTuber 嗓音相近的情況下，仍會遇到和現行方法相同的閾值問題。

### Gaps
- EEND-VC、DiariZen 這類混合系統的「線上化」版本在 2025–2026 主流會議上的 DER 與延遲數字：未找到。
- "Slots Are Not Speakers" 的作者單位、程式碼是否釋出：未查到。

## Q5. 串流模式下穩定 ID 所需的延遲（演算法 + 計算），以及人數 >4 的處理

### Takeaway
以 Sortformer 系列來看，從準離線 30 s 縮到 1 s 演算法延遲，DER 只增加約 0.5–1.5 個百分點；縮到 0.32 s 才明顯變差，尤其在 4 人以上的情況。計算延遲在現代 GPU 上遠小於即時：Nemotron-3 在 1.04 s 設定下 RTFx 為 38（eager）到 164（compiled）。人數 >4 有兩種處理：一是換成 8 槽模型（Nemotron-3、LS-EEND 最多 8 人），二是外掛 speaker linking。

### Cited Findings
- 4spk-v2：DIHARD III full 在 30.4 s / 1.04 s / 0.32 s 分別為 19.68 / 19.85 / 20.19；CALLHOME 4spk 為 12.30 / 13.75 / 16.19；CALLHOME 5spk 為 19.08 / 23.22 / 29.40 — [HF 4spk-v2](https://huggingface.co/nvidia/diar_streaming_sortformer_4spk-v2)
- Nemotron-3：DIHARD III 在 30.4 s / 1.04 s / 0.64 s / 0.32 s 分別為 12.73 / 13.18 / 13.28 / 13.55；AMI SDM 為 11.14 / 12.80 / 13.06 / 12.95 — [HF Nemotron-3](https://huggingface.co/nvidia/Nemotron-3-Diarization)
- 4spk 系列的延遲定義為 chunk + right context（以 80 ms frame 計）：1.04 s 是 6+7 frames，0.32 s 是 3+1 frames — [HF 4spk-v2.1](https://huggingface.co/nvidia/diar_streaming_sortformer_4spk-v2.1)
- 計算延遲：
  - 4spk-v2 在 RTX 6000 Ada 上的 RTF：1.04 s 為 0.093，0.32 s 為 0.180 — [HF 4spk-v2](https://huggingface.co/nvidia/diar_streaming_sortformer_4spk-v2)
  - Nemotron-3 在 RTX PRO 5000 上的 RTFx：1.04 s 為 38 / 164，0.32 s 為 12.5 / 54 — [HF Nemotron-3](https://huggingface.co/nvidia/Nemotron-3-Diarization)
- 串流版在 DIHARD ≥5spk 上反而優於離線 Sortformer（41–44 vs 47.7–51.5），作者歸因於離線模型在長錄音上退化 — [arXiv 2507.18446 HTML](https://arxiv.org/html/2507.18446v1)
- diart 的延遲 0.5–5 s，每 500 ms 更新 — [arXiv 2109.06483](https://arxiv.org/abs/2109.06483)
- LS-EEND 是 frame-in-frame-out，最多 8 人 — [arXiv 2410.06670](https://arxiv.org/abs/2410.06670)
- 人數 >4 的處理：
  - 4 槽模型會追蹤「最主要的 4 人」— [arXiv 2507.18446 HTML](https://arxiv.org/html/2507.18446v1)
  - 外掛 linker 可把超過上限的 DER 從 36.8 降到 22.6 — [arXiv 2610.28053](https://arxiv.org/abs/2610.28053)
  - 第三方指出 8 槽仍只是「同時出現人數」的上限，超過 8 人仍有問題 — [arXiv 2610.28053](https://arxiv.org/pdf/2610.28053)（取自搜尋摘要）

### Inferences
- kikitori 句尾後 1–2 s 的預算足以使用 1.04 s profile：每句結束後最多再等約 1 s 的右側 context，就能拿到該句所有 frame 的穩定標籤。如果再把句尾後的 VAD hangover 也算進去，還可以考慮 0.64 s profile。
- 6 人連動直播用 4 槽模型必然會混淆，建議優先評估 8 槽的 Nemotron-3。

### Gaps
- 沒有找到「ID 穩定度」的專門指標（例如串流中 ID 被翻轉的頻率），各論文只報 DER。
- 沒有 GB10 / aarch64 上的實測延遲。

## Q6. 2025–2026 主流選擇與挑戰賽優勝系統

### Takeaway
目前的主流大致分三類，2024–2026 的頂會與挑戰賽系統多在這三類之內：

1. **NVIDIA Sortformer 系**：Interspeech 2025 的 Streaming Sortformer、2026 的 Nemotron-3。這是串流 E2E 的業界標竿，常被當作下游 ASR（DiCoW）的 diarization 前端。
2. **WavLM 型 EEND + 分群**：DiariZen（ICASSP 2025）、pyannote community-1。這是離線開源系統的主力。
3. **挑戰賽專用多階段系統**：EEND-VC 或分群做第一階段，再接 TS-VAD refinement，例如 CHiME-8 的 NTT 與 STCON。MISP 2025 則出現 Seq2Seq 神經 diarization 與混合系統。

挑戰賽系統多為離線、多通道，不能直接拿來做直播。

### Cited Findings
- CHiME-7/8 DASR 的回顧：所有最佳系統都用 target-speaker diarization（TS-VAD 類）做 refinement，第一階段的人數計數很關鍵；NOTSOFAR-1 因人數多、時長短而特別困難；官方 baseline 是 NeMo — [CHiME-8 DASR 挑戰賽論文 arXiv 2407.16447](https://arxiv.org/pdf/2407.16447)；相關搜尋摘要
- NTT CHiME-8：EEND-VC 加 TS-VAD — [arXiv 2502.09859](https://arxiv.org/html/2502.09859v1)
- MISP 2025 diarization 賽道有兩篇都宣稱第一：
  - MC-S2SND（DER 8.09）— [arXiv 2505.16387](https://arxiv.org/pdf/2505.16387)
  - Fosafer 混合系統（Track 1 DER 8.88，宣稱 Track 2 與 Track 3 第一）— [arXiv 2505.22013](https://arxiv.org/pdf/2505.22013)；[Interspeech 2025](https://www.isca-archive.org/interspeech_2025/huang25k_interspeech.html)
  - 兩者說法衝突，未查證官方排名。
- Nemotron-3 宣稱在 DIHARD III 與 CALLHOME 上達到新 SOTA；搭配 DiCoW 時，在 AMI 與 NOTSOFAR-1 單麥克風條件下的 tcpWER 為 SOTA — [arXiv 2611.12246](https://arxiv.org/abs/2611.12246)
- DiariZen 在 8 個資料集上，以同一組設定、不做 domain 調適，就全面優於 pyannote 3.1 — [GitHub DiariZen](https://github.com/BUTSpeechFIT/DiariZen)
- 2026 年第三方串流研究（"Slots Are Not Speakers"）把 Streaming Sortformer 的 4 槽版與 8 槽版當作主要的串流宿主模型 — [arXiv 2610.28053](https://arxiv.org/abs/2610.28053)

### Inferences
- 就「開源、可本地跑、串流、>4 人」這幾個條件來看，2026 年底的主流答案是 Nemotron-3-Diarization。它的授權寬鬆，模型卡也列出 DGX Spark 支援。
- 如果需要學界的對照組，可以用 LS-EEND（8 人，線上 SOTA 級）與 DiariZen 離線版（作為 DER 上限參考）。

### Gaps
- CHiME-8 的官方排名與 DIHARD 新一輪結果：未取得官方結果頁。
- 2025–2026 年 Interspeech/ICASSP 論文裡各方法的使用比例：沒有統計資料可引用。
- Mamba 系 EEND 的主流論文：本次未搜尋到。
