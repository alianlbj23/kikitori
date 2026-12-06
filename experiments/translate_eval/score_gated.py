"""XCOMET-XL 與 CometKiwi 計分＋paired bootstrap（隔離環境；有 CUDA 就用 GPU）。

為什麼另外算這兩個：chrF／BLEU、COMET-22 與 MetricX-24 對同一批譯文的排名互相矛盾
（README「MetricX-24 重新計分」）。XCOMET 與 MetricX-24 同在 WMT24 Metrics 與人評最吻合
的一群，但模型家族不同（XLM-R 對 mT5），可以看 MetricX 的結論是不是那個模型特有的；
CometKiwi 是不看參考譯文的 QE 指標，可以逐片段評只有整篇參考譯文的 zh_speech。兩者
都是分數**越高越好**（0–1 左右）。

兩個模型在 Hugging Face 上要登入並同意條款才能下載（CC BY-NC-SA 4.0，只能非商用；本專案
是學術用途）。token 由 huggingface_hub 從環境變數 `HF_TOKEN` 讀，這支腳本不經手、不印出。

由 menu.py 以下列方式呼叫（套件與 COMET 相同，torch 換成 CUDA 版）：

    uv run --isolated --no-project --python 3.12 \
        --with-requirements experiments/translate_eval/requirements-comet.txt \
        --index https://download.pytorch.org/whl/cu132 --index-strategy unsafe-best-match \
        python -I -X utf8 experiments/translate_eval/score_gated.py <scoring 目錄>

輸入沿用 MetricX 的 `metricx_input.json`（逐片段；`report.build_metricx_inputs()`）。
逐題分數依內容雜湊快取。以 `python -I` 執行，不 import 同目錄的模組。
"""

import hashlib
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import torch
from comet import load_from_checkpoint
from huggingface_hub import snapshot_download

SEED = 12345
N_SAMPLES = 1000
CHECKPOINT = "checkpoints/model.ckpt"


@dataclass(frozen=True)
class Metric:
    """一個要算的指標。

    Attributes:
        key: 輸出與快取用的名稱。
        repo: Hugging Face 的模型。
        revision: 固定的 commit：checkpoint 是 pickle，不讓之後的上傳改變實際載入的內容。
        modes: 支援的模式（"ref" 有參考譯文、"qe" 沒有）。
        half: 在 GPU 上用半精度。XCOMET-XL 全精度約 14 GB，放不進 12 GB 的顯示卡。
        batch: 每批幾題。
    """

    key: str
    repo: str
    revision: str
    modes: tuple[str, ...]
    half: bool
    batch: int


METRICS = (
    Metric(
        key="xcomet",
        repo="Unbabel/XCOMET-XL",
        revision="6a123c5e8e6dccab25e5fcffa3c8b417abadb462",  # gitleaks:allow（git commit）
        modes=("ref", "qe"),
        half=True,
        batch=8,
    ),
    Metric(
        key="cometkiwi",
        repo="Unbabel/wmt22-cometkiwi-da",
        revision="1ad785194e391eebc6c53e2d0776cada8f83179a",  # gitleaks:allow（git commit）
        modes=("qe",),
        half=False,
        batch=16,
    ),
)


def make_sample(item: dict[str, str], mode: str) -> dict[str, str]:
    """COMET 的輸入；QE 不給參考譯文。"""
    sample = {"src": item["src"], "mt": item["hyp"]}
    if mode == "ref":
        sample["ref"] = item["ref"]
    return sample


def _digest(metric: Metric, items: list[dict[str, str]], mode: str) -> str:
    payload = json.dumps([make_sample(i, mode) for i in items], ensure_ascii=False)
    head = f"{metric.repo}@{metric.revision}|half={metric.half}\n"
    return hashlib.sha256((head + payload).encode()).hexdigest()


def paired_bootstrap(base: np.ndarray, other: np.ndarray) -> dict[str, float]:
    """對逐單位分數做 paired bootstrap（固定種子），算法與 score_comet.py 相同。

    回傳差值（other − base）的平均、95% 信賴區間與雙尾 p 值；正的表示 other 較好。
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


def load(metric: Metric) -> Any:
    """下載（第一次）並載入模型。"""
    print(f"載入 {metric.repo}（第一次要下載）…", flush=True)
    folder = snapshot_download(metric.repo, revision=metric.revision)
    model = load_from_checkpoint(str(Path(folder) / CHECKPOINT))
    if metric.half and torch.cuda.is_available():
        model.half()
    return model


def _group_means(job: dict[str, Any], scores: list[float]) -> dict[str, float]:
    """依重抽單位（speech 是文件，其他是句子）取平均。"""
    sums: dict[str, list[float]] = {}
    for item, score in zip(job["items"], scores, strict=True):
        sums.setdefault(item["group"], []).append(score)
    return {group: float(np.mean(values)) for group, values in sums.items()}


def score_metric(
    metric: Metric, data: dict[str, Any], cache_dir: Path
) -> dict[str, Any]:
    """算一個指標在所有（資料集, 模式, 系統）上的分數與成對比較。"""
    gpus = 1 if torch.cuda.is_available() else 0
    model: Any = None
    # (資料集, 模式) → 系統 → {重抽單位 → 平均分}
    tables: dict[tuple[str, str], dict[str, dict[str, float]]] = {}
    for job in data["jobs"]:
        mode = job["mode"]
        if mode not in metric.modes:
            continue
        items = job["items"]
        digest = _digest(metric, items, mode)
        name = f"{metric.key}__{job['set']}__{mode}__{job['system']}"
        cache = cache_dir / (re.sub(r"[^A-Za-z0-9._-]", "_", name) + ".json")
        scores: list[float] | None = None
        if cache.exists():
            cached = json.loads(cache.read_text(encoding="utf-8"))
            if cached.get("digest") == digest:
                scores = cached["scores"]
        if scores is None:
            if model is None:
                model = load(metric)
            print(
                f"{metric.key} {job['set']} / {mode} / {job['system']}：{len(items)} 題…",
                flush=True,
            )
            result = model.predict(
                [make_sample(i, mode) for i in items],
                batch_size=metric.batch,
                gpus=gpus,
                progress_bar=False,
            )
            scores = [float(s) for s in result.scores]
            if not all(np.isfinite(scores)):
                raise SystemExit(f"{name}：分數出現 NaN／inf（半精度溢位？）")
            cache.write_text(
                json.dumps({"digest": digest, "scores": scores}), encoding="utf-8"
            )
        tables.setdefault((job["set"], mode), {})[job["system"]] = _group_means(
            job, scores
        )
    del model
    if torch.cuda.is_available():
        torch.cuda.empty_cache()

    out: dict[str, Any] = {
        "model": metric.repo,
        "revision": metric.revision,
        "half_precision": metric.half and torch.cuda.is_available(),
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
        print(f"\n{metric.key} {set_name} / {mode}（{len(groups)} 單位，越高越好）")
        for key, mean in sorted(report["scores"].items(), key=lambda kv: -kv[1]):
            print(f"  {mean:6.4f}  {key}")
    return out


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit("用法：score_gated.py <scoring 目錄>")
    folder = Path(sys.argv[1])
    source = folder / "metricx_input.json"
    if not source.exists():
        raise SystemExit(f"找不到 {source}；先在選單產生 MetricX 的計分輸入")
    data = json.loads(source.read_text(encoding="utf-8"))
    cache_dir = folder / "gated_cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    out = {
        "n_samples": N_SAMPLES,
        "seed": SEED,
        "higher_is_better": True,
        "metrics": {m.key: score_metric(m, data, cache_dir) for m in METRICS},
    }
    (folder / "gated.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    print(f"已寫入 {folder / 'gated.json'}")


if __name__ == "__main__":
    main()
