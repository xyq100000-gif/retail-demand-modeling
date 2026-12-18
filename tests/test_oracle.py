"""Independent checks for the hindsight bound. No evaluation records are needed."""

import itertools
import unittest

import numpy as np
from scipy.optimize import linprog

from stocklab.oracle import oracle


def fulfilled_cost(d, opening, orders, lead, ratio):
    # Cumulative net inventory reflected at zero. Each new running deficit
    # records additional lost sales. Older deficits never become backorders.
    receipts = np.concatenate((opening, orders), axis=1)[:, :d.shape[1]]
    net = np.cumsum(receipts - d, axis=1)
    gone = np.maximum.accumulate(np.maximum(0, -net), axis=1)
    assert receipts.shape == d.shape and opening.shape[1] == lead
    return int((net + gone).sum() + ratio * gone[:, -1].sum())


def small_lp(d, opening, caps, lead, ratio):
    """Unpooled item by week network flow with explicit order bounds."""
    n, weeks = d.shape
    size = n * weeks
    equality = np.zeros((size, 3 * size))
    capacity = np.zeros((weeks, 3 * size))
    rhs = -d.astype(float)
    limits = [(0, None)] * size + [(0, int(v)) for v in d.flat]
    for i in range(n):
        for t in range(weeks):
            j = i * weeks + t
            equality[j, j] = 1
            equality[j, j + size] = -1
            if t:
                equality[j, j - 1] = -1
            if t < lead:
                rhs[i, t] += opening[i, t]
            else:
                equality[j, j + 2 * size - lead] = -1
            capacity[t, j + 2 * size] = 1
            limits.append((0, 0) if t + lead >= weeks else (0, None))
    result = linprog(np.repeat([1.0, float(ratio), 0.0], size),
                     A_eq=equality, b_eq=rhs.ravel(), A_ub=capacity, b_ub=caps,
                     bounds=limits, method="highs-ds")
    if not result.success:
        raise ArithmeticError(result.message)
    return result.fun


def enumerate_cost(d, opening, caps, lead, ratio):
    choices = []
    for t, c in enumerate(caps):
        allowed = int(c) if t + lead < len(caps) else 0
        vectors = itertools.product(range(allowed + 1), repeat=len(d))
        choices.append([v for v in vectors if sum(v) <= allowed])
    return min(fulfilled_cost(d, opening, np.asarray(plan).T, lead, ratio)
               for plan in itertools.product(*choices))


class OracleTests(unittest.TestCase):
    def check_witness(self, d, o, c, lead, ratio):
        plan = oracle(d, o, c, lead, ratio)
        self.assertIs(type(plan["cost"]), int)
        q = plan["orders"]
        self.assertEqual(q.shape, d.shape)
        self.assertTrue(np.issubdtype(q.dtype, np.integer))
        self.assertTrue((q >= 0).all() and (q.sum(axis=0) <= c).all())
        if lead:
            self.assertFalse(q[:, -lead:].any())
        self.assertEqual(plan["cost"], fulfilled_cost(d, o, q, lead, ratio))
        self.assertEqual(plan["cost"], plan["holding"] + ratio * plan["lost"])
        # Compute residual requests independently using the no-order prefix path.
        no_orders = np.concatenate((o, np.zeros_like(d)), axis=1)[:, :len(c)]
        balance = np.cumsum(no_orders - d, axis=1)
        lost = np.maximum.accumulate(np.maximum(-balance, 0), axis=1)
        net = np.diff(lost.sum(axis=0), prepend=0)
        fixed = int((balance + lost).sum())
        arrival = np.pad(c, (lead, 0))[:len(c)]
        np.testing.assert_array_equal(plan["residual"], net)
        np.testing.assert_array_equal(plan["arrival_caps"], arrival)
        self.assertEqual(fixed, plan["fixed_holding"])
        p = plan["dual"]
        self.assertEqual(p.shape, c.shape)
        self.assertTrue((p >= 0).all() and (p <= ratio).all() and (np.diff(p) <= 1).all())
        self.assertEqual(plan["cost"], fixed + int(p @ (net - arrival)))
        return plan

    def test_separate_opening_stock_cannot_be_moved_between_items(self):
        d = np.array([[0, 0, 0], [1, 1, 1]])
        plan = self.check_witness(d, np.array([[3], [0]]), np.zeros(3, int), 1, 4)
        self.assertEqual((plan["holding"], plan["lost"], plan["cost"]), (9, 3, 21))

    def test_late_receipts_and_no_backorders(self):
        d = np.array([[0, 4, 1, 2]])
        plan = self.check_witness(d, np.array([[1, 3]]), np.array([0, 2, 99, 99]), 2, 4)
        self.assertEqual(plan["cost"], 5)
        self.assertEqual(plan["orders"].tolist(), [[0, 2, 0, 0]])
        plan = self.check_witness(np.array([[3, 0, 0]]), np.array([[0]]),
                                  np.array([9, 9, 9]), 1, 4)
        self.assertEqual(plan["cost"], 12)
        self.assertEqual(plan["orders"].sum(), 0)

    def test_zero_lead_and_break_even_wait(self):
        d, o, c = np.array([[5, 0, 0, 3]]), np.empty((1, 0), int), np.array([4, 3, 0, 0])
        cheap = self.check_witness(d, o, c, 0, 2)
        dear = self.check_witness(d, o, c, 0, 4)
        self.assertEqual((cheap["cost"], dear["cost"]), (8, 10))
        self.assertEqual((cheap["orders"][0, 1], dear["orders"][0, 1]), (0, 3))

    def test_shorter_window_than_lead(self):
        result = self.check_witness(np.array([[1]]), np.array([[0, 8]]), np.array([20]), 2, 4)
        self.assertEqual(result["cost"], 4)

    def test_tiny_integer_enumeration(self):
        for lead, ratio in itertools.product(range(3), (2, 4, 8)):
            d = np.array([[1, 0, 2, 0], [0, 2, 0, 3]])
            o = np.array([[0, 1], [1, 1]])[:, :lead]
            c = np.array([2, 0, 2, 1])
            plan = self.check_witness(d, o, c, lead, ratio)
            self.assertEqual(plan["cost"], enumerate_cost(d, o, c, lead, ratio))

    def test_independent_linear_programmes(self):
        rng = np.random.default_rng(9053)
        for lead, ratio, _ in itertools.product(range(3), (2, 4, 8), range(4)):
            d = rng.integers(0, 10, size=(3, 7))
            o, c = rng.integers(0, 12, size=(3, lead)), rng.integers(0, 26, size=7)
            plan = self.check_witness(d, o, c, lead, ratio)
            self.assertAlmostEqual(plan["cost"], small_lp(d, o, c, lead, ratio))

    def test_higher_caps_cannot_increase_the_bound(self):
        d, o = np.array([[2, 5, 8], [6, 3, 2]]), np.array([[1], [3]])
        values = [oracle(d, o, np.full(3, cap, int), 1, 4)["cost"] for cap in range(16)]
        self.assertTrue((np.diff(values) <= 0).all())

    def test_invalid_inputs_fail_instead_of_rounding(self):
        d, o, c = np.array([[1, 4]]), np.array([[0]]), np.array([4, 7])
        for args in ((d * 0.5, o, c, 1, 4), (d, o.astype(float), c, 1, 4),
                     (d, o, c + 0.2, 1, 4), (d, o, c, 1.0, 4), (d, o, c, 1, 4.5),
                     (d, o, c, True, 4), (d, o, c, 1, False), (-d, o, c, 1, 4),
                     (d, o, c, 2, 4), (d, o, c[:1], 1, 4), (d, o, -c, 1, 4)):
            with self.assertRaises(ValueError):
                oracle(*args)
        with self.assertRaises(OverflowError):
            oracle(d, o, np.array([2**63, 2], dtype=np.uint64), 1, 4)


if __name__ == "__main__":
    unittest.main()
