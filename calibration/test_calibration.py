"""Synthetic timing, inventory and service calibration tests."""

import unittest
from dataclasses import replace
from fractions import Fraction

import numpy as np

from calibration import Arrival, choose, replay, check_feedback
from stocklab.engine import Setting, run
from stocklab.panels import Panel


def synthetic():
    rng = np.random.default_rng(1701)
    x = rng.integers(1, 9, (6, 44))
    x[0, 33:37] += 20
    x[1, 39:] += 10
    return Panel(
        "uk", tuple("abcdef"), x, np.repeat(np.arange(3), 2), np.arange(44), 26, 32, 8
    )


class TestRule(unittest.TestCase):
    def test_arrival_denominator_and_rounding(self):
        # Three single-unit misses and a large fully served week yield +3 points.
        past = [Arrival(i, i + 1, 24, 24, 0, 1) for i in range(4)]
        past[-1] = replace(past[-1], served=97, units=97)
        self.assertEqual(choose(5, 1, past).request, 73)
        past[-1] = replace(past[-1], served=117, units=117)
        d = choose(5, 1, past)
        self.assertEqual(d.correction, Fraction(5, 2))
        self.assertEqual(d.request, 72)

    def test_bounds_and_missing_inputs(self):
        past = [Arrival(i, i + 1, 24, 24, 0, 1) for i in range(4)]
        self.assertEqual(choose(5, 1, past).request, 85)
        low = [replace(a, projected_served=0, served=1) for a in past]
        self.assertEqual(choose(5, 1, low).request, 55)
        for event in (
            replace(past[2], units=0),
            replace(past[2], projected_served=0, projected_units=0),
        ):
            past[2] = event
            d = choose(5, 1, past)
            self.assertEqual(d.request, 70)
            self.assertEqual(d.mode, "missing_denominator")

    def test_reject_bad_dates_and_censored_input(self):
        past = [Arrival(i, i + 1, 24, 24, 0, 1) for i in range(4)]
        for bad in (
            past[:-1],
            past + past[-1:],
            past[::-1],
            past[:-1] + [replace(past[-1], arrived=5)],
            past[:-1] + [replace(past[-1], issued=4)],
        ):
            with self.assertRaises(ValueError):
                choose(5, 1, bad)
        with self.assertRaises(ValueError):
            replay(synthetic(), Setting(feedback="fulfilled"))

    def test_all_leads_and_fixed_benchmarks(self):
        panel = synthetic()
        for lead in (0, 1, 2):
            cfg = Setting(lead=lead)
            book, decisions, log = replay(panel, cfg)
            check_feedback(panel, cfg, book, decisions, log)
            controls = run(panel, "evaluation", cfg, names=("floor70", "floor85"))
            for floor in (70, 85):
                reference = controls[f"floor{floor}"]
                fixed, _, _ = replay(panel, cfg, fixed=floor)
                for attr in ("order", "received", "filled", "end"):
                    np.testing.assert_array_equal(
                        getattr(reference, attr), getattr(fixed, attr)
                    )
            early = lead + 4
            np.testing.assert_array_equal(
                book.order[:, :early], controls["floor70"].order[:, :early]
            )
            self.assertTrue(
                all(d.request == 70 and d.mode == "opening" for d in decisions[:early])
            )
            self.assertEqual(decisions[early].mode, "active")
            self.assertTrue(any(d.request != 70 for d in decisions[early:]))
            for t in range(early, len(decisions)):
                self.assertEqual(decisions[t].last_order, t - lead - 1)
                self.assertEqual(decisions[t].last_arrival, t - 1)

    def test_current_and_future_requests_cannot_change_issued_orders(self):
        panel = synthetic()
        for lead in (0, 1, 2):
            cfg = Setting(lead=lead)
            base, decisions, _ = replay(panel, cfg)
            for t in range(len(decisions)):
                x = panel.x.copy()
                x[:, 32 + t :] = 3 * x[:, 32 + t :] + 40
                changed, alt, _ = replay(replace(panel, x=x), cfg)
                self.assertEqual(decisions[: t + 1], alt[: t + 1])
                np.testing.assert_array_equal(
                    base.order[:, : t + 1], changed.order[:, : t + 1]
                )
                np.testing.assert_array_equal(base.end[:, :t], changed.end[:, :t])

    def test_zero_capacity_uses_attainable_projection(self):
        panel = synthetic()
        panel = replace(panel, x=np.full_like(panel.x, 4))
        cfg = Setting(percent=1)
        book, decisions, log = replay(panel, cfg)
        check_feedback(panel, cfg, book, decisions, log)
        self.assertFalse(book.order.any())
        self.assertTrue(all(p.applied == 0 for p in book.plans[:-1]))
        self.assertTrue(all(a.projected_served == a.served == 0 for a in log))
        self.assertTrue(all(d.request == 70 for d in decisions))
        self.assertEqual(decisions[5].correction, 0)

    def test_zero_demand_and_recovery(self):
        panel = synthetic()
        panel.x[:2, 33] = 0
        book, decisions, log = replay(panel)
        check_feedback(panel, Setting(), book, decisions, log)
        self.assertEqual(decisions[5].mode, "missing_denominator")
        self.assertEqual(decisions[6].mode, "active")
        panel.x[:2] = 0
        book, decisions, log = replay(panel)
        check_feedback(panel, Setting(), book, decisions, log)
        self.assertTrue(all(d.request == 70 for d in decisions))


if __name__ == "__main__":
    unittest.main()
