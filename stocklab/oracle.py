"""Exact hindsight bound for lost sales, verified by a feasible plan and prices.

See docs/oracle.md. Do not use future requests or the resulting orders in a
forecast, a policy, a service target or a model selection criterion.
"""

from __future__ import annotations

from numbers import Integral

import numpy as np


def _count_array(value, name, shape=None):
    a = np.asarray(value)
    if a.dtype.kind not in "iu" or (a < 0).any():
        raise ValueError(f"{name} must contain nonnegative integers with integer dtype")
    if shape is not None and a.shape != shape:
        raise ValueError(f"Expected {name} shape {shape}")
    if a.size and int(a.max()) > np.iinfo(np.int64).max:
        raise OverflowError(f"{name} exceeds the int64 range")
    return a.astype(np.int64, copy=False)


def _inputs(demand, opening, caps, lead, ratio):
    for key, value in (("lead", lead), ("ratio", ratio)):
        if isinstance(value, bool) or not isinstance(value, Integral):
            raise ValueError(f"{key} must be an integer")
    lead, ratio = int(lead), int(ratio)
    if lead not in (0, 1, 2) or ratio not in (2, 4, 8):
        raise ValueError("This study uses leads 0, 1, 2 and shortage penalties 2, 4, 8")
    d = _count_array(demand, "demand")
    if d.ndim != 2 or min(d.shape) == 0:
        raise ValueError("Expected a nonempty product by week matrix")
    n, weeks = d.shape
    o = _count_array(opening, "opening", (n, lead))
    c = _count_array(caps, "caps", (weeks,))
    # Keep array sums and running balances in range, even for malformed inputs.
    if sum(int(x.max(initial=0)) * x.size for x in (d, o, c)) > np.iinfo(np.int64).max:
        raise OverflowError("The panel is too large for checked int64 inventory arithmetic")
    return d, o, c, lead, ratio


def _uncovered(d, opening, lead):
    """Replay committed receipts alone, item by item, at their due dates."""
    residual = np.empty_like(d)
    stock = np.zeros(len(d), dtype=np.int64)
    holding = 0
    for t in range(d.shape[1]):
        if t < lead:
            stock += opening[:, t]
        stock -= d[:, t]
        residual[:, t] = np.maximum(-stock, 0)
        np.maximum(stock, 0, out=stock)
        holding += int(stock.sum())
    return residual, holding


def _schedule(residual, caps, lead, ratio):
    """Match uncovered requests to the latest unused eligible arrival slots."""
    orders = np.zeros_like(residual)
    slots = caps.copy()
    for t in range(lead, residual.shape[1]):
        needs = residual[:, t].copy()
        # Carrying a unit for ratio weeks costs as much as losing that sale.
        for due in range(t, max(lead - 1, t - ratio), -1):
            order_week = due - lead
            space = int(slots[order_week])
            if not space:
                continue
            # Split the available slots deterministically without expanding units.
            before = np.cumsum(needs) - needs
            take = np.minimum(needs, np.maximum(0, space - before))
            orders[:, order_week] += take
            slots[order_week] -= take.sum()
            needs -= take
            if not needs.any():
                break
    return orders


def _prices(net, ratio):
    """Maximise the certificate over integer prices by a five-state DP at ratio 4."""
    states = range(ratio + 1)
    values = [0] * len(states)
    parents = []
    for gap in net:
        # For current price k the predecessor must be at least k-1.
        best = [ratio] * len(states)
        for j in range(ratio - 1, -1, -1):
            other = best[j + 1]
            best[j] = j if values[j] >= values[other] else other
        prev = [best[max(0, k - 1)] for k in states]
        values = [values[prev[k]] + k * int(gap) for k in states]
        parents.append(prev)
    price = max(states, key=values.__getitem__)
    dual = np.empty(len(net), dtype=np.int64)
    for t in range(len(net) - 1, -1, -1):
        dual[t] = price
        price = parents[t][price]
    return dual


def _replay(d, opening, caps, lead, orders):
    n, weeks = d.shape
    if (orders.sum(axis=0) > caps).any():
        raise ArithmeticError("Order cap exceeded")
    if lead and orders[:, -lead:].any():
        raise ArithmeticError("An order would arrive beyond the scoring window")
    stock = np.zeros(n, dtype=np.int64)
    lost = holding = 0
    for t in range(weeks):
        stock += opening[:, t] if t < lead else orders[:, t - lead]
        lost += int(np.maximum(0, d[:, t] - stock).sum())
        stock = np.maximum(0, stock - d[:, t])
        holding += int(stock.sum())
    return lost, holding


def oracle(demand, opening, caps, lead: int, ratio: int) -> dict:
    """Return an exact cost floor for one fully known request path.

    All inputs are nonnegative integers. Demand has shape (items, weeks).
    Opening has shape (items, lead) with all initial stock in column zero.
    At lead zero opening is empty and an order arrives in its issue week.
    Caps index order weeks. Only orders due within the window are allowed.

    The schedule is an optimality witness, never a deployable allocation.
    The price vector is indexed by arrival week. Cost equals holding plus
    ratio times lost units and also equals the dual expression in the notes.
    """
    d, o, c, lead, ratio = _inputs(demand, opening, caps, lead, ratio)
    residual, fixed = _uncovered(d, o, lead)
    totals = residual.sum(axis=0)
    arrivals = np.zeros_like(c)
    arrivals[lead:] = c[:max(0, len(c) - lead)]
    orders = _schedule(residual, c, lead, ratio)
    lost, holding = _replay(d, o, c, lead, orders)
    cost = holding + ratio * lost
    net = totals - arrivals
    dual = _prices(net, ratio)
    if (dual < 0).any() or (dual > ratio).any() or (np.diff(dual) > 1).any():
        raise ArithmeticError("Infeasible lower-bound prices")
    bound = fixed + sum(int(p) * int(gap) for p, gap in zip(dual, net))
    if cost != bound:
        raise ArithmeticError(f"Replayed cost {cost} differs from certificate {bound}")
    return dict(cost=cost, dual=dual, lost=lost, holding=holding,
                fixed_holding=fixed, orders=orders, residual=totals,
                arrival_caps=arrivals)
