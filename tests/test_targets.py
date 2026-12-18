"""Checks on artificial prefixes, including independent scalar reconstructions."""

import math
import unittest

import numpy as np
from scipy.special import pdtr

from stocklab.targets import _features, _replay, _seasonal_volume, _tsb_mean, targets

EXPECTED = {
    "mean4",
    "mean24",
    "emp12",
    "emp26",
    "poisson",
    "nb12",
    "tsb",
    "tsb75",
    "season_tsb",
    "season_trim",
    "pooled",
    "lost_sales",
}


def scalar_replay(row, h, ratio, pooled, q12, q26):
    """Physical order and delivery events for a constant target."""
    choices = {0, q12, q26}
    for factor in (0.5, 0.7, 0.85, 1.0, 1.2, 1.5):
        choices.add(math.floor(pooled * factor + 0.5))
    lead = h - 1

    def cost(target):
        stock = target
        arrivals = {}
        total = 0.0
        for t, demand in enumerate(row[-26:]):
            stock += arrivals.get(t, 0)
            sold = min(demand, stock)
            stock -= sold
            # A sale generates a replacement at the next order review.
            arrivals[t + 1 + lead] = sold
            if t >= lead:
                total = 0.93 * total + ratio * (demand - sold) + stock
        return total

    return min(choices, key=lambda s: (cost(s), s))


class TargetTests(unittest.TestCase):
    def setUp(self):
        rng = np.random.default_rng(195)
        self.matrix = rng.poisson(3, (80, 64))
        self.matrix[rng.random(self.matrix.shape) < 0.35] = 0

    def test_input_is_read_only_and_repeatable(self):
        x = self.matrix.copy()
        x.flags.writeable = False
        a = targets(x, 1, 4)
        b = targets(x, 1, 4)
        self.assertEqual(set(a), EXPECTED)
        for key in a:
            self.assertEqual(a[key].shape, (len(x),))
            self.assertEqual(a[key].dtype, np.dtype("int64"))
            self.assertTrue((a[key] >= 0).all())
            np.testing.assert_array_equal(a[key], b[key])
        np.testing.assert_array_equal(x, self.matrix)

    def test_small_and_all_zero_histories(self):
        for n in (1, 3, 100):
            for lead in (0, 1, 2):
                values = targets(np.zeros((n, 20)), lead, 8)
                for v in values.values():
                    np.testing.assert_array_equal(v, np.zeros(n))

    def test_constant_rate(self):
        for lead in (0, 1, 2):
            out = targets(np.full((8, 55), 6), lead, 4)
            for key in (
                "emp12",
                "emp26",
                "mean4",
                "mean24",
                "tsb",
                "pooled",
                "lost_sales",
            ):
                np.testing.assert_array_equal(out[key], np.full(8, 6 * (lead + 1)))
            for key in ("season_tsb", "season_trim", "tsb75"):
                np.testing.assert_array_equal(
                    out[key], np.full(8, math.floor(0.75 * 6 * (lead + 1) + 0.5))
                )
            np.testing.assert_array_equal(out["poisson"], out["nb12"])

    def test_empirical_lower_endpoint_and_poisson_quantiles(self):
        for lead in (0, 1, 2):
            x = self.matrix[:6, :25]
            h = lead + 1
            for ratio in (2, 4, 8):
                p = ratio / (1 + ratio)
                out = targets(x, lead, ratio)
                for i, row in enumerate(x):
                    sums = [sum(row[j : j + h]) for j in range(len(row) - h + 1)]
                    for n in (12, 26):
                        ordered = sorted(sums[-n:])
                        q = ordered[math.ceil(p * len(ordered)) - 1]
                        self.assertEqual(out["emp" + str(n)][i], q)
                    rate = h * row[-12:].mean()
                    value = out["poisson"][i]
                    self.assertGreaterEqual(pdtr(value, rate), p)
                    if value:
                        self.assertLess(pdtr(value - 1, rate), p)

    def test_half_up_and_empirical_tie(self):
        row = np.arange(1, 21)[None, :]
        out = targets(row, 0, 2)
        self.assertEqual(out["mean4"][0], 19)
        self.assertEqual(out["mean24"][0], 11)
        # Twelve observations 9 through 20, with n * tau = 8.
        self.assertEqual(out["emp12"][0], 16)

    def test_smoothing_after_first_nonzero(self):
        x = np.zeros((1, 20))
        x[0, 6] = 10
        x[0, 17] = 25
        occurrence = (0.15 * 0.85**11 + 0.15) * 0.85**2
        self.assertAlmostEqual(_tsb_mean(x)[0], occurrence * 13)

    def test_historical_feature_slots_use_only_prior_values(self):
        x = self.matrix[:7].astype(float)
        h = 3
        denominator, bins, response = _features(x, h)
        origins = list(range(x.shape[1] - h - 11, x.shape[1] - h + 1)) + [x.shape[1]]
        for j, t in enumerate(origins):
            mean = x[:, t - 12 : t].mean(axis=1)
            short = x[:, t - 4 : t].mean(axis=1)
            np.testing.assert_allclose(
                denominator[:, j], h * (0.65 * mean + 0.35 * short) + 0.5
            )
            if j < len(origins) - 1:
                np.testing.assert_array_equal(
                    response[:, j], x[:, t : t + h].sum(axis=1)
                )
                altered = x.copy()
                altered[:, t:] = 20_000
                new_d, new_b, _ = _features(altered, h)
                np.testing.assert_array_equal(
                    new_d[:, : j + 1], denominator[:, : j + 1]
                )
                np.testing.assert_array_equal(new_b[:, : j + 1], bins[:, : j + 1])

    def test_replay_matches_physical_deliveries(self):
        x = self.matrix[:8, :32].astype(float)
        pool = np.arange(1, 9) * 1.3
        empirical = np.arange(8)
        for h in (1, 2, 3):
            answer = _replay(x, h, 4, pool, empirical, empirical + 2)
            independent = [
                scalar_replay(row, h, 4, pool[i], i, i + 2) for i, row in enumerate(x)
            ]
            np.testing.assert_array_equal(answer, independent)

    def test_cycle_and_trailing_fallback(self):
        x = np.full((2, 51), 10)
        x[:, :2] = [4, 6]
        expected = 0.65 * 10 + 0.35 * 20
        self.assertAlmostEqual(_seasonal_volume(x, 2), expected)
        self.assertAlmostEqual(
            _seasonal_volume(np.insert(x, 3, 0, axis=1), 2), expected
        )
        self.assertEqual(_seasonal_volume(x[:, :50], 2), 20)

    def test_permutation_equivariance(self):
        idx = np.random.default_rng(941).permutation(len(self.matrix))
        a = targets(self.matrix, 2, 4)
        b = targets(self.matrix[idx], 2, 4)
        for key in a:
            np.testing.assert_array_equal(a[key][idx], b[key])

    def test_invalid_inputs(self):
        for x in (
            np.ones(20),
            np.ones((3, 19)),
            np.zeros((0, 20)),
            np.full((1, 20), 0.5),
            np.full((1, 20), -1),
            np.full((1, 20), np.nan),
            np.full((1, 20), np.inf),
        ):
            with self.assertRaises(ValueError):
                targets(x, 1, 4)
        for lag, ratio in [
            (-1, 4),
            (1.5, 4),
            (True, 4),
            (64, 4),
            (1, 0),
            (1, np.inf),
            (1, np.nan),
            (1, False),
        ]:
            with self.assertRaises(ValueError):
                targets(self.matrix, lag, ratio)


if __name__ == "__main__":
    unittest.main()
