"""合成連動場景的排程與時間軸（純邏輯，不碰音訊）。

評測工具（`menu.py`）用這裡決定「誰在什麼時候說幾秒」，再由 `audio.py` 拼出音訊。
設計依據 `docs/specs/speaker-labels-v2.md`：主持人說得比較多、同一人常連續說幾句、
約 20% 是極短的反應、約 10% 在換人時和前一句重疊。舊實驗（`speaker_diarization`）是
每人 6 句平均輪流，看不出這些情況。
"""

from __future__ import annotations

import random
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

MIN_SPEAKERS = 2
MAX_SPEAKERS = 6
HOST_SHARE = 0.4
"""3 人以上時主持人（第 0 位）占的句數比例；2 人時用 `_weights` 的下限讓主持人仍然說得比較多。"""
STAY = 0.3
"""下一句直接沿用同一人的機率（其餘依比例抽，也可能抽到同一人）。"""
SHORT_SHARE = 0.2
SHORT_SECS = (0.4, 1.0)
OVERLAP_SHARE = 0.1
OVERLAP_SECS = (0.2, 1.0)
GAP_SECS = (0.3, 1.0)
MIN_FULL_TURNS = 3
"""每個人至少要有這麼多完整句：只說了一兩句短句的人，任何方法都分不出來，場景就沒有意義。"""


@dataclass(frozen=True)
class Turn:
    """場景中的一句。

    Attributes:
        speaker: 第幾位說話者（0 是主持人）。
        short_secs: 短句要剪成幾秒；None 表示用完整片段。
        gap_secs: 和前一句之間的靜音秒數；負數表示和前一句重疊這麼多秒。第一句不使用。
    """

    speaker: int
    short_secs: float | None
    gap_secs: float


def split_videos(videos: Iterable[str], seed: int) -> tuple[list[str], list[str]]:
    """依影片切成調參組與報告組（各約一半，不重疊；只看 seed，不看輸入順序）。"""
    pool = sorted(set(videos))
    random.Random(seed).shuffle(pool)
    half = (len(pool) + 1) // 2
    return sorted(pool[:half]), sorted(pool[half:])


def _weights(speakers: int) -> list[float]:
    host = max(HOST_SHARE, 1 / speakers + 0.05)
    return [host] + [(1 - host) / (speakers - 1)] * (speakers - 1)


def _draw(rng: random.Random, speakers: int, count: int) -> list[Turn]:
    weights = _weights(speakers)
    change = (1 - STAY) * (1 - sum(w * w for w in weights))
    overlap_given_change = min(1.0, OVERLAP_SHARE / change)
    turns: list[Turn] = []
    current: int | None = None
    for _ in range(count):
        if current is not None and rng.random() < STAY:
            speaker = current
        else:
            speaker = rng.choices(range(speakers), weights)[0]
        short = rng.uniform(*SHORT_SECS) if rng.random() < SHORT_SHARE else None
        if (
            current is not None
            and speaker != current
            and rng.random() < overlap_given_change
        ):
            gap = -rng.uniform(*OVERLAP_SECS)
        else:
            gap = rng.uniform(*GAP_SECS)
        turns.append(Turn(speaker, short, gap))
        current = speaker
    return turns


def schedule(rng: random.Random, speakers: int, count: int) -> list[Turn]:
    """排出一個場景的 `count` 句。

    Raises:
        ValueError: 人數不在 2–6，或句數少到無法讓每個人都有 `MIN_FULL_TURNS` 句完整句。
    """
    if not MIN_SPEAKERS <= speakers <= MAX_SPEAKERS:
        raise ValueError(
            f"speakers must be {MIN_SPEAKERS}-{MAX_SPEAKERS}, got {speakers}"
        )
    for _ in range(10_000):
        turns = _draw(rng, speakers, count)
        full = [0] * speakers
        for t in turns:
            if t.short_secs is None:
                full[t.speaker] += 1
        if min(full) >= MIN_FULL_TURNS:
            return turns
    raise ValueError(f"{count} turns are too few for {speakers} speakers")


def place(
    turns: Sequence[Turn],
    lengths: Sequence[int],
    *,
    sr: int = 16_000,
    lead: int = 8_000,
) -> tuple[list[tuple[int, int, int]], int]:
    """把每句放上時間軸。

    重疊最多蓋住前一句的一半：真值是「VAD 句中占比較大的人」，蓋掉整句就沒有真值可言。

    Args:
        turns: `schedule()` 的結果。
        lengths: 每句實際用的音訊長度（樣本數，短句已剪過）。
        sr: 取樣率。
        lead: 第一句之前的靜音（樣本數）。

    Returns:
        (每句的 (起點, 終點, 說話者), 總長度)。

    Raises:
        ValueError: `lengths` 與 `turns` 數量不同。
    """
    if len(lengths) != len(turns):
        raise ValueError(f"{len(turns)} turns but {len(lengths)} lengths")
    truth: list[tuple[int, int, int]] = []
    cursor = lead
    for i, (turn, length) in enumerate(zip(turns, lengths, strict=True)):
        if i == 0:
            start = lead
        elif turn.gap_secs < 0:
            prev_start, prev_end, _ = truth[-1]
            overlap = min(round(-turn.gap_secs * sr), (prev_end - prev_start) // 2)
            start = cursor - overlap
        else:
            start = cursor + round(turn.gap_secs * sr)
        truth.append((start, start + length, turn.speaker))
        cursor = max(cursor, start + length)
    return truth, cursor


def truth_of(start: int, end: int, truth: Sequence[Sequence[int]]) -> int | None:
    """這一句的主要說話者：蓋住超過一半句長的人；沒有人超過一半時 None（不計分）。"""
    covered: dict[int, int] = {}
    for a, b, speaker in truth:
        overlap = min(end, b) - max(start, a)
        if overlap > 0:
            covered[speaker] = covered.get(speaker, 0) + overlap
    if not covered:
        return None
    speaker, amount = max(covered.items(), key=lambda kv: kv[1])
    return speaker if amount * 2 > end - start else None
