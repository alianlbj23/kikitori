"""說話者標籤的評測指標（純邏輯）。

一句的結果是它的標籤歷史：第一個是觀眾當下看到的標籤，最後一個是修正完（匯出看到的）標籤。
預測的編號與真實說話者用一對一配對對齊（讓對上的句數最多）。定義見
`docs/specs/speaker-labels-v2.md` 的「指標」。
"""

from __future__ import annotations

import itertools
import math
import statistics
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np

LENGTH_BUCKETS: tuple[tuple[str, float, float], ...] = (
    ("<1s", 0.0, 1.0),
    ("1-2s", 1.0, 2.0),
    ("2-4s", 2.0, 4.0),
    (">4s", 4.0, math.inf),
)
NEW_SECS = 1.5
"""短於這個長度的句子不應該開新的人（規格「短句不開新的人」）。"""


@dataclass(frozen=True)
class Outcome:
    """一句的評測結果。

    Attributes:
        truth: 真實說話者；None 表示這句沒有明確的主要說話者（不計分）。
        secs: 句長。
        history: 依時間排列的標籤（第一次標籤、之後每次修正）；None 為不標。
        opened: 這句第一次標籤時是否開了一個新的人。
    """

    truth: int | None
    secs: float
    history: tuple[int | None, ...]
    opened: bool

    @property
    def first(self) -> int | None:
        return self.history[0]

    @property
    def final(self) -> int | None:
        return self.history[-1]


def best_mapping(pairs: Iterable[tuple[int, int]]) -> dict[int, int]:
    """預測編號 → 真實說話者的一對一配對，讓配對到的次數最多；多出來的編號不配對。"""
    counts: dict[tuple[int, int], int] = {}
    for pred, true in pairs:
        counts[(pred, true)] = counts.get((pred, true), 0) + 1
    preds = sorted({p for p, _ in counts})
    trues = sorted({t for _, t in counts})
    best: dict[int, int] = {}
    best_score = -1
    if len(preds) >= len(trues):
        for chosen in itertools.permutations(preds, len(trues)):
            score = sum(counts.get(pt, 0) for pt in zip(chosen, trues, strict=True))
            if score > best_score:
                best_score, best = score, dict(zip(chosen, trues, strict=True))
    else:
        for chosen in itertools.permutations(trues, len(preds)):
            score = sum(counts.get(pt, 0) for pt in zip(preds, chosen, strict=True))
            if score > best_score:
                best_score, best = score, dict(zip(preds, chosen, strict=True))
    return {p: t for p, t in best.items() if counts.get((p, t), 0) > 0}


def _accuracy(
    labelled: Sequence[tuple[int, int]], mapping: Mapping[int, int]
) -> float | None:
    if not labelled:
        return None
    return sum(mapping.get(p) == t for p, t in labelled) / len(labelled)


def score(
    outcomes: Sequence[Outcome], *, true_speakers: int, short_secs: float = NEW_SECS
) -> dict[str, Any]:
    """一個場景的指標。正確率只算有標籤、有真值的句子；沒標的另外以 `unlabelled` 報告。"""
    scored = [o for o in outcomes if o.truth is not None]
    first = [(o.first, o.truth) for o in scored if o.first is not None]
    final = [(o.final, o.truth) for o in scored if o.final is not None]
    first_map = best_mapping(first)  # type: ignore[arg-type]
    final_map = best_mapping(final)  # type: ignore[arg-type]

    changes = 0
    harmful = 0
    judged = 0
    for o in outcomes:
        for old, new in itertools.pairwise(o.history):
            if old == new:
                continue
            changes += 1
            if o.truth is not None:
                judged += 1
                was_right = old is not None and final_map.get(old) == o.truth
                now_right = new is not None and final_map.get(new) == o.truth
                harmful += was_right and not now_right

    by_length: dict[str, dict[str, Any]] = {}
    for name, lo, hi in LENGTH_BUCKETS:
        bucket = [o for o in scored if lo <= o.secs < hi]
        labelled = [(o.final, o.truth) for o in bucket if o.final is not None]
        by_length[name] = {
            "n": len(bucket),
            "final_accuracy": _accuracy(labelled, final_map),  # type: ignore[arg-type]
        }

    found = len({o.final for o in outcomes if o.final is not None})
    return {
        "utterances": len(scored),
        "first_accuracy": _accuracy(first, first_map),  # type: ignore[arg-type]
        "final_accuracy": _accuracy(final, final_map),  # type: ignore[arg-type]
        "unlabelled": (
            sum(o.final is None for o in scored) / len(scored) if scored else None
        ),
        "found": found,
        "count_error": found - true_speakers,
        "short_opened": sum(o.opened and o.secs < short_secs for o in outcomes),
        "revisions_per_100": changes / len(outcomes) * 100 if outcomes else 0.0,
        "harmful_share": harmful / judged if judged else None,
        "by_length": by_length,
    }


def _percentile(ordered: Sequence[float], q: float) -> float:
    position = (len(ordered) - 1) * q
    lo = math.floor(position)
    hi = min(lo + 1, len(ordered) - 1)
    return ordered[lo] + (ordered[hi] - ordered[lo]) * (position - lo)


def latency(values: Iterable[float]) -> dict[str, float | None]:
    """p50／p95（線性內插，同 numpy 預設），四捨五入到 4 位。"""
    ordered = sorted(values)
    if not ordered:
        return {"p50": None, "p95": None}
    return {
        "p50": round(_percentile(ordered, 0.5), 4),
        "p95": round(_percentile(ordered, 0.95), 4),
    }


def aggregate(
    rows: Iterable[Mapping[str, Any]], keys: Sequence[str], fields: Sequence[str]
) -> dict[tuple[Any, ...], dict[str, Any]]:
    """依 `keys` 分組，每個欄位取場景的中位數（略過 None，全是 None 時為 None）。"""
    groups: dict[tuple[Any, ...], list[Mapping[str, Any]]] = {}
    for row in rows:
        groups.setdefault(tuple(row[k] for k in keys), []).append(row)
    out: dict[tuple[Any, ...], dict[str, Any]] = {}
    for key, members in groups.items():
        summary: dict[str, Any] = {}
        for field in fields:
            values = [m[field] for m in members if m.get(field) is not None]
            summary[field] = round(statistics.median(values), 4) if values else None
        summary["scenes"] = len(members)
        out[key] = summary
    return out


# --------------------------------------------------------------------------- 只看向量


def eer(same: Sequence[float], different: Sequence[float]) -> float:
    """等錯誤率：門檻掃過所有分數，取「同一人被判成不同人」與「不同人被判成同一人」最接近處的平均。

    Raises:
        ValueError: 任一邊沒有分數。
    """
    if not same or not different:
        raise ValueError("eer needs both same-speaker and different-speaker scores")
    # 句對多達十萬組：排序後用 searchsorted，不逐一比較
    s = np.sort(np.asarray(same, dtype=np.float64))
    d = np.sort(np.asarray(different, dtype=np.float64))
    thresholds = np.append(np.unique(np.concatenate([s, d])), np.inf)
    miss = np.searchsorted(s, thresholds, side="left") / len(s)
    false_alarm = 1.0 - np.searchsorted(d, thresholds, side="left") / len(d)
    best = int(np.argmin(np.abs(miss - false_alarm)))
    return float((miss[best] + false_alarm[best]) / 2)


def pair_scores(
    embeddings: Any, truths: Sequence[int | None], secs: Sequence[float]
) -> dict[str, tuple[list[float], list[float]]]:
    """同一場景內每對句子的 cosine（向量已正規化），依較短那句的長度分層：
    {分層: (同一人的分數, 不同人的分數)}。沒有真實說話者的句子不成對。"""
    out: dict[str, tuple[list[float], list[float]]] = {
        name: ([], []) for name, _, _ in LENGTH_BUCKETS
    }
    for i, j in itertools.combinations(range(len(truths)), 2):
        if truths[i] is None or truths[j] is None:
            continue
        shorter = min(secs[i], secs[j])
        name = next(n for n, lo, hi in LENGTH_BUCKETS if lo <= shorter < hi)
        score = float(embeddings[i] @ embeddings[j])
        out[name][0 if truths[i] == truths[j] else 1].append(score)
    return out
