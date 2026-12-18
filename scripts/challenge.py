"""Challenge the allocation rules against enumerated optima and exact fractions.

Reconstruct inventory flows on the UK development prefix and change synthetic
future observations to test that earlier orders remain unchanged.
"""

from __future__ import annotations

import itertools
import sys
import warnings
from dataclasses import replace
from fractions import Fraction
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np

from stocklab.carry import carry_order
from stocklab.dispatch import allocate, apportion, scenarios
from stocklab.engine import Setting, run, select, summary
from stocklab.oracle import oracle
from stocklab.panels import Panel


def expected_apportion(request, cap):
    """Rank fractional remainders exactly, breaking ties in input order."""
    total = sum(map(int, request))
    if cap >= total:
        return np.asarray(request)
    exact = [Fraction(int(n) * int(cap), total) for n in request]
    base = [int(x) for x in exact]
    for k in sorted(range(len(base)), key=lambda i: (base[i] - exact[i], i))[
        : cap - sum(base)
    ]:
        base[k] += 1
    return np.array(base)


def all_orders(n, cap):
    # Integer points in the closed simplex by stars and bars. Last component is slack.
    dividers = np.asarray(list(itertools.combinations(range(n + cap), n)), int)
    return np.diff(dividers, axis=1, prepend=-1) - 1


def all_scenarios(x, on_hand, pipe, lead, m):
    residual = np.zeros((len(x), m), int)
    arrival = np.zeros_like(residual)
    for j in range(m):
        for i in range(len(x)):
            stock = int(on_hand[i])
            s = x.shape[1] - m - lead + j
            for k in range(lead):
                stock -= min(stock, int(x[i, s + k]))
                if k + 1 < lead:
                    stock += int(pipe[i, k])
            arrival[i, j] = x[i, s + lead]
            residual[i, j] = max(int(arrival[i, j]) - stock, 0)
    return residual, arrival


def exhaustive_allocations(seed=307, trials=1300):
    """Find the highest feasible whole percentage and least costly order by enumeration."""
    rng = np.random.default_rng(seed)
    relaxed = zero = prior = 0
    for k in range(trials):
        n = int(rng.integers(1, 6))
        m = int(rng.integers(1, 8))
        cap = int(rng.integers(0, 9))
        penalty = (2, 4, 8)[k % 3]
        floor = (0, 40, 55, 70, 85, 100, int(rng.integers(101)))[k % 7]
        g = rng.integers(0, 3, n)
        d = rng.integers(0, 9, (n, m))
        need = np.maximum(0, d - rng.integers(0, 6, (n, m)))
        if k % 11 == 0:
            d[g == 0] = 0
            need[g == 0] = 0
        if k % 19 == 0:
            need *= 0
        if k % 5 == 0:
            need = d.copy()
        plan = allocate(need, d, g, cap, penalty, floor)
        choices = all_orders(n, cap)
        residual = need[None, :, :] - choices[:, :, None]
        lost = np.maximum(residual, 0)
        values = (penalty * lost + np.maximum(-residual, 0)).sum(axis=(1, 2))
        served = d[None, :, :] - lost
        ratio = np.full(len(choices), floor, int)
        volumes = []
        covered = []
        for group in (0, 1, 2):
            here = g == group
            volume = int(d[here].sum())
            fulfilled = served[:, here, :].sum(axis=(1, 2))
            if volume:
                ratio = np.minimum(ratio, (100 * fulfilled) // volume)
            else:
                zero += 1
            volumes.append(volume)
            covered.append(fulfilled)
        possible = ratio == ratio.max()
        used = choices.sum(axis=1)
        winners = possible & (values == values[possible].min())
        row = np.flatnonzero(np.all(choices == plan.order, axis=1))
        assert len(row) == 1 and winners[row[0]], (k, choices[winners], plan)
        assert plan.applied == ratio.max() and plan.minimum_units == used[possible].min()
        assert plan.order.sum() == used[winners].min()
        assert np.array_equal(plan.expected_demand_sum, volumes)
        assert np.array_equal(plan.expected_filled_sum, np.array(covered)[:, row[0]])
        relaxed += int(plan.applied < floor)
        prior += int(plan.minimum_units == 0 and floor > 0)
    return dict(
        trials=trials,
        relaxed=relaxed,
        empty_group_instances=zero,
        floor_met_from_stock_or_vacuous=prior,
    )


def scenario_checks(seed=409, trials=720):
    rng = np.random.default_rng(seed)
    for k in range(trials):
        L = k % 3
        m = int(rng.integers(1, 25))
        n = int(rng.integers(1, 13))
        x = rng.integers(0, 10, (n, m + L + int(rng.integers(0, 27))))
        a = rng.integers(0, 20, n)
        p = rng.integers(0, 12, (n, max(0, L - 1)))
        actual = scenarios(x, a, p, L, m)
        expected = all_scenarios(x, a, p, L, m)
        for v, w in zip(actual, expected):
            assert np.array_equal(v, w)
    return trials


def exhaustive_carry(seed=601, trials=400):
    """Score every integer order, tracking the units remaining on every path."""
    rng = np.random.default_rng(seed)
    for k in range(trials):
        n = int(rng.integers(1, 5))
        m = int(rng.integers(1, 7))
        L = k % 3
        P = (1, 2, 4, 8)[k % 4]
        p = (2, 4, 8)[(k // 3) % 3]
        a = rng.integers(0, 7, n)
        pipe = rng.integers(0, 7, (n, max(0, L - 1)))
        cap = int(rng.integers(8))
        events = rng.integers(0, 5, (n, L + m + P + 5))
        actual = carry_order(events, a, pipe, cap, L, p, P, m)
        options = all_orders(n, cap)
        objective = np.zeros(len(options), int)
        for j in range(m):
            start = events.shape[1] - (m + L + P - 1) + j
            existing = a.copy()
            for t in range(L):
                existing = np.maximum(existing - events[:, start + t], 0)
                if t + 1 < L:
                    existing += pipe[:, t]
            stock = existing[None, :] + options
            for day in range(P):
                d = events[:, start + L + day]
                if day == 0:
                    objective += p * np.maximum(d - stock, 0).sum(axis=1)
                stock = np.maximum(stock - d, 0)
                objective += stock.sum(axis=1)
        matches = objective == objective.min()
        assert any(np.array_equal(actual, q) for q in options[matches])
        assert actual.sum() == options[matches].sum(axis=1).min()
    return trials


def synthetic():
    rng = np.random.default_rng(8007)
    x = rng.poisson(4, (8, 43))
    x[0, :] = 0
    x[0, 38] = 23
    x[1, 29:] = 0
    x[-1, 37] = 97
    return Panel(
        "uk",
        tuple(map(str, range(len(x)))),
        x,
        np.array([0, 0, 1, 1, 1, 2, 2, 2]),
        np.arange(x.shape[1]),
        35,
        43,
        7,
    )


def development():
    # Parse exactly 78 UK columns. The score window never enters any numeric array.
    raw = np.loadtxt(
        ROOT / "data/uk_weekly.csv",
        dtype=np.int64,
        delimiter=",",
        skiprows=1,
        usecols=range(1, 79),
    )
    assert raw.shape == (4013, 78)
    history = raw[:, :52]
    observed = (history > 0).sum(axis=1)
    group = np.select([observed <= 13, observed >= 39], [0, 2], default=1)
    clip = int(np.quantile(history[history > 0], 0.995, method="higher"))
    operating = np.delete(np.arange(78), [3, 55])
    return Panel(
        "uk",
        tuple(map(str, range(len(raw)))),
        np.ascontiguousarray(raw[:, operating]),
        group,
        operating,
        51,
        len(operating),
        clip,
    )


def audit_states(panel, cfg, books):
    """Use running cumulative deficits to reconstruct lost sales independently."""
    start, stop = panel.start, panel.evaluation
    left = panel.x[:, start - 8 : start]
    # Ties to even with exact rational arithmetic.
    opening = np.array([round(Fraction(int(r.sum()), 8)) for r in left], int)
    opening = np.repeat(opening[:, None], cfg.lead, axis=1)
    caps = np.array(
        [int(panel.x[:, t - 4 : t].sum()) * cfg.percent // 400 for t in range(start, stop)],
        int,
    )
    d = panel.x[:, start:stop]
    bound = oracle(d, opening, caps, cfg.lead, cfg.ratio)["cost"]
    for key, b in books.items():
        q = b.order
        assert (q.sum(axis=0) <= caps).all() and (q >= 0).all()
        if cfg.lead:
            assert not q[:, -cfg.lead :].any()
        received = np.hstack([opening, q])[:, : d.shape[1]]
        assert np.array_equal(b.received, received)
        net = np.cumsum(received - d, axis=1)
        cumulative = np.maximum.accumulate(np.maximum(-net, 0), axis=1)
        lost = np.diff(cumulative, axis=1, prepend=0)
        assert np.array_equal(b.filled, d - lost)
        assert np.array_equal(b.end, net + cumulative)
        cost = int((net + cumulative).sum() + cfg.ratio * lost.sum())
        summary_row = summary(panel, "development", cfg, key, b)
        assert cost >= bound and cost == summary_row["cost"]
        for g, label in enumerate(["slow", "middle", "regular"]):
            matches = panel.groups == g
            units = d[matches].sum()
            fill = summary_row[label + "_fill"]
            if units:
                assert abs(fill - (1 - lost[matches].sum() / units)) < 1e-12
            else:
                assert fill is None
        if key == "mean4":
            for t in range(d.shape[1] - cfg.lead):
                known = panel.x[:, : start + t]
                if cfg.feedback == "fulfilled":
                    known = np.hstack([panel.x[:, :start], (d - lost)[:, :t]])
                elif cfg.feedback == "clipped":
                    known = np.minimum(known, panel.clip)
                desired = (known[:, -4:].sum(axis=1) * (cfg.lead + 1) + 2) // 4
                prior = b.end[:, t - 1] if t else np.zeros(len(d), int)
                before = prior + received[:, t : t + cfg.lead].sum(axis=1)
                ask = np.maximum(0, desired - before)
                assert np.array_equal(q[:, t], expected_apportion(ask, int(caps[t])))
    return len(books)


def perturb_suffix(panel, cfg, names=None):
    """Replace requests from the order week onward, including that week itself."""
    books = run(panel, "development", cfg, names)
    audit_states(panel, cfg, books)
    checks = 0
    T = panel.evaluation - panel.start
    for t in sorted(set([0, 1, T // 2, T - 1 - cfg.lead])):
        altered = panel.x.copy()
        altered[:, panel.start + t :] = 127 + altered[:, panel.start + t :] * 3
        trial = run(replace(panel, x=altered), "development", cfg, names)
        for name, b in books.items():
            assert np.array_equal(b.order[:, : t + 1], trial[name].order[:, : t + 1]), (
                name,
                t,
                cfg,
            )
            assert np.array_equal(b.filled[:, :t], trial[name].filled[:, :t]), (
                name,
                t,
                cfg,
            )
            checks += 1
    return len(books), checks


def state_checks():
    small = synthetic()
    book_count = prefix_tests = 0
    for lead, feedback in itertools.product(range(3), ("recorded", "fulfilled", "clipped")):
        cfg = Setting(lead=lead, feedback=feedback)
        n, k = perturb_suffix(small, cfg)
        book_count += n
        prefix_tests += k
    uk = development()
    uk_count = 0
    for cfg in [
        Setting(lead=0),
        Setting(),
        Setting(lead=2),
        Setting(feedback="fulfilled"),
        Setting(feedback="clipped"),
        Setting(ratio=2),
        Setting(ratio=8),
    ]:
        # Full real development prefix, no score weeks. Limit candidate count for this audit.
        methods = ["mean4", "path24", "floor70", "carry4"]
        books = run(uk, "development", cfg, names=methods)
        uk_count += audit_states(uk, cfg, books)
    return dict(
        synthetic_policy_paths=book_count,
        unchanged_order_prefixes=prefix_tests,
        uk_development_paths=uk_count,
        uk_development_weeks=uk.evaluation - uk.start,
        first_uk_week=int(uk.weeks[uk.start]),
        last_uk_week=int(uk.weeks[-1]),
    )


def boundary_cases():
    # A zero cap on an inactive day is not a binding positive-capacity order.
    null = Panel(
        "uk", ("a", "b"), np.zeros((2, 36), int), np.array([1, 2]), np.arange(36), 28, 36, 1
    )
    cfg = Setting(lead=2)
    zero = run(null, "development", cfg, names=["mean4"])["mean4"]
    record = summary(null, "development", cfg, "mean4", zero)
    assert record["cap_hits"] == 0 and record["slow_fill"] is None
    choice = select([record])
    assert not choice["service_feasible"] and choice["service"] == choice["cost"]
    # An extra slot can reduce one item's share under largest remainders.
    assert apportion([5, 3, 1], 4).tolist() == [2, 1, 1]
    assert apportion([5, 3, 1], 5).tolist() == [3, 2, 0]
    # A very large integer penalty cannot silently turn a useful unit into a loss.
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        try:
            result = allocate([[1, 1]], [[1, 1]], [0], 1, 2**62)
        except (ValueError, OverflowError):
            pass
        else:
            assert result.order.tolist() == [1]


def proportional_checks(trials=1000):
    rng = np.random.default_rng(3104)
    for _ in range(trials):
        x = rng.integers(0, 500, size=rng.integers(1, 30))
        cap = int(rng.integers(0, int(x.sum()) + 10))
        assert np.array_equal(apportion(x, cap), expected_apportion(x, cap))
    return trials


def main():
    if not __debug__:
        raise SystemExit("Run without -O so all assertions are active.")
    tasks = [
        ("Arrival scenarios", scenario_checks),
        ("Integer allocation with service floors", exhaustive_allocations),
        ("FIFO surrogate", exhaustive_carry),
        ("Exact proportional splits", proportional_checks),
        ("Boundary cases", boundary_cases),
        ("Inventory, cost and timing", state_checks),
    ]
    for name, check in tasks:
        try:
            report = check()
        except Exception as exc:
            raise SystemExit(f"{name} failed ({type(exc).__name__}).") from None
        if isinstance(report, dict):
            detail = ", ".join(f"{k}={v}" for k, v in report.items())
        else:
            detail = str(report) if report is not None else "passed"
        print(f"{name} | {detail}")


if __name__ == "__main__":
    main()
