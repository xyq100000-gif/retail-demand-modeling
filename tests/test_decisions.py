"""Small exhaustive checks and information-boundary challenges."""

from dataclasses import replace
from itertools import product
import unittest

import numpy as np

from stocklab.dispatch import allocate, apportion, scenarios
from stocklab.carry import carry_order
from stocklab.engine import Setting, run, select, summary
from stocklab.panels import Panel, load


def possibilities(n, cap):
    for r in product(range(cap + 1), repeat=n):
        if sum(r) <= cap:
            yield np.array(r)


def small(seed=318, record=40):
    n = 9
    x = np.random.default_rng(seed).integers(0, 9, (n, record))
    return Panel(
        "tiny", tuple(map(str, range(n))), x, np.arange(n) % 3, np.arange(record), 28, 34, 6
    )


class TestAllocation(unittest.TestCase):
    def test_brute_force_including_relaxation_and_zero_volume(self):
        rng = np.random.default_rng(87)
        for k in range(110):
            n, m, cap = 3, 5, int(rng.integers(0, 6))
            volume = rng.integers(0, 5, (n, m))
            if k % 3 == 0:
                volume[0] = 0
            need = np.maximum(volume - rng.integers(0, 4, (n, m)), 0)
            g = rng.integers(0, 3, n)
            floor = int(rng.choice([0, 60, 80, 90, 100]))
            ratio = int(rng.choice([1, 2, 4, 8]))

            def value(q):
                gap = need - q[:, None]
                cost = np.maximum(gap, 0).sum() * ratio + np.maximum(-gap, 0).sum()
                met = volume - np.maximum(gap, 0)
                floors = [floor]
                for z in range(3):
                    total = volume[g == z].sum()
                    if total:
                        floors.append(int(100 * met[g == z].sum() // total))
                return (-min(floors), int(cost), int(q.sum()))

            expected = min(value(q) for q in possibilities(n, cap))
            result = allocate(need, volume, g, cap, ratio, floor)
            self.assertEqual(value(result.order), expected)
            self.assertEqual(result.applied, -expected[0])

    def test_integer_capacity(self):
        np.testing.assert_equal(apportion([3, 7, 6], 8), [2, 3, 3])
        np.testing.assert_equal(apportion([0, 3, 0], 5), [0, 3, 0])
        np.testing.assert_equal(apportion([5, 3, 1], 4), [2, 1, 1])
        np.testing.assert_equal(apportion([5, 3, 1], 5), [3, 2, 0])
        np.testing.assert_equal(allocate([[1, 1]], [[1, 1]], [0], 1, 2**62).order, [1])

    def test_flat_returns_stop_early(self):
        plan = allocate([[1, 0, 0, 0, 0]], [[1, 0, 0, 0, 0]], [0], 2, 4)
        self.assertEqual(plan.order.tolist(), [0])
        fill = allocate([[1, 0, 0, 0, 0]], [[1, 0, 0, 0, 0]], [0], 2, 4, 1)
        self.assertEqual(fill.order.tolist(), [1])

    def test_no_backorders_in_scenario(self):
        x = np.array([[12, 2, 1], [1, 2, 0]])
        needs, raw = scenarios(x, [2, 10], np.array([[1], [0]]), 2, 1)
        self.assertEqual(needs.tolist(), [[1], [0]])
        self.assertEqual(raw.tolist(), [[1], [0]])

    def test_reject_bad_inputs(self):
        for x in ([1, -1], [1, 0.3], [1, True, 2.2]):
            with self.assertRaises(ValueError):
                apportion(x, 5)
        for c in (-1, 1.2, True):
            with self.assertRaises(ValueError):
                apportion([1, 2], c)
        with self.assertRaises(ValueError):
            allocate([[9]], [[1]], [0], 3, 4)

    def test_carry_exact_against_fifo_paths(self):
        rng = np.random.default_rng(77)
        for lead, span in product((0, 1, 2), (1, 2, 4, 8)):
            n, window, cap = 3, 6, 4
            history = rng.integers(0, 5, (n, window + lead + span - 1))
            stock = rng.integers(0, 5, n)
            pipe = rng.integers(0, 4, (n, max(0, lead - 1)))
            actual = carry_order(history, stock, pipe, cap, lead, 4, span, window)

            def score(q):
                total = 0
                for j in range(window):
                    s = stock.copy()
                    for u in range(lead):
                        s = np.maximum(s - history[:, j + u], 0)
                        if u < lead - 1:
                            s += pipe[:, u]
                    s += q
                    for u in range(span):
                        d = history[:, j + lead + u]
                        if u == 0:
                            total += 4 * np.maximum(d - s, 0).sum()
                        s = np.maximum(s - d, 0)
                        total += s.sum()
                return (int(total), int(q.sum()))

            self.assertEqual(score(actual), min(score(q) for q in possibilities(n, cap)))


class TestInformation(unittest.TestCase):
    def test_prefix_perturbation(self):
        base = small()
        changed = base.x.copy()
        changed[:, 30:] = 1000
        for lag, feedback in product((0, 1, 2), ("recorded", "fulfilled", "clipped")):
            setting = Setting(lead=lag, feedback=feedback)
            a = run(base, "development", setting)
            b = run(replace(base, x=changed), "development", setting)
            self.assertGreaterEqual(len(a), 23)
            for key in a:
                np.testing.assert_equal(a[key].order[:, :3], b[key].order[:, :3])
                np.testing.assert_equal(a[key].end[:, :2], b[key].end[:, :2])
                np.testing.assert_equal(a[key].received[:, :3], b[key].received[:, :3])

    def test_multiple_leads_and_zero_cap(self):
        p = small()
        for lag in (0, 1, 2):
            book = run(p, "evaluation", Setting(lead=lag), ["path12"])["path12"]
            np.testing.assert_equal(book.order[:, : 6 - lag], book.received[:, lag:])
        nothing = replace(p, x=p.x * 0)
        book = run(nothing, "evaluation", Setting(), ["emp12"])["emp12"]
        row = summary(nothing, "evaluation", Setting(), "emp12", book)
        self.assertIsNone(row["fill"])
        self.assertEqual(row["cap_hits"], 0)
        with self.assertRaises(ValueError):
            select([row])
        row.update(panel="uk", stage="development")
        self.assertFalse(select([row])["service_feasible"])

    def test_development_prefix_only(self):
        for label, size in (("uk", 76), ("weekly", 40)):
            p = load(label, development_only=True)
            self.assertEqual(p.x.shape[1], size)
            with self.assertRaises(ValueError):
                p.period("evaluation")


if __name__ == "__main__":
    unittest.main()
