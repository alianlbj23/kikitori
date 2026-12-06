"""MetricX-24 計分與 paired bootstrap（隔離環境；有 CUDA 就用 GPU）。

為什麼加這個指標：WMT24 Metrics 的 ja→zh 人評顯示 chrF 與人評的吻合度偏低，MetricX-24
在第一群（`reports/主流研究可用技術調查 2026-12.md` E1）；它的 hybrid 模型同時支援
有參考譯文與沒有參考譯文（QE）兩種模式，後者可以逐片段評 zh_speech（那個資料集只有
整篇的參考譯文，逐片段沒有）。分數是預測的錯誤量：0–25，**越低越好**。

由 menu.py 以下列方式呼叫（套件版本與 COMET 相同，只是 torch 換成 CUDA 版）：

    uv run --isolated --no-project --python 3.12 \
        --with-requirements experiments/translate_eval/requirements-comet.txt \
        --index https://download.pytorch.org/whl/cu132 --index-strategy unsafe-best-match \
        python -I -X utf8 experiments/translate_eval/score_metricx.py <scoring 目錄>

做法照官方 `metricx24/predict.py` 與 `models.py`（google-research/metricx，Apache-2.0）：
輸入字串 `source: … candidate: … reference: …`（QE 沒有 reference 一段）、mT5-XL 的
tokenizer、最長 1536 token、去掉結尾的 EOS；decoder 只餵一個 0，取第 0 個位置
`<extra_id_10>`（id 250089）的 logit，夾在 0–25。官方的 `MT5ForRegression` 與
`MT5ForConditionalGeneration` 的權重名稱和前向計算相同，差別只在取哪個 logit，所以直接
用 transformers 內建的類別，不必把官方程式碼抓下來執行。

模型（Apache-2.0，bfloat16 版約 7.5 GB）下載到 `HF_HOME`（menu.py 設在 git-ignore 的
data/）。逐題分數依內容雜湊快取。以 `python -I` 執行，不 import 同目錄的模組。
"""

import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

import numpy as np
import torch
from transformers import (
    AutoTokenizer,
    MT5ForConditionalGeneration,
)  # gitleaks:allow（類別名稱，不是金鑰）

MODEL = "google/metricx-24-hybrid-xl-v2p6-bfloat16"
# 固定 revision：權重是 pickle 格式的 .bin，不讓之後的上傳改變實際載入的內容。
MODEL_REVISION = "1aa765b1705d36c85c9fab40e2f7ce1e0ff69705"
TOKENIZER = "google/mt5-xl"
TOKENIZER_REVISION = (
    "63fc6450d80515b48e026b69ef2fbbd426433e84"  # gitleaks:allow（git commit）
)
MAX_INPUT_LENGTH = 1536
SCORE_TOKEN_ID = 250089  # <extra_id_10>
SCORE_MIN, SCORE_MAX = 0.0, 25.0
SEED = 12345
N_SAMPLES = 1000
BATCH = 16
MODES = ("ref", "qe")


def make_input(item: dict[str, str], mode: str) -> str:
    """官方 `predict.py` 的輸入字串。"""
    text = "source: " + item["src"] + " candidate: " + item["hyp"]
    return text + " reference: " + item["ref"] if mode == "ref" else text


def _digest(items: list[dict[str, str]], mode: str) -> str:
    payload = json.dumps([make_input(i, mode) for i in items], ensure_ascii=False)
    return hashlib.sha256(f"{MODEL}@{MODEL_REVISION}\n{payload}".encode()).hexdigest()


def paired_bootstrap(base: np.ndarray, other: np.ndarray) -> dict[str, float]:
    """對逐單位分數做 paired bootstrap（固定種子），算法與 score_comet.py 相同。

    回傳差值（other − base）的平均、95% 信賴區間與雙尾 p 值。MetricX 越低越好，所以
    差值是負的表示 other 較好。
    """
    rng = np.random.default_rng(SEED)
    n = len(base)
    idx = rng.integers(0, n, size=(N_SAMPLES, n))
    diff = other - base
    deltas = diff[idx].mean(axis=1)
    observed = float(diff.mean())
    p = (1 + int(np.sum(np.abs(deltas - observed) >= abs(observed)))) / (N_SAMPLES + 1)
    lo, hi = np.percentile(deltas, [2.5, 97.5])
    return {"delta": observed, "ci_low": float(lo), "ci_high": float(hi), "p_value": p}


class Scorer:
    """載入一次模型，之後逐批計分。"""

    def __init__(self) -> None:
        self.device = "cuda" if torch.cuda.is_available() else "cpu"
        # bfloat16 的權重在 CPU 上轉成 float32 算（CPU 的 bfloat16 運算很慢，也不完整）。
        dtype = torch.bfloat16 if self.device == "cuda" else torch.float32
        print(f"載入 {MODEL}（{self.device}；第一次會下載約 7.5 GB）…", flush=True)
        # use_fast=False：直接用 SentencePiece 的斷詞器。轉成 fast 版要較新的 protobuf，
        # 而這個環境的 protobuf 版本是跟著 COMET 固定的；兩種斷詞器的 token 相同。
        self.tokenizer = AutoTokenizer.from_pretrained(
            TOKENIZER, revision=TOKENIZER_REVISION, use_fast=False
        )
        self.model = MT5ForConditionalGeneration.from_pretrained(
            MODEL, revision=MODEL_REVISION, torch_dtype=dtype
        )
        self.model.to(self.device)
        self.model.eval()

    def score(self, texts: list[str]) -> list[float]:
        """每個輸入字串的 MetricX 分數（0–25，越低越好）。"""
        encoded = [
            # 官方做法：照一般方式 tokenize（結尾有 EOS），再去掉最後一個 token。
            self.tokenizer(t, max_length=MAX_INPUT_LENGTH, truncation=True)[
                "input_ids"
            ][:-1]
            for t in texts
        ]
        # 長度相近的排在同一批，padding 才少；最後照原順序放回去。
        order = sorted(range(len(encoded)), key=lambda i: len(encoded[i]))
        scores = [0.0] * len(encoded)
        pad = self.tokenizer.pad_token_id
        for start in range(0, len(order), BATCH):
            batch = order[start : start + BATCH]
            width = max(len(encoded[i]) for i in batch)
            ids = torch.full((len(batch), width), pad, dtype=torch.long)
            mask = torch.zeros((len(batch), width), dtype=torch.long)
            for row, i in enumerate(batch):
                ids[row, : len(encoded[i])] = torch.tensor(encoded[i])
                mask[row, : len(encoded[i])] = 1
            with torch.inference_mode():
                logits = self.model(
                    input_ids=ids.to(self.device),
                    attention_mask=mask.to(self.device),
                    decoder_input_ids=torch.zeros(
                        (len(batch), 1), dtype=torch.long, device=self.device
                    ),
                ).logits
            values = torch.clamp(
                logits[:, 0, SCORE_TOKEN_ID].float(), SCORE_MIN, SCORE_MAX
            )
            for i, value in zip(batch, values.tolist(), strict=True):
                scores[i] = float(value)
        return scores


def _group_means(job: dict[str, Any], scores: list[float]) -> dict[str, float]:
    """依重抽單位（speech 是文件，其他是句子）取平均。"""
    sums: dict[str, list[float]] = {}
    for item, score in zip(job["items"], scores, strict=True):
        sums.setdefault(item["group"], []).append(score)
    return {group: float(np.mean(values)) for group, values in sums.items()}


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit("用法：score_metricx.py <scoring 目錄>")
    folder = Path(sys.argv[1])
    source = folder / "metricx_input.json"
    if not source.exists():
        raise SystemExit(f"找不到 {source}；先在選單產生 MetricX 的計分輸入")
    data = json.loads(source.read_text(encoding="utf-8"))
    cache_dir = folder / "metricx_cache"
    cache_dir.mkdir(parents=True, exist_ok=True)

    scorer: Scorer | None = None
    # (資料集, 模式) → 系統 → {重抽單位 → 平均分}
    tables: dict[tuple[str, str], dict[str, dict[str, float]]] = {}
    for job in data["jobs"]:
        mode = job["mode"]
        if mode not in MODES:
            raise SystemExit(f"不認得的模式：{mode!r}")
        items = job["items"]
        digest = _digest(items, mode)
        safe = re.sub(r"[^A-Za-z0-9._-]", "_", f"{job['set']}__{mode}__{job['system']}")
        cache = cache_dir / f"{safe}.json"
        scores: list[float] | None = None
        if cache.exists():
            cached = json.loads(cache.read_text(encoding="utf-8"))
            if cached.get("digest") == digest:
                scores = cached["scores"]
        if scores is None:
            if scorer is None:
                scorer = Scorer()
            print(
                f"MetricX {job['set']} / {mode} / {job['system']}：{len(items)} 題…",
                flush=True,
            )
            scores = scorer.score([make_input(i, mode) for i in items])
            cache.write_text(
                json.dumps({"digest": digest, "scores": scores}), encoding="utf-8"
            )
        tables.setdefault((job["set"], mode), {})[job["system"]] = _group_means(
            job, scores
        )

    out: dict[str, Any] = {
        "model": MODEL,
        "revision": MODEL_REVISION,
        "n_samples": N_SAMPLES,
        "seed": SEED,
        "lower_is_better": True,
        "sets": {},
    }
    for (set_name, mode), systems in tables.items():
        groups = sorted(set.intersection(*(set(v) for v in systems.values())))
        vectors = {k: np.array([v[g] for g in groups]) for k, v in systems.items()}
        report = {
            "units": len(groups),
            "scores": {k: float(v.mean()) for k, v in vectors.items()},
            "contrasts": [
                {"a": a, "b": b, **paired_bootstrap(vectors[a], vectors[b])}
                for a, b in data.get("contrasts", [])
                if a in vectors and b in vectors
            ],
        }
        out["sets"].setdefault(set_name, {})[mode] = report
        print(f"\n{set_name} / {mode}（{len(groups)} 單位，越低越好）")
        for key, mean in sorted(report["scores"].items(), key=lambda kv: kv[1]):
            print(f"  {mean:6.3f}  {key}")
    (folder / "metricx.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8"
    )


if __name__ == "__main__":
    main()
