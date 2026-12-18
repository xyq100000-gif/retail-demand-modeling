"""History-only stock-position targets for weekly review."""

from __future__ import annotations

import math
from numbers import Integral, Real

import numpy as np
from scipy.stats import nbinom, poisson


def _rounded(x):
    if not np.isfinite(x).all() or (x < 0).any() or (x >= 2**63).any():
        raise ArithmeticError(
            "An estimated target is outside the nonnegative int64 range"
        )
    return np.floor(x + 0.5).astype(np.int64)


def _prepare(history, lead, ratio):
    a = np.asarray(history)
    if a.ndim != 2 or not len(a) or a.shape[1] < 20 or a.dtype.kind not in "uif":
        raise ValueError(
            "Supply a numeric product by week matrix with at least 20 weeks"
        )
    x = a.astype(float, copy=False)
    if not np.isfinite(x).all() or (x < 0).any() or (x != np.floor(x)).any():
        raise ValueError("Weekly values must be finite nonnegative integer counts")
    if (
        isinstance(lead, bool)
        or not isinstance(lead, Integral)
        or not 0 <= lead < x.shape[1]
    ):
        raise ValueError(
            "Lead must be an integer from zero to one less than history length"
        )
    if (
        isinstance(ratio, bool)
        or not isinstance(ratio, Real)
        or not math.isfinite(ratio)
        or ratio <= 0
    ):
        raise ValueError("The loss ratio must be positive and finite")
    tau = float(ratio) / (1 + float(ratio))
    if not 0 < tau < 1:
        raise ValueError("Loss ratio lies outside the usable numerical range")
    return x, int(lead) + 1, tau


def _sums(x, length):
    cs = np.cumsum(np.pad(x, ((0, 0), (1, 0))), axis=1)
    return cs[:, length:] - cs[:, :-length]


def _quantile(x, tau):
    index = math.ceil(x.shape[1] * tau) - 1
    return np.partition(x, index, axis=1)[:, index]


def _tsb_mean(x, occurrence=0.15, size=0.20):
    """Smoothed occurrence probability and nonzero size, updated separately."""
    p = (x[:, :4] > 0).mean(axis=1)
    z = x[:, :4].sum(axis=1) / np.maximum((x[:, :4] > 0).sum(axis=1), 1)
    for observation in x[:, 4:].T:
        arrived = observation > 0
        p = (1 - occurrence) * p + occurrence * arrived
        z = np.where(
            arrived,
            np.where(z > 0, (1 - size) * z + size * observation, observation),
            z,
        )
    return p * z


def _seasonal_volume(x, h):
    """Project the network's weekly volume using completed periods only.

    The operating clock excludes one empty calendar week per initial year.
    When a completely empty week is retained the cycle is 52 weeks.
    Without a complete cycle only the trailing six-week median is used.
    """
    total = x.sum(axis=0)
    current = float(np.median(total[-6:]))
    cycle = 52 if np.any(total[:52] == 0) else 51
    if len(total) < cycle or h > cycle:
        return current
    start = len(total) - cycle
    seasonal = total[start : start + h].mean()
    return 0.65 * seasonal + 0.35 * current


def _season_targets(x, h, tsb):
    """Retain a quarter of the untrimmed blend after winsorising each row."""
    recent = x[:, -12:]
    ordered = np.sort(recent, axis=1)
    wins = (ordered[:, :-1].sum(axis=1) + ordered[:, -2]) / 12
    blend = 0.65 * recent.mean(axis=1) + 0.35 * recent[:, -4:].mean(axis=1)
    robust = 0.75 * wins + 0.25 * blend
    volume = _seasonal_volume(x, h)
    # Scale the trimmed blend by its original total. This keeps the discount
    # from capping isolated spikes instead of reallocating it to other SKUs.
    return (
        0.75 * h * tsb * volume / max(tsb.sum(), 1.0),
        0.75 * h * robust * volume / max(blend.sum(), 1.0),
    )


def _overdispersed(x, h, tau, fallback):
    recent = x[:, -12:]
    m = recent.mean(axis=1)
    v = recent.var(axis=1, ddof=1)
    active = (m > 0) & (v > m * (1 + 1e-7))
    out = fallback.copy()
    a = m[active]
    b = v[active]
    out[active] = nbinom.ppf(tau, h * a * a / (b - a), a / b)
    return out


def _features(x, h):
    """Return the last historical origins plus the current forecast origin."""
    last = x[:, -(12 + h + 11) :]
    starts = np.arange(12, last.shape[1] - h + 1)
    times = np.r_[starts, last.shape[1]]
    base = _sums(last, 12)[:, times - 12] / 12
    short = _sums(last, 4)[:, times - 4] / 4
    visits = _sums(last > 0, 12)[:, times - 12]
    second = _sums(last**2, 12)[:, times - 12] / 12
    cv = np.sqrt(np.maximum(0, second - base**2)) / (base + 0.5)
    denom = h * (0.65 * base + 0.35 * short) + 0.5
    frequency = np.digitize(visits, [1, 3, 6, 10, 12])
    level = np.digitize(base, [1, 4, 15, 60, 200])
    shape = np.digitize(cv, [0.5, 1, 2])
    group = (frequency * 6 + level) * 4 + shape
    outcomes = _sums(last, h)[:, starts]
    return denom, group, outcomes


def _pooled(x, h, tau):
    denom, group, outcomes = _features(x, h)
    if not outcomes.shape[1]:
        return _quantile(_sums(x, h)[:, -12:], tau)
    scaled = outcomes / denom[:, :-1]
    previous = group[:, :-1].ravel()
    ordering = np.argsort(previous, kind="stable")
    scores = scaled.ravel()[ordering]
    counts = np.bincount(previous, minlength=144)
    ends = counts.cumsum()
    current = group[:, -1]
    out = _quantile(_sums(x, h)[:, -12:], tau)
    for key in np.unique(current):
        count = counts[key]
        if count < 35:
            continue
        index = math.ceil(tau * count) - 1
        q = np.partition(scores[ends[key] - count : ends[key]], index)[index]
        out[current == key] = q * denom[current == key, -1]
    return out


def _replay(x, h, ratio, pool, emp12, emp26):
    """Fit a constant stock position to a short history with lost sales."""
    grid = np.column_stack(
        [
            np.zeros(len(x)),
            emp12,
            emp26,
            *[pool * k for k in (0.5, 0.7, 0.85, 1.0, 1.2, 1.5)],
        ]
    )
    level = np.sort(_rounded(grid), axis=1)
    recent = x[:, -min(26, x.shape[1]) :]
    used = np.zeros_like(level, dtype=float)
    memory = []
    cost = np.zeros_like(used)
    for j, demand in enumerate(recent.T):
        available = np.maximum(level - used, 0)
        served = np.minimum(demand[:, None], available)
        if j >= min(h - 1, len(recent) - 1):
            cost = (
                0.93 * cost + ratio * (demand[:, None] - served) + (available - served)
            )
        memory.append(served)
        used += served
        if len(memory) >= h:
            used -= memory.pop(0)
    return level[np.arange(len(x)), np.argmin(cost, axis=1)]


def targets(history: np.ndarray, lead: int, ratio: float) -> dict[str, np.ndarray]:
    """Return one integer stock-position target per row, using only weeks before t.

    An order placed at t arrives before demand at t + lead. All quantile
    baselines forecast lead + 1 weeks. The inventory engine applies the
    current position, capacity and nonnegative-order constraint separately.
    """
    x, h, tau = _prepare(history, lead, ratio)
    totals = _sums(x, h)
    emp12 = _quantile(totals[:, -12:], tau)
    emp26 = _quantile(totals[:, -26:], tau)
    count = poisson.ppf(tau, h * x[:, -12:].mean(axis=1))
    pool = _pooled(x, h, tau)
    tsb = _tsb_mean(x)
    season_tsb, season_trim = _season_targets(x, h, tsb)
    plans = dict(
        mean4=h * x[:, -4:].mean(axis=1),
        mean24=h * x[:, -24:].mean(axis=1),
        emp12=emp12,
        emp26=emp26,
        poisson=count,
        nb12=_overdispersed(x, h, tau, count),
        tsb=h * tsb,
        tsb75=0.75 * h * tsb,
        season_tsb=season_tsb,
        season_trim=season_trim,
        pooled=pool,
        lost_sales=_replay(x, h, ratio, pool, emp12, emp26),
    )
    return {key: _rounded(value) for key, value in plans.items()}
