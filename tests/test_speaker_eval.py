"""說話者標籤評測工具的純邏輯測試（場景排程、時間軸、指標）；不需要模型與音訊。

`experiments/` 不是套件，依檔案路徑載入。
"""

import importlib.util
import itertools
import random
import sys
import unittest
from pathlib import Path
from types import ModuleType

import numpy as np

EXPERIMENT_DIR = Path(__file__).resolve().parent.parent / "experiments" / "speaker_eval"


def load(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        f"speaker_eval_{name}", EXPERIMENT_DIR / f"{name}.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    # dataclass 在解析延後的型別標註時會查 sys.modules，所以先登記再執行
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


scenes = load("scenes")
metrics = load("metrics")
audio = load("audio")
runner = load("runner")


class SplitVideosTest(unittest.TestCase):
    def test_tuning_and_report_sets_share_no_video(self) -> None:
        videos = [f"v{i:03d}" for i in range(109)]
        tune, report = scenes.split_videos(videos, seed=1)
        self.assertFalse(set(tune) & set(report))
        self.assertEqual(sorted(tune + report), videos)
        self.assertLessEqual(abs(len(tune) - len(report)), 1)

    def test_the_split_depends_only_on_the_seed_not_the_input_order(self) -> None:
        videos = [f"v{i:03d}" for i in range(20)]
        shuffled = list(reversed(videos))
        self.assertEqual(
            scenes.split_videos(videos, seed=7), scenes.split_videos(shuffled, seed=7)
        )
        self.assertNotEqual(
            scenes.split_videos(videos, seed=7), scenes.split_videos(videos, seed=8)
        )


class ScheduleTest(unittest.TestCase):
    def turns(self, speakers: int, seed: int = 3, count: int = 600) -> list:
        return scenes.schedule(random.Random(seed), speakers, count)

    def test_same_seed_same_schedule(self) -> None:
        self.assertEqual(self.turns(4, seed=5), self.turns(4, seed=5))

    def test_every_speaker_has_enough_full_sentences_to_be_found(self) -> None:
        for speakers in (2, 3, 4, 5, 6):
            for seed in range(20):
                turns = scenes.schedule(random.Random(seed), speakers, 45)
                for who in range(speakers):
                    full = [
                        t for t in turns if t.speaker == who and t.short_secs is None
                    ]
                    self.assertGreaterEqual(
                        len(full), scenes.MIN_FULL_TURNS, (speakers, seed, who)
                    )

    def test_the_host_talks_more_than_anyone_else(self) -> None:
        turns = self.turns(5)
        share = [sum(t.speaker == who for t in turns) / len(turns) for who in range(5)]
        self.assertAlmostEqual(share[0], scenes.HOST_SHARE, delta=0.08)
        self.assertGreater(share[0], max(share[1:]))

    def test_people_often_say_several_sentences_in_a_row(self) -> None:
        turns = self.turns(4)
        repeats = sum(a.speaker == b.speaker for a, b in itertools.pairwise(turns))
        self.assertGreater(repeats / len(turns), 0.2)

    def test_about_a_fifth_are_short_reactions(self) -> None:
        turns = self.turns(4)
        short = [t.short_secs for t in turns if t.short_secs is not None]
        self.assertAlmostEqual(len(short) / len(turns), scenes.SHORT_SHARE, delta=0.05)
        lo, hi = scenes.SHORT_SECS
        self.assertTrue(all(lo <= s <= hi for s in short))

    def test_some_turns_overlap_the_previous_one_only_when_the_speaker_changes(
        self,
    ) -> None:
        turns = self.turns(4)
        overlapping = [
            (prev, t) for prev, t in itertools.pairwise(turns) if t.gap_secs < 0
        ]
        self.assertAlmostEqual(
            len(overlapping) / len(turns), scenes.OVERLAP_SHARE, delta=0.05
        )
        self.assertTrue(all(prev.speaker != t.speaker for prev, t in overlapping))
        lo, hi = scenes.OVERLAP_SECS
        self.assertTrue(all(lo <= -t.gap_secs <= hi for _, t in overlapping))
        gaps = [t.gap_secs for t in turns if t.gap_secs >= 0]
        lo, hi = scenes.GAP_SECS
        self.assertTrue(all(lo <= g <= hi for g in gaps))

    def test_rejects_unsupported_speaker_counts(self) -> None:
        with self.assertRaises(ValueError):
            scenes.schedule(random.Random(0), 1, 40)
        with self.assertRaises(ValueError):
            scenes.schedule(random.Random(0), 7, 40)


class PlaceTest(unittest.TestCase):
    Turn = scenes.Turn

    def test_gaps_and_overlaps_become_sample_positions(self) -> None:
        turns = [
            self.Turn(speaker=0, short_secs=None, gap_secs=0.5),
            self.Turn(speaker=1, short_secs=None, gap_secs=-0.25),
        ]
        truth, total = scenes.place(turns, [16_000, 8_000], lead=1_000)
        self.assertEqual(truth, [(1_000, 17_000, 0), (13_000, 21_000, 1)])
        self.assertEqual(total, 21_000)

    def test_an_overlap_never_covers_more_than_half_of_the_previous_turn(self) -> None:
        turns = [
            self.Turn(speaker=0, short_secs=0.5, gap_secs=0.3),
            self.Turn(speaker=1, short_secs=None, gap_secs=-1.0),
        ]
        truth, _ = scenes.place(turns, [8_000, 32_000], lead=0)
        self.assertEqual(truth[1][0], 4_000)

    def test_lengths_must_match_turns(self) -> None:
        with self.assertRaises(ValueError):
            scenes.place([self.Turn(0, None, 0.3)], [], lead=0)


class BestMappingTest(unittest.TestCase):
    def test_one_to_one_mapping_that_maximises_agreement(self) -> None:
        pairs = [(7, 0)] * 5 + [(7, 1)] * 3 + [(9, 1)] * 2
        self.assertEqual(metrics.best_mapping(pairs), {7: 0, 9: 1})

    def test_extra_predicted_speakers_stay_unmapped(self) -> None:
        pairs = [(1, 0)] * 4 + [(2, 0)] * 1 + [(3, 1)] * 4
        self.assertEqual(metrics.best_mapping(pairs), {1: 0, 3: 1})


class ScoreTest(unittest.TestCase):
    O = metrics.Outcome

    def test_first_and_final_accuracy_with_revisions(self) -> None:
        outcomes = [
            self.O(truth=0, secs=3.0, history=(1,), opened=True),
            self.O(truth=1, secs=3.0, history=(2,), opened=True),
            self.O(truth=0, secs=3.0, history=(2, 1), opened=False),  # 錯改對
            self.O(truth=1, secs=3.0, history=(2, 1), opened=False),  # 對改錯
            self.O(truth=0, secs=3.0, history=(1,), opened=False),
        ]
        s = metrics.score(outcomes, true_speakers=2)
        self.assertAlmostEqual(s["first_accuracy"], 4 / 5)
        self.assertAlmostEqual(s["final_accuracy"], 4 / 5)
        self.assertAlmostEqual(s["revisions_per_100"], 2 / 5 * 100)
        self.assertAlmostEqual(s["harmful_share"], 1 / 2)

    def test_unlabelled_sentences_are_reported_not_counted_as_right_or_wrong(
        self,
    ) -> None:
        outcomes = [
            self.O(truth=0, secs=3.0, history=(1,), opened=True),
            self.O(truth=1, secs=3.0, history=(2,), opened=True),
            self.O(truth=1, secs=0.6, history=(None,), opened=False),
            self.O(
                truth=None, secs=2.0, history=(1,), opened=False
            ),  # 沒有真值：不計分
        ]
        s = metrics.score(outcomes, true_speakers=2)
        self.assertEqual(s["utterances"], 3)
        self.assertAlmostEqual(s["final_accuracy"], 1.0)
        self.assertAlmostEqual(s["unlabelled"], 1 / 3)
        self.assertIsNone(s["harmful_share"])

    def test_count_error_and_short_sentences_that_opened_a_speaker(self) -> None:
        outcomes = [
            self.O(truth=0, secs=3.0, history=(1,), opened=True),
            self.O(truth=1, secs=3.0, history=(2,), opened=True),
            self.O(truth=1, secs=0.8, history=(3,), opened=True),
        ]
        s = metrics.score(outcomes, true_speakers=2, short_secs=1.5)
        self.assertEqual(s["found"], 3)
        self.assertEqual(s["count_error"], 1)
        self.assertEqual(s["short_opened"], 1)

    def test_accuracy_by_sentence_length(self) -> None:
        outcomes = [
            self.O(truth=0, secs=0.5, history=(2,), opened=False),
            self.O(truth=0, secs=1.5, history=(1,), opened=True),
            self.O(truth=1, secs=3.0, history=(2,), opened=True),
            self.O(truth=1, secs=6.0, history=(2,), opened=False),
        ]
        by = metrics.score(outcomes, true_speakers=2)["by_length"]
        self.assertEqual(by["<1s"], {"n": 1, "final_accuracy": 0.0})
        self.assertEqual(by["1-2s"], {"n": 1, "final_accuracy": 1.0})
        self.assertEqual(by["2-4s"], {"n": 1, "final_accuracy": 1.0})
        self.assertEqual(by[">4s"], {"n": 1, "final_accuracy": 1.0})

    def test_nothing_labelled_gives_no_accuracy(self) -> None:
        s = metrics.score(
            [self.O(truth=0, secs=0.5, history=(None,), opened=False)], true_speakers=1
        )
        self.assertIsNone(s["final_accuracy"])
        self.assertEqual(s["found"], 0)


class PercentileTest(unittest.TestCase):
    def test_p50_and_p95(self) -> None:
        values = [float(v) for v in range(1, 101)]
        self.assertEqual(metrics.latency(values), {"p50": 50.5, "p95": 95.05})

    def test_empty(self) -> None:
        self.assertEqual(metrics.latency([]), {"p50": None, "p95": None})


class AggregateTest(unittest.TestCase):
    def test_median_per_group_skipping_missing_values(self) -> None:
        rows = [
            {"speakers": 2, "condition": "clean", "acc": 0.9},
            {"speakers": 2, "condition": "clean", "acc": 0.7},
            {"speakers": 2, "condition": "clean", "acc": None},
            {"speakers": 3, "condition": "clean", "acc": 0.5},
        ]
        self.assertEqual(
            metrics.aggregate(rows, ("speakers", "condition"), ("acc",)),
            {
                (2, "clean"): {"acc": 0.8, "scenes": 3},
                (3, "clean"): {"acc": 0.5, "scenes": 1},
            },
        )


class TruthOfTest(unittest.TestCase):
    truth = ((0, 16_000, 0), (12_000, 30_000, 1))

    def test_the_speaker_covering_most_of_the_sentence(self) -> None:
        self.assertEqual(scenes.truth_of(0, 14_000, self.truth), 0)
        self.assertEqual(scenes.truth_of(13_000, 30_000, self.truth), 1)

    def test_no_truth_when_nobody_covers_half(self) -> None:
        self.assertIsNone(scenes.truth_of(40_000, 50_000, self.truth))
        self.assertIsNone(scenes.truth_of(25_000, 45_000, self.truth))


class CropShortTest(unittest.TestCase):
    def test_keeps_the_loudest_window_of_the_requested_length(self) -> None:
        clip = np.zeros(32_000, dtype=np.int16)
        clip[20_000:28_000] = 8_000
        short = audio.crop_short(clip, 0.5)
        self.assertEqual(len(short), 8_000)
        self.assertGreater(int(np.abs(short[4_000])), 7_000)

    def test_edges_fade_to_avoid_clicks(self) -> None:
        clip = np.full(32_000, 8_000, dtype=np.int16)
        short = audio.crop_short(clip, 0.5)
        self.assertEqual(int(short[0]), 0)
        self.assertLess(abs(int(short[-1])), 100)

    def test_a_clip_shorter_than_requested_is_kept_whole(self) -> None:
        clip = np.full(4_000, 100, dtype=np.int16)
        self.assertEqual(len(audio.crop_short(clip, 0.5)), 4_000)


class MixTest(unittest.TestCase):
    def test_overlapping_turns_add_up_and_clip_instead_of_wrapping(self) -> None:
        parts = [np.full(4, 30_000, dtype=np.int16), np.full(4, 10_000, dtype=np.int16)]
        mixed = audio.mix(parts, [(1, 5, 0), (3, 7, 1)], total=8)
        self.assertEqual(
            mixed.tolist(), [0, 30_000, 30_000, 32_767, 32_767, 10_000, 10_000, 0]
        )


class FakeLabeler:
    """依序回傳預先排好的 (標籤, 修正)。"""

    def __init__(self, script: list) -> None:
        self.script = list(script)
        self.seen: list[tuple[int, float]] = []

    def label(self, utterance_id: int, embedding: object, secs: float) -> tuple:
        self.seen.append((utterance_id, secs))
        return self.script.pop(0)


class ReplayTest(unittest.TestCase):
    def test_labels_and_revisions_become_each_sentences_history(self) -> None:
        R = runner.Revision
        labeler = FakeLabeler(
            [
                (1, None),
                (2, None),
                (3, None),
                (2, R(merged=((3, 1),), changes=())),  # 3 併入 1
                (None, R(merged=(), changes=((2, 1), (4, None)))),
            ]
        )
        outcomes, timings = runner.replay(
            labeler,
            embeddings=[np.zeros(2)] * 5,
            secs=[3.0, 3.0, 3.0, 0.5, 0.6],
            truths=[0, 1, 0, 1, None],
        )
        self.assertEqual(
            [o.history for o in outcomes],
            [(1,), (2, 1), (3, 1), (2, None), (None,)],
        )
        self.assertEqual([o.opened for o in outcomes], [True, True, True, False, False])
        self.assertEqual(labeler.seen[0], (1, 3.0))
        self.assertEqual(len(timings), 5)

    def test_a_reused_number_after_a_merge_counts_as_a_new_speaker(self) -> None:
        R = runner.Revision
        labeler = FakeLabeler(
            [(1, None), (2, R(merged=((2, 1),), changes=())), (2, None)]
        )
        outcomes, _ = runner.replay(
            labeler, embeddings=[np.zeros(2)] * 3, secs=[3.0] * 3, truths=[0, 0, 1]
        )
        self.assertEqual([o.opened for o in outcomes], [True, True, True])
        self.assertEqual([o.history for o in outcomes], [(1,), (2, 1), (2,)])

    def test_changes_for_unknown_sentences_are_an_error(self) -> None:
        R = runner.Revision
        labeler = FakeLabeler([(1, R(merged=(), changes=((9, 1),)))])
        with self.assertRaises(ValueError):
            runner.replay(labeler, embeddings=[np.zeros(2)], secs=[3.0], truths=[0])


class AppAlgorithmTest(unittest.TestCase):
    def test_app_defaults_label_like_the_tuned_first_label_setting(self) -> None:
        # app 用 `SpeakerTracker` 的預設值、不回頭修正；評測的數字來自 `V2_FIRST_ONLY`。兩者必須一致
        rng = np.random.default_rng(7)
        voices = rng.normal(size=(4, 16))
        truths = [int(t) for t in rng.integers(0, 4, size=200)]
        embeddings = [
            (voices[t] + rng.normal(scale=0.6, size=16)).astype(np.float32)
            for t in truths
        ]
        secs = [float(s) for s in rng.choice([0.6, 1.2, 1.8, 2.5, 3.5, 5.0], 200)]
        for count in (None, 3):
            with self.subTest(count=count):
                app, _ = runner.replay(
                    runner.V2First(count),
                    embeddings=embeddings,
                    secs=secs,
                    truths=truths,
                )
                tuned, _ = runner.replay(
                    runner.V2(count, **runner.V2_FIRST_ONLY),
                    embeddings=embeddings,
                    secs=secs,
                    truths=truths,
                )
                self.assertEqual([o.history for o in app], [o.history for o in tuned])
                self.assertTrue(all(len(o.history) == 1 for o in app))
                self.assertGreater(len({o.history[0] for o in app}), 2)


class EerTest(unittest.TestCase):
    def test_perfectly_separated_scores_have_no_errors(self) -> None:
        self.assertEqual(metrics.eer([0.9, 0.8], [0.1, 0.2]), 0.0)

    def test_reversed_scores_are_always_wrong(self) -> None:
        self.assertEqual(metrics.eer([0.1, 0.2], [0.8, 0.9]), 1.0)

    def test_the_rate_where_misses_equal_false_alarms(self) -> None:
        # 門檻在 0.3–0.5 之間：同一人漏掉 1/3（0.3），不同人誤認 1/3（0.5）
        self.assertAlmostEqual(
            metrics.eer([0.9, 0.8, 0.3], [0.5, 0.1, 0.2]), 1 / 3, places=6
        )

    def test_needs_both_kinds_of_pairs(self) -> None:
        with self.assertRaises(ValueError):
            metrics.eer([], [0.1])
        with self.assertRaises(ValueError):
            metrics.eer([0.1], [])


class PairScoresTest(unittest.TestCase):
    def test_pairs_go_to_the_bucket_of_the_shorter_sentence(self) -> None:
        a = np.array([1.0, 0.0], dtype=np.float32)
        b = np.array([0.5, 0.75**0.5], dtype=np.float32)
        out = metrics.pair_scores(
            np.stack([a, a, b, b]),
            truths=[0, 0, 1, None],
            secs=[3.0, 0.5, 1.5, 5.0],
        )
        # (0,1) 同一人、較短 0.5 s；(0,2) 不同人、較短 1.5 s；(1,2) 不同人、較短 0.5 s；
        # 第 4 句沒有真實說話者，不成對
        self.assertEqual(out["<1s"], ([1.0], [0.5]))
        self.assertEqual(out["1-2s"], ([], [0.5]))
        self.assertEqual(out["2-4s"], ([], []))
        self.assertEqual(out[">4s"], ([], []))


class ModelComparisonTest(unittest.TestCase):
    @staticmethod
    def row(speakers: int, accuracy: float) -> dict:
        return {
            "kind": "normal",
            "speakers": speakers,
            "condition": "clean",
            "mode": "auto",
            "final_accuracy": accuracy,
        }

    def test_worst_group_is_the_largest_drop_against_the_reference(self) -> None:
        rows = [self.row(2, 0.9), self.row(3, 0.7), self.row(4, 0.95)]
        reference = [self.row(2, 0.95), self.row(3, 0.8), self.row(4, 0.9)]
        self.assertEqual(
            runner.worst_group(rows, reference),
            (-0.1, ("normal", 3, "clean", "auto")),
        )

    def test_no_drop_when_every_group_is_at_least_as_good(self) -> None:
        self.assertEqual(
            runner.worst_group([self.row(2, 0.9)], [self.row(2, 0.8)]), (0.0, None)
        )

    def test_labelling_less_than_allowed_is_penalised(self) -> None:
        reference = {"unlabelled": 0.03}
        fine = {"final": 0.9, "unlabelled": 0.05}
        over = {"final": 0.9, "unlabelled": 0.08}
        self.assertEqual(runner._model_objective(fine, reference), 0.9)
        self.assertAlmostEqual(runner._model_objective(over, reference), 0.6)


if __name__ == "__main__":
    unittest.main()
