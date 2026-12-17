"""Exploratory one-period allocations under a shared integer capacity.

Ordering is by ascending F(j-1), the chance the j-th unit will be surplus.
This is a decreasing marginal gain ordering when the loss ratio is common.
Inputs are in stable product order. Units are interchangeable in capacity only.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.stats import poisson

from .evaluation import save_table

PERCENTAGES = (90, 100, 110)


def _capacity(limit):
    if isinstance(limit, bool) or not isinstance(limit, (int, np.integer)) or limit < 0:
        raise ValueError("Capacity must be a non-negative integer")
    return int(limit)


def _increments(top):
    top = np.asarray(top)
    if top.ndim != 1 or not np.isfinite(top).all() or np.any(top < 0) or np.any(top % 1):
        raise ValueError("The starting plan must be a vector of non-negative integers")
    top = top.astype(np.int64)
    sku = np.repeat(np.arange(len(top)), top)
    before = np.arange(len(sku)) - np.repeat(top.cumsum() - top, top)
    return sku, before


def queue(means, ratio, history=None):
    """Product positions for consecutive useful units, exact under the assumed law."""
    if not np.isfinite(ratio) or ratio <= 0:
        raise ValueError("Supply a positive shortage weight")
    tau = ratio / (ratio + 1.0)
    if history is None:
        m = np.asarray(means, float)
        if m.ndim != 1 or not np.isfinite(m).all() or np.any(m < 0):
            raise ValueError("Require finite nonnegative means")
        top = poisson.ppf(tau, m).astype(int)
        sku, before = _increments(top)
        cdf = poisson.cdf(before, m[sku])
    else:
        h = np.asarray(history)
        if (
            h.ndim != 2
            or not h.shape[1]
            or not np.isfinite(h).all()
            or np.any(h < 0)
            or np.any(h % 1)
        ):
            raise ValueError("Require an integer history matrix")
        size = h.shape[1]
        ix = int(np.ceil(tau * size) - 1)
        top = np.partition(h, ix, axis=1)[:, ix]
        sku, before = _increments(top)
        cdf = np.mean(h[sku] <= before[:, None], axis=1)
    ordering = np.lexsort((sku, before, cdf))
    return sku[ordering]


def take(priorities, n, limit):
    limit = _capacity(limit)
    return np.bincount(priorities[:limit], minlength=n)


def proportional(plan, limit):
    """Largest-remainder rounding. Use positions as the tie break."""
    limit = _capacity(limit)
    q = np.asarray(plan)
    if q.ndim != 1 or (q < 0).any() or not np.isfinite(q).all() or np.any(q % 1):
        raise ValueError("Require integer quantities")
    q = q.astype(int)
    total = int(q.sum())
    if total <= limit:
        return q.copy()
    base, rem = np.divmod(q * limit, total)
    extra = limit - int(base.sum())
    base[np.argsort(-rem, kind="stable")[:extra]] += 1
    return base


def expected_loss(mu, q, ratio):
    """Model-implied expectation from the truncated first Poisson moment."""
    # E[(Y-q)+] = mu P(Y>=q) - q P(Y>=q+1). Excess = q - mu + shortfall.
    short = mu * poisson.sf(q - 1, mu) - q * poisson.sf(q, mu)
    return float(np.sum((ratio + 1) * short + q - mu))


def allocate(tab, ratio, limit):
    """Preserve all rows. Include the uncomplicated proportional comparator."""
    mu = tab["mean"].to_numpy()
    ids = queue(mu, ratio)
    q = tab[f"q_{ratio}"].to_numpy()
    if not np.array_equal(take(ids, len(q), len(ids)), q):
        raise RuntimeError("Marginal order does not reconstruct unconstrained quantities")
    return tab[["item", "target_week", "mean"]].assign(
        ratio=ratio,
        capacity=limit,
        unconstrained=q,
        proportional=proportional(q, limit),
        allocated=take(ids, len(q), limit),
    )


def activity(m):
    return np.where(m < 1, "low", np.where(m < 10, "middle", "high"))


def with_band_totals(priorities, bands, reference):
    """Take the best increments within each group, preserving its reference quota."""
    bands = np.asarray(bands)
    reference = np.asarray(reference)
    if bands.shape != reference.shape or bands.ndim != 1:
        raise ValueError("Mismatched activity groups and quantities")
    qty = np.zeros(len(reference), dtype=int)
    for band in np.unique(bands):
        quota = int(reference[bands == band].sum())
        subset = priorities[bands[priorities] == band]
        if quota > len(subset):
            raise ValueError("Reference exceeds unconstrained demand for a group")
        qty += take(subset, len(qty), quota)
    return qty


def grouped_example(tab, ratio, limit):
    raw = allocate(tab, ratio, limit)
    bands = activity(tab.previous_12_mean.to_numpy())
    priorities = queue(tab["mean"].to_numpy(), ratio)
    qty = with_band_totals(priorities, bands, raw.proportional.to_numpy())
    return raw.assign(band=bands, within_band=qty)


def explore(mat, scored, plan, out, ratio=3):
    """Freezes each week's decisions before reading target-week purchases."""
    rows = []
    band_rows = []
    for week, part in scored.groupby("week"):
        if not np.array_equal(part.item, mat.index) or not np.all(part.ratio == ratio):
            raise ValueError("Mismatched query rows")
        mu = part.mu.to_numpy()
        h = mat.iloc[:, week - 12 : week].to_numpy()
        ranked = queue(mu, ratio)
        empirical = queue(None, ratio, history=h)
        q = part.q.to_numpy()
        if not np.array_equal(take(ranked, len(q), len(ranked)), q):
            raise RuntimeError("Marginal allocation mismatch")
        for pct in PERCENTAGES:
            limit = int(h[:, -4:].sum()) * pct // 400
            strategies = {
                "proportional": proportional(q, limit),
                "poisson": take(ranked, len(q), limit),
                "empirical": take(empirical, len(q), limit),
            }
            bands = activity(h.mean(axis=1))
            grouped = with_band_totals(ranked, bands, strategies["proportional"])
            y = part.actual.to_numpy()
            for key, units in [
                ("proportional", strategies["proportional"]),
                ("poisson", strategies["poisson"]),
                ("within_band", grouped),
            ]:
                for band in ["low", "middle", "high"]:
                    mask = bands == band
                    d = units[mask] - y[mask]
                    band_rows.append(
                        dict(
                            week=week,
                            percent=pct,
                            method=key,
                            band=band,
                            n=int(mask.sum()),
                            ratio=ratio,
                            planned=int(units[mask].sum()),
                            actual=int(y[mask].sum()),
                            short=int(np.maximum(-d, 0).sum()),
                            excess=int(np.maximum(d, 0).sum()),
                            loss=int(np.maximum(-ratio * d, d).sum()),
                            model_loss=expected_loss(mu[mask], units[mask], ratio),
                        )
                    )
            allowed = expected_loss(mu, strategies["poisson"], ratio)
            for name, qty in strategies.items():
                loss = expected_loss(mu, qty, ratio)
                if (qty < 0).any() or qty.sum() > limit or loss < allowed - 1e-6:
                    raise RuntimeError("Invalid constrained solution")
                low = np.maximum(y - qty, 0)
                high = np.maximum(qty - y, 0)
                rows.append(
                    dict(
                        week=week,
                        percent=pct,
                        method=name,
                        capacity=limit,
                        ratio=ratio,
                        planned=int(qty.sum()),
                        actual=int(y.sum()),
                        short=int(low.sum()),
                        excess=int(high.sum()),
                        loss=int(ratio * low.sum() + high.sum()),
                        model_loss=loss,
                    )
                )
    by_band = pd.DataFrame(band_rows)
    save_table(out / "capacity_band_weeks.csv", by_band)
    grouped_total = by_band.groupby(["percent", "method", "band"], as_index=False)[
        ["n", "planned", "actual", "short", "excess", "loss", "model_loss"]
    ].sum()
    save_table(out / "capacity_bands.csv", grouped_total)
    weekly = pd.DataFrame(rows)
    save_table(out / "capacity_weeks.csv", weekly)
    totals = weekly.groupby(["percent", "ratio", "method"], as_index=False)[
        ["capacity", "planned", "actual", "short", "excess", "loss", "model_loss"]
    ].sum()
    save_table(out / "capacity.csv", totals)
    limit = int(mat.iloc[:, -4:].to_numpy().sum()) // 4
    save_table(out / "capacity_example.csv", allocate(plan, ratio, limit))
    save_table(out / "capacity_group_example.csv", grouped_example(plan, ratio, limit))
