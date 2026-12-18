"""Replay ten main-case policies using the Python standard library alone.

Run with python -S scripts/independent.py. The checks read the original two
aggregate panels, the development record and the table of reported scores.
All lead times, costs and windows here are specific to the main experiment.
"""

from bisect import bisect_right
from collections import defaultdict, deque
import csv
from dataclasses import dataclass
from hashlib import sha256
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXPERTS = ("tsb", "mean24", "emp26", "season_trim", "season_tsb", "tsb75")
POLICIES = EXPERTS + ("mean4", "emp12", "pooled", "adaptive")
GROUPS = ("slow", "middle", "regular")
DATA = {
    "uk": ("uk_weekly.csv", 52, 78, 104, (3, 55)),
    "weekly": ("public_weekly.csv", 28, 40, 52, ()),
}


def check(condition, label):
    if not condition:
        raise ValueError(f"Reference replay mismatch in {label}")


class Catalogue:
    def __init__(self, name, lock):
        self.name = name
        file, train, cutoff, width, gaps = DATA[name]
        path = ROOT / "data" / file
        checksum = sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
        check(checksum == lock["sha256"]["data/" + file], file)
        with path.open(encoding="utf8", newline="") as f:
            rows = csv.reader(f)
            check(next(rows)[1:] == [f"W{j}" for j in range(width)], "week labels")
            pairs = [(r[0], list(map(int, r[1:]))) for r in rows]
        self.codes = [code for code, _ in pairs]
        check(self.codes == sorted(set(self.codes)), "catalogue order")
        self.weeks = [j for j in range(width) if j not in gaps]
        self.start, self.cut = self.weeks.index(train), self.weeks.index(cutoff)
        self.groups, self.rows = [], []
        for _, r in pairs:
            check(len(r) == width and min(r) >= 0 and not any(r[j] for j in gaps), "panel")
            k = sum(v > 0 for v in r[:train])
            self.groups.append(0 if 4 * k <= train else 2 if 4 * k >= 3 * train else 1)
            self.rows.append([r[j] for j in self.weeks])
        self.volume = [sum(col) for col in zip(*self.rows)]


def half_up(n, d):
    return (2 * n + d) // (2 * d)


def apportion(request, limit):
    total = sum(request)
    if total <= limit:
        return request
    q = [v * limit // total for v in request]
    # Stable descending sort preserves the published item order on ties.
    priority = sorted(range(len(q)), key=lambda i: request[i] * limit % total, reverse=True)
    for i in priority[: limit - sum(q)]:
        q[i] += 1
    return q


def smoothed(rows, stop):
    """Exact TSB. Multiply both denominators by fixed factors every week.

    Occurrence gets weight 3/20, nonzero size 1/5. The denominator 12
    represents every possible initial average across one to four sales.
    """
    p = [sum(x > 0 for x in r[:4]) for r in rows]
    z = [sum(r[:4]) * 12 // max(k, 1) for r, k in zip(rows, p)]
    dp, dz = 4, 12
    for j in range(4, stop - 2):
        for i, r in enumerate(rows):
            x = r[j]
            p[i] = 17 * p[i] + (3 * dp if x else 0)
            if not x:
                z[i] *= 5
            elif z[i]:
                z[i] = 4 * z[i] + dz * x
            else:
                z[i] = 5 * dz * x
        dp *= 20
        dz *= 5
        yield [a * b for a, b in zip(p, z)], dp * dz


def bucket(r, t):
    """Recompute pooled cells with the estimator's floating-point convention."""
    last = r[t - 12 : t]
    mean = sum(last) / 12
    spread = math.sqrt(max(0, sum(v * v for v in last) / 12 - mean**2)) / (mean + 0.5)
    key = (
        bisect_right((1, 3, 6, 10, 12), sum(x > 0 for x in last)),
        bisect_right((1, 4, 15, 60, 200), mean),
        bisect_right((0.5, 1, 2), spread),
    )
    return key, 2 * (0.65 * mean + 0.35 * (sum(last[-4:]) / 4)) + 0.5


def pooled(samples, current, fallback):
    banks = defaultdict(list)
    for batch in samples:
        for key, score in batch:
            banks[key].append(score)
    # At ratio 4 the empirical quantile is the smallest value covering 4/5 of the sample.
    q = {key: sorted(v)[(4 * len(v) - 1) // 5] for key, v in banks.items() if len(v) >= 35}
    return [math.floor(q[k] * d + 0.5) if k in q else x for (k, d), x in zip(current, fallback)]


def projected_volume(network, t):
    recent = sorted(network[t - 6 : t])
    twice_median = recent[2] + recent[3]
    # The UK clock has 51 operating weeks per year. The shorter panel
    # never reaches 51 prior weeks at an eligible order date.
    if t < 51:
        return twice_median, 2
    pair = network[t - 51] + network[t - 50]
    return 13 * pair + 7 * twice_median, 40


def targets(panel, left, right):
    """Produce levels after t completed weeks, with two weeks of protection."""
    rows = panel.rows
    pending, samples = deque(), deque(maxlen=12)
    for t, (est, den) in enumerate(smoothed(rows, right), start=5):
        if t < left - 13:
            continue
        # A feature row at t-2 only gets its two-week outcome now.
        if len(pending) == 2:
            prior = pending.popleft()
            samples.append([(k, (r[t - 2] + r[t - 1]) / d) for r, (k, d) in zip(rows, prior)])
        pending.append([bucket(r, t) for r in rows])
        if t < left:
            continue
        levels = defaultdict(list)
        v, divisor = projected_volume(panel.volume, t)
        total = max(sum(est), den)
        raw_total = 0
        robust = []
        for r, rate in zip(rows, est):
            levels["tsb"].append(half_up(2 * rate, den))
            levels["tsb75"].append(half_up(3 * rate, 2 * den))
            levels["season_tsb"].append(half_up(3 * rate * v, 2 * divisor * total))
            levels["mean4"].append(half_up(sum(r[t - 4 : t]), 2))
            levels["mean24"].append(half_up(sum(r[t - 24 : t]), 12))
            pairs = [r[j - 1] + r[j] for j in range(t - 26, t)]
            levels["emp12"].append(sorted(pairs[-12:])[9])
            levels["emp26"].append(sorted(pairs)[20])
            # Scale the original 65/35 blend by 240 and the trimmed blend by 960.
            recent = sorted(r[t - 12 : t])
            blend = 13 * sum(recent) + 21 * sum(r[t - 4 : t])
            raw_total += blend
            robust.append(60 * (sum(recent[:-1]) + recent[-2]) + blend)
        levels["season_trim"] = [
            half_up(3 * x * v, 8 * divisor * max(raw_total, 240)) for x in robust
        ]
        levels["pooled"] = pooled(samples, pending[-1], levels["emp12"])
        yield t, dict(levels)


@dataclass
class Step:
    order: list
    received: list
    filled: list
    end: list
    costs: list
    choice: tuple | None


def replay(panel, left, right, levels):
    """Reconstruct all shadows as separate stores, then borrow targets only."""
    opening = [round(sum(r[left - 8 : left]) / 8) for r in panel.rows]
    traces = {name: [] for name in POLICIES}
    caps = [sum(panel.volume[t - 4 : t]) // 4 for t in range(left, right)]
    for t, cap in enumerate(caps, left):
        can_order = t + 1 < right
        picks = None
        if can_order:
            picks = tuple(
                min(EXPERTS, key=lambda k: sum(w.costs[g] for w in traces[k][-8:]))
                for g in range(3)
            )
            plans = dict(levels[t])
            plans["adaptive"] = [plans[picks[g]][i] for i, g in enumerate(panel.groups)]
        decisions = {}
        for name, trace in traces.items():
            arrived = trace[-1].order if trace else opening
            stock = [a + b for a, b in zip(arrived, trace[-1].end)] if trace else opening
            order = [0] * len(stock)
            if can_order:
                order = apportion([max(x - s, 0) for x, s in zip(plans[name], stock)], cap)
            decisions[name] = stock, arrived, order
        # No policy can inspect the week's requests before all orders are fixed.
        for name, (stock, arrived, order) in decisions.items():
            sold, end, costs = [], [], [0, 0, 0]
            for r, b, g in zip(panel.rows, stock, panel.groups):
                sold.append(min(r[t], b))
                end.append(max(0, b - r[t]))
                costs[g] += end[-1] + 4 * (r[t] - sold[-1])
            traces[name].append(
                Step(order, arrived, sold, end, costs, picks if name == "adaptive" else None)
            )
    return traces, caps


def score(panel, left, right, trace, caps):
    units = [sum(r[left:right]) for r in panel.rows]
    served = [sum(q) for q in zip(*(w.filled for w in trace))]
    stock = sum(sum(w.end) for w in trace)
    orders = sum(sum(w.order) for w in trace)
    ending = sum(trace[-1].end)
    cost = stock + 4 * (sum(units) - sum(served))
    check(sum(trace[0].received) + orders == ending + sum(served), "stock balance")
    check(cost == sum(sum(w.costs) for w in trace), "cost balance")
    result = dict(
        units=sum(units),
        served=sum(served),
        lost=sum(units) - sum(served),
        orders=orders,
        holding=stock,
        ending=ending,
        cost=cost,
        capacity=sum(caps[:-1]),
        cap_hits=sum(sum(w.order) == cap > 0 for w, cap in zip(trace[:-1], caps)),
    )
    for g, group in enumerate(GROUPS):
        idx = [i for i, label in enumerate(panel.groups) if label == g]
        result[group + "_fill"] = sum(served[i] for i in idx) / sum(units[i] for i in idx)
    return result


def cases():
    lock = json.loads((ROOT / "docs/development.json").read_bytes())
    saved = {}
    with (ROOT / "results/summary.csv").open(encoding="utf8", newline="") as f:
        for row in csv.DictReader(f):
            if row["scenario"] == "main":
                tag = row["panel"], row["stage"], row["method"]
                check(tag not in saved, ("duplicate row", tag))
                saved[tag] = row
    for key in DATA:
        panel = Catalogue(key, lock)
        for phase, left, right in (
            ("development", panel.start, panel.cut),
            ("evaluation", panel.cut, len(panel.weeks)),
        ):
            levels = dict(targets(panel, left, right))
            traces, caps = replay(panel, left, right, levels)
            for name, trace in traces.items():
                metrics = score(panel, left, right, trace, caps)
                check((key, phase, name) in saved, ("missing row", key, phase, name))
                row = saved[key, phase, name]
                for field, value in metrics.items():
                    same = (
                        abs(value - float(row[field])) <= 5.1e-11
                        if field.endswith("_fill")
                        else value == int(row[field])
                    )
                    check(same, (key, phase, name, field))
                if phase == "development":
                    check(metrics["cost"] == lock["costs"][key][name], (key, name, "cost"))
                    if key == "uk":
                        check(
                            math.floor(metrics["slow_fill"] * 1e8 + 0.5)
                            == lock["uk_slow_fill_times_1e8"][name],
                            (key, name, "slow service"),
                        )
            yield panel, phase, left, right, levels, traces, caps


if __name__ == "__main__":
    for panel, phase, left, right, _, traces, _ in cases():
        print(f"{panel.name} {phase} matched {len(traces)} policies over {right-left} weeks.")
