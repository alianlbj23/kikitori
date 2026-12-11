"""匈牙利演算法：和暴力法比較最佳配對的總成本。"""

import itertools
import random
import unittest

import numpy as np

from kikitori.speakers.hungarian import min_cost_matching


def brute_force(cost: np.ndarray) -> float:
    rows, cols = cost.shape
    if rows <= cols:
        return min(
            sum(cost[r, c] for r, c in enumerate(chosen))
            for chosen in itertools.permutations(range(cols), rows)
        )
    return min(
        sum(cost[r, c] for c, r in enumerate(chosen))
        for chosen in itertools.permutations(range(rows), cols)
    )


class MinCostMatchingTest(unittest.TestCase):
    def test_matches_brute_force_on_random_matrices(self) -> None:
        rng = random.Random(4)
        for _ in range(300):
            rows, cols = rng.randint(1, 7), rng.randint(1, 7)
            cost = np.array(
                [[rng.uniform(-1, 1) for _ in range(cols)] for _ in range(rows)]
            )
            pairs = min_cost_matching(cost)
            self.assertEqual(len(pairs), min(rows, cols))
            self.assertEqual(len({r for r, _ in pairs}), len(pairs))
            self.assertEqual(len({c for _, c in pairs}), len(pairs))
            total = sum(cost[r, c] for r, c in pairs)
            self.assertAlmostEqual(total, brute_force(cost), places=9)

    def test_ties_and_integer_costs(self) -> None:
        cost = np.array([[1, 1, 1], [1, 0, 1], [1, 1, 1]], dtype=np.int64)
        pairs = min_cost_matching(cost)
        self.assertIn((1, 1), pairs)
        self.assertEqual(sum(cost[r, c] for r, c in pairs), 2)

    def test_pairs_are_sorted_by_row(self) -> None:
        cost = np.array([[0.0, 5.0], [5.0, 0.0], [1.0, 1.0]])
        self.assertEqual(min_cost_matching(cost), [(0, 0), (1, 1)])

    def test_empty(self) -> None:
        self.assertEqual(min_cost_matching(np.zeros((0, 3))), [])
        self.assertEqual(min_cost_matching(np.zeros((2, 0))), [])

    def test_rejects_bad_input(self) -> None:
        with self.assertRaises(ValueError):
            min_cost_matching(np.zeros(3))
        with self.assertRaises(ValueError):
            min_cost_matching(np.array([[0.0, np.nan]]))
        with self.assertRaises(ValueError):
            min_cost_matching(np.array([[0.0, np.inf]]))


if __name__ == "__main__":
    unittest.main()
