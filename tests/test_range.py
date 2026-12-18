"""Small exact range and time-order challenges."""

import unittest

import numpy as np

from stocklab.range_study import METHODS, full_range, simulate, protected


def ample_targets(x, lead, ratio):
    return {m: np.full(len(x), 9, dtype=np.int64) for m in METHODS}


class RangeStudy(unittest.TestCase):
    def setUp(self):
        self.x = np.zeros((5, 19), np.int64)
        self.x[0] = 100
        self.x[1, 9:] = 4
        self.x[2, 12:] = 4
        self.x[3, 13:] = 4
        self.x[4, 15:] = 4

    def test_timing(self):
        books, limits = simulate(self.x, 8, 12, ample_targets)
        self.assertTrue(all(c == 100 for c in limits["original"]))
        self.assertTrue(all(c > 100 for c in limits["expanded"]))
        for (c, r, _), b in books.items():
            self.assertFalse(b.received[1:, 0].any())
            self.assertFalse(b.order[:, -1].any())
            if r == "frozen":
                self.assertFalse(b.filled[1:].any())
            if r == "once":
                self.assertEqual(4, b.filled[1, 1])
                self.assertFalse(b.filled[2:].any())
            if r == "rolling":
                for i, first in ((2, 0), (3, 1), (4, 3)):
                    self.assertFalse(b.order[i, : first + 1].any())
                    self.assertEqual(9, b.order[i, first + 1])
                    self.assertFalse(b.filled[i, : first + 2].any())
                    self.assertEqual(4, b.filled[i, first + 2])

    def test_added_rows_cannot_affect_earlier_forecasts(self):
        x = np.tile(self.x, (1, 3))
        x[1:, :43] = 0
        x[1, 41:] = 7
        a, _ = simulate(x, 27, 39)
        y = np.vstack((x, np.zeros((4, x.shape[1]), np.int64)))
        y[-4:, 45:] = 3000
        y[2:, 45:] += 2
        b, _ = simulate(y, 27, 39)
        for k in a:
            np.testing.assert_array_equal(a[k].order[:, :7], b[k].order[: len(x), :7])
            self.assertFalse(b[k].order[len(x) :, :7].any())

    def test_reserved_orders(self):
        books, caps = simulate(self.x, 8, 12, ample_targets)
        old = books["original", "frozen", "pooled"]
        guard = protected(self.x, 8, 12, old, caps["original"], ample_targets)
        self.assertGreater(guard.filled[1:].sum(), 0)
        self.assertFalse(guard.order[2:, 0].any())
        old.filled[0, 1] -= 1
        with self.assertRaisesRegex(ArithmeticError, "trajectory"):
            protected(self.x, 8, 12, old, caps["original"], ample_targets)

    def test_volume(self):
        for name, total, original in (("uk", 2629859, 1946106), ("export", 542422, 371421)):
            x, t, s = full_range(name)
            self.assertEqual(int(x[:, s:].sum()), total)
            self.assertEqual(int(x[x[:, :t].any(axis=1), s:].sum()), original)


if __name__ == "__main__":
    unittest.main()
