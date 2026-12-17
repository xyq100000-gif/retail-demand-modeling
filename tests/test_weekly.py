"""Public matrix, chronological guards, count conventions and order actions."""

import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd
from threadpoolctl import threadpool_limits

from retail_lab.data import ROOT, weekly
from retail_lab.orders import (
    features,
    prediction_options,
    simulate,
    percentile,
    next_period,
    choose,
    POLICIES,
    RATIOS,
    public_study,
)


class TestWeekly(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mat = weekly(ROOT / "data/public_weekly.csv")
        cls.small = cls.mat.iloc[:42, :32]

    def test_public_shape_and_explicit_zeros(self):
        self.assertEqual(self.mat.shape, (811, 52))
        self.assertEqual(int((self.mat == 0).sum().sum()), 11899)
        self.assertEqual(int(self.mat.iloc[:, 40:].sum().sum()), 83401)

    def test_ignored_columns_and_bad_products(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "matrix.csv"
            test = self.mat.iloc[:3].reset_index()
            augmented = test.assign(Max=1e10, normalised=0.4)
            augmented.iloc[::-1].to_csv(path, index=False)
            pd.testing.assert_frame_equal(weekly(path), self.mat.iloc[:3], check_dtype=False)
            for bad in (
                test.assign(Product_Code="SAME"),
                test.assign(W0=-1),
                test.assign(W3=1.2),
                test.assign(W4=np.nan),
                test.assign(Product_Code=[" =42", "X", "Y"]),
                test.drop(columns=["W50"]),
            ):
                bad.to_csv(path, index=False)
                with self.assertRaises(ValueError):
                    weekly(path)
            with self.assertRaisesRegex(ValueError, "fingerprint"):
                public_study(path, tmp)

    def test_empirical_p75_is_smallest_integer_optimum(self):
        y = np.array([[0, 1, 1, 2, 2, 3, 3, 7, 7, 10, 11, 12]])
        q = percentile(y, 0.75)
        actions = np.arange(15)
        d = actions[:, None] - y
        loss = np.maximum(-3 * d, d).sum(axis=1)
        self.assertEqual(q[0], 7)
        np.testing.assert_array_equal(actions[loss == loss.min()], [7, 8, 9, 10])

    def test_sql_exact_boundaries(self):
        hist = features(self.small)
        self.assertNotIn("units", hist)
        self.assertTrue(hist[hist.week == 0].prev.isna().all())
        for w in (1, 4, 12, 28, 31):
            values = self.small.to_numpy()[:, :w]
            f = hist[hist.week == w]
            np.testing.assert_array_equal(f.prev, values[:, -1])
            np.testing.assert_array_equal(f.mean4, values[:, -4:].mean(axis=1))
            np.testing.assert_array_equal(f.mean12, values[:, -12:].mean(axis=1))
            np.testing.assert_array_equal(f.past_mean, values.mean(axis=1))
            np.testing.assert_array_equal(f.zeros12, (values[:, -12:] == 0).sum(axis=1))
            np.testing.assert_array_equal(f.second12, (values[:, -12:] ** 2).mean(axis=1))

    def test_current_and_future_outcomes_do_not_change_any_action(self):
        cut = 28
        changed = self.small.copy()
        changed.iloc[:, cut:] += 1000
        original = simulate(self.small, [cut], list(POLICIES), RATIOS)
        alternative = simulate(changed, [cut], list(POLICIES), RATIOS)
        cols = ["item", "policy", "ratio", "mu", "band", "q"]
        pd.testing.assert_frame_equal(original[cols], alternative[cols], check_exact=True)
        self.assertFalse(original.actual.equals(alternative.actual))
        self.assertTrue((original.groupby(["policy", "item"]).q.diff().dropna() >= 0).all())
        self.assertTrue((original.q >= 0).all())
        with self.assertRaises(ValueError):
            prediction_options(self.small.to_numpy(), features(self.small), cut, ["boost"])

    def test_plan_exactly_reproduces_hidden_week(self):
        t = 30
        planned = next_period(self.small.iloc[:, :t])
        truth = simulate(self.small, [t], ["boost_blend"], RATIOS)
        for ratio in RATIOS:
            ref = truth[truth.ratio == ratio]
            np.testing.assert_array_equal(planned.item, ref.item)
            np.testing.assert_array_equal(planned["mean"], ref.mu)
            np.testing.assert_array_equal(planned[f"q_{ratio}"], ref.q)
        with self.assertRaises(ValueError):
            next_period(self.small.iloc[:, :12])

    def test_selection_rule_boundaries(self):
        s = pd.DataFrame(
            dict(policy=["boost_blend", "boost", "mean4"], ratio=[3, 3, 1], loss=[32611, 32778, 1])
        )
        self.assertEqual(choose(s), "boost_blend")
        s.loc[1, "loss"] = 32774
        self.assertEqual(choose(s), "boost")


if __name__ == "__main__":
    with threadpool_limits(limits=1):
        unittest.main()
