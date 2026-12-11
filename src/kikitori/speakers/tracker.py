"""逐句的說話者分群 v2：第一次標籤、合併、回頭修正。

位於 speakers 模組的決策層，不碰音訊與模型：輸入是說話者向量與句長，輸出是 1 起算的說話者
編號，以及事後的修正（`VoiceRevision`）。取代 v0.3 的 `OnlineSpeakers`，規則見
`docs/specs/speaker-labels-v2.md`。app 只用第一次標籤（`assign`），不呼叫 `revise`：評測上事後修正
沒有提高正確率（檢查點 B 的決定）；`revise` 留給評測重現那次比較。

- 中心是「可信句子」（夠長、而且明顯只像一個人）向量的平均；不可信的句子只拿標籤。
- 短句不開新的人；沒把握時不標，因為標錯比不標更糟（觀眾會以為換人了）。
- 每隔幾句在字幕送出「之後」回頭修正：合併同一個人的兩個編號、重新分群、改最近幾句的標籤，
  並以防閃爍規則限制修正。
- 編號不重新排序：觀眾與使用者取的名字跟著編號走。被併掉的編號之後可以給新的人重用。

不是執行緒安全的：pipeline 只在完整路徑 worker 上用。
"""

from collections import deque
from dataclasses import dataclass

import numpy as np
import numpy.typing as npt

from kikitori.speakers.hungarian import min_cost_matching

MAX_SPEAKERS = 6
"""指定人數的上限；自動判斷時也最多開到這麼多人。"""

# 第一次標籤的常數：只用評測的調參組決定（`experiments/speaker_eval`，「v2 調參」一節）
DEFAULT_THRESHOLD = 0.4
DEFAULT_MARGIN = 0.0
DEFAULT_TRUST_SECS = 3.0
DEFAULT_NEW_SECS = 1.5
# 回頭修正的常數：app 不做回頭修正（檢查點 B 的決定），只有評測用到
DEFAULT_MERGE_SIM = 0.8
DEFAULT_MAX_MEMBERS = 40
DEFAULT_RECLUSTER_EVERY = 5
DEFAULT_WINDOW = 20
DEFAULT_HYSTERESIS = 0.05
DEFAULT_MAX_REVISIONS = 2


@dataclass(frozen=True)
class VoiceRevision:
    """一次修正。

    Attributes:
        merged: (被併掉的編號, 併入的編號)，依序套用：所有標成前者的句子（不限最近幾句）改成後者。
        changes: (utterance_id, 新編號)：在 `merged` 之後逐句套用。
    """

    merged: tuple[tuple[int, int], ...]
    changes: tuple[tuple[int, int | None], ...]


class _Speaker:
    def __init__(self, number: int, order: int, max_members: int) -> None:
        self.number = number
        self.order = order  # 開出的先後：合併時保留較早的編號
        self.members: deque[tuple[int, npt.NDArray[np.float32]]] = deque(
            maxlen=max_members
        )
        self.center = np.zeros(0, dtype=np.float32)

    def refresh(self) -> None:
        mean = np.mean([v for _, v in self.members], axis=0)
        self.center = (mean / max(float(np.linalg.norm(mean)), 1e-9)).astype(np.float32)


class _Recent:
    """最近一句：回頭修正時可能改它的標籤。"""

    def __init__(
        self,
        utterance_id: int,
        vector: npt.NDArray[np.float32],
        secs: float,
        label: int | None,
    ) -> None:
        self.utterance_id = utterance_id
        self.vector = vector
        self.secs = secs
        self.label = label
        self.revisions = 0


class SpeakerTracker:
    """一個 session 的說話者狀態。"""

    def __init__(
        self,
        count: int | None = None,
        *,
        threshold: float = DEFAULT_THRESHOLD,
        margin: float = DEFAULT_MARGIN,
        trust_secs: float = DEFAULT_TRUST_SECS,
        new_secs: float = DEFAULT_NEW_SECS,
        merge_sim: float = DEFAULT_MERGE_SIM,
        max_members: int = DEFAULT_MAX_MEMBERS,
        recluster_every: int = DEFAULT_RECLUSTER_EVERY,
        window: int = DEFAULT_WINDOW,
        hysteresis: float = DEFAULT_HYSTERESIS,
        max_revisions: int = DEFAULT_MAX_REVISIONS,
        recluster: bool = True,
        fill: bool = True,
    ) -> None:
        """
        Args:
            count: 指定人數（2–`MAX_SPEAKERS`）；None 為自動判斷。
            threshold: 餘弦相似度門檻：最像的人低於它就是新的人（或不標）。
            margin: 最像與第二像的差距至少這麼多，才算「明顯只像一個人」。
            trust_secs: 至少這麼長、而且明顯只像一個人的句子才更新中心。
            new_secs: 短於這個長度的句子不開新的人。
            merge_sim: 兩個中心的相似度到這裡就合併成一個人。
            max_members: 每個人保留的可信句子數上限（記憶體與運算量的上限）。
            recluster_every: 每幾句做一次回頭修正。
            window: 回頭修正只改最近這麼多句。
            hysteresis: 新的人要比原本的人相似度高出這麼多，才改標籤（防閃爍）。
            max_revisions: 每句最多被改幾次（不含合併）。
            recluster: 回頭修正時是否重新分群。
            fill: 回頭修正時是否替當初沒標的句子補上標籤。

        Raises:
            ValueError: 參數超出範圍。
        """
        if count is not None and not 2 <= count <= MAX_SPEAKERS:
            raise ValueError(f"count must be 2-{MAX_SPEAKERS} or None, got {count}")
        for name, value in (("threshold", threshold), ("merge_sim", merge_sim)):
            if not -1.0 <= value <= 1.0:
                raise ValueError(f"{name} must be in [-1, 1], got {value}")
        for name, value in (
            ("margin", margin),
            ("trust_secs", trust_secs),
            ("new_secs", new_secs),
            ("hysteresis", hysteresis),
        ):
            if value < 0:
                raise ValueError(f"{name} must be >= 0, got {value}")
        for name, number in (
            ("max_members", max_members),
            ("recluster_every", recluster_every),
            ("window", window),
        ):
            if number < 1:
                raise ValueError(f"{name} must be >= 1, got {number}")
        if max_revisions < 0:
            raise ValueError(f"max_revisions must be >= 0, got {max_revisions}")
        self._limit = MAX_SPEAKERS if count is None else count
        self._fixed = count is not None
        self._threshold = threshold
        self._margin = margin
        self._trust_secs = trust_secs
        self._new_secs = new_secs
        self._merge_sim = merge_sim
        self._max_members = max_members
        self._recluster_every = recluster_every
        self._hysteresis = hysteresis
        self._max_revisions = max_revisions
        self._recluster = recluster
        self._fill = fill
        self._speakers: list[_Speaker] = []
        self._opened = 0
        self._dims: int | None = None
        self._last_id = 0
        self._recent: deque[_Recent] = deque(maxlen=window)
        self._since_revision = 0
        self.revisions_run = 0
        """做過幾次回頭修正（測試與評測用）。"""

    # ------------------------------------------------------------------ 查詢

    @property
    def speakers(self) -> int:
        """目前有幾個人。"""
        return len(self._speakers)

    def center(self, number: int) -> npt.NDArray[np.float32]:
        """第 `number` 位的中心（已正規化）。Raises KeyError：沒有這個人。"""
        return self._find(number).center

    def members(self, number: int) -> int:
        """第 `number` 位保留了幾句可信句子。Raises KeyError：沒有這個人。"""
        return len(self._find(number).members)

    def _find(self, number: int) -> _Speaker:
        for speaker in self._speakers:
            if speaker.number == number:
                return speaker
        raise KeyError(number)

    # ------------------------------------------------------------------ 第一次標籤

    def assign(
        self, utterance_id: int, embedding: npt.NDArray[np.float32], secs: float
    ) -> int | None:
        """這句第一次的標籤（1 起算）；沒把握時 None。

        Args:
            utterance_id: 句子編號，必須遞增（修正時用它指出要改哪一句）。
            embedding: 一維的說話者向量；維度必須與之前的相同。不必事先正規化。
            secs: 句長（秒）。

        Raises:
            ValueError: 向量不是一維、維度不一致、含 NaN／inf、長度為 0，或 `utterance_id` 沒有遞增。
        """
        vector = self._check(embedding)
        if utterance_id <= self._last_id:
            raise ValueError(
                f"utterance_id must increase: {utterance_id} after {self._last_id}"
            )
        self._last_id = utterance_id
        label = self._decide(vector, secs, may_open=True)
        self._recent.append(_Recent(utterance_id, vector, secs, label))
        return label

    def _check(self, embedding: npt.NDArray[np.float32]) -> npt.NDArray[np.float32]:
        if embedding.ndim != 1:
            raise ValueError(f"embedding must be 1-D, got shape {embedding.shape}")
        if self._dims is not None and embedding.shape[0] != self._dims:
            raise ValueError(
                f"embedding has {embedding.shape[0]} dims, expected {self._dims}"
            )
        if not np.all(np.isfinite(embedding)):
            raise ValueError("embedding contains NaN or inf")
        norm = float(np.linalg.norm(embedding))
        if norm < 1e-9:
            raise ValueError("embedding has zero length")
        self._dims = embedding.shape[0]
        return (embedding / norm).astype(np.float32)

    def _similarities(self, vector: npt.NDArray[np.float32]) -> npt.NDArray[np.float32]:
        if not self._speakers:
            return np.zeros(0, dtype=np.float32)
        return np.stack([s.center for s in self._speakers]) @ vector

    def _clear(self, sims: npt.NDArray[np.float32], best: int) -> bool:
        """最像的人是否明顯比第二像的人像（只有一個人時一律算明顯）。"""
        if len(sims) < 2:
            return True
        second = float(np.max(np.delete(sims, best)))
        return float(sims[best]) - second >= self._margin

    def _choose(
        self, sims: npt.NDArray[np.float32], secs: float
    ) -> tuple[int | None, bool]:
        """依規則選人（不開新的人）：回傳 (speakers 的索引或 None, 是否可信)。"""
        if len(sims) == 0:
            return None, False
        best = int(np.argmax(sims))
        similar = float(sims[best]) >= self._threshold
        clear = self._clear(sims, best)
        full = len(self._speakers) >= self._limit
        if secs < self._new_secs:
            ok = clear and (similar or (self._fixed and full))
            return (best if ok else None), False
        if similar or full:
            return best, similar and clear and secs >= self._trust_secs
        return None, False

    def _decide(
        self, vector: npt.NDArray[np.float32], secs: float, *, may_open: bool
    ) -> int | None:
        sims = self._similarities(vector)
        index, trusted = self._choose(sims, secs)
        if index is not None:
            speaker = self._speakers[index]
            if trusted:
                speaker.members.append((self._last_id, vector))
                speaker.refresh()
            return speaker.number
        if not may_open or secs < self._new_secs or len(self._speakers) >= self._limit:
            return None
        return self._open(vector).number

    def _open(self, vector: npt.NDArray[np.float32]) -> _Speaker:
        used = {s.number for s in self._speakers}
        number = next(n for n in range(1, len(used) + 2) if n not in used)
        self._opened += 1
        speaker = _Speaker(number, self._opened, self._max_members)
        speaker.members.append((self._last_id, vector))
        speaker.refresh()
        self._speakers.append(speaker)
        return speaker

    # ------------------------------------------------------------------ 回頭修正

    def revise(self) -> VoiceRevision | None:
        """在送出這句字幕之後呼叫：到了該修正的時候，回傳要套用的修正；沒有修正時 None。"""
        self._since_revision += 1
        if self._since_revision < self._recluster_every:
            return None
        self._since_revision = 0
        self.revisions_run += 1
        merged = self._merge()
        if self._recluster:
            self._recluster_members()
        changes = self._relabel()
        if not merged and not changes:
            return None
        return VoiceRevision(tuple(merged), tuple(changes))

    def _merge(self) -> list[tuple[int, int]]:
        merged: list[tuple[int, int]] = []
        while len(self._speakers) >= 2:
            centers = np.stack([s.center for s in self._speakers])
            sims = centers @ centers.T
            np.fill_diagonal(sims, -np.inf)
            i, j = np.unravel_index(int(np.argmax(sims)), sims.shape)
            if float(sims[i, j]) < self._merge_sim:
                break
            keep, drop = sorted(
                (self._speakers[i], self._speakers[j]), key=lambda s: s.order
            )
            combined = sorted([*keep.members, *drop.members], key=lambda m: m[0])
            keep.members = deque(
                combined[-self._max_members :], maxlen=self._max_members
            )
            keep.refresh()
            self._speakers.remove(drop)
            for recent in self._recent:
                if recent.label == drop.number:
                    recent.label = keep.number
            merged.append((drop.number, keep.number))
        return merged

    def _recluster_members(self) -> None:
        """把所有可信句子重新分成目前的人數，再對應回原本的編號（讓重疊最多）。

        線上指派只看當下的中心，早期的錯誤會一直留在中心裡；整批重新分群可以把放錯的句子搬回去。
        不會增加或減少人數（新的人只在線上開，同一個人由合併處理）。
        """
        k = len(self._speakers)
        owners = [i for i, s in enumerate(self._speakers) for _ in s.members]
        if k < 2 or len(owners) <= k:
            return
        members = [m for s in self._speakers for m in s.members]
        vectors = np.stack([v for _, v in members])
        clusters = average_linkage(vectors, k)
        overlap = np.zeros((k, k))
        for owner, cluster in zip(owners, clusters, strict=True):
            overlap[owner, cluster] += 1
        mapping = dict(min_cost_matching(-overlap))
        target = {cluster: owner for owner, cluster in mapping.items()}
        regrouped: list[list[tuple[int, npt.NDArray[np.float32]]]] = [
            [] for _ in range(k)
        ]
        for member, cluster in zip(members, clusters, strict=True):
            regrouped[target[cluster]].append(member)
        for speaker, group in zip(self._speakers, regrouped, strict=True):
            group.sort(key=lambda m: m[0])
            speaker.members = deque(
                group[-self._max_members :], maxlen=self._max_members
            )
            speaker.refresh()

    def _relabel(self) -> list[tuple[int, int | None]]:
        changes: list[tuple[int, int | None]] = []
        numbers = [s.number for s in self._speakers]
        for recent in self._recent:
            if recent.revisions >= self._max_revisions:
                continue
            if recent.label is None and not self._fill:
                continue
            sims = self._similarities(recent.vector)
            index, _ = self._choose(sims, recent.secs)
            if index is None:
                continue
            candidate = numbers[index]
            if candidate == recent.label:
                continue
            if recent.label is not None and recent.label in numbers:
                gain = float(sims[index]) - float(sims[numbers.index(recent.label)])
                if gain < self._hysteresis:
                    continue
            recent.label = candidate
            recent.revisions += 1
            changes.append((recent.utterance_id, candidate))
        return changes


def average_linkage(vectors: npt.NDArray[np.float32], k: int) -> list[int]:
    """把正規化的向量用 average-linkage（餘弦相似度）分成 `k` 群；回傳每個向量的群編號（0 起算）。"""
    n = len(vectors)
    sims = (vectors @ vectors.T).astype(np.float64)
    np.fill_diagonal(sims, -np.inf)
    sizes = np.ones(n)
    group = list(range(n))
    for _ in range(n - k):
        i, j = np.unravel_index(int(np.argmax(sims)), sims.shape)
        # Lance–Williams：合併後與其他群的平均相似度是兩群依大小加權的平均
        merged = (sizes[i] * sims[i] + sizes[j] * sims[j]) / (sizes[i] + sizes[j])
        sims[i] = merged
        sims[:, i] = merged
        sims[i, i] = -np.inf
        sims[j] = -np.inf
        sims[:, j] = -np.inf
        sizes[i] += sizes[j]
        group = [i if g == j else g for g in group]
    roots = {root: index for index, root in enumerate(sorted(set(group)))}
    return [roots[g] for g in group]
