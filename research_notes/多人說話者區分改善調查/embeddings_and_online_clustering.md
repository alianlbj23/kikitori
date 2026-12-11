# Speaker embeddings and online clustering: drop-in improvements for kikitori's per-sentence diarization (as of Dec 2026)

Baseline being improved: one CAM++ (3D-Speaker `campplus_sv_zh_en_16k-common_advanced`, 192-d, ONNX CPU) embedding per VAD sentence, then nearest-centroid cosine matching (threshold 0.4, sum-of-embeddings centroids, no centroid update for sentences under 1.0 s, cap at N speakers).

Note on evidence: everything below has an inline source. Where a page did not state something (license, ONNX, exact config), that is listed under Gaps rather than filled in from memory.

## Q1. Which speaker embedding models are strongest, which have ONNX exports, and under what licenses?

### Takeaway
On VoxCeleb, current open models clearly beat CAM++ (Vox1-O 0.65–0.80% EER). Lightweight CNNs (ReDimNet-B5/B6, ResNet293-LM, ERes2NetV2) reach about 0.4–0.6% Vox1-O. SSL-based models (w2v-BERT 2.0 + MFA/LoRA) reach 0.12–0.25% Vox1-O and 0.55–0.84% Vox1-H, roughly 2–3x lower EER than CAM++, at 600M parameters. ONNX is readily available for the 3D-Speaker and WeSpeaker CNNs. ReDimNet, ECAPA2 and w2v-BERT are PyTorch/TorchScript only per their pages. On the GB10, the SSL and large CNN models become feasible within the 1–2 s budget.

### Cited Findings
**3D-Speaker models (Apache-2.0 toolkit)**
- 3D-Speaker reports this EER table (VoxCeleb1-O / CN-Celeb / 3D-Speaker). It has no Vox1-E/H columns. Source: [3D-Speaker GitHub](https://github.com/modelscope/3D-Speaker).

  | Model | Params | Vox1-O | CN-Celeb | 3D-Speaker |
  |---|---|---|---|---|
  | ResNet34 | 6.34M | 1.05% | 6.92% | 7.29% |
  | ECAPA-TDNN | 20.8M | 0.86% | 8.01% | 8.87% |
  | ERes2Net-base | 6.61M | 0.84% | 6.69% | 7.21% |
  | CAM++ | 7.2M | 0.65% | 6.78% | 7.75% |
  | ERes2NetV2 | 17.8M | 0.61% | 6.14% | 6.52% |
  | ERes2Net-large | 22.46M | 0.52% | 6.17% | 6.34% |
- Models trained on 200k speakers (Mandarin-centric, "zh-cn") are on ModelScope:
  - CAM++: `iic/speech_campplus_sv_zh-cn_16k-common`
  - ERes2Net: `iic/speech_eres2net_sv_zh-cn_16k-common`
  - ERes2NetV2: `iic/speech_eres2netv2_sv_zh-cn_16k-common` (released 2024.8, along with ERes2NetV2_w24s4ep4)

  The repo has had ONNX Runtime inference scripts since 2024.4 and is licensed Apache-2.0. Source: [3D-Speaker GitHub](https://github.com/modelscope/3D-Speaker).
- The 3D-Speaker diarization recipe itself uses CAM++ with 80-dim fbank and 192-dim embeddings. Source: [3D-Speaker diar.yaml](https://github.com/modelscope/3D-Speaker/blob/main/egs/3dspeaker/speaker-diarization/conf/diar.yaml).

**WeSpeaker VoxCeleb results (cosine scoring; LM = large-margin fine-tune; AS-norm; QMF)**

All rows below are from the [WeSpeaker voxceleb/v2 README](https://github.com/wenet-e2e/wespeaker/blob/master/examples/voxceleb/v2/README.md).

| Model | Params | Setting | Vox1-O | Vox1-E | Vox1-H |
|---|---|---|---|---|---|
| CAM++ | 7.18M | no LM / no AS-norm | 0.803 | 0.932 | 1.860 |
| CAM++ | 7.18M | LM + AS-norm | 0.659 | 0.803 | 1.569 |
| ResNet34 | 6.63M | no LM / no AS-norm | 0.867 | 1.049 | 1.959 |
| ResNet34 | 6.63M | LM + AS-norm + QMF | 0.659 | 0.821 | 1.437 |
| ResNet221 | 23.79M | LM + AS-norm | 0.505 | 0.676 | 1.213 |
| ResNet293 | 28.62M | LM only | 0.532 | 0.707 | 1.311 |
| ResNet293 | 28.62M | LM + AS-norm + QMF | 0.425 | 0.641 | 1.146 |
| ERes2Net34_Base | 7.88M | LM + AS-norm | 0.744 | 0.896 | 1.603 |
| Gemini DF-ResNet114 | 6.53M | LM + AS-norm | 0.638 | 0.839 | 1.427 |
| WavLM-Large + ECAPA c512, frozen → joint ft → LM | – | no AS-norm / no QMF | 0.521 | 0.626 | 1.344 |
| WavLM-Large + ECAPA c512, frozen → joint ft → LM | – | AS-norm + QMF | 0.415 | 0.551 | 1.118 |
| w2v-BERT 2.0 (LoRA → joint ft → joint LM) | – | – | 0.250 | 0.398 | 0.838 |
| ReDimNet2-B6, LM (official ckpt) | – | – | 0.276 | 0.518 | 1.003 |

**WeSpeaker pretrained models and availability**
- ONNX exports exist for:
  - ResNet34 (VoxCeleb and CN-Celeb)
  - ResNet152/221/293-LM
  - CAM++ and CAM++-LM
  - ECAPA512/1024 (+LM)
  - Gemini DF-ResNet114-LM
  - SimAM-ResNet34/100, pretrained on VoxBlink2 (multilingual), including a VoxBlink2-pretrain + VoxCeleb2-finetune variant
- No ONNX for:
  - W2V-BERT2.0 (+LM): checkpoint on ModelScope only
  - W2V-BERT2.0-MFA (+LM): VoxCeleb + VoxBlink2
  - ReDimNet2B6_LM: Hugging Face only
- License: pretrained models "follow the license of [the] corresponding dataset". VoxCeleb is CC BY 4.0. No license is stated for the CN-Celeb or VoxBlink2 models.

Source for this block: [WeSpeaker pretrained.md](https://github.com/wenet-e2e/wespeaker/blob/master/docs/pretrained.md).

**ReDimNet (IDR&D, Interspeech 2024; MIT license; torch.hub, PyTorch ≥2.0; ONNX not mentioned)**

From the paper table (LM; with AS-norm in parentheses). Source: [ReDimNet EVALUATION.md](https://github.com/IDRnD/ReDimNet/blob/master/EVALUATION.md).

| Model | Params | GMACs | Vox1-O | Vox1-E | Vox1-H |
|---|---|---|---|---|---|
| ReDimNet-B2 | 4.7M | 0.90 | 0.57 (0.52) | 0.76 (0.74) | 1.32 (1.27) |
| ReDimNet-B5 | 9.2M | 9.87 | 0.43 (0.39) | – | 1.08 (1.05) |
| ReDimNet-B6 | 15.0M | 20.27 | 0.40 (0.37) | 0.55 (0.53) | 1.05 (1.00) |
| CAM++ (comparison row) | 7.2M | 1.15 | 0.71 | 0.85 | 1.66 |
| ResNet293 (comparison row) | 23.8M | 28.10 | 0.53 | 0.71 | 1.30 |
| ECAPA2 (comparison row) | 27.1M | 187* | 0.44 | 0.62 | 1.15 |

\* GMACs value estimated on the source page.

- Multilingual ReDimNet "M" and "S" models fine-tuned on VoxBlink2 + VoxCeleb2 + CN-Celeb (`ft_mix`) also exist. Source: [ReDimNet EVALUATION.md](https://github.com/IDRnD/ReDimNet/blob/master/EVALUATION.md).

  | Model | Vox1-O | Vox1-E | Vox1-H | CN-Celeb |
  |---|---|---|---|---|
  | M (`ft_mix`) | 0.835 | 0.745 | 1.284 | 7.474 |
  | S (`ft_mix`) | 0.936 | 0.874 | 1.510 | 8.043 |
- ReDimNet2 (github.com/PalabraAI/redimnet2), the Interspeech 2026 successor with B0–B6 sizes and pretrained weights, was released 2026.07.01. Source: [ReDimNet GitHub](https://github.com/IDRnD/ReDimNet).

**w2v-BERT 2.0 for speaker verification (Li, Cheng, Li; arXiv 2510.04213, Oct 2025 / v3 Mar 2026)**
- Method: MFA plus a layer adapter and LoRA on top of w2v-BERT 2.0. The base model has about 600M parameters and was pretrained on 4.5M hours across 143 languages.
- EER: Vox1-O 0.12%, Vox1-H 0.55%.
- Knowledge-distillation-guided structured pruning cuts the model by 80% at a cost of only +0.04% EER.
- Code and models: github.com/ZXHY-82/w2v-BERT-2.0_SV.

Source: [arXiv 2510.04213](https://arxiv.org/abs/2510.04213).

**ECAPA2 (Jenthe Thienpondt)**
- Released as TorchScript (`ecapa2.pt`), not ONNX. Supports fp16 on CUDA. License is CC-BY-NC-4.0 (non-commercial, which is OK for this academic project). Source: [HF ECAPA2 card](https://huggingface.co/Jenthe/ECAPA2).
- About 27.1M parameters and an estimated 187 GMACs, which makes it far heavier than ReDimNet at similar EER. Source: [ReDimNet EVALUATION.md](https://github.com/IDRnD/ReDimNet/blob/master/EVALUATION.md).

**sherpa-onnx**
- The sherpa-onnx diarization docs use `3dspeaker_speech_eres2net_base_sv_zh-cn_3dspeaker_16k.onnx` and `nemo_en_titanet_small.onnx` as embedding examples. They credit 3D-Speaker and WeSpeaker as upstream sources and say each model has its own license. Source: [sherpa-onnx diarization models](https://k2-fsa.github.io/sherpa/onnx/speaker-diarization/models.html).
- The full asset list on the speaker-recognition release page did not load, so the complete set of files could not be listed. Source: [release page](https://github.com/k2-fsa/sherpa-onnx/releases/tag/speaker-recongition-models).

### Inferences
- **Easiest upgrade (zero new runtime):** swap CAM++ for ERes2NetV2 (200k-speaker zh-cn) or for WeSpeaker ResNet293-LM / ResNet221-LM ONNX. All run on the existing onnxruntime + Kaldi-fbank path.
  - Expected EER cut is about 20–35% relative: Vox1-O goes from 0.65–0.80 to 0.42–0.61.
  - Compute: ResNet293 is about 28 GMACs and ERes2NetV2 about 12.6 GFLOPs, versus about 1.15 GMACs for CAM++. That is trivial on a GB10 GPU via the onnxruntime CUDA EP, and probably still fine on CPU for a single sentence.
- **Largest EER gain:** an SSL front-end, either w2v-BERT 2.0 (WeSpeaker or ZXHY-82 checkpoints) or WavLM-Large + ECAPA. It needs PyTorch on the GB10. Its multilingual pretraining (143 languages) is the strongest prior for Japanese. The 600M parameters fit easily in 128 GB.
- **Multilingual training data:** VoxBlink2-trained models (WeSpeaker SimAM-ResNet100 ONNX; ReDimNet M `ft_mix`) are the most likely to cover Japanese YouTube-style speech among the ONNX-ready options. This is inferred from the VoxBlink2 "multilingual" label, not from a Japanese benchmark.
- **Current model's training language:** the current model (`zh_en ... common_advanced`) is not in the 3D-Speaker EER table above. Its training languages are Mandarin and English, not Japanese.

### Gaps
- No Vox1-E/H numbers on the 3D-Speaker README for ERes2NetV2 or the 200k-speaker models.
- No source fetched for NeMo TitaNet-Large EER; only sherpa-onnx's TitaNet-small ONNX file was confirmed.
- Licenses of the 200k-speaker 3D-Speaker model weights on ModelScope, and of the sherpa-onnx ONNX files, were not individually verified. The toolkit is Apache-2.0.
- No confirmation of ONNX exports for ReDimNet, ReDimNet2 or w2v-BERT speaker models.
- Diarization DER as a function of the embedding model alone (holding the pipeline fixed) was not found, except FASTDIAR's chunked ReDimNet2 baseline under Q3.

## Q2. How do these models behave on short segments, Japanese/East-Asian speech, cross-lingual data, and anime/character voices?

### Takeaway
Short segments are the dominant error source. EER roughly doubles to quadruples going from full length to 2 s, and it is very high below 1 s. Bigger or better models shrink the gap but do not close it. Denoising or enhancement before embedding hurts. No published benchmark exists for anime or VTuber voices, and none was found for Japanese speaker verification with modern models.

### Cited Findings
- ERes2NetV2 (Interspeech 2024) targets short-duration verification. Source: [ERes2NetV2 paper](https://arxiv.org/html/2406.02167v1).

  | Model (Vox1-O EER / minDCF) | 3 s | 2 s | Full |
  |---|---|---|---|
  | ERes2Net | 1.89 / 0.220 | 3.28 / 0.325 | 0.84 |
  | ERes2NetV2 | 0.98 / 0.106 | 1.48 / 0.183 | 0.61 |
  | ResNet34 | 1.47 | 2.12 | – |
  | ECAPA | 1.27 | 1.95 | – |

  At 2 s, ERes2NetV2 cuts EER by 55% relative to ERes2Net. The paper does not report CAM++ at short durations.
- A 2026 sub-second benchmark (Gautam, arXiv 2611.09516, CC BY 4.0; single author, telephony, Hindi production data, treat as moderate-quality evidence) compared embedders on raw audio under 1 s. Source: [arXiv 2611.09516](https://arxiv.org/pdf/2611.09516).
  - EER in this regime is about 28–30%: CAM++ 28.69%, TitaNet-L/S and ECAPA about 1 point behind.
  - DeepFilterNet denoising raised EER for every competitive model, by 2.03–4.89 points.
  - Cropping to 700 ms instead of the full VAD chunk (up to about 1 s) cost 0.8–2.2 points. CAM++ was the most duration-sensitive.
  - Recommendations: raw audio, full VAD chunks, and precision-oriented thresholds.
  - Model rankings inverted between the controlled benchmark and production. ECAPA collapsed to 51.3% EER in production. The lesson is to validate on in-domain data.
- In the same benchmark, CAM++ trained on 3D-Speaker data beat the VoxCeleb-trained and Chinese-trained CAM++ variants on production data. Source: [arXiv 2611.09516](https://arxiv.org/pdf/2611.09516).
- FASTDIAR reports EER on VoxCeleb1-E for a causal frame-level encoder with a 2 s window. Source: [FASTDIAR arXiv 2610.02941](https://arxiv.org/html/2610.02941v1).
  - 2 s window encoder: 1.51% EER.
  - Its teacher, ReDimNet2-B6 on full utterances: 0.34%.
  - ReDimNet2-B6 chunked into 2 s windows: 0.44%.

  So a strong teacher keeps much of its accuracy on 2 s chunks.
- Anime or character voices: an open-source PyPI package, `anime-speaker-embedding`, provides a SpeechBrain ECAPA-TDNN trained on visual-novel voice data. It has a "char" variant that separates characters even when they share a voice actor, and a "VA" variant (since 0.2.0) that groups by voice actor. This is community work, not a top-venue paper, and the PyPI page failed to load for license and EER details. Source: [PyPI anime_speaker_embedding 0.1.1](https://pypi.org/project/anime_speaker_embedding/0.1.1/).
- No published speaker-verification benchmark on anime or character voices by Japanese voice actors was found. JTubeSpeech (2021, older) is a Japanese YouTube corpus with a speaker-verification subset. Source: [JTubeSpeech arXiv 2112.09323](https://arxiv.org/pdf/2112.09323).

### Inferences
- **Keep short sentences out of centroids, but go further:** the existing "< 1.0 s does not update centroids" rule is well supported. Beyond that, sentences under about 1 s should get a provisional label, or a carry-over label from the previous speaker, with low confidence. They should not be allowed to open new speakers.
- **Do not put a denoiser or source separator in front of the embedder without measuring.** The only 2024–2026 evidence found shows that enhancement hurts speaker verification. Whether music/voice separation such as Demucs behaves like DeepFilterNet is untested (see Gaps). Branch the audio so separated audio feeds ASR and raw audio feeds the embedder, or A/B test both paths.
- **Model choice for short sentences:** ERes2NetV2 is the best-documented model for short durations, and it is ONNX-ready from 3D-Speaker.
- **In-domain test set:** rankings can invert across domains, so kikitori should build a small labeled test set from real VTuber collab clips (a few hours, 2–6 speakers) before picking a model.

### Gaps
- No EER numbers at 0.5 s or 1 s on VoxCeleb or CN-Celeb for modern models (ReDimNet, ResNet293, w2v-BERT) were found.
- No Japanese-language or cross-lingual speaker-verification evaluation of these models was found. CN-Celeb is the only East-Asian benchmark reported.
- No evidence on singing voice, or on music/BGM-separation front-ends (Demucs, MDX) for speaker embeddings, was found in this pass.

## Q3. Which online/incremental clustering methods beat nearest-centroid thresholding?

### Takeaway
The strongest recent evidence is FASTDIAR (Microsoft/KTH, arXiv 2610.02941, Oct 2026). It keeps the same "cosine ≥ 0.4 → assign, else new" core as kikitori, but adds four things:
1. Confidence gating, so only stable frames update centroids.
2. Median-of-anchors centroids instead of sums.
3. Cluster merging at cosine 0.8 when a new cluster appears.
4. Delayed, revisable labels.

With those, it reaches 12.35% DER on VoxConverse versus 16.12% for diart and 19.15% for Streaming Sortformer. AS-norm is a cheap, proven 5–15% relative EER gain in verification. Re-clustering everything seen so far, so that past labels can be revised, is an established technique.

### Cited Findings
FASTDIAR. Source for all bullets: [FASTDIAR arXiv 2610.02941](https://arxiv.org/html/2610.02941v1).
- **Encoder:** a causal ReDimNet2 that emits one 192-d L2-normalized embedding every 80 ms from a 2 s past window. Silero VAD marks non-speech.
- **Confidence:** a frame's confidence is its cosine similarity to the embedding 10 frames earlier. Only frames with confidence ≥ 0.8 update anchors.
- **Centroids:** each centroid is the normalized median of its anchors.
- **Assignment:** a confident frame joins the closest centroid if similarity ≥ 0.4; otherwise it opens a new cluster.
- **Merging:** when a new cluster receives its first speech, clusters whose medians exceed cosine 0.8 are fused. An optional offline merge runs at end of stream.
- **Delay and revision:** labels are emitted with a 12-frame (960 ms) delay, and later merges can revise them.
- **Unconfident frames** are assigned to the nearest centroid but never update anchors.
- **Thresholds** are fixed across all datasets.

FASTDIAR DER, excluding overlap:

| System | VoxConverse | NOTSOFAR | RAMC |
|---|---|---|---|
| FASTDIAR-L | 12.35 | 21.58 | 21.61 |
| Streaming Sortformer | 19.15 | 23.39 | – |
| diart | 16.12 | 48.01 | – |
| LS-EEND | 39.07 | 41.58 | – |
| Chunked ReDimNet2-B6 with the same clustering | 14.79 | – | 27.97 |

- Including overlap on NOTSOFAR, Sortformer is better (27.63 vs FASTDIAR's 39.63). FASTDIAR's stated weakness is overlap, because it outputs one label per frame.
- Speaker count: Sortformer is capped at 4 speakers, and its DER grows 2.3–4.4x beyond 4 speakers, versus 1.2–1.5x for FASTDIAR.
- Speed: FASTDIAR runs at RTF 0.19 on one CPU thread. Chunked ReDimNet2-B6 runs at RTF 4.85 on CPU. Code is at github.com/microsoft/fastdiar; no license is stated.

diart (Coria, Bredin et al., ASRU 2021, older). Source: [diart search results / arXiv 2109.06483](https://arxiv.org/pdf/2109.06483).
- Incremental clustering is controlled by three parameters:
  - `tau_active`: activity threshold.
  - `rho_update`: minimum active duration for an embedding to update a centroid; shorter embeddings are "too noisy".
  - `delta_new`: distance above which a new speaker opens.
- It also uses cannot-link constraints: two speakers active in the same local window cannot be merged.
- Tuned values: DIHARD III τ = 0.555, ρ = 0.422, δ = 1.517; AMI τ = 0.507, ρ = 0.006, δ = 1.057. The tuned values differ a lot between datasets.

Revisable labels (Google 2022, older): re-running spectral clustering over all embeddings so far at each new embedding lets earlier labels be revised, with bounded sequence length for memory. Source: [arXiv 2210.13690](https://arxiv.org/pdf/2210.13690).

Streaming Sortformer (NVIDIA, arXiv 2507.18446, Jul 2025): an end-to-end model with an arrival-order speaker cache (AOSC). It is state of the art on DIHARD III and CALLHOME for up to 4 speakers and degrades beyond that. Source: [arXiv 2507.18446](https://arxiv.org/html/2507.18446v1).

Score normalization (AS-norm) in WeSpeaker, relative EER gain on Vox1-H:
- CAM++: 1.860 → 1.735 (−7%).
- ResNet34: 1.959 → 1.726 (−12%).
- ResNet221: 1.464 → 1.290 (−12%).
- Adding QMF quality-aware calibration takes ResNet293 from 1.183 to 1.146.

Source: [WeSpeaker voxceleb/v2 README](https://github.com/wenet-e2e/wespeaker/blob/master/examples/voxceleb/v2/README.md).

Offline clustering for comparison:
- WeSpeaker VoxConverse test DER (ResNet34, Silero v5.1 VAD): spectral 8.8% vs UMAP+HDBSCAN 7.3%. With oracle VAD: 4.9% vs 3.5%. Speaker confusion drops from 3.3 to 1.8. Source: [WeSpeaker voxconverse/v2 README](https://github.com/wenet-e2e/wespeaker/blob/master/examples/voxconverse/v2/README.md).
- 3D-Speaker uses spectral clustering with `pval` 0.012, `mer_cos` 0.8 (merge clusters whose cosine exceeds 0.8), `min_cluster_size` 4 and `max_num_spks` 15. UMAP-HDBSCAN is an alternative (n_neighbors 40, n_components 60, min_cluster_size 10). Source: [3D-Speaker diar.yaml](https://github.com/modelscope/3D-Speaker/blob/main/egs/3dspeaker/speaker-diarization/conf/diar.yaml).
- sherpa-onnx's "fast clustering" uses either a fixed number of clusters or a cluster threshold (default 0.5; "larger threshold → fewer speakers"). Source: [sherpa-onnx docs](https://k2-fsa.github.io/sherpa/onnx/speaker-diarization/models.html).

### Inferences
Concrete changes to kikitori's clusterer, cheapest first:
1. **Store embeddings, not just sums.** Use a normalized median, or a quality-weighted mean, of per-speaker "anchor" embeddings, and admit only sentences that are at least 1–1.5 s long and internally consistent. FASTDIAR shows that median-of-confident-anchors plus a 0.4 assignment threshold works across 2–21 speakers with fixed thresholds.
2. **Merge step.** Whenever a new speaker is opened, or periodically, merge clusters whose centroid cosine is ≥ 0.8. Both FASTDIAR and 3D-Speaker (`mer_cos` 0.8) use this. This targets kikitori's "one speaker split into two" failure. Because labels are shown live, a merge should relabel past subtitles, or map labels through an alias table.
3. **Gate new-speaker creation.** Sentences under about 1–1.5 s, or with low intra-sentence consistency, should never open a new speaker (diart's `rho_update` idea). Instead, assign them to the nearest speaker with a "low-confidence" flag.
4. **Delayed or revisable labeling.** Every few sentences, re-cluster all stored embeddings offline-style (spectral or AHC with the fixed N, or UMAP+HDBSCAN). Re-map to the current labels with Hungarian matching and correct recent labels. Cost is negligible for hundreds of 192–256-d vectors.
5. **AS-norm or cohort normalization.** Subtract the session mean embedding, and/or normalize scores against a cohort of other speakers' anchors, before thresholding. Verification gains are 7–12% relative EER. The threshold will need re-tuning.
6. **Cannot-link constraint.** If the in-sentence sliding windows (Q4) detect two distinct speakers inside one sentence, those two must not be merged (diart).

### Gaps
- No 2024–2026 top-venue paper on "online VBx" or online PLDA was found in this pass. Older literature exists but was not fetched.
- No direct ablation of "sum centroid vs median vs EMA" outside FASTDIAR's overall system was found.
- The DER contribution of AS-norm in diarization, as opposed to verification, was not found.
- The Speaker Tracking paper (arXiv 2610.05693) appeared in search, but its method could not be read.

## Q4. Embedding extraction strategies: sliding windows within a sentence, overlap detection, and voice/music separation

### Takeaway
Mainstream pipelines (3D-Speaker, WeSpeaker, FASTDIAR) embed short sub-segments, about 1.5–2 s, rather than whole utterances. That is what lets them detect speaker changes inside a sentence. pyannote segmentation-3.0 overlap detection cuts DER substantially on meeting data (AMI 35.8 → 21.8%) but can slightly hurt low-overlap data. The only evidence found on denoising says it harms embeddings.

### Cited Findings
- FASTDIAR evaluates the chunked baseline on 2 s windows: ReDimNet2-B6 applied to 2 s windows plus the same clustering gives 14.79% DER on VoxConverse. FASTDIAR itself emits embeddings every 80 ms from 2 s windows. Source: [FASTDIAR](https://arxiv.org/html/2610.02941v1).
- 3D-Speaker's pipeline is: optional overlap detection (pyannote/segmentation-3.0, needs an HF token) → VAD → segmentation → embedding → clustering. Source: [3D-Speaker diarization recipe](https://github.com/modelscope/3D-Speaker/tree/main/egs/3dspeaker/speaker-diarization).

  3D-Speaker DER without vs with overlap detection:

  | Dataset | Without | With |
  |---|---|---|
  | Aishell-4 | 23.04% | 10.30% |
  | AliMeeting | 32.79% | 19.73% |
  | AMI_SDM | 35.76% | 21.76% |
  | VoxConverse | 12.09% | 11.75% |
  | Meeting-CN_ZH-1 (internal) | 16.80% | 18.91% (worse) |
  | Meeting-CN_ZH-2 (internal) | 11.98% | 12.78% (worse) |
- In the same recipe:
  - CPU RTF is 0.03 with overlap detection, versus 0.19 for pyannote.audio and 0.3 for DiariZen.
  - Accuracy may drop for audio shorter than 30 s or with many speakers.
  - An audio-visual variant gets 3.7% DER versus 5.3% audio-only on a conversation-video set.
- Comparison with other systems (3D-Speaker vs pyannote.audio vs DiariZen-WavLM). Source: [3D-Speaker GitHub](https://github.com/modelscope/3D-Speaker).

  | Dataset | 3D-Speaker | pyannote.audio | DiariZen-WavLM |
  |---|---|---|---|
  | AMI_SDM | 21.76 | 22.4 | 15.4 |
  | AliMeeting | 19.73 | 24.4 | 17.6 |
  | VoxConverse | 11.75 | 11.3 | 28.39 |
- WeSpeaker's VoxConverse recipe uses ResNet34 + Silero VAD + spectral or UMAP clustering. Test DER is 7.3% (UMAP, Silero v5.1). Source: [WeSpeaker voxconverse/v2](https://github.com/wenet-e2e/wespeaker/blob/master/examples/voxconverse/v2/README.md).
- Sherpa-onnx ships the pyannote segmentation-3.0 ONNX (`model.onnx` 5.7 MB, int8 1.5 MB) and Rev's reverb-diarization-v1 ONNX (non-commercial license). Source: [sherpa-onnx models](https://k2-fsa.github.io/sherpa/onnx/speaker-diarization/models.html).
- Denoising with DeepFilterNet before embedding raised EER by 2.03–4.89 points. DTLN helped only ECAPA, and only by 0.45 points. Source: [arXiv 2611.09516](https://arxiv.org/pdf/2611.09516).

### Inferences
- **In-sentence speaker change.** For sentences over about 2.5 s, also extract 1.5–2 s window embeddings with a 0.5–0.75 s hop. If adjacent windows fall below a cosine threshold of about 0.4–0.5, split the label inside the sentence, or at least avoid updating centroids from that sentence. On a GPU this adds only a few extra forward passes per sentence.
- **Overlap.** Run pyannote segmentation-3.0 (ONNX, 5.7 MB, very cheap) on each sentence. Drop frames with overlap or with two active local speakers before embedding, and never use such sentences as anchors. The 3D-Speaker numbers say this matters a lot for high-overlap meetings and is roughly neutral for broadcast-like audio. VTuber collabs have frequent interjections, so they likely sit in between.
- **BGM and game audio.** Do not separate by default. If tried, embed both raw and vocal-separated audio and A/B test on the in-domain set.

### Gaps
- The exact window/shift values in the 3D-Speaker and WeSpeaker recipes were not confirmed. They are not in `diar.yaml` or the README fetched.
- No mainstream 2024–2026 evaluation of music-source separation (Demucs/MDX) before speaker embedding or diarization was found.

## Q5. Ranking of improvements: expected gain vs effort (synthesis for kikitori)

### Takeaway
Sorted by gain per unit of effort, as an engineering judgment from the cited evidence:
1. Clustering-logic fixes (anchors with median, merge at 0.8, short-sentence gating, periodic re-clustering with relabel). Low effort, likely the largest gain for 3+ speakers.
2. Swapping to a stronger ONNX embedder (ERes2NetV2 200k zh-cn, WeSpeaker ResNet293-LM, or SimAM-ResNet100 VoxBlink2). Low effort, 20–35% relative EER.
3. AS-norm or session-mean normalization. Low effort, 7–12% relative EER.
4. In-sentence sliding windows plus pyannote-3.0 overlap masking. Medium effort, handles speaker changes and overlap.
5. SSL embedder (w2v-BERT 2.0 MFA) on the GB10. Medium effort, about 2–3x lower EER on VoxCeleb.
6. Frame-level streaming encoder in the style of FASTDIAR. High effort, a pipeline change.

### Cited Findings
- Clustering design and its DER gains vs diart and Sortformer: [FASTDIAR](https://arxiv.org/html/2610.02941v1).
- Merge threshold 0.8 and UMAP vs spectral: [3D-Speaker diar.yaml](https://github.com/modelscope/3D-Speaker/blob/main/egs/3dspeaker/speaker-diarization/conf/diar.yaml); [WeSpeaker voxconverse](https://github.com/wenet-e2e/wespeaker/blob/master/examples/voxconverse/v2/README.md).
- Embedder EERs and AS-norm gains: [WeSpeaker voxceleb/v2](https://github.com/wenet-e2e/wespeaker/blob/master/examples/voxceleb/v2/README.md); [3D-Speaker](https://github.com/modelscope/3D-Speaker); [ReDimNet](https://github.com/IDRnD/ReDimNet/blob/master/EVALUATION.md); [w2v-BERT SV](https://arxiv.org/abs/2510.04213).
- Short-duration and denoising evidence: [ERes2NetV2](https://arxiv.org/html/2406.02167v1); [arXiv 2611.09516](https://arxiv.org/pdf/2611.09516).

### Inferences
- **Compute is not the constraint on the GB10.**
  - Even ResNet293 (about 28 GMACs) or ECAPA2 (about 187 GMACs, estimated) per sentence takes milliseconds on GPU.
  - A 600M-parameter w2v-BERT pass over a 2–10 s sentence should fit the 1–2 s budget. This is inferred and not measured; benchmark it on the GB10 (aarch64 + CUDA 13 PyTorch/onnxruntime wheel availability is a practical risk).
  - The CPU fallback should stay ONNX CNNs (CAM++, ERes2NetV2, ResNet34/221).
- **Thresholds must be re-tuned after any embedder swap.** Cosine score distributions differ across models. kikitori's 0.4 was tuned for CAM++. FASTDIAR's 0.4 / 0.8 values are for ReDimNet2-derived embeddings.

### Gaps
- None of the gains above have been measured on Japanese VTuber audio. Absolute DER gains for kikitori are unknown until an in-domain labeled test set exists.
