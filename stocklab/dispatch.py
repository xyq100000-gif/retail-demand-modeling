"""Integer orders for one arrival decision with optional group service floors.

All projected fills are sums over equally weighted historical scenarios.
No realised future sales enter these functions.
"""

from __future__ import annotations

from dataclasses import dataclass
from numbers import Integral
import numpy as np

GROUPS = ("slow", "middle", "regular")


def counts(x, ndim):
    a = np.asarray(x)
    if (
        a.ndim != ndim
        or a.dtype.kind not in "iu"
        or a.size
        and (a.min() < 0 or a.max() > 10**9)
    ):
        raise ValueError("Expected bounded nonnegative integer counts")
    return a.astype(np.int64, copy=False)


def natural(x):
    if not isinstance(x, Integral) or isinstance(x, bool) or x < 0:
        raise ValueError("Expected a nonnegative integer")
    return int(x)


def apportion(request, capacity):
    """Largest remainders with stable item order. Never raise an order."""
    request = counts(request, 1)
    capacity = natural(capacity)
    total = int(request.sum())
    if total <= capacity:
        return request.copy()
    if not capacity:
        return np.zeros_like(request)
    if int(request.max()) * capacity > np.iinfo(np.int64).max:
        raise ValueError("Excessive capacity for integer apportionment")
    q, rem = np.divmod(request * capacity, total)
    surplus = capacity - int(q.sum())
    if surplus:
        q[np.argsort(-rem, kind="stable")[:surplus]] += 1
    return q


def scenarios(history, available, pipeline, lead, window):
    """Compute positive residual demand at arrival, with lost sales in between."""
    x, a, pipe = counts(history, 2), counts(available, 1), counts(pipeline, 2)
    lead, window = natural(lead), natural(window)
    n = len(x)
    if not n or len(a) != n or pipe.shape != (n, max(0, lead - 1)):
        raise ValueError("Opening state and pipeline shapes disagree")
    if not window or x.shape[1] < lead + window:
        raise ValueError("Insufficient history for these paths")
    x = x[:, -(window + lead) :]
    left = a[:, None]
    for j in range(lead):
        left = np.maximum(left - x[:, j : j + window], 0)
        if j < lead - 1:
            left += pipe[:, j : j + 1]
    demand = x[:, lead:]
    return np.maximum(demand - left, 0), demand


@dataclass(frozen=True)
class Plan:
    order: np.ndarray
    target: int
    applied: int
    expected_demand_sum: np.ndarray
    expected_filled_sum: np.ndarray
    path_count: int
    minimum_units: int
    last_marginal_gain: int | None

    def fills(self):
        return [
            None if not d else float(f / d)
            for d, f in zip(self.expected_demand_sum, self.expected_filled_sum)
        ]


def _required(units, scores, missing):
    if missing <= 0:
        return 0
    cumulative = np.cumsum(units * scores)
    j = int(np.searchsorted(cumulative, missing))
    if j == len(units):
        raise ArithmeticError("Arrival demand cannot be covered by its own positive needs")
    prior = int(cumulative[j - 1]) if j else 0
    marginal = int(scores[j])
    return int(units[:j].sum()) + (missing - prior + marginal - 1) // marginal


def _take(blocks, groups, g, amount, q):
    """Spend a group's required units in descending hit count."""
    if not amount:
        return
    idx = np.flatnonzero(groups == g)
    for j in range(blocks.shape[1]):
        rows = blocks[idx, j]
        add = apportion(rows, amount)
        q[idx] += add
        blocks[idx, j] -= add
        amount -= int(add.sum())
        if amount == 0:
            return
    raise ArithmeticError("Unfilled quota")


def allocate(needs, demand, groups, capacity, ratio, floor=0):
    """Minimise projected arrival loss for a feasible common group fill target.

    If the requested floor is impossible with the given cap, maximise the
    common feasible whole percentage up to that floor. Among feasible orders
    we minimise expected shortage plus carrying cost in the arrival week.
    """
    needs, demand = counts(needs, 2), counts(demand, 2)
    groups = counts(groups, 1)
    cap, ratio, floor = map(natural, (capacity, ratio, floor))
    n, m = needs.shape
    if (
        not n
        or not m
        or len(groups) != n
        or groups.max() >= len(GROUPS)
        or demand.shape != needs.shape
        or np.any(needs > demand)
        or floor > 100
        or not ratio
    ):
        raise ValueError("Invalid scenario panel, cost or floor")

    # Column j is the size of a run of units serving m-j of the m scenarios.
    # Memory is O(products * paths) and does not scale with order quantities.
    levels = np.sort(needs, axis=1)
    blocks = np.diff(levels, axis=1, prepend=np.zeros((n, 1), dtype=np.int64))
    scores = np.arange(m, 0, -1, dtype=np.int64)
    sets = [groups == g for g in range(len(GROUPS))]
    supply = np.array([blocks[idx].sum(axis=0) for idx in sets])
    volume = np.array([demand[idx].sum() for idx in sets])
    existing = volume - supply @ scores

    def minima(p):
        short = (volume * p + 99) // 100 - existing
        return [_required(u, scores, int(v)) for u, v in zip(supply, short)]

    applied = floor
    required = minima(floor)
    if sum(required) > cap:
        lo, hi = 0, floor
        while hi - lo > 1:
            mid = (lo + hi) // 2
            if sum(minima(mid)) <= cap:
                lo = mid
            else:
                hi = mid
        applied, required = lo, minima(lo)

    q = np.zeros(n, dtype=np.int64)
    for g, quantity in enumerate(required):
        _take(blocks, groups, g, quantity, q)

    left = cap - sum(required)
    last = None
    for j, hits in enumerate(scores):
        gain = (ratio + 1) * int(hits) - m
        if gain <= 0 or not left:
            break
        add = apportion(blocks[:, j], left)
        if np.any(add):
            last = gain
            q += add
            left -= int(add.sum())

    served = demand - np.maximum(needs - q[:, None], 0)
    covered = np.array([served[idx].sum() for idx in sets])
    if np.any(covered * 100 < applied * volume) or int(q.sum()) > cap:
        raise ArithmeticError("Infeasible dispatch")
    return Plan(q, floor, applied, volume, covered, m, sum(required), last)


def dispatch(history, available, pipeline, groups, capacity, lead, ratio, window, floor=0):
    needs, demand = scenarios(history, available, pipeline, lead, window)
    return allocate(needs, demand, groups, capacity, ratio, floor)
