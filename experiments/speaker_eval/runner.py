"""在向量快取上重播分群演算法、計分、與基準比較。

重播的順序與產品相同：每句先得到第一次的標籤（觀眾當下看到的），之後演算法可以回傳修正
（合併編號、改最近幾句的標籤）。一句的標籤歷史交給 `metrics.score()` 計分。演算法只看
向量與句長，所以同一份快取可以很快地比較不同的演算法與常數。
"""

from __future__ import annotations

import json
import subprocess
import sys
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Protocol

import numpy as np
import numpy.typing as npt

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import metrics
import scenes

RESULTS = HERE / "results"
BASELINE = RESULTS / "baseline.json"
MODES = ("auto", "fixed")
SUMMARY_FIELDS = (
    "first_accuracy",
    "final_accuracy",
    "unlabelled",
    "count_error",
    "short_opened",
    "revisions_per_100",
    "harmful_share",
)
REGRESSION = {
    # 比基準差超過這些量就標紅：正確率掉 1 個百分點、多 2% 沒標、多開 0.5 人、修正多 2 次／百句
    "first_accuracy": -0.01,
    "final_accuracy": -0.01,
    "unlabelled": 0.02,
    "count_error": 0.5,
    "short_opened": 0.5,
    "revisions_per_100": 2.0,
}


@dataclass(frozen=True)
class Revision:
    """演算法的一次修正。

    Attributes:
        merged: (被併掉的編號, 併入的編號)：所有標成前者的句子改成後者。先套用。
        changes: (utterance_id, 新標籤)：逐句改。後套用。
    """

    merged: tuple[tuple[int, int], ...]
    changes: tuple[tuple[int, int | None], ...]


class Labeler(Protocol):
    def label(
        self, utterance_id: int, embedding: npt.NDArray[np.float32], secs: float
    ) -> tuple[int | None, Revision | None]: ...


def replay(
    labeler: Labeler,
    *,
    embeddings: Sequence[npt.NDArray[np.float32]],
    secs: Sequence[float],
    truths: Sequence[int | None],
) -> tuple[list[metrics.Outcome], list[float]]:
    """依序把每句交給演算法，記下每句的標籤歷史與每次呼叫的耗時（ms）。

    Raises:
        ValueError: 修正指到還沒出現的句子。
    """
    histories: list[list[int | None]] = []
    opened: list[bool] = []
    timings: list[float] = []
    for index, (vector, length) in enumerate(zip(embeddings, secs, strict=True)):
        active = {h[-1] for h in histories if h[-1] is not None}
        started = time.perf_counter()
        label, revision = labeler.label(index + 1, vector, length)
        timings.append((time.perf_counter() - started) * 1000)
        histories.append([label])
        opened.append(label is not None and label not in active)
        if revision is None:
            continue
        for source, target in revision.merged:
            for h in histories:
                if h[-1] == source:
                    h.append(target)
        for utterance_id, new in revision.changes:
            if not 1 <= utterance_id <= len(histories):
                raise ValueError(f"revision for unknown utterance {utterance_id}")
            h = histories[utterance_id - 1]
            if h[-1] != new:
                h.append(new)
    outcomes = [
        metrics.Outcome(truth=t, secs=s, history=tuple(h), opened=o)
        for t, s, h, o in zip(truths, secs, histories, opened, strict=True)
    ]
    return outcomes, timings


# --------------------------------------------------------------------------- 演算法


class V1:
    """v0.3 的 `OnlineSpeakers`（基準）。"""

    def __init__(self, count: int | None) -> None:
        from kikitori.speakers.clustering import OnlineSpeakers

        self._speakers = OnlineSpeakers(count)

    def label(
        self, utterance_id: int, embedding: npt.NDArray[np.float32], secs: float
    ) -> tuple[int | None, Revision | None]:
        return self._speakers.assign(embedding, secs), None


class V2:
    """`SpeakerTracker`：先給第一次標籤，再（像產品一樣在送出字幕之後）回頭修正。"""

    def __init__(self, count: int | None, **params: Any) -> None:
        from kikitori.speakers.tracker import SpeakerTracker

        self._tracker = SpeakerTracker(count, **params)
        self.revise_ms: list[float] = []

    def label(
        self, utterance_id: int, embedding: npt.NDArray[np.float32], secs: float
    ) -> tuple[int | None, Revision | None]:
        label = self._tracker.assign(utterance_id, embedding, secs)
        before = self._tracker.revisions_run
        started = time.perf_counter()
        revision = self._tracker.revise()
        if self._tracker.revisions_run > before:  # 只計真的做了回頭修正的那幾句
            self.revise_ms.append((time.perf_counter() - started) * 1000)
        if revision is None:
            return label, None
        return label, Revision(revision.merged, revision.changes)


ALGORITHMS: dict[str, Callable[..., Labeler]] = {"v1": V1, "v2": V2}


# --------------------------------------------------------------------------- 評測


def evaluate(
    specs: Sequence[dict[str, Any]],
    algorithm: str,
    load: Callable[[dict[str, Any], str], dict[str, Any]],
    conditions: Sequence[str],
    params: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """每個場景 × 條件 × 模式（自動／指定人數）重播一次並計分。`params` 傳給演算法（調參用）。"""
    params = params or {}
    rows = []
    label_ms: list[float] = []
    revise_ms: list[float] = []
    embed_ms: list[float] = []
    for spec in specs:
        for condition in conditions:
            cached = load(spec, condition)
            spans = [tuple(int(x) for x in s) for s in cached["spans"]]
            secs = [(b - a) / 16_000 for a, b in spans]
            truths = [scenes.truth_of(a, b, spec["truth"]) for a, b in spans]
            embed_ms.extend(float(x) for x in cached["embed_ms"])
            for mode in MODES:
                count = spec["speakers"] if mode == "fixed" else None
                labeler = ALGORITHMS[algorithm](count, **params)
                outcomes, timings = replay(
                    labeler,
                    embeddings=list(cached["embeddings"]),
                    secs=secs,
                    truths=truths,
                )
                label_ms.extend(timings)
                revise_ms.extend(getattr(labeler, "revise_ms", []))
                rows.append(
                    {
                        "scene": spec["name"],
                        "kind": spec["kind"],
                        "speakers": spec["speakers"],
                        "condition": condition,
                        "mode": mode,
                        **metrics.score(outcomes, true_speakers=spec["speakers"]),
                    }
                )
    return {
        "meta": {
            "algorithm": algorithm,
            "split": specs[0]["split"] if specs else None,
            "commit": _commit(),
            "date": datetime.now().isoformat(timespec="seconds"),
            "params": params,
            "label_ms": metrics.latency(label_ms),
            "revise_ms": metrics.latency(revise_ms),
            "embed_ms": metrics.latency(embed_ms),
        },
        "rows": rows,
    }


def _commit() -> str:
    try:
        out = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        print(f"(git commit unknown: {exc})")
        return "unknown"
    return out.stdout.strip()


def result_path(algorithm: str, split: str) -> Path:
    return RESULTS / f"{algorithm}-{split}.json"


def save(result: dict[str, Any], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result, indent=1, ensure_ascii=False), encoding="utf-8")


GROUP = ("kind", "speakers", "condition", "mode")


def _fmt(value: Any) -> str:
    if value is None:
        return "—"
    if isinstance(value, float):
        return f"{value:.3f}" if abs(value) < 10 else f"{value:.1f}"
    return str(value)


def summary_table(result: dict[str, Any]) -> list[str]:
    """場景中位數的 markdown 表。"""
    table = metrics.aggregate(result["rows"], GROUP, SUMMARY_FIELDS)
    lines = [
        "| 場景 | 人數 | 條件 | 模式 | " + " | ".join(SUMMARY_FIELDS) + " |",
        "|" + "---|" * (4 + len(SUMMARY_FIELDS)),
    ]
    for key in sorted(table):
        row = table[key]
        lines.append(
            "| "
            + " | ".join(str(k) for k in key)
            + " | "
            + " | ".join(_fmt(row[f]) for f in SUMMARY_FIELDS)
            + " |"
        )
    meta = result["meta"]
    lines.append("")
    lines.append(
        f"{meta['algorithm']} / {meta['split']} @ {meta['commit']}："
        f"分群每句 p50 {meta['label_ms']['p50']} ms、p95 {meta['label_ms']['p95']} ms；"
        f"向量推論每句 p50 {meta['embed_ms']['p50']} ms、p95 {meta['embed_ms']['p95']} ms"
    )
    return lines


def compare(result: dict[str, Any], baseline: dict[str, Any]) -> tuple[list[str], int]:
    """逐組比較；回傳 (markdown 表, 退步的格數)。退步的格子以 ❌ 標出。"""
    now = metrics.aggregate(result["rows"], GROUP, SUMMARY_FIELDS)
    base = metrics.aggregate(baseline["rows"], GROUP, SUMMARY_FIELDS)
    lines = [
        "| 場景 | 人數 | 條件 | 模式 | " + " | ".join(SUMMARY_FIELDS) + " |",
        "|" + "---|" * (4 + len(SUMMARY_FIELDS)),
    ]
    worse = 0
    for key in sorted(set(now) & set(base)):
        cells = []
        for field in SUMMARY_FIELDS:
            a, b = now[key][field], base[key][field]
            if a is None or b is None:
                cells.append(f"{_fmt(a)}（基準 {_fmt(b)}）")
                continue
            delta = a - b
            limit = REGRESSION.get(field)
            bad = limit is not None and (delta < limit if limit < 0 else delta > limit)
            worse += bad
            cells.append(f"{_fmt(a)} ({delta:+.3f}){' ❌' if bad else ''}")
        lines.append(
            "| " + " | ".join(str(k) for k in key) + " | " + " | ".join(cells) + " |"
        )
    return lines, worse


# --------------------------------------------------------------------------- 調參

SWEEP_CONDITIONS = ("clean", "music10")
SWEEP_BASE: dict[str, Any] = {}
"""從 `SpeakerTracker` 的預設值出發。"""
SWEEP_GRID: dict[str, Sequence[Any]] = {
    "threshold": (0.3, 0.35, 0.4, 0.45, 0.5, 0.55),
    "margin": (0.0, 0.03, 0.05, 0.08, 0.12),
    "trust_secs": (1.5, 2.0, 2.5, 3.0, 4.0),
    "new_secs": (1.5, 2.0, 2.5),
    "merge_sim": (0.6, 0.7, 0.75, 0.8, 0.85, 0.9, 1.0),
    "max_members": (10, 20, 40, 80),
    "recluster": (True, False),
    "fill": (True, False),
    "recluster_every": (1, 3, 5, 10),
    "window": (5, 10, 20, 40),
    "hysteresis": (0.0, 0.03, 0.05, 0.1, 0.15, 0.2),
    "max_revisions": (1, 2, 3),
}
UNLABELLED_SLACK = 0.02
"""未標比例最多比 v1 多 2 個百分點。"""
REVISION_LIMIT = 5.0
"""規格的上限：一般場景每 100 句最多修正 5 次（每一組的場景中位數）。"""


def _means(result: dict[str, Any]) -> dict[str, float]:
    table = metrics.aggregate(result["rows"], GROUP, SUMMARY_FIELDS)

    def mean(field: str, kind: str | None = None) -> float:
        values = [
            row[field]
            for key, row in table.items()
            if row[field] is not None and (kind is None or key[0] == kind)
        ]
        return sum(values) / len(values) if values else 0.0

    return {
        "final": mean("final_accuracy"),
        "first": mean("first_accuracy"),
        "final_normal": mean("final_accuracy", "normal"),
        "final_similar": mean("final_accuracy", "similar"),
        "unlabelled": mean("unlabelled"),
        "short_opened": mean("short_opened"),
        "max_revisions": max(
            (
                row["revisions_per_100"]
                for key, row in table.items()
                if key[0] == "normal"
            ),
            default=0.0,
        ),
    }


def violation(means: dict[str, float], reference: dict[str, float]) -> float:
    """違反規格限制的程度（0 = 全部符合）：修正太多、短句開人、第一次標籤比 v1 差、
    未標的句子比 v1 多太多（正確率只算有標的句子，不限制的話掃描會靠「少標」衝高分數）。"""
    return (
        max(0.0, means["max_revisions"] - REVISION_LIMIT) / REVISION_LIMIT
        + means["short_opened"]
        + max(0.0, reference["first"] - 0.005 - means["first"]) * 10
        + max(0.0, means["unlabelled"] - reference["unlabelled"] - UNLABELLED_SLACK)
        * 10
    )


def objective(means: dict[str, float], reference: dict[str, float]) -> float:
    """符合限制時是最終正確率的平均；不符合時依違反程度扣分，讓座標下降先往可行的方向走。"""
    return means["final"] - violation(means, reference)


def sweep(
    specs: Sequence[dict[str, Any]],
    load: Callable[[dict[str, Any], str], dict[str, Any]],
    base: dict[str, Any],
    grid: dict[str, Sequence[Any]],
    rounds: int = 2,
    log: Callable[[str], None] = print,
) -> dict[str, Any]:
    """座標下降：一次只改一個常數，留下目標最高的值；重複 `rounds` 輪。只該用調參組。"""
    cache: dict[tuple[str, str], dict[str, Any]] = {}

    def cached(spec: dict[str, Any], condition: str) -> dict[str, Any]:
        key = (spec["name"], condition)
        if key not in cache:
            cache[key] = load(spec, condition)
        return cache[key]

    reference = _means(evaluate(specs, "v1", cached, SWEEP_CONDITIONS))
    log(f"v1: {reference}")
    trials: list[dict[str, Any]] = []

    def trial(params: dict[str, Any]) -> float:
        means = _means(evaluate(specs, "v2", cached, SWEEP_CONDITIONS, params))
        score = objective(means, reference)
        trials.append({"params": dict(params), "means": means, "objective": score})
        log(f"{score:.4f} {means} {params}")
        return score

    best = dict(base)
    best_score = trial(best)
    for _ in range(rounds):
        for name, values in grid.items():
            for value in values:
                if value == best.get(name):
                    continue
                candidate = {**best, name: value}
                score = trial(candidate)
                if score > best_score:
                    best, best_score = candidate, score
    return {"v1": reference, "best": best, "objective": best_score, "trials": trials}
