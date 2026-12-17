"""Independent post-hoc calculation of fixed activity-group budgets.

Run python scripts/verify_band_caps.py data/public_weekly.csv from the repository root.
This diagnostic uses the public matrix alone. It prints scores without writing files.
"""

import argparse
from fractions import Fraction
from pathlib import Path

import numpy as np
import pandas as pd
from threadpoolctl import threadpool_limits

from verify_capacity import assign, probabilities, scale
from verify_orders import reconstruct


def expected(pmf, q):
    delta = np.arange(pmf.shape[1]) - q[:, None]
    return (pmf * np.maximum(3 * delta, -delta)).sum(axis=1)


def verify(path):
    source = pd.read_csv(path, index_col="Product_Code").sort_index()
    np.testing.assert_array_equal(source.columns, [f"W{j}" for j in range(52)])
    data = source.to_numpy(dtype=int)
    np.testing.assert_array_equal(data, source.to_numpy())
    if len(data) != 811 or not source.index.is_unique or (data < 0).any():
        raise ValueError("Expected the public 811-product matrix")
    records = []
    for week, means, actions in reconstruct(data):
        if week < 40:
            continue
        mu = means["boost_blend"]
        plan = actions[3]["boost_blend"]
        pmf = probabilities(mu)
        cdf = pmf.cumsum(axis=1)
        previous = data[:, week - 12 : week]
        groups = np.digitize(previous.mean(axis=1), [1, 10])
        volume = int(previous[:, -4:].sum())
        rates = [100] if week == 52 else [90, 100, 110]
        caps = {pct: int(Fraction(volume * pct, 400)) for pct in rates}
        plain = {p: scale(plan, c) for p, c in caps.items()}
        pooled = assign(cdf, caps.values(), plan)
        masks = {name: groups == j for j, name in enumerate(["low", "middle", "high"])}
        allocated = {pct: np.zeros_like(plan) for pct in caps}
        for mask in masks.values():
            budgets = {p: int(q[mask].sum()) for p, q in plain.items()}
            limits = assign(cdf[mask], budgets.values(), plan[mask])
            for p, lim in budgets.items():
                allocated[p][mask] = limits[lim]
                np.testing.assert_equal(allocated[p][mask].sum(), lim)
        for p, c in caps.items():
            plans = {
                "poisson": pooled[c],
                "grouped": allocated[p],
                "proportional": plain[p],
            }
            implied = {k: expected(pmf, v) for k, v in plans.items()}
            if implied["poisson"].sum() > implied["grouped"].sum() + 1e-8:
                raise AssertionError("Group constraints improved the model optimum")
            for mask in masks.values():
                if (
                    implied["grouped"][mask].sum()
                    > implied["proportional"][mask].sum() + 1e-8
                ):
                    raise AssertionError("Proportional plan has lower expected loss")
            for q in plans.values():
                np.testing.assert_equal(q.sum(), min(int(plan.sum()), c))
            if week == 52:
                print("W52 group plans, without outcomes")
                for label, mask in masks.items():
                    print(label, {key: int(v[mask].sum()) for key, v in plans.items()})
                print(
                    "W52 expected loss",
                    {k: round(float(v.sum()), 6) for k, v in implied.items()},
                )
                continue
            y = data[:, week]
            for policy, q in plans.items():
                short = (y - q).clip(min=0)
                excess = (q - y).clip(min=0)
                loss = 3 * short + excess
                for label, mask in masks.items():
                    records.append(
                        dict(
                            percent=p,
                            week=week,
                            band=label,
                            method=policy,
                            planned=q[mask].sum(),
                            actual=y[mask].sum(),
                            short=short[mask].sum(),
                            excess=excess[mask].sum(),
                            loss=loss[mask].sum(),
                            model_loss=implied[policy][mask].sum(),
                        )
                    )
    rows = pd.DataFrame(records)
    np.testing.assert_equal(len(rows), 12 * 3 * 3 * 3)
    print("Weekly grouped loss")
    weekly = rows.groupby(["percent", "week", "method"])["loss"].sum().unstack()
    print(weekly.grouped.unstack("percent").to_string())
    print("Weekly wins over pooled Poisson and proportional allocation by capacity")
    print(
        weekly[["poisson", "proportional"]]
        .gt(weekly.grouped, axis=0)
        .groupby(level="percent")
        .sum()
        .to_string()
    )
    print("Combined scores across weeks")
    print(
        rows.drop(columns=["week", "band"])
        .groupby(["percent", "method"])
        .sum()
        .round(7)
        .to_string()
    )
    print("Activity scores across weeks")
    print(
        rows.drop(columns="week")
        .groupby(["percent", "band", "method"])
        .sum()
        .round(7)
        .to_string()
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("matrix", type=Path)
    with threadpool_limits(limits=1):
        verify(parser.parse_args().matrix)
