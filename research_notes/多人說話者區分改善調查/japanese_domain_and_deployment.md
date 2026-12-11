# 日語／直播娛樂音訊的說話者區分表現，與 DGX Spark / GB10 部署可行性（截至 2026-12）

> 研究範圍：(A) 日語與直播／娛樂類音訊上的 diarization 表現；(B) 主流 diarization／speaker embedding 模型在 NVIDIA GB10（aarch64、sm_121、CUDA 13）上的部署路徑。
> 資料蒐集：2026-12-10，約 24 次搜尋／抓取。WebFetch 讀不到部分 arXiv PDF（TEA-ASLP 2507.18051、2106.05792），這兩篇只能用搜尋摘要的內容，已標註。

## A1. 日語 diarization 資料集與結果：DER 比英語差多少？

### Takeaway
目前可以直接比較日語和英語的唯一公開數據，是 MLC-SLM 2025 baseline（3D-Speaker 管線）：Japanese DER 26.46%，15 個語言／口音中最差，平均 16.44%，English-American 20.18%。舊研究（2019–2021）同樣顯示日語對話的 DER 較高，原因是短 backchannel（あいづち）多、換人間隔短、重疊多。2024–2026 年沒有找到專門做日語會話 diarization 的論文。

### Cited Findings
- MLC-SLM 2025 官方 baseline（3D-Speaker diarization，dev set）的 DER（w/o overlap / w/ overlap）：Japanese **26.46 / 26.32**；Korean 23.25 / 25.45；French 22.62 / 23.50；German 22.33 / 24.17；English-American 20.18 / 22.37；English-British 18.85 / 19.52；English-Indian 8.19 / 8.03；15 個語言平均 **16.44 / 17.16**。日語是所有語言中最差的。— [MLC-SLM-Baseline GitHub](https://github.com/mubingshen/MLC-SLM-Baseline)
- 同一份 baseline 的 ASR 結果：Japanese CER 在 vanilla Whisper-large-v3 下是 21.64，Baseline-Qwen 34.74，Baseline-Llama 33.82。日語、韓語、泰語用 CER/tcpCER 計分。— [MLC-SLM-Baseline GitHub](https://github.com/mubingshen/MLC-SLM-Baseline)
- MLC-SLM 資料集的性質：真實多語會話，包含自然停頓、插話與重疊；repo 頁面沒有列出每個語言的時數和說話者數。— [MLC-SLM-Baseline GitHub](https://github.com/mubingshen/MLC-SLM-Baseline)
- 參賽系統：DKU 的 offline DER 在 dev set 是 14.27%，在 test set 引用 18.08%。BUT 報告 fine-tuned DER 12.7%（不設 collar），Task 2 的 micro-average tcpWER/CER 是 16.75%，排名第二。TEA-ASLP 的 Task II tcpWER 17.49%。這些都是**跨語言平均**，不是日語單獨的數字。— [DKU (arXiv 2507.09499)](https://arxiv.org/pdf/2507.09499)、[BUT (ISCA)](https://www.isca-archive.org/mlcslm_2025/polok25_mlcslm.pdf)、[TEA-ASLP (arXiv 2507.18051)](https://arxiv.org/pdf/2507.18051)（註：TEA-ASLP 的 PDF 讀不到，這些數字來自搜尋摘要）
- BUT 論文的表格裡有一行 "Japanese 42.0 26.5 34.7 17.8"，但抓不到欄位標題，無法判斷哪個數字對應哪個系統。依數值推測，baseline 約 26.5，fine-tune 後可能約 17.8，**未驗證**。— [BUT System for MLC-SLM](https://www.isca-archive.org/mlcslm_2025/polok25_mlcslm.pdf)
- 2026 年有第二屆 MLC-SLM，日語、韓語、泰語用 tcpCER 計分（例：Transsion 的系統論文）。— [Transsion MLC-SLM 2026 (arXiv 2609.20833)](https://arxiv.org/pdf/2609.20833)
- 【舊研究，2019】CSJ 對話子集（54 段雙人對話，約 11.5 小時）：baseline DER 32.37%，主要來自大量重疊；提出的 joint ASR+diarization 方法降到約 24.63%。— [arXiv 1909.08103](https://arxiv.org/pdf/1909.08103)
- 【舊研究，2020】Online EEND（speaker-tracing buffer）在 1.4 秒實際延遲下：CALLHOME 12.54%、CSJ 20.77%。— [arXiv 2006.02616](https://arxiv.org/pdf/2006.02616)
- 【舊研究，2021】Speaker-conversation factorial 分析：Japanese 子集的 DER 明顯比較差，可能和會話風格有關；日語會話的換人間隔較短，短 backchannel 也比美式英語多很多。— [arXiv 2106.05792](https://arxiv.org/pdf/2106.05792)（PDF 讀不到，內容來自搜尋摘要，沒有拿到確切數字）
- CEJC（日常會話語料）有 200 小時、461 個 session，含影音，但找不到任何用它做 diarization 的 DER 結果。— [CEJC LREC 2018 workshop](http://lrec-conf.org/workshops/lrec2018/W20/pdf/5_W20.pdf)
- Streaming Sortformer v2 和 Nemotron 3 Diarization 的 model card 都**沒有列出 Japanese** 訓練資料。Sortformer v2 主要用英語資料，並警告在非英語上表現可能下降。— [Sortformer v2 card](https://huggingface.co/nvidia/diar_streaming_sortformer_4spk-v2)、[Nemotron-3-Diarization card](https://huggingface.co/nvidia/Nemotron-3-Diarization)

### Inferences
- 用 MLC-SLM baseline 估算：同一套 3D-Speaker 管線在日語上的 DER 約比英語平均（各英語口音 8–20%）高 6–18 個百分點，比 15 語平均高約 10 個百分點。VTuber 聯動的重疊與短反應比電話對話更多，實際 DER 很可能比這個數字還差。
- 日語的主要失分來源是短 backchannel 和快速換人，這正好是 per-sentence embedding 加 online 聚類最弱的地方（片段太短，embedding 不穩），也是 frame-level EEND 類模型（Sortformer／DiariZen）理論上比較有優勢的地方。

### Gaps
- 找不到 JVS／JVNV 的 diarization 結果；這兩個是 TTS／情緒語料，本來就不是 diarization benchmark。
- 找不到 CALLHOME Japanese 單獨列出的近年 DER（多數 CALLHOME 結果是多語混合的 Part 2）。
- 拿不到 MLC-SLM 2025 overview paper 的日語分項 DER 表，也拿不到冠軍系統的日語 DER。
- 2024–2026 年沒有找到專門做日語會話或會議 diarization 的論文。

## A2. 廣播／娛樂／遊戲／Podcast 音訊（有音樂和音效）：什麼方法有效？

### Takeaway
在「野外」資料（MSDWild、VoxConverse、DIHARD3）上，SSL-based 的 DiariZen 明顯比 pyannote 3.1 好（例：MSDWild 25.3→15.6）。Demucs 類人聲分離作為前處理的證據很分歧：clustering 管線有時進步 3–4 個百分點，有時反而變差。沒有找到嚴謹的 peer-reviewed 研究，必須在自家資料上做 A/B。

### Cited Findings
- DiariZen 的 DER（%，no collar），依序為 pyannote 3.1 / Large-s80 / Large-s80-v2：MSDWild 25.3 / 15.6 / 15.8；VoxConverse 11.3 / 9.2 / 9.1；DIHARD3 full 21.7 / 14.5 / 14.5；AMI-SDM 22.4 / 14.0 / 13.9；AliMeeting far 24.4 / 12.5 / 10.8；RAMC 22.2 / 11.0 / 11.0。所有資料集都沒做 domain adaptation，共用同一組 clustering 超參數。— [DiariZen GitHub](https://github.com/BUTSpeechFIT/DiariZen)
- 2025 年的獨立 benchmark：PyannoteAI（商用）DER 11.2% 最佳，DiariZen 13.3% 是最好的開源替代；整體來說 Sortformer v2-streaming、DiariZen、PyannoteAI 表現最好（collar 0.25s，overlap 計入）。— [Benchmarking Diarization Models (arXiv 2509.26177)](https://arxiv.org/html/2509.26177v1)
- Streaming Sortformer v2 在 DIHARD III 上：≤4 人 14.63%、≥5 人 **40.74%**（30.4s 延遲，無 post-processing）；0.32s 超低延遲下，≤4 人 14.64%、≥5 人 43.47%。5 人以上時嚴重退化。— [Sortformer v2 card](https://huggingface.co/nvidia/diar_streaming_sortformer_4spk-v2)
- Nemotron 3 Diarization（2026-09，最多 8 人）在 DIHARD III full 上：30.4s 為 12.73%，0.32s 為 13.55%；作為對照，Sortformer 4spk-v2.1 是 19.09 / 19.85。訓練資料含 VoxConverse、DIHARD III、YODAS-v2 等「multilingual」來源。— [Nemotron-3-Diarization card](https://huggingface.co/nvidia/Nemotron-3-Diarization)
- 第三方 Voice Arena Diarization-Bench：Nemotron 3 Diarization 在 12 個系統中排名第一，DER 14.72%。— [AlphaSignal](https://alphasignal.ai/news/nvidia-s-nemotron-3-beats-12-rivals-with-a-14-72-speaker-error-rate)（二手報導）
- Demucs 前處理的結果分歧：某部落格 benchmark 指出它讓 clustering-based NeMo 進步 3–4 個百分點，但讓 VibeVoice 略差，辯論音訊上 9.19%→9.31% 略升。— [neosophie blog 2026](https://neosophie.com/en/blog/20260223-diarization)（部落格，非同儕審查）
- Bengali 長音訊研究：一篇說 Demucs 讓 diarization 明顯變好、對 ASR 沒幫助；另一篇說 Demucs 反而讓 diarization 變差、ASR 變好。— [arXiv 2603.03158](https://arxiv.org/pdf/2603.03158)、[arXiv 2602.23070](https://arxiv.org/html/2602.23070)
- 西班牙廣播（RTVE2022）研究用 HDemucs 人聲分離加 high-pass，DER 29.92%，但沒有單獨評估分離的貢獻。— [ScienceDirect, CSL 2026](https://www.sciencedirect.com/science/article/abs/pii/S088523082600029X)
- Demucs 成本：GPU 上每 10 分鐘音訊約多 1–2 分鐘前處理時間。— [neosophie blog](https://neosophie.com/en/blog/20260223-diarization)

### Inferences
- MSDWild（多模態野外影片）和 VoxConverse（新聞／辯論類 web video）最接近直播類型。在這兩個資料集上，WavLM-based 模型比傳統 pyannote 少約 10 個百分點，代表 SSL 特徵對雜訊和音樂比較穩健，這是比前處理更可靠的改善來源。
- 對即時字幕來說，Demucs 的延遲成本高，效果又不確定。建議先在幾段實際錄下的聯動直播上做 A/B，用 MDX／BS-RoFormer 類 vocal-only 模型比較，再決定是否加入。
- VTuber 聯動常見 4–6 人，Sortformer v2 的 4 人上限是硬傷；Nemotron 3 Diarization 的 8 人上限比較符合。

### Gaps
- 找不到 AVA-AVD、Ego4D、DIHARD 各 domain（broadcast / web video）的最新 per-domain 數據，也找不到 BS-RoFormer／MDX 搭配 diarization 的正式研究。
- 找不到遊戲實況或 VTuber 直播的 diarization 研究或資料集。

## A3. 相似聲音、動漫聲線、變聲器的穩健性

### Takeaway
一般用 VoxCeleb 訓練的 speaker embedding 在日語動漫演出語音上，同角色同語言的 EER 約 14–20%，遠比 VoxCeleb 上的 <1% 差。有一個以約 7,000 個日本 galgame 角色和 989 位聲優訓練的 MIT 授權模型（litagin anime_speaker_embedding），可以直接拿來對照實驗。

### Cited Findings
- KyaraBench（2026，以 Anim-400K 建立，86 個角色，約 91 小時日語動漫加英語配音）的 EER，依序為 Mono（同角色同語言）/ Mono-VA（同一聲優的不同角色）/ XLing-KP（pitch 相近的冒充者）：ECAPA-TDNN (VoxCeleb) .138 / .305 / .437；ReDimNet-b2 .156 / .295 / .418；WavLM-base+ SV .201 / .288 / .420；KyaraEmbed .155 / .207 / .281。人類聽者在 Mono 上的 balanced error 是 .226。論文採 CC BY-NC-SA 4.0，code 和模型在 github.com/sizigi/kyarabench。— [KyaraBench (arXiv 2610.06013)](https://arxiv.org/html/2610.06013)
- 這篇論文沒有評估 CAM++、ERes2Net、WeSpeaker ResNet，也沒有報告「相似女聲」的分項結果。— [KyaraBench](https://arxiv.org/html/2610.06013)
- litagin/anime_speaker_embedding_ecapa_tdnn_groupnorm（MIT 授權）：char 版用 OOPPEENN 視覺小說語音資料，約 696 萬個檔案、7,357 個角色；VA 版約 695 萬個檔案、989 位聲優，VA 版 validation EER 0.41%。PyTorch（SpeechBrain），192 維，沒有提到 ONNX。和 VoxCeleb ECAPA、pyannote wespeaker ResNet34、Resemblyzer 只做了 t-SNE 的定性比較。作者提醒：同一人的 cosine 相似度普遍比其他模型低；char 版會把同一聲優的不同角色當成不同人，VA 版則依聲優分群。訓練程式碼尚未公開。— [HF model card](https://huggingface.co/litagin/anime_speaker_embedding_ecapa_tdnn_groupnorm)
- 其他資源：poyu39/VoiceActor 資料集（動漫和遊戲角色聲音，用途是 deepfake 偵測和 TTS）；MoeSpeech（專業聲優的角色演技語音，偏 TTS）。— [VoiceActor HF](https://huggingface.co/datasets/poyu39/VoiceActor)、[MoeSpeech 介紹](https://blog.unrealspeech.com/a-comprehensive-dataset-for-japanese-character-voice-synthesis-mospeech/)

### Inferences
- VTuber 是「一個中之人對應一個角色」，而且通常用本人聲線演出，比較接近 Mono 條件。但動漫腔加上相似女聲，一般 embedding 的 EER 可能落在 10–20% 區間，這可以解釋 CAM++ 加 cosine 聚類容易混淆。可以把 litagin VA 版的 192 維 embedding 和現行 CAM++ 在自錄資料上直接比 EER；它需要 PyTorch 或自行匯出 ONNX。
- 變聲器（voice changer）的穩健性：沒有找到研究。

### Gaps
- 沒有找到針對「變聲器」或「VTuber」的 speaker verification 研究。
- 沒有找到 CAM++／ERes2NetV2 在動漫語音上的 EER。
- 沒有找到「相似女聲」或 pitch／speed perturbation 等資料增強技巧對動漫語音效果的量化研究。

## A4. 用少量 enrollment 語音（target-speaker）改善：有沒有支援？效果如何？

### Takeaway
TS-VAD 類方法（以每位說話者的 embedding 作為條件、逐 frame 預測）在研究上 DER 改善很大，但主流開源工具都沒有開箱即用的「註冊每位主播幾分鐘聲音」API。最實際的做法是用 enrollment embedding 當作 clustering 的固定 centroid／prior，或拿少量資料微調 EEND。

### Cited Findings
- 原始 TS-VAD（Interspeech 2020，舊研究）：輸入每位說話者的 i-vector，在 CHiME-6 上比 x-vector baseline 好超過 30% 絕對 DER；它的 embedding 來自第一輪 clustering，不是人工 enrollment。— [arXiv 2005.07272](https://arxiv.org/pdf/2005.07272)
- TS-VAD+（APSIPA 2025）：DIHARD-III DER 19.53%→17.97%。— [APSIPA 2025](https://www.apsipa.org/proceedings/2025/papers/APSIPA2025_P333.pdf)
- 有些 E2E 變體改用聯合訓練產生的 embedding，以避免需要 enrollment。— [Emergent Mind 彙整](https://www.emergentmind.com/topics/target-speaker-voice-activity-detection-ts-vad)（彙整站，需回原始論文確認）
- DiariZen 的結果是「不做 domain adaptation」得到的，代表同一套模型還有在目標 domain 上微調的空間。BUT 在 MLC-SLM 上的 fine-tuned DER 12.7% 也是在目標資料上微調的例子。— [DiariZen GitHub](https://github.com/BUTSpeechFIT/DiariZen)、[BUT MLC-SLM](https://www.isca-archive.org/mlcslm_2025/polok25_mlcslm.pdf)

### Inferences
- 對 kikitori 最便宜的改善是「已知名單的 enrollment centroid」：預先錄每位主播 1–3 分鐘，算出平均 embedding，online 聚類時先對 centroid 做 nearest-match 並設拒絕閾值，不必改模型。TS-VAD 或 EEND 微調需要標註資料和 PyTorch 訓練環境。

### Gaps
- 沒有確認 NeMo、pyannote、3D-Speaker 是否有官方的 enrollment／known-speaker diarization API（pyannote community-1 的 model card 和 NeMo Sortformer card 都沒有提到）。
- 沒有找到「每人幾分鐘 enrollment 能帶來多少 DER 改善」的受控研究。

## B1. 各候選模型的部署可行性（GB10：aarch64 + CUDA 13）

### Takeaway
GB10 上 PyTorch 已經可行（官方 cu130 aarch64 wheel 或 NGC container），但 torchaudio 和 torchcodec 在 ARM+CUDA 上仍然缺件。onnxruntime-gpu 官方 PyPI 直到 2026 年初還沒有 aarch64 加 CUDA 13 的 wheel，上游已經有加入的 PR，社群也有自建 wheel。ONNX 路線最成熟的是 sherpa-onnx（pyannote segmentation-3.0 搭配 3D-Speaker／TitaNet embedding，僅 offline）。Sortformer／Nemotron 3 Diarization 官方只支援 PyTorch/NeMo，加上 GGUF 的 NeMo-Speech.cpp；ONNX 只有社群匯出版本。

### 部署可行性表

| 模型 | 授權 | 參數／大小 | 官方 runtime | ONNX | TensorRT | GB10 註記 |
|---|---|---|---|---|---|---|
| Nemotron 3 Diarization（2026-09，≤8 人，streaming） | OpenMDW-1.1（可商用）；preview 版是 NVIDIA eval-only 授權 | 99.2M，F32（估計約 400 MB） | NeMo v3.0（Python ≥3.12，`nemo-toolkit[asr]`）、Transformers（from source）、NeMo-Speech.cpp | 卡片沒提 | 卡片沒提 | 卡片硬體清單**明列 DGX Spark**（Blackwell workstation）；aarch64 沒提 |
| Streaming Sortformer 4spk-v2 | 現行卡片寫 CC-BY-4.0（舊版 revision 是 CC-BY-NC-SA-4.0；v2.1 是 NVIDIA Open Model License） | 117M；Q8_0 GGUF 147 MB | NeMo main、NeMo-Speech.cpp（GGUF） | 社群：Bragi-GmbH（只匯出 streaming step，fp32 / int8）、ooobo v2.1、safenotes；官方 export 曾因動態 slicing 失敗（issue #15077） | 有社群 Triton 版（MinhLe999） | ≤4 人；RTF 在 RTX 6000 Ada 上，0.32s 設定為 0.180 |
| pyannote community-1 | CC-BY-4.0，HF gated | — | pyannote.audio（PyTorch） | 有社群 CoreML 版；ONNX 未確認 | — | 需要 PyTorch + torchaudio（GB10 有 torchaudio 問題，見 B2） |
| pyannote segmentation-3.0（經 sherpa-onnx） | 授權沒在 sherpa 頁面列出（上游 pyannote 是 MIT，**未在本次驗證**） | 有 int8 版 | sherpa-onnx | **官方 sherpa-onnx 轉檔** | — | 跟 ORT CUDA 的可用性一樣 |
| DiariZen（WavLM-large s80 / v2） | code 是 MIT；**weights 是 CC BY-NC 4.0**（僅研究用途） | WavLM-large 級（大小未查） | PyTorch 2.1.1 + cu121 釘版、內含改版 pyannote | 沒提 | 沒提 | 要在 GB10 上跑必須升級到 cu130 的 PyTorch，未驗證 |
| 3D-Speaker ERes2Net / CAM++ | 未查 | — | 3D-Speaker（PyTorch） | sherpa-onnx 有 ERes2Net base 的 ONNX；kikitori 已經在用 CAM++ ONNX | — | CPU ORT 現在就能用 |
| NeMo TitaNet small | 未查 | — | NeMo | sherpa-onnx 有 `nemo_en_titanet_small.onnx` | — | — |
| ReDimNet、WeSpeaker ResNet | 未查 | — | PyTorch | sherpa 的 models 頁面沒列，需查 release 頁 | — | — |
| litagin anime ECAPA | MIT | 192 維 | SpeechBrain / PyTorch | 沒提 | — | 需要 PyTorch |
| reverb-diarization-v1（sherpa） | **non-commercial** | int8 版 | sherpa-onnx | 有 | — | — |

### Cited Findings
- Sortformer v2：117M 參數，Q8_0 GGUF 147 MB，最多 4 人，主要以英語訓練，CC-BY-4.0；串流設定 RTF 為 0.002（30.4s）、0.093（1.04s）、0.180（0.32s），在 RTX 6000 Ada、batch 1 下測得；卡片沒有提到 ONNX／TensorRT。— [Sortformer v2 card](https://huggingface.co/nvidia/diar_streaming_sortformer_4spk-v2)
- Sortformer v2 授權在不同 revision 間不一致：舊 revision（720c6b9）寫 CC-BY-NC-SA-4.0；v2.1 是 NVIDIA Open Model License。— [舊 README revision](https://huggingface.co/nvidia/diar_streaming_sortformer_4spk-v2/blob/720c6b9fbd4f0944d9274ecadeabfcf3d00a3709/README.md)、[ooobo v2.1 ONNX card](https://huggingface.co/ooobo/diar_streaming_sortformer_4spk-v2.1-onnx/blob/main/README.md)
- Sortformer ONNX：Bragi-GmbH 匯出 streaming step（NeMo 3.0.0、torch 2.8.0，int8 用 ORT dynamic quantization）；NeMo issue #15077 指出 v2 streaming 因動態 tensor slicing 而無法 export。— [Bragi ONNX](https://huggingface.co/Bragi-GmbH/sortformer-4spk-v2-onnx)、[NeMo #15077](https://github.com/NVIDIA-NeMo/Speech/issues/15077)
- Nemotron 3 Diarization：OpenMDW-1.1、99.2M、最多 8 人、NeMo v3.0 / Python ≥3.12，以 BF16 搭配 `torch.compile()` 評測；硬體清單含 DGX Spark；卡片沒提 ONNX／TensorRT／Riva。— [Nemotron-3-Diarization card](https://huggingface.co/nvidia/Nemotron-3-Diarization)
- Nemotron-3-Diarization-preview 是另一個 gated repo，採 NVIDIA Software and Model Evaluation License。— [runtimewire](https://runtimewire.com/article/nvidia-nemotron-diarization-eight-speakers-open-weights)（二手報導）
- pyannote community-1：CC-BY-4.0，gated（下載前要同意條款），官方說它比 3.1 好很多。— [HF card](https://huggingface.co/pyannote/speaker-diarization-community-1)
- DiariZen：code 是 MIT；weights 是 CC BY-NC 4.0，原因是 AISHELL-4／AliMeeting 為 CC BY-SA；依賴 PyTorch 2.1.1 + cu121 和內含的 pyannote；沒提 ONNX。— [DiariZen GitHub](https://github.com/BUTSpeechFIT/DiariZen)

### Inferences
- 依目前的「無 PyTorch」架構，阻力最小的是 sherpa-onnx（pyannote-seg-3.0 + ERes2Net/CAM++），但它只做 offline，不適合即時字幕。即時又要多人的最佳候選是 Nemotron 3 Diarization，但需要在 GB10 上引入 PyTorch + NeMo。

### Gaps
- pyannote segmentation-3.0、3D-Speaker、WeSpeaker、TitaNet、ReDimNet 的授權本次都沒有逐一驗證。
- 沒有找到任何模型在 GB10 上的實測記憶體或速度數據。
- 沒有找到 TensorRT 官方路徑（Riva 也沒在 Nemotron 卡片上提到）。

## B2. GB10 上的 PyTorch／onnxruntime-gpu／sherpa-onnx 實況

### Takeaway
PyTorch 2.9 開始有 Linux aarch64 的 CUDA wheel，包含 CUDA 13，GB10 在 cu130 index 上可以用（會出現 sm_121 的警告，但能跑）；2.11 起 aarch64 上的預設 `pip install torch` 就會拿到 CUDA 版。NGC PyTorch 25.12 container 沒附 torchaudio，torchcodec 也沒有 ARM+CUDA binary，這會影響 pyannote 和 NeMo 的音訊 I/O。onnxruntime-gpu 需要自建或用社群 wheel，或等上游 PR 出 aarch64 CUDA 13 wheel。

### Cited Findings
- PyTorch 2.9 release notes：所有支援的 CUDA 版本都啟用 Linux aarch64 binary wheel；CUDA 13 wheel variant 標示為 experimental。— [PyTorch 2.9 blog](https://pytorch.org/blog/pytorch-2-9/)、[2.9.0 release notes](https://newreleases.io/project/pypi/torch/release/2.9.0)
- 從 PyTorch 2.11.0 開始，aarch64 Linux 上的預設 `pip install torch` 會拿到 CUDA 版 wheel；SBSA CUDA wheel 是應 NVIDIA 要求發布到 PyPI 的。— 來源為搜尋摘要中引用的 PyTorch 官方 blog，本次沒有直接開啟確認；可參考 [PyTorch 2.13 release blog](https://pytorch.org/blog/pytorch-2-13-release/)
- 社群經驗：官方 cu130 index 上的 aarch64 wheel 在 GB10 上能跑，會出現 sm_121 沒有正式支援的警告，但功能正常；建議用 `torch.cuda.get_device_capability()` 確認回傳 (12, 1)。也有第三方 sm_121 wheel，但沒有經過驗證。— [natolambert/dgx-spark-setup](https://github.com/natolambert/dgx-spark-setup)、[jethac PYTORCH_SM121_SUPPORT](https://github.com/jethac/dgx-spark-hijinks/blob/main/docs/PYTORCH_SM121_SUPPORT.md)、[cypheritai/pytorch-blackwell](https://github.com/cypheritai/pytorch-blackwell)
- NGC `nvcr.io/nvidia/pytorch:25.12-py3` 在 DGX Spark 上：PyTorch 2.10.0a0 能用 GPU，但**沒附 torchaudio**。`pip install torchaudio` 會拉進 CPU 版並破壞 CUDA；從 source 編譯會因 header 位置不同而失敗。NVIDIA 回覆說 torchcodec「no ARM+CUDA binaries are built」，建議用 conda-forge。社群提供 `scitrera/dgx-spark-pytorch-dev:2.10.0-rc6-cu131` image，未驗證。— [NVIDIA 論壇](https://forums.developer.nvidia.com/t/incompatibility-of-torchaudio-in-ngc-pytorch-container-25-12-on-dgx-spark-blackwell-gb10/357745)
- onnxruntime-gpu：NVIDIA 論壇有「sbsa/cu130 沒有 onnxruntime_gpu」的回報；有 ORT 1.24.4 在 DGX Spark 上的自建指南（CUDA 13.0、cuDNN 9.20、Ubuntu 24.04，`CMAKE_CUDA_ARCHITECTURES=121`）；有社群 wheel `onnxruntime_gpu-1.25.0-cp312-linux_aarch64`（sm_121、CUDA 13）；上游 PR #27760 把 aarch64 加進 CUDA 13 的 Python 打包流程，nightly 在 Azure DevOps feed 上。— [論壇：No onnxruntime_gpu in sbsa/cu130](https://forums.developer.nvidia.com/t/no-onnxruntime-gpu-in-sbsa-cu130/345197)、[論壇：ORT build guide](https://forums.developer.nvidia.com/t/onnx-runtime-gpu-inference-on-dgx-spark-gx10-build-guide-and-prebuilt-binaries/366157)、[社群 wheel](https://huggingface.co/WeilJimmer/onnxruntime-gpu-aarch64-cuda13-sm121)、[dev.to 指南](https://dev.to/albatross1382/getting-onnx-runtime-cuda-working-on-nvidia-blackwell-gx10dgx-spark-ngb)、[ORT PR #27760](https://app.semanticdiff.com/gh/microsoft/onnxruntime/pull/27760/overview)、[ORT issue #27944](https://github.com/microsoft/onnxruntime/issues/27944)
- sherpa-onnx diarization：segmentation 支援 pyannote-segmentation-3-0（fp32 / int8）和 reverb-diarization-v1（non-commercial）；embedding 範例用 3D-Speaker ERes2Net base 和 NeMo TitaNet small；文件只有 `sherpa-onnx-offline-speaker-diarization`，沒有 Sortformer，也沒有 streaming diarization。— [sherpa models 頁](https://k2-fsa.github.io/sherpa/onnx/speaker-diarization/models.html)、[PyPI sherpa-onnx](https://pypi.org/project/sherpa-onnx/)
- sherpa-onnx diarization 用 CUDA：Go API 可以把 provider 設成 "cuda"；在 RTX 3090 上處理 21 分鐘音訊約 5 分鐘，回覆中引用 3D-Speaker int8 設定的 RTF 約 0.241。PR #4021 批次化 segmentation window，在 RTX 3060 上沒有加速。— [Discussion #3233](https://github.com/k2-fsa/sherpa-onnx/discussions/3233)、[PR #4021](https://github.com/k2-fsa/sherpa-onnx/pull/4021)

### Inferences
- sherpa-onnx diarization 在 GPU 上的瓶頸似乎不在 GPU（RTF 0.24 偏慢），所以把 per-sentence embedding 搬到 GPU 對延遲的幫助有限。kikitori 目前在 CPU 上跑 CAM++ ONNX，在 Grace CPU 上應該也夠用（推論，未實測）。
- 如果要導入 Nemotron 3 Diarization，建議先試 PyTorch ≥2.11 的官方 aarch64 CUDA wheel 加 NeMo，或用 NeMo-Speech.cpp（GGUF）避開 Python 依賴。音訊 I/O 繞過 torchaudio／torchcodec，直接把 numpy 陣列餵給模型。

### Gaps
- 沒有找到 sherpa-onnx 在 Linux aarch64 上的 CUDA 預編版資訊。
- 沒有確認 NeMo Framework v3.0 在 aarch64 上的安裝實績，也沒有安裝大小數據。
- 沒有找到任何 diarization 模型在 GB10 上的實測 RTF 或記憶體用量。
