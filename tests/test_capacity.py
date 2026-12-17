"""Numerically verify the integer allocation by exhaustive search on tiny panels."""

import itertools
import unittest
import numpy as np
from scipy.stats import poisson

from retail_lab.capacity import queue, take, proportional, expected_loss


def feasible(n, limit):
    return np.array([v for v in itertools.product(range(limit + 1), repeat=n) if sum(v) <= limit])


class TestCapacity(unittest.TestCase):
    def test_poisson_expected_loss_and_discrete_optimality(self):
        grid = np.arange(70)
        for mu in [np.array([0.0, 0.5, 2.1]), np.array([2.0, 2.0, 4.5]), np.array([0.1, 0.1, 1.3])]:
            prob = poisson.pmf(grid, mu[:, None])
            for ratio in (1, 3, 9):
                order = queue(mu, ratio)
                for limit in (0, 1, 2, 3, 5, 7):
                    qty = take(order, len(mu), limit)
                    actions = feasible(len(mu), limit)
                    diff = actions[:, :, None] - grid
                    total = (prob * np.maximum(diff, -ratio * diff)).sum(axis=(1, 2))
                    self.assertAlmostEqual(expected_loss(mu, qty, ratio), total.min(), places=9)
                    self.assertLessEqual(qty.sum(), limit)
                    self.assertTrue((qty >= 0).all())

    def test_empirical_optimality(self):
        history = np.array([[0, 1, 3, 4], [1, 1, 2, 3], [0, 0, 2, 3]])
        for ratio in (1, 2, 3, 9):
            order = queue(None, ratio, history=history)
            for limit in range(8):
                action = take(order, len(history), limit)
                options = feasible(len(history), limit)

                def cost(q):
                    d = q[..., None] - history
                    return np.maximum(d, -ratio * d).sum(axis=(-2, -1))

                self.assertEqual(cost(action), cost(options).min())

    def test_increasing_limit_and_zero_sales(self):
        ids = queue(np.zeros(10), 3)
        np.testing.assert_array_equal(take(ids, 10, 200), np.zeros(10))
        order = queue(np.array([3.0, 3.0, 1.0]), 3)
        self.assertEqual(list(order[:2]), [0, 1])
        path = np.stack([take(order, 3, i) for i in range(len(order) + 3)])
        self.assertTrue((np.diff(path, axis=0) >= 0).all())
        self.assertEqual(path[-1].sum(), len(order))

    def test_largest_remainder(self):
        np.testing.assert_array_equal(proportional([1, 1, 1], 2), [1, 1, 0])
        np.testing.assert_array_equal(proportional([2, 4, 6], 6), [1, 2, 3])
        np.testing.assert_array_equal(proportional([3, 6, 9], 0), [0, 0, 0])
        np.testing.assert_array_equal(proportional([3, 6, 9], 20), [3, 6, 9])

    def test_invalid_inputs(self):
        for limit in (-1, 1.1, True):
            with self.assertRaises(ValueError):
                take([], 2, limit)
        for mu in ([np.inf], [-1], [np.nan]):
            with self.assertRaises(ValueError):
                queue(mu, 3)
        with self.assertRaises(ValueError):
            queue([1], 0)
        with self.assertRaises(ValueError):
            queue(None, 3, history=[[1, 2.5]])
        with self.assertRaises(ValueError):
            proportional([-1, 1], 2)
