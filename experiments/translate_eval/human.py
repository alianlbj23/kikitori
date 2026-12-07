"""人工評分：固定抽樣、蓋掉設定名稱後逐句打 0–100 分，再做成對比較。

為什麼需要：2026-12-06 的新候選在 ja→zh 的 ASR 片段上 chrF 較高、COMET 較低，兩種自動
指標方向相反，只有人看過才能定論。做法是 WMT 的 direct assessment 簡化版：每一題顯示
前文、原文與各設定的譯文（順序打亂、只標 A／B／C，內容相同的譯文合併成一個），評分者
對每個譯文給 0–100 分。抽樣由種子決定，所以不同人、不同時間評的是同一批句子。

只用標準庫（與 `common.py` 相同），不翻譯、不連網，只讀 `results/outputs/` 既有的輸出；
評分逐題寫入 `results/human/<評分名稱>.jsonl`，中斷後可續評。
"""

import hashlib
import json
import random
import statistics
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from common import (
    BOOTSTRAP_SAMPLES,
    CONTEXT_LINES,
    RESULTS_DIR,
    SEED,
    output_path,
    read_json,
    read_jsonl,
    set_path,
)

HUMAN_DIR = RESULTS_DIR / "human"
MIN_SCORE = 0
MAX_SCORE = 100
MAX_ITEMS = 500
MIN_ITEMS_FOR_TEST = 20
"""少於這個題數不顯示信賴區間與 p 值：重抽兩三題算出來的「顯著」沒有意義。"""
"""一次評分最多抽幾題：再多一個人也評不完，也避免輸入錯誤時產生巨大的檔案。"""
SCALE_HELP = "0 完全錯或沒有翻、25 大意錯、50 大意對但有明顯錯誤、75 意思對只有小瑕疵、100 完全正確自然"


@dataclass(frozen=True)
class Item:
    """一題：一句原文與各設定的譯文。

    Attributes:
        id: 片段 id。
        src: 原文。
        context: 同一份文件的前幾句原文（給評分者看懂指代用）。
        ref: 參考譯文；資料集沒有逐句參考時是 None。
        outputs: 設定 key → 譯文。
    """

    id: str
    src: str
    context: tuple[str, ...]
    ref: str | None
    outputs: Mapping[str, str]


@dataclass(frozen=True)
class Sample:
    """抽出的題目，以及抽樣時略過了多少句。"""

    items: tuple[Item, ...]
    eligible: int
    identical: int
    incomplete: int


def session_path(name: str) -> Path:
    """評分紀錄檔；`name` 只能是英數、底線與連字號，避免寫到別的目錄。"""
    if not name or not all(c.isascii() and (c.isalnum() or c in "-_") for c in name):
        raise ValueError(
            f"session name must be ASCII letters, digits, - or _: {name!r}"
        )
    return HUMAN_DIR / f"{name}.jsonl"


def build_sample(
    segments: Sequence[Mapping[str, Any]],
    outputs: Mapping[str, Mapping[str, str]],
    count: int,
    seed: int = SEED,
) -> Sample:
    """從資料集抽 `count` 題。

    只抽「每個設定都有譯文」而且「譯文不是全部相同」的句子：全部相同的句子評不出差別，
    只會浪費評分者的時間（略過的數量記在回傳值，報告時要一併交代）。

    Args:
        segments: 資料集的片段（依文件內順序），每個有 `id`、`doc`、`src`、`ref`。
        outputs: 設定 key → {片段 id → 譯文}；空字串視為沒有譯文。
        count: 要抽幾題；可抽的句子不夠時全部抽出。
        seed: 抽樣種子。

    Raises:
        ValueError: 設定少於兩個，或 `count` 不在 1–`MAX_ITEMS`。
    """
    if len(outputs) < 2:
        raise ValueError("need at least two systems to compare")
    if not isinstance(count, int) or not 1 <= count <= MAX_ITEMS:
        raise ValueError(f"count must be an integer in 1..{MAX_ITEMS}, got {count!r}")
    history: dict[str, list[str]] = {}
    candidates: list[Item] = []
    identical = incomplete = 0
    for seg in segments:
        previous = history.setdefault(seg["doc"], [])
        context = tuple(previous[-CONTEXT_LINES:])
        previous.append(seg["src"])
        texts = {key: rows.get(seg["id"], "") for key, rows in outputs.items()}
        if not all(texts.values()):
            incomplete += 1
        elif len(set(texts.values())) == 1:
            identical += 1
        else:
            candidates.append(
                Item(seg["id"], seg["src"], context, seg.get("ref"), texts)
            )
    picked = candidates
    if len(candidates) > count:
        picked = random.Random(seed).sample(candidates, count)
    return Sample(tuple(picked), len(candidates), identical, incomplete)


def blind_choices(item: Item, seed: int = SEED) -> list[tuple[str, tuple[str, ...]]]:
    """這一題要顯示的譯文：內容相同的合併，順序依（種子, 片段 id）打亂。

    Returns:
        [(譯文, 輸出這個譯文的設定 key…), …]，顯示時依序標成 A、B、C…。打亂只看種子與
        片段 id，所以續評時同一題的順序不變，但每一題各設定的位置不同，評分者猜不出哪個是誰。
    """
    groups: dict[str, list[str]] = {}
    for key in sorted(item.outputs):
        groups.setdefault(item.outputs[key], []).append(key)
    choices = [(text, tuple(keys)) for text, keys in groups.items()]
    digest = hashlib.sha256(f"{seed}:{item.id}".encode()).digest()
    random.Random(int.from_bytes(digest[:8], "big")).shuffle(choices)
    return choices


def parse_score(answer: str) -> int | None:
    """評分者輸入的分數；不是 `MIN_SCORE`–`MAX_SCORE` 的整數時回傳 None。"""
    answer = answer.strip()
    if not answer.isascii() or not answer.isdigit() or len(answer) > 3:
        return None
    score = int(answer)
    return score if MIN_SCORE <= score <= MAX_SCORE else None


def read_scores(path: Path, systems: Sequence[str]) -> dict[str, dict[str, int]]:
    """讀評分紀錄：片段 id → {設定 key → 分數}。

    同一題有多筆時以最後一筆為準（重評）；缺設定、分數不是範圍內整數的紀錄略過並提示，
    不讓壞掉的一行影響統計。
    """
    scores: dict[str, dict[str, int]] = {}
    for row in read_jsonl(path):
        item_id, raw = row.get("id"), row.get("scores")
        if not isinstance(item_id, str) or not isinstance(raw, dict):
            print(f"略過 {path.name} 中格式不對的紀錄")
            continue
        entry = {key: raw.get(key) for key in systems}
        if not all(
            isinstance(v, int)
            and not isinstance(v, bool)
            and MIN_SCORE <= v <= MAX_SCORE
            for v in entry.values()
        ):
            print(f"略過 {path.name} 中 {item_id} 的紀錄（分數不完整或超出範圍）")
            continue
        scores[item_id] = {
            key: int(value) for key, value in entry.items() if value is not None
        }
    return scores


def append_score(path: Path, item_id: str, scores: Mapping[str, int]) -> None:
    """把一題的評分附加到紀錄檔（一題一行，寫完立刻落盤，中斷不會丟掉已評的題目）。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    row = {
        "id": item_id,
        "scores": dict(scores),
        "at": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(row, ensure_ascii=False) + "\n")
        handle.flush()


def rate(
    sample: Sample,
    path: Path,
    show_reference: bool,
    seed: int = SEED,
    ask: Callable[[str], str] = input,
    show: Callable[[str], None] = print,
) -> int:
    """互動評分；回傳這次新評了幾題。輸入 `s` 跳過這一題，`q` 存檔離開。"""
    systems = sorted(sample.items[0].outputs) if sample.items else []
    done = read_scores(path, systems)
    todo = [item for item in sample.items if item.id not in done]
    show(f"共 {len(sample.items)} 題，已評 {len(sample.items) - len(todo)} 題。")
    show(f"評分 {MIN_SCORE}–{MAX_SCORE}：{SCALE_HELP}。s 跳過、q 存檔離開。")
    rated = 0
    for number, item in enumerate(todo, 1):
        show(f"\n── 第 {number}/{len(todo)} 題 ──")
        for line in item.context:
            show(f"  前文：{line}")
        show(f"  原文：{item.src}")
        if show_reference and item.ref:
            show(f"  參考：{item.ref}")
        choices = blind_choices(item, seed)
        labels = [chr(ord("A") + i) for i in range(len(choices))]
        for label, (text, _) in zip(labels, choices, strict=True):
            show(f"  {label}：{text}")
        scores: dict[str, int] = {}
        skipped = False
        for label, (_, keys) in zip(labels, choices, strict=True):
            while True:
                answer = ask(f"  {label} 的分數：").strip().lower()
                if answer == "q":
                    return rated
                if answer == "s":
                    skipped = True
                    break
                score = parse_score(answer)
                if score is not None:
                    scores.update(dict.fromkeys(keys, score))
                    break
                show(f"  請輸入 {MIN_SCORE}–{MAX_SCORE} 的整數，或 s／q。")
            if skipped:
                break
        if not skipped:
            append_score(path, item.id, scores)
            rated += 1
    return rated


@dataclass(frozen=True)
class Comparison:
    """`other` 對 `baseline` 的成對比較（同一批題目）。"""

    baseline: str
    other: str
    count: int
    mean_difference: float
    ci_low: float
    ci_high: float
    p_value: float
    wins: int
    ties: int
    losses: int


def compare(
    scores: Mapping[str, Mapping[str, int]],
    baseline: str,
    other: str,
    samples: int = BOOTSTRAP_SAMPLES,
    seed: int = SEED,
) -> Comparison | None:
    """成對 bootstrap（以題為單位重抽）；沒有同時評過兩個設定的題目時回傳 None。

    p 值是雙尾：重抽的平均差與觀察到的平均差方向相反（或為 0）的比例乘以 2，上限 1。
    """
    differences = [
        row[other] - row[baseline]
        for row in scores.values()
        if other in row and baseline in row
    ]
    if not differences:
        return None
    mean = statistics.fmean(differences)
    rng = random.Random(seed)
    count = len(differences)
    means = sorted(
        statistics.fmean(rng.choices(differences, k=count)) for _ in range(samples)
    )
    opposite = sum(1 for m in means if (m <= 0 if mean > 0 else m >= 0))
    return Comparison(
        baseline=baseline,
        other=other,
        count=count,
        mean_difference=mean,
        ci_low=means[int(0.025 * (samples - 1))],
        ci_high=means[int(0.975 * (samples - 1))],
        p_value=min(1.0, 2 * opposite / samples),
        wins=sum(1 for d in differences if d > 0),
        ties=sum(1 for d in differences if d == 0),
        losses=sum(1 for d in differences if d < 0),
    )


def summary_markdown(
    scores: Mapping[str, Mapping[str, int]], systems: Sequence[str], baseline: str
) -> str:
    """評分摘要（Markdown）：各設定的平均分，以及對 `baseline` 的成對比較。"""
    if not scores:
        return "還沒有評分。"
    lines = [
        f"已評 {len(scores)} 題。",
        "",
        "| 設定 | 平均分 | 中位數 | 對基準的平均差 [95% CI] | p | 勝／平／負 |",
        "|---|---|---|---|---|---|",
    ]
    for key in systems:
        values = [row[key] for row in scores.values() if key in row]
        if not values:
            continue
        cells = [
            f"`{key}`",
            f"{statistics.fmean(values):.1f}",
            f"{statistics.median(values):g}",
        ]
        result = None if key == baseline else compare(scores, baseline, key)
        if result is None:
            cells += ["（基準）" if key == baseline else "—", "—", "—"]
        elif result.count < MIN_ITEMS_FOR_TEST:
            cells += [
                f"{result.mean_difference:+.1f}（不到 {MIN_ITEMS_FOR_TEST} 題，不做檢定）",
                "—",
                f"{result.wins}／{result.ties}／{result.losses}",
            ]
        else:
            cells += [
                f"{result.mean_difference:+.1f} [{result.ci_low:+.1f}, {result.ci_high:+.1f}]",
                "<0.001" if result.p_value < 0.001 else f"{result.p_value:.3f}",
                f"{result.wins}／{result.ties}／{result.losses}",
            ]
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


def load_sample(
    set_name: str, systems: Sequence[str], count: int, seed: int = SEED
) -> Sample:
    """讀資料集與各設定既有的輸出，抽出題目。翻譯出錯的句子視為沒有譯文。"""
    data = read_json(set_path(set_name))
    outputs = {
        key: {
            row["id"]: row["output"]
            for row in read_jsonl(output_path(key, set_name))
            if not row.get("error")
        }
        for key in systems
    }
    return build_sample(data["segments"], outputs, count, seed)
