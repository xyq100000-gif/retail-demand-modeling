"""The store study can be exercised entirely with artificial data."""

import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd
from threadpoolctl import threadpool_limits

from retail_lab.data import synthetic, panel, audit, KEY, FLAGS, FIELDS
from retail_lab.evaluation import evaluate, scoring_rows, paired_blocks, weekly_errors
from retail_lab.history_depth import _predict, _forecast_block
from retail_lab.models import predict, MODELS


class TestStore(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        cls.path = Path(cls.tmp.name) / "synthetic.csv"
        cls.raw = synthetic()
        cls.raw.to_csv(cls.path, index=False)
        cls.frame = panel(cls.path)
        cls.train = cls.frame[cls.frame.week <= 60]
        cls.test = cls.frame[cls.frame.week.between(61, 72)]
        cls.limit = threadpool_limits(limits=1)
        cls.addClassCleanup(cls.limit.restore_original_limits)

    def test_validation(self):
        raw = self.raw
        tmp = self.path.with_name("malformed.csv")
        for case in (
            pd.concat([raw, raw.iloc[:1]]),
            raw.assign(BASE_PRICE=0),
            raw.assign(PRICE=np.nan),
            raw.assign(DISPLAY=2),
            raw.assign(UNITS=0.4),
            raw.assign(UPC=" "),
            raw[raw.WEEK_END_DATE != 49000 + 7 * 13],
            raw.drop(columns="UNITS"),
            raw.assign(UPC="single_item"),
        ):
            case.to_csv(tmp, index=False)
            with self.assertRaises(ValueError):
                panel(tmp)

    def test_gap_is_measured_in_weeks(self):
        d = self.frame.iloc[:4].copy().assign(week=[1, 2, 4, 10], store="a", item="b")
        a = audit(d)
        self.assertEqual(a["prior_eligible"], 3)
        self.assertEqual(a["exact_week_lag"], 1)
        self.assertEqual(a["median_gap"], 2)
        self.assertEqual(a["median_pair_rows"], 4)

    def test_prediction_interface_guards(self):
        for code in ("H0", "H9", "P9", "M4", "H5"):
            with self.assertRaisesRegex(ValueError, "outcomes"):
                predict(self.train, self.test, code)
            with self.assertRaisesRegex(ValueError, "overlap"):
                predict(self.train, self.train[MODELS[code].inputs], code)
        self.assertEqual(set(MODELS["H9"].inputs), set(KEY))
        self.assertEqual(set(MODELS["D1"].inputs), set(KEY + FLAGS))

    def test_unseen_ids_and_batch_independence(self):
        for code in ("H0", "H9", "P9", "M4", "P4"):
            x = self.test[MODELS[code].inputs].iloc[:20].copy()
            new = x.iloc[:2].assign(item="not_seen", store="new")
            single = predict(self.train, x, code)
            batch = predict(self.train, pd.concat([new, x.iloc[::-1]], ignore_index=True), code)
            np.testing.assert_allclose(single, batch[2:][::-1], rtol=1e-8, atol=1e-8)
            self.assertTrue(np.isfinite(batch).all())
            self.assertTrue((batch >= 0).all())

    def test_history_invariant_to_current_price_and_flags(self):
        raw = self.test.drop(columns="units")
        altered = raw.assign(price=500, base=500, display=0, feature=0, tpr=0, discount=0.95)
        for code in ("H0", "H9"):
            np.testing.assert_array_equal(
                predict(self.train, raw, code), predict(self.train, altered, code)
            )

    def test_baseline_fallbacks(self):
        t = pd.DataFrame(
            {
                "store": ["a", "b", "a"],
                "item": ["1", "1", "2"],
                "week": [1, 2, 1],
                "units": [2, 4, 12],
            }
        )
        q = pd.DataFrame({"store": ["a", "x", "a"], "item": ["1", "1", "3"], "week": [3, 3, 3]})
        for pred in (predict(t, q, "H0"), _predict(t, q, 2)):
            np.testing.assert_array_equal(pred, [2.0, 3.0, 6.0])

    def test_sql_metrics_and_pairing(self):
        scores = scoring_rows(self.train, self.test, ["H0", "H9"])
        result = evaluate(scores)
        a = result.query("model=='H0' and segment=='all'").iloc[0]
        s = scores[scores.model == "H0"]
        delta = s.fitted - s.units
        self.assertAlmostEqual(a.rmse, np.sqrt(np.mean(delta**2)), places=9)
        self.assertAlmostEqual(a.wape, delta.abs().sum() / s.units.sum(), places=9)
        self.assertAlmostEqual(a.bias, delta.sum() / s.units.sum(), places=9)
        self.assertAlmostEqual(result.loc[result.model == "H0", "sse_share"].sum(), 2)
        w = weekly_errors(scores)
        b = paired_blocks(w, "H0", "H0", draws=20)
        self.assertEqual([b[k] for k in ["delta_rmse", "p025", "p975"]], [0.0, 0.0, 0.0])
        with self.assertRaisesRegex(ValueError, "Unmatched"):
            paired_blocks(w.iloc[1:], "H9", "H0", draws=20)

    def test_archive_prefix_cannot_see_future(self):
        d = self.frame.copy()
        d["store"] = d.store.str[1:].astype(int).astype(str)
        d["item"] = d["item"].str[1:].astype(int).astype(str)
        src = d.rename(columns={v: k for k, v in FIELDS.items()})
        q = d.loc[d.week.between(61, 72), KEY]
        before = _forecast_block(d, src, 60, q)
        damaged = src.copy()
        damaged.loc[damaged.week > 60, "UNITS"] = 1000000
        after = _forecast_block(d, damaged, 60, q)
        pd.testing.assert_frame_equal(before[0], after[0])
        np.testing.assert_allclose(before[0]["B"], predict(d[d.week <= 60], q, "H0"))
        self.assertEqual(before[1], before[2])
