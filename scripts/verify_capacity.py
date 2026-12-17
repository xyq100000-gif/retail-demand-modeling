"""Recompute the capacity exercise without importing the planning package.

Run python scripts/verify_capacity.py data/public_weekly.csv reports/public
from the repository root. Only the public matrix and three tables are read.
Scores are in hypothetical loss units. W52 has no observed outcome.
"""

import argparse
import heapq
from fractions import Fraction
from pathlib import Path

import numpy as np
import pandas as pd
from threadpoolctl import threadpool_limits

from verify_orders import reconstruct


def probabilities(mu):
    """Generate Poisson probabilities by recurrence and check the finite support."""
    k = np.arange(256)
    factors = np.column_stack((np.exp(-mu), mu[:, None] / k[1:]))
    pmf = np.cumprod(factors, axis=1)
    # For this panel the omitted mass and first moment are below numerical precision.
    np.testing.assert_allclose(pmf.sum(axis=1), 1, rtol=0, atol=1e-13)
    np.testing.assert_allclose(pmf @ k, mu, rtol=0, atol=1e-12)
    return pmf


def assign(cdf, caps, top):
    """Keep only the next unit of each product in a priority queue."""
    q = np.zeros(len(cdf), dtype=int)
    heap = [(row[0], 0, i) for i, row in enumerate(cdf)]
    heapq.heapify(heap)
    plans = {}
    used = 0
    for limit in sorted(set(caps) | {int(top.sum())}):
        while used < limit and heap[0][0] < 0.75:
            _, j, i = heapq.heappop(heap)
            q[i] += 1
            used += 1
            heapq.heappush(heap, (cdf[i, j + 1], j + 1, i))
        plans[limit] = q.copy()
        np.testing.assert_equal(used, min(limit, int(top.sum())))
    np.testing.assert_array_equal(q, top)
    if heap[0][0] < 0.75:
        raise AssertionError("A beneficial unit remains after the full plan")
    return plans


def scale(q, cap):
    """Largest remainders using exact rational shares and stable product order."""
    total = int(q.sum())
    if cap >= total:
        return q.copy()
    shares = [Fraction(int(x) * cap, total) for x in q]
    base = np.array([int(x) for x in shares])
    priority = sorted(range(len(q)), key=lambda i: int(shares[i]) - shares[i])
    base[priority[: cap - int(base.sum())]] += 1
    return base


def compare(file, data, keys):
    ref = pd.read_csv(file).set_index(keys).sort_index()
    actual = pd.DataFrame(data).set_index(keys).sort_index()
    pd.testing.assert_index_equal(ref.index, actual.index)
    pd.testing.assert_index_equal(ref.columns, actual.columns)
    for field in ref:
        tol = 1e-8 if field in ("model_loss", "mean") else 0
        np.testing.assert_allclose(
            actual[field], ref[field], atol=tol, rtol=0, err_msg=f"{file.name} {field}"
        )
    print(f"Verified {file.name} ({len(ref)} records)")


def verify(path, directory):
    panel = pd.read_csv(path, index_col="Product_Code").sort_index()
    np.testing.assert_array_equal(panel.columns, [f"W{i}" for i in range(52)])
    if len(panel) != 811 or not panel.index.is_unique:
        raise ValueError("Expected the public matrix with 811 distinct products")
    raw = panel.to_numpy(dtype=int)
    np.testing.assert_array_equal(raw, panel.to_numpy())
    if np.any(raw < 0):
        raise ValueError("Expected nonnegative counts")
    weekly, by_activity = [], []
    for week, means, orders in reconstruct(raw):
        if week < 40:
            continue
        mu = means["boost_blend"]
        full = orders[3]["boost_blend"]
        prev = raw[:, week - 12 : week]
        volume = int(prev[:, -4:].sum())
        percentages = (100,) if week == 52 else (90, 100, 110)
        caps = {p: int(Fraction(volume * p, 400)) for p in percentages}
        pmf = probabilities(mu)
        poisson = assign(pmf.cumsum(axis=1), caps.values(), full)
        freq = np.array([np.bincount(row, minlength=prev.max() + 1) for row in prev])
        empirical = assign(freq.cumsum(axis=1) / 12, caps.values(), orders[3]["emp12"])
        band = np.digitize(prev.mean(axis=1), [1, 10])
        for pct, cap in caps.items():
            plans = dict(
                poisson=poisson[cap],
                empirical=empirical[cap],
                proportional=scale(full, cap),
            )
            if week == 52:
                example = dict(
                    item=panel.index,
                    target_week=52,
                    mean=mu,
                    ratio=3,
                    capacity=cap,
                    unconstrained=full,
                    proportional=plans["proportional"],
                    allocated=plans["poisson"],
                )
                compare(directory / "capacity_example.csv", example, ["item"])
                continue
            observed = raw[:, week]
            for method, q in plans.items():
                if q.min() < 0 or q.sum() > cap:
                    raise AssertionError("Infeasible decision")
                # Direct enumeration of demand under the same fitted law for all actions.
                diff = np.arange(pmf.shape[1]) - q[:, None]
                implied = (pmf * np.maximum(3 * diff, -diff)).sum(axis=1)
                shortage = (observed - q).clip(min=0)
                surplus = (q - observed).clip(min=0)
                cost = 3 * shortage + surplus
                weekly.append(
                    dict(
                        week=week,
                        percent=pct,
                        method=method,
                        capacity=cap,
                        ratio=3,
                        planned=q.sum(),
                        actual=observed.sum(),
                        short=shortage.sum(),
                        excess=surplus.sum(),
                        loss=cost.sum(),
                        model_loss=implied.sum(),
                    )
                )
                for b, label in enumerate(("low", "middle", "high")):
                    m = band == b
                    by_activity.append(
                        dict(
                            percent=pct,
                            method=method,
                            band=label,
                            planned=q[m].sum(),
                            short=shortage[m].sum(),
                            excess=surplus[m].sum(),
                            loss=cost[m].sum(),
                            model_loss=implied[m].sum(),
                        )
                    )
    df = pd.DataFrame(weekly)
    compare(directory / "capacity_weeks.csv", df, ["week", "percent", "method"])
    groups = ["percent", "ratio", "method"]
    totals = df.drop(columns="week").groupby(groups, as_index=False).sum()
    compare(directory / "capacity.csv", totals, groups)
    for metric in ("loss", "model_loss"):
        gap = df.pivot(index=["percent", "week"], columns="method", values=metric)
        if metric == "model_loss" and (gap.poisson > gap.min(axis=1) + 1e-8).any():
            raise AssertionError("A comparator improved on the Poisson objective")
        wins = (
            gap[["empirical", "proportional"]]
            .gt(gap.poisson, axis=0)
            .groupby(level="percent")
            .sum()
        )
        print(f"Weekly Poisson wins against each comparator by {metric}")
        print(wins.to_string())
    summary = pd.DataFrame(by_activity).groupby(["percent", "band", "method"]).sum()
    print("Poisson minus proportional by prior 12-week mean quantity")
    print("Low is below 1, middle is 1 to under 10, high is 10 or above.")
    delta = summary.xs("poisson", level="method") - summary.xs(
        "proportional", level="method"
    )
    print(delta.round(2).to_string())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("reports", type=Path)
    args = parser.parse_args()
    with threadpool_limits(limits=1):
        verify(args.matrix, args.reports)
