"""`human.py`（人工評分）的單元測試。

執行：uv run python -m unittest discover -s experiments/translate_eval -p "test_*.py"
"""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import human

SEGMENTS = [
    {"id": f"d{doc}#{i}", "doc": f"d{doc}", "src": f"原文{doc}-{i}", "ref": None}
    for doc in range(3)
    for i in range(10)
]


def outputs_for(*keys: str) -> dict[str, dict[str, str]]:
    return {key: {s["id"]: f"{key}:{s['id']}" for s in SEGMENTS} for key in keys}


class BuildSampleTest(unittest.TestCase):
    def test_sample_is_deterministic_and_sized(self) -> None:
        outputs = outputs_for("a", "b")
        first = human.build_sample(SEGMENTS, outputs, 8)
        again = human.build_sample(SEGMENTS, outputs, 8)
        self.assertEqual(len(first.items), 8)
        self.assertEqual([i.id for i in first.items], [i.id for i in again.items])
        other = human.build_sample(SEGMENTS, outputs, 8, seed=1)
        self.assertNotEqual([i.id for i in first.items], [i.id for i in other.items])

    def test_context_is_the_previous_lines_of_the_same_document(self) -> None:
        sample = human.build_sample(SEGMENTS, outputs_for("a", "b"), 30)
        by_id = {item.id: item for item in sample.items}
        self.assertEqual(by_id["d1#0"].context, ())
        self.assertEqual(by_id["d1#3"].context, ("原文1-1", "原文1-2"))

    def test_identical_and_incomplete_sentences_are_left_out(self) -> None:
        outputs = outputs_for("a", "b")
        outputs["b"]["d0#0"] = outputs["a"]["d0#0"]  # 兩個設定譯文相同
        outputs["b"]["d0#1"] = ""  # 空輸出
        del outputs["a"]["d0#2"]  # 沒翻到
        sample = human.build_sample(SEGMENTS, outputs, 30)
        ids = {item.id for item in sample.items}
        self.assertEqual(len(ids), 27)
        self.assertTrue(ids.isdisjoint({"d0#0", "d0#1", "d0#2"}))
        self.assertEqual(
            (sample.eligible, sample.identical, sample.incomplete), (27, 1, 2)
        )

    def test_rejects_bad_arguments(self) -> None:
        for count in (0, -1, human.MAX_ITEMS + 1, 2.5, "3"):
            with self.subTest(count=count), self.assertRaises(ValueError):
                human.build_sample(SEGMENTS, outputs_for("a", "b"), count)  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            human.build_sample(SEGMENTS, outputs_for("a"), 5)


class BlindChoicesTest(unittest.TestCase):
    def test_same_text_is_merged_and_order_is_stable(self) -> None:
        item = human.Item("x", "src", (), None, {"a": "一", "b": "二", "c": "一"})
        choices = human.blind_choices(item)
        self.assertEqual(sorted(choices), [("一", ("a", "c")), ("二", ("b",))])
        self.assertEqual(choices, human.blind_choices(item))

    def test_positions_vary_between_items(self) -> None:
        first = []
        for i in range(40):
            item = human.Item(f"id{i}", "s", (), None, {"a": "甲", "b": "乙"})
            first.append(human.blind_choices(item)[0][1])
        self.assertIn(("a",), first)
        self.assertIn(("b",), first)


class ScoreInputTest(unittest.TestCase):
    def test_parse_score(self) -> None:
        self.assertEqual(human.parse_score(" 75 "), 75)
        self.assertEqual(human.parse_score("0"), 0)
        self.assertEqual(human.parse_score("100"), 100)
        for bad in ("", "101", "-1", "7.5", "abc", "１０", "1000", "0x10"):
            with self.subTest(bad=bad):
                self.assertIsNone(human.parse_score(bad))

    def test_session_name_cannot_escape_the_directory(self) -> None:
        self.assertEqual(human.session_path("me_1").name, "me_1.jsonl")
        for bad in ("", "../x", "a/b", "a b", "名字", "a.b"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                human.session_path(bad)


class RateTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "s.jsonl"
        self.sample = human.build_sample(SEGMENTS, outputs_for("a", "b"), 3)

    def run_with(self, answers: list[str]) -> tuple[int, list[str]]:
        queue = list(answers)
        shown: list[str] = []
        rated = human.rate(
            self.sample, self.path, False, ask=lambda _: queue.pop(0), show=shown.append
        )
        return rated, shown

    def test_scores_are_saved_per_system_and_resumed(self) -> None:
        rated, shown = self.run_with(["80", "x", "101", "40", "q"])
        self.assertEqual(rated, 1)
        self.assertFalse(any("a:" in line or "b:" in line for line in shown[:2]))
        scores = human.read_scores(self.path, ["a", "b"])
        first = self.sample.items[0]
        order = [keys[0] for _, keys in human.blind_choices(first)]
        self.assertEqual(scores, {first.id: {order[0]: 80, order[1]: 40}})
        # 續評：已評的題目不再出現；s 跳過的題目不寫入
        rated, shown = self.run_with(["s", "10", "20"])
        self.assertEqual(rated, 1)
        self.assertIn("共 3 題，已評 1 題。", shown[0])
        self.assertEqual(len(human.read_scores(self.path, ["a", "b"])), 2)

    def test_system_names_are_never_shown(self) -> None:
        sample = human.build_sample(
            SEGMENTS,
            {
                "q9-m16": {s["id"]: "甲" + s["id"] for s in SEGMENTS},
                "g4e-ctx": {s["id"]: "乙" + s["id"] for s in SEGMENTS},
            },
            2,
        )
        shown: list[str] = []
        human.rate(sample, self.path, False, ask=lambda _: "50", show=shown.append)
        self.assertFalse(any("q9-m16" in line or "g4e-ctx" in line for line in shown))

    def test_bad_records_are_ignored(self) -> None:
        self.path.write_text(
            '{"id": "d0#1", "scores": {"a": 50}}\n'
            '{"id": "d0#2", "scores": {"a": 500, "b": 1}}\n'
            '{"id": "d0#3", "scores": {"a": true, "b": 1}}\n'
            '{"id": "d0#4", "scores": {"a": 10, "b": 90}}\n'
            '{"id": "d0#4", "scores": {"a": 20, "b": 90}}\n',
            encoding="utf-8",
        )
        self.assertEqual(
            human.read_scores(self.path, ["a", "b"]), {"d0#4": {"a": 20, "b": 90}}
        )


class CompareTest(unittest.TestCase):
    def test_clear_difference_is_significant(self) -> None:
        scores = {f"i{n}": {"base": 50 + n % 5, "new": 70 + n % 7} for n in range(40)}
        result = human.compare(scores, "base", "new")
        assert result is not None
        self.assertEqual(result.count, 40)
        self.assertGreater(result.mean_difference, 15)
        self.assertGreater(result.ci_low, 0)
        self.assertLess(result.p_value, 0.01)
        self.assertEqual((result.wins, result.ties, result.losses), (40, 0, 0))
        reverse = human.compare(scores, "new", "base")
        assert reverse is not None
        self.assertAlmostEqual(reverse.mean_difference, -result.mean_difference)
        self.assertLess(reverse.ci_high, 0)

    def test_no_difference_is_not_significant(self) -> None:
        scores = {
            f"i{n}": {"base": 60, "new": 60 + (5 if n % 2 else -5)} for n in range(40)
        }
        result = human.compare(scores, "base", "new")
        assert result is not None
        self.assertEqual(result.mean_difference, 0)
        self.assertGreater(result.p_value, 0.5)
        self.assertLessEqual(result.ci_low, 0)
        self.assertGreaterEqual(result.ci_high, 0)

    def test_summary(self) -> None:
        self.assertEqual(human.summary_markdown({}, ["a", "b"], "a"), "還沒有評分。")
        self.assertIsNone(human.compare({"x": {"a": 1}}, "a", "b"))
        text = human.summary_markdown(
            {"x": {"a": 40, "b": 60}, "y": {"a": 50, "b": 50}}, ["a", "b"], "a"
        )
        self.assertIn("已評 2 題。", text)
        self.assertIn("| `a` | 45.0 | 45 | （基準） |", text)
        # 題數太少時不顯示信賴區間與 p 值
        self.assertIn(
            "| `b` | 55.0 | 55 | +10.0（不到 20 題，不做檢定） | — | 1／1／0 |", text
        )
        many = {f"i{n}": {"a": 40, "b": 60 + n % 3} for n in range(20)}
        self.assertRegex(
            human.summary_markdown(many, ["a", "b"], "a"),
            r"\| `b` \| 61\.0 \| 61 \| \+20\.9 \[\+20\.\d, \+21\.\d\] \| <0\.001 \| 20／0／0 \|",
        )


if __name__ == "__main__":
    unittest.main()
