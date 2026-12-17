"""Offline checks on the distributed tables. No private rows required."""

import unittest
import json
import numpy as np
import pandas as pd

from retail_lab.data import digest, ROOT
from retail_lab.models import MODELS
from retail_lab.orders import choose
from retail_lab.capacity import queue, with_band_totals, take, activity

BASE = ROOT / "reports"


def table(rel):
    return pd.read_csv(BASE / rel)


def data(rel):
    return json.loads((ROOT / rel).read_text(encoding="utf8"))


class TestRelease(unittest.TestCase):
    def test_source_and_output_fingerprints(self):
        for mode in ["public", "sample", "archive"]:
            run = data(f"reports/{mode}/run.json")
            for file, key in run["source_sha256"].items():
                self.assertEqual(digest(ROOT / file), key, file)
            for file, key in run["output_sha256"].items():
                self.assertEqual(digest(BASE / mode / file), key, file)
        self.assertEqual(digest(ROOT / "retail_lab/peer.py"), data("docs/peer_lock.json")["sha256"])
        self.assertEqual(
            digest(ROOT / "data/public_weekly.csv"), data("docs/public_lock.json")["input_sha256"]
        )

    def test_selection_record(self):
        public = data("docs/public_lock.json")
        dev = table("public/development.csv")
        self.assertEqual(choose(dev), public["selected"])
        self.assertEqual(dict(zip(dev.policy, dev.loss)), public["development_primary_losses"])
        panel = data("docs/sample_lock.json")
        for code, spec in panel["candidates"].items():
            self.assertEqual(MODELS[code].config(), spec)
        dev = table("sample/development.csv")
        self.assertEqual(len(dev), 34)
        for key in ("history", "conditional"):
            err = dev.loc[dev.track == key].set_index("model").mean_rmse
            self.assertLessEqual(err[panel[key]], 1.01 * err.min())

    def test_losses_by_policy_ratio_and_week(self):
        summary = table("public/summary.csv").set_index(["ratio", "policy"]).sort_index()
        self.assertEqual(len(summary), 75)
        self.assertTrue(summary.n.eq(9732).all())
        for part, n in [("weekly", 900), ("bands", 225)]:
            rows = table(f"public/{part}.csv")
            self.assertEqual(len(rows), n)
            keys = ["planned", "actual", "short", "excess", "n", "loss"]
            pd.testing.assert_frame_equal(
                rows.groupby(["ratio", "policy"])[keys].sum(), summary[keys]
            )
            self.assertTrue((rows.loss == rows.short * rows.ratio + rows.excess).all())
            self.assertTrue((rows.planned - rows.actual == rows.excess - rows.short).all())
        primary = summary.loc[3].sort_values("loss")
        self.assertEqual(primary.loc["boost_blend", "loss"], 35629)
        self.assertEqual(primary.index[2], "boost_blend")
        self.assertEqual(primary.loc["emp12", "loss"], 38739)
        tie = table("public/tie_checks.csv").groupby("convention").total_loss.sum()
        self.assertEqual(tie.to_dict(), {"lower": 38739, "mid_half_up": 37018, "upper": 37094})

    def test_capacity_and_group_conservation(self):
        week = table("public/capacity_weeks.csv")
        self.assertTrue((week.planned <= week.capacity).all())
        costs = week.pivot(index=["percent", "week"], columns="method", values="model_loss")
        self.assertTrue((costs.poisson <= costs.min(axis=1) + 1e-7).all())
        groups = table("public/capacity_band_weeks.csv")
        q = groups.pivot(index=["week", "percent", "band"], columns="method", values="planned")
        np.testing.assert_array_equal(q.proportional, q.within_band)
        self.assertEqual(
            groups.query("percent==100").groupby("method").loss.sum().to_dict(),
            {"within_band": 44069, "poisson": 43189, "proportional": 44017},
        )

    def test_plan_is_an_unscored_integer_example(self):
        plan = table("public/capacity_group_example.csv")
        self.assertTrue(plan.target_week.eq(52).all())
        self.assertEqual(len(plan), 811)
        self.assertNotIn("actual", plan)
        self.assertEqual(plan.unconstrained.sum(), 8212)
        self.assertEqual(plan.allocated.sum(), 7161)
        bands = activity(table("public/next_period.csv").previous_12_mean.to_numpy())
        ids = queue(plan["mean"].to_numpy(), 3)
        np.testing.assert_array_equal(take(ids, 811, 7161), plan.allocated)
        np.testing.assert_array_equal(
            with_band_totals(ids, bands, plan.proportional.to_numpy()), plan.within_band
        )

    def test_archive_support_and_legacy_bridge(self):
        source = data("reports/archive/provenance.json")
        self.assertEqual(source["matched_keys"], 9996)
        self.assertEqual(sum(source["mismatches_by_field"].values()), 0)
        self.assertEqual(source["archive_test_rows"], 16763)
        panel = data("reports/sample/panel_audit.json")
        self.assertEqual(panel["zeros"], 0)
        self.assertEqual((panel["exact_week_lag"], panel["prior_eligible"]), (878, 9952))
        old = table("evidence/stage2_model_summary.csv")
        recent = table("sample/summary.csv").set_index(["period", "model"])
        for model in ("M3", "M4", "M5"):
            row = old.loc[old.model.str.startswith(model)].iloc[0]
            self.assertAlmostEqual(
                recent.loc[("legacy_bridge", model), "mean_rmse"], row.rolling_mean_rmse, places=5
            )
            self.assertAlmostEqual(
                recent.loc[("replay", model), "mean_rmse"], row.holdout_rmse, places=5
            )
        depth = table("archive/history_depth.csv").set_index(["period", "model"])
        for block, period in [("W97-132", "later"), ("W133-156", "replay")]:
            self.assertAlmostEqual(
                recent.loc[(period, "H0"), "pooled_rmse"], depth.loc[(block, "A"), "rmse"], places=8
            )
