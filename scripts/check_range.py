"""Rebuild assortment decisions independently, then compare the program's ledgers.

Run python scripts/check_range.py from the project root. The reference uses
standard Python on the public weekly files. Only the final ledger comparison
imports the numerical model.
"""

from array import array
from collections import deque
import csv
from dataclasses import dataclass
from pathlib import Path
import sys

if __package__:
    from . import independent as ref
else:
    import independent as ref

ROOT = Path(__file__).resolve().parents[1]
WEEKS = [w for w in range(104) if w not in (3, 55)]
FIRST, LEFT, END = WEEKS.index(52), WEEKS.index(78), len(WEEKS)
METHODS = ("pooled", "mean4", "emp12", "season_trim")
RULES = ("frozen", "once", "rolling")
COHORTS = ("original", "development", "recent")
FROZEN = ("original", "frozen", "pooled")
PROTECTED = ("original", "protected", "pooled")
FIELDS = ("order", "received", "filled", "end")
check = ref.check


class Panel:
    """Build the visible set incrementally from past product-week counts."""

    def __init__(self, region):
        self.region = region
        merged = {}
        for source in ("weekly", "additions"):
            with (ROOT / f"data/{region}_{source}.csv").open(encoding="utf8", newline="") as f:
                rows = csv.reader(f)
                check(next(rows) == ["product", *(f"W{i}" for i in range(104))], "calendar")
                for code, *cells in rows:
                    x = list(map(int, cells))
                    check(code not in merged and len(x) == 104 and min(x) >= 0 and any(x), "item")
                    check(not x[3] and not x[55], "source gap")
                    check(any(x[:52]) == (source == "weekly"), "opening cohort")
                    merged[code] = [x[w] for w in WEEKS]
        self.codes = sorted(merged)
        self.rows = [merged[k] for k in self.codes]
        self.n = len(self.codes)
        self.by_week = [array("I", col) for col in zip(*self.rows)]
        self.cohort = [0 if any(r[:FIRST]) else 1 if any(r[:LEFT]) else 2 for r in self.rows]
        self.original = [i for i, g in enumerate(self.cohort) if g == 0]
        self.opening = array(
            "I",
            (
                round(sum(r[LEFT - 8 : LEFT]) / 8) if g == 0 else 0
                for r, g in zip(self.rows, self.cohort)
            ),
        )
        self.caps = {}
        for tag, idx in (("original", self.original), ("expanded", range(self.n))):
            self.caps[tag] = [
                sum(sum(self.rows[i][t - 4 : t]) for i in idx) // 4 for t in range(LEFT, END)
            ]
        initial = [i for i, g in enumerate(self.cohort) if g < 2]
        seen = set(initial)
        self.visible = []
        for t in range(LEFT, END):
            self.visible.append(dict(frozen=self.original, once=initial, rolling=sorted(seen)))
            seen.update(i for i, x in enumerate(self.by_week[t]) if x)
        check(len(seen) == self.n, "full catalogue")


def forecasts(panel):
    """Rebuild historical calibration groups on the products visible at each review."""
    pending = deque()
    completed = deque(maxlen=12)
    for t in range(LEFT - 13, END - 1):
        if len(pending) == 2:
            prior = pending.popleft()
            completed.append(
                [(k, (r[t - 2] + r[t - 1]) / d) for (k, d), r in zip(prior, panel.rows)]
            )
        now = [ref.bucket(r, t) for r in panel.rows]
        pending.append(now)
        if t < LEFT:
            continue
        common = []
        for r in panel.rows:
            recent = sorted(r[t - 12 : t])
            # As in the independent replay, use exact integer scales 240 and 960.
            raw = 13 * sum(recent) + 21 * sum(r[t - 4 : t])
            trimmed = 60 * (sum(recent[:-1]) + recent[-2]) + raw
            q = sorted(r[j - 1] + r[j] for j in range(t - 12, t))[9]
            common.append((raw, trimmed, q, ref.half_up(sum(r[t - 4 : t]), 2)))
        plans = {}
        for rule, idx in panel.visible[t - LEFT].items():
            batch = ([sample[i] for i in idx] for sample in completed)
            pool = ref.pooled(batch, [now[i] for i in idx], [common[i][2] for i in idx])
            network = [sum(col[i] for i in idx) for col in panel.by_week[:t]]
            volume, den = ref.projected_volume(network, t)
            base = max(240, sum(common[i][0] for i in idx))
            levels = {key: [0] * panel.n for key in METHODS}
            for i, prediction in zip(idx, pool):
                _, trimmed, emp12, mean4 = common[i]
                levels["pooled"][i] = prediction
                levels["season_trim"][i] = ref.half_up(3 * trimmed * volume, 8 * den * base)
                levels["emp12"][i] = emp12
                levels["mean4"][i] = mean4
            plans[rule] = levels
        yield plans


@dataclass
class Step:
    order: array
    received: array
    filled: array
    end: array


def settle(order, received, stock, requests):
    sold = array("I", (min(d, s) for d, s in zip(requests, stock)))
    left = array("I", (s - f for s, f in zip(stock, sold)))
    return Step(order, received, sold, left)


def allocate(panel, plans, stock, limit, rule, method):
    if rule != "protected":
        desired = plans[rule][method]
        return ref.apportion([max(u - b, 0) for u, b in zip(desired, stock)], limit)
    # The protected store has its own inventory. No orders are copied.
    first = plans["frozen"]["pooled"]
    later = plans["rolling"]["pooled"]
    original = [max(a - b, 0) if g == 0 else 0 for a, b, g in zip(first, stock, panel.cohort)]
    additions = [max(a - b, 0) if g else 0 for a, b, g in zip(later, stock, panel.cohort)]
    old = ref.apportion(original, limit)
    new = ref.apportion(additions, limit - sum(old))
    return [a + b for a, b in zip(old, new)]


def replay(panel):
    traces = {(cap, rule, key): [] for cap in panel.caps for rule in RULES for key in METHODS}
    traces[PROTECTED] = []
    prediction = forecasts(panel)
    for j, t in enumerate(range(LEFT, END)):
        plans = next(prediction) if t + 1 < END else None
        decisions = {}
        for (cap, rule, method), trace in traces.items():
            limit = panel.caps[cap][j]
            receipts = trace[-1].order if trace else panel.opening
            stock = [a + b for a, b in zip(receipts, trace[-1].end)] if trace else receipts
            q = allocate(panel, plans, stock, limit, rule, method) if plans else [0] * panel.n
            visible = set(panel.visible[j]["rolling" if rule == "protected" else rule])
            check(
                sum(q) <= limit and all(i in visible for i, x in enumerate(q) if x),
                "order eligibility",
            )
            decisions[cap, rule, method] = array("I", q), receipts, stock
        # Release the observation only after every decision has been taken.
        for policy, inputs in decisions.items():
            traces[policy].append(settle(*inputs, panel.by_week[t]))
    for a, b in zip(traces[FROZEN], traces[PROTECTED]):
        for key in FIELDS:
            old, new = getattr(a, key), getattr(b, key)
            check(all(old[i] == new[i] for i in panel.original), ("original protection", key))
    return traces


def score(panel, cap, trace, requests):
    units = [sum(col) for col in zip(*requests)]
    filled = [sum(col) for col in zip(*(r.filled for r in trace))]
    hold = sum(sum(r.end) for r in trace)
    placed = sum(sum(r.order) for r in trace)
    check(not any(trace[-1].order), "last order")
    check(sum(panel.opening) + placed == sum(filled) + sum(trace[-1].end), "flow")
    totals = dict(
        capacity=sum(panel.caps[cap][:-1]),
        orders=placed,
        units=sum(units),
        served=sum(filled),
        fill=sum(filled) / sum(units),
        holding=hold,
        cost=hold + 4 * (sum(units) - sum(filled)),
        active=sum(x > 0 for x in units),
        zero_service=sum(d > 0 and f == 0 for d, f in zip(units, filled)),
    )
    for group, name in enumerate(COHORTS):
        idx = [i for i, g in enumerate(panel.cohort) if g == group]
        totals[name + "_units"] = sum(units[i] for i in idx)
        totals[name + "_served"] = sum(filled[i] for i in idx)
    return totals


def verify_table(panel, traces):
    with (ROOT / "results/range.csv").open(encoding="utf8", newline="") as f:
        rows = [r for r in csv.DictReader(f) if r["panel"] == panel.region]
    expected = {(r["budget"], r["rule"], r["method"]): r for r in rows}
    check(set(expected) == set(traces) and len(rows) == len(traces), "comparison rows")
    for tag, trace in traces.items():
        record = score(panel, tag[0], trace, panel.by_week[LEFT:])
        for key, x in record.items():
            value = expected[tag][key]
            equal = abs(x - float(value)) <= 5.1e-11 if key == "fill" else x == int(value)
            check(equal, (panel.region, tag, key))


def compare(panel, traces):
    """Check every fitted prefix and every inventory entry against the numerical engine."""
    import numpy as np

    if not __package__:
        sys.path.insert(0, str(ROOT))
    from stocklab import range_study
    from stocklab.targets import targets

    x, train, start = range_study.full_range(panel.region)
    reference = np.array(panel.rows, dtype=np.int64)
    check((train, start) == (FIRST, LEFT) and np.array_equal(x, reference), "input alignment")
    visited = set()

    def observe(history, lead, ratio):
        t = history.shape[1]
        check((lead, ratio) == (1, 4) and LEFT <= t < END - 1, "decision time")
        matches = {
            rule
            for rule, idx in panel.visible[t - LEFT].items()
            if len(history) == len(idx) and np.array_equal(history, reference[idx, :t])
        }
        check(matches, ("visible product history", t))
        visited.update((rule, t) for rule in matches)
        return targets(history, lead, ratio)

    model, caps = range_study.simulate(x, train, start, predict=observe)
    for tag, expected in panel.caps.items():
        check(np.array_equal(expected, caps[tag]), "capacity")
    model[PROTECTED] = range_study.protected(
        x, train, start, model[FROZEN], caps["original"], predict=observe
    )
    check(len(visited) == len(RULES) * (END - LEFT - 1), "all forecast origins")
    check(set(model) == set(traces), "ledger keys")
    count = 0
    for tag, ledger in model.items():
        for field in FIELDS:
            expected = np.asarray([getattr(w, field) for w in traces[tag]]).T
            check(np.array_equal(expected, getattr(ledger, field)), (tag, field))
            count += expected.size
    return count


if __name__ == "__main__":
    for region in ("uk", "export"):
        panel = Panel(region)
        records = replay(panel)
        verify_table(panel, records)
        count = compare(panel, records)
        print(f"{region} matched {len(records)} policy summaries and {count:,} inventory entries.")
