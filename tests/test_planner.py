import tempfile
import unittest
from pathlib import Path
import numpy as np

from stocklab.panels import Panel, load
from stocklab.planner import opening_state, propose


class PlannerTest(unittest.TestCase):
    def setUp(self):
        self.panel = Panel(
            "small", ("aa", "bb", "cc"), np.ones((3, 40), dtype=int), np.arange(3), np.arange(40), 20, 28, 8
        )

    def test_ceiling_and_floor(self):
        _, small = propose(self.panel, 2, floor=80)
        _, large = propose(self.panel, 3, floor=80)
        self.assertEqual(small["applied_floor"], 0)
        self.assertEqual(large["applied_floor"], 80)
        self.assertEqual(large["ordered"], 3)

    def test_real_matrix_dry_run(self):
        data = load("uk")
        rows, info = propose(data, 26000, lead=2)
        self.assertEqual(len(rows), 4013)
        self.assertLessEqual(sum(r["order"] for r in rows), 26000)
        self.assertTrue(info["unobserved"])

    def test_external_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "stock.csv"
            p.write_text("product,available,due_1\ncc,0,4\naa,1,2\nbb,3,5\n", encoding="utf8")
            a, b = opening_state(self.panel, 2, p)
            self.assertEqual(a.tolist(), [1, 3, 0])
            self.assertEqual(b[:, 0].tolist(), [2, 5, 4])
            for s in [
                "bb,1\ncc,2\n",
                "aa,1\naa,1\ncc,2\n",
                "aa,2\nbb,-1\ncc,0\n",
                "aa,1\nbb,2\nzz,1\n",
            ]:
                p.write_text("product,available\n" + s, encoding="utf8")
                with self.assertRaises(ValueError):
                    opening_state(self.panel, 1, p)
