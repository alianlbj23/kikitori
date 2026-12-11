"""`SpeakerTracker`：分群規則、短句、合併、回頭修正（用手工構造的向量，不需要模型）。"""

import unittest

import numpy as np
import numpy.typing as npt

from kikitori.speakers.tracker import SpeakerTracker, VoiceRevision

DIMS = 16
LONG = 3.0  # 可信句子的長度
MEDIUM = 1.8  # 夠長可以開新的人，但不夠長、不能更新中心
SHORT = 0.6


def unit(*pairs: tuple[int, float]) -> npt.NDArray[np.float32]:
    """在指定的軸上給值後正規化。"""
    v = np.zeros(DIMS, dtype=np.float32)
    for axis, value in pairs:
        v[axis] = value
    return v / np.linalg.norm(v)


A = unit((0, 1.0))
B = unit((1, 1.0))
C = unit((2, 1.0))


def near(
    base: npt.NDArray[np.float32], axis: int, amount: float
) -> npt.NDArray[np.float32]:
    v = base.copy()
    v[axis] += amount
    return v / np.linalg.norm(v)


class Feeder:
    def __init__(self, tracker: SpeakerTracker) -> None:
        self.tracker = tracker
        self.next_id = 1
        self.revisions: list[VoiceRevision] = []

    def say(self, vector: npt.NDArray[np.float32], secs: float = LONG) -> int | None:
        label = self.tracker.assign(self.next_id, vector, secs)
        self.next_id += 1
        revision = self.tracker.revise()
        if revision is not None:
            self.revisions.append(revision)
        return label


class AssignTest(unittest.TestCase):
    def test_new_voices_open_new_speakers_and_known_voices_return(self) -> None:
        f = Feeder(SpeakerTracker())
        self.assertEqual(
            [f.say(A), f.say(B), f.say(near(A, 3, 0.2)), f.say(C)], [1, 2, 1, 3]
        )
        self.assertEqual(f.tracker.speakers, 3)

    def test_a_short_sentence_never_opens_a_speaker(self) -> None:
        f = Feeder(SpeakerTracker())
        self.assertIsNone(f.say(A, SHORT))
        self.assertEqual(f.tracker.speakers, 0)
        f.say(A)
        self.assertIsNone(f.say(B, SHORT))
        self.assertEqual(f.tracker.speakers, 1)

    def test_a_short_sentence_is_labelled_only_when_clearly_one_speaker(self) -> None:
        f = Feeder(SpeakerTracker(margin=0.1))
        f.say(A)
        f.say(B)
        self.assertEqual(f.say(near(A, 3, 0.3), SHORT), 1)
        between = unit((0, 1.0), (1, 0.95))  # 和 A、B 一樣像
        self.assertIsNone(f.say(between, SHORT))

    def test_only_long_clear_sentences_move_the_centre(self) -> None:
        tracker = SpeakerTracker()
        f = Feeder(tracker)
        f.say(A)
        moved = near(A, 4, 0.8)
        before = tracker.center(1).copy()
        self.assertEqual(f.say(moved, SHORT), 1)
        self.assertEqual(f.say(moved, MEDIUM), 1)
        np.testing.assert_allclose(tracker.center(1), before)
        f.say(moved, LONG)
        self.assertGreater(float(tracker.center(1) @ moved), float(before @ moved))

    def test_an_ambiguous_long_sentence_is_labelled_but_does_not_move_the_centre(
        self,
    ) -> None:
        tracker = SpeakerTracker(margin=0.1)
        f = Feeder(tracker)
        f.say(A)
        f.say(B)
        before = tracker.center(1).copy()
        between = unit((0, 1.0), (1, 0.97))
        self.assertEqual(f.say(between), 1)
        np.testing.assert_allclose(tracker.center(1), before)

    def test_a_fixed_count_never_opens_more_and_then_picks_the_closest(self) -> None:
        f = Feeder(SpeakerTracker(2))
        f.say(A)
        f.say(B)
        self.assertEqual(f.say(near(C, 0, 0.3)), 1)
        self.assertEqual(f.tracker.speakers, 2)

    def test_automatic_mode_stops_at_six(self) -> None:
        f = Feeder(SpeakerTracker())
        labels = [f.say(unit((axis, 1.0))) for axis in range(8)]
        self.assertEqual(f.tracker.speakers, 6)
        self.assertEqual(labels[:6], [1, 2, 3, 4, 5, 6])

    def test_members_are_capped(self) -> None:
        tracker = SpeakerTracker(max_members=5)
        f = Feeder(tracker)
        for k in range(30):
            f.say(near(A, 5, 0.01 * k))
        self.assertLessEqual(tracker.members(1), 5)

    def test_rejects_bad_embeddings_and_settings(self) -> None:
        tracker = SpeakerTracker()
        with self.assertRaises(ValueError):
            tracker.assign(1, np.zeros((2, 2), dtype=np.float32), LONG)
        with self.assertRaises(ValueError):
            tracker.assign(1, np.array([np.nan] * DIMS, dtype=np.float32), LONG)
        with self.assertRaises(ValueError):
            tracker.assign(1, np.zeros(DIMS, dtype=np.float32), LONG)  # 零向量沒有方向
        tracker.assign(1, A, LONG)
        with self.assertRaises(ValueError):
            tracker.assign(2, np.ones(DIMS + 1, dtype=np.float32), LONG)
        with self.assertRaises(ValueError):
            tracker.assign(1, A, LONG)  # utterance_id 必須遞增
        with self.assertRaises(ValueError):
            SpeakerTracker(1)
        with self.assertRaises(ValueError):
            SpeakerTracker(7)


class MergeTest(unittest.TestCase):
    def test_two_numbers_for_one_voice_are_merged_into_the_older(self) -> None:
        tracker = SpeakerTracker(threshold=0.9, merge_sim=0.85, recluster_every=1)
        f = Feeder(tracker)
        f.say(A)
        f.say(B)
        self.assertEqual(f.say(near(A, 6, 0.6)), 3)  # 門檻太嚴：同一個人被開成第 3 位
        self.assertEqual([m for r in f.revisions for m in r.merged], [(3, 1)])
        self.assertEqual(tracker.speakers, 2)

    def test_voices_less_alike_than_the_merge_threshold_stay_apart(self) -> None:
        tracker = SpeakerTracker(threshold=0.9, merge_sim=0.9, recluster_every=1)
        f = Feeder(tracker)
        f.say(A)
        f.say(near(A, 6, 0.6))
        self.assertEqual(f.revisions, [])
        self.assertEqual(tracker.speakers, 2)

    def test_a_merged_number_is_reused_for_the_next_new_speaker(self) -> None:
        tracker = SpeakerTracker(threshold=0.9, merge_sim=0.85, recluster_every=1)
        f = Feeder(tracker)
        f.say(A)
        f.say(B)
        f.say(near(A, 6, 0.6))
        self.assertEqual(f.say(C), 3)


class ReviseTest(unittest.TestCase):
    def test_a_wrong_label_is_fixed_once_the_centres_have_learned_more(self) -> None:
        tracker = SpeakerTracker(recluster_every=1, hysteresis=0.05)
        f = Feeder(tracker)
        f.say(A)
        f.say(B)
        x = unit((0, 1.0), (1, 1.05), (7, 0.9))  # 稍微比較像 B
        self.assertEqual(f.say(x, MEDIUM), 2)
        x_id = f.next_id - 1
        for _ in range(6):
            f.say(unit((0, 1.0), (7, 0.9)))  # A 其實常常帶著軸 7 的特徵
        changes = [c for r in f.revisions for c in r.changes]
        self.assertIn((x_id, 1), changes)

    def test_a_small_difference_does_not_flip_a_label(self) -> None:
        tracker = SpeakerTracker(recluster_every=1, hysteresis=0.5)
        f = Feeder(tracker)
        f.say(A)
        f.say(B)
        f.say(unit((0, 1.0), (1, 1.05), (7, 0.9)), MEDIUM)
        for _ in range(6):
            f.say(unit((0, 1.0), (7, 0.9)))
        self.assertEqual([c for r in f.revisions for c in r.changes], [])

    def test_sentences_outside_the_window_are_not_changed(self) -> None:
        tracker = SpeakerTracker(recluster_every=1, window=1)
        f = Feeder(tracker)
        f.say(A)
        f.say(B)
        f.say(unit((0, 1.0), (1, 1.05), (7, 0.9)), MEDIUM)
        x_id = f.next_id - 1
        for _ in range(6):
            f.say(unit((0, 1.0), (7, 0.9)))
        changed = {u for r in f.revisions for u, _ in r.changes}
        self.assertNotIn(x_id, changed)

    def test_each_sentence_changes_at_most_max_revisions_times(self) -> None:
        def changes_of_x(max_revisions: int) -> list:
            tracker = SpeakerTracker(
                recluster_every=1, max_revisions=max_revisions, hysteresis=0.01
            )
            f = Feeder(tracker)
            f.say(A)
            f.say(B)
            f.say(unit((0, 1.0), (1, 1.05), (7, 0.9)), MEDIUM)
            x_id = f.next_id - 1
            for _ in range(6):
                f.say(unit((0, 1.0), (7, 0.9)))  # 先把它拉向 1
            for _ in range(12):
                f.say(unit((1, 1.0), (7, 1.5)))  # 再把它拉回 2
            return [c for r in f.revisions for c in r.changes if c[0] == x_id]

        self.assertEqual(len(changes_of_x(2)), 2)  # 這個情境確實會來回改
        self.assertEqual(len(changes_of_x(1)), 1)

    def test_unlabelled_sentences_can_be_filled_in_later_unless_turned_off(
        self,
    ) -> None:
        def changes(fill: bool) -> list:
            tracker = SpeakerTracker(recluster_every=1, margin=0.1, fill=fill)
            f = Feeder(tracker)
            f.say(A)
            f.say(B)
            f.say(unit((0, 1.0), (1, 0.95), (7, 0.9)), SHORT)  # 當下分不出來：不標
            x_id = f.next_id - 1
            for _ in range(6):
                f.say(unit((0, 1.0), (7, 0.9)))
            return [c for r in f.revisions for c in r.changes if c[0] == x_id]

        self.assertEqual(changes(True), [(3, 1)])
        self.assertEqual(changes(False), [])

    def test_revisions_happen_only_every_few_sentences(self) -> None:
        tracker = SpeakerTracker(recluster_every=3)
        f = Feeder(tracker)
        for vector in (A, B, A, B, A, B, A):
            f.say(vector)
        self.assertEqual(tracker.revisions_run, 2)

    def test_reclustering_keeps_the_same_numbers_with_a_fixed_count(self) -> None:
        tracker = SpeakerTracker(3, recluster_every=1)
        f = Feeder(tracker)
        rng = np.random.default_rng(0)
        for k in range(30):
            base = (A, B, C)[k % 3]
            noise = rng.normal(0, 0.15, DIMS).astype(np.float32)
            v = base + noise
            self.assertEqual(f.say(v / np.linalg.norm(v)), k % 3 + 1)
        self.assertEqual(tracker.speakers, 3)
        self.assertEqual([c for r in f.revisions for c in r.changes], [])
        self.assertEqual([m for r in f.revisions for m in r.merged], [])


if __name__ == "__main__":
    unittest.main()
