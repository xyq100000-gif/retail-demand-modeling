"""One delayed service calibration rule, with three fixed comparators.

Run from the repository root. Without arguments this checks the archived
comparators and prints a summary. --output writes three aggregate CSVs.
"""

from __future__ import annotations

import argparse
import csv
import io
import sys
from dataclasses import dataclass, replace
from fractions import Fraction
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np

from stocklab.dispatch import GROUPS, dispatch
from stocklab.engine import Ledger, Setting, group_results, limits, run, summary
from stocklab.panels import ROOT, Panel, load
from stocklab.regional import load_export

STAGE = "evaluation"
COMPARATORS = ("floor70", "floor85", "pooled")
BASE = 70
WINDOW = 4


@dataclass(frozen=True)
class Arrival:
    issued: int
    arrived: int
    projected_served: int
    projected_units: int
    served: int
    units: int

    def error(self):
        if self.projected_units <= 0 or self.units <= 0:
            return None
        return Fraction(self.projected_served, self.projected_units) - Fraction(
            self.served, self.units
        )


@dataclass(frozen=True)
class Decision:
    request: int
    mode: str
    correction: Fraction | None = None
    last_order: int | None = None
    last_arrival: int | None = None


def choose(week: int, lead: int, arrivals: list[Arrival]) -> Decision:
    """Use only the last four complete arrivals before this order."""
    if len(arrivals) != max(0, week - lead):
        raise ValueError("Expected one completed observation per controllable arrival")
    if len(arrivals) < WINDOW:
        return Decision(BASE, "opening")
    past = arrivals[-WINDOW:]
    for day, obs in enumerate(past, start=week - WINDOW):
        if obs.arrived != day or obs.issued != day - lead:
            raise ValueError("The observation is early or linked to the wrong decision")
    if any(a.error() is None for a in past):
        return Decision(BASE, "missing_denominator")
    error = 100 * sum(a.error() * a.units for a in past) / sum(a.units for a in past)
    return Decision(
        min(85, max(55, BASE + round(error))),
        "active",
        error,
        past[-1].issued,
        past[-1].arrived,
    )


def replay(panel: Panel, cfg=Setting(), fixed=None):
    """Run a policy on its own stock, using the same dispatch and ledger as the main study."""
    if cfg.feedback != "recorded":
        raise ValueError("This diagnostic needs the recorded request path")
    left, right = panel.period(STAGE)
    n, size, lead = len(panel.x), right - left, cfg.lead
    if left < 24 + lead or size <= lead:
        raise ValueError("Insufficient historical data or scoring horizon")
    initial = np.rint(panel.x[:, left - 8 : left].mean(axis=1)).astype(np.int64)
    opening = np.repeat(initial[:, None], lead, axis=1)
    book = Ledger.new(n, size, opening)
    slow = panel.groups == 0
    caps = np.empty(size, dtype=np.int64)
    observations, decisions = [], []
    for t in range(size):
        prefix = panel.x[:, : left + t]
        caps[t] = int(prefix[:, -4:].sum()) * cfg.percent // 400
        available = book.received[:, t] + (book.end[:, t - 1] if t else 0)
        if t + lead < size:
            decision = (
                choose(t, lead, observations) if fixed is None else Decision(fixed, "fixed")
            )
            decisions.append(decision)
            pipeline = book.received[:, t + 1 : t + lead]
            plan = dispatch(
                prefix,
                available,
                pipeline,
                panel.groups,
                caps[t],
                lead,
                cfg.ratio,
                24,
                decision.request,
            )
            book.plans[t] = plan
            book.order[:, t] = plan.order
            book.received[:, t + lead] = plan.order
            if lead == 0:
                available = available + plan.order

        # The current request is exposed only after the order has been committed.
        units = panel.x[:, left + t]
        book.filled[:, t] = np.minimum(available, units)
        book.end[:, t] = available - book.filled[:, t]
        if t >= lead:
            old = book.plans[t - lead]
            observations.append(
                Arrival(
                    t - lead,
                    t,
                    int(old.expected_filled_sum[0]),
                    int(old.expected_demand_sum[0]),
                    int(book.filled[slow, t].sum()),
                    int(units[slow].sum()),
                )
            )

    book.verify(panel.x[:, left:right], opening, caps, lead)
    return book, decisions, observations


def require(condition, context):
    if not condition:
        raise ArithmeticError(context)


def check_feedback(panel, cfg, book, decisions, observations):
    """Independent projection, stock and timing audit using the completed ledger."""
    left, right = panel.period(STAGE)
    lead = cfg.lead
    actual = panel.x[:, left:right]
    opening, caps = limits(panel, STAGE, cfg)
    receipts = np.column_stack([opening, book.order])[:, : right - left]
    net = np.cumsum(receipts - actual, axis=1)
    cumulative = np.maximum.accumulate(np.maximum(-net, 0), axis=1)
    require(np.array_equal(net + cumulative, book.end), "Reconstructed ending stock")
    lost = np.diff(cumulative, prepend=0, axis=1)
    require(np.array_equal(actual - lost, book.filled), "Reconstructed lost sales")
    require((book.order.sum(axis=0) <= caps).all(), "Capacity exceeded")
    require(len(observations) == len(decisions) == right - left - lead, "Missing orders")
    slow = panel.groups == 0
    for t, decision in enumerate(decisions):
        u = t + lead
        data = panel.x[:, left + t - 24 - lead : left + t]
        paths = np.lib.stride_tricks.sliding_window_view(data, lead + 1, axis=1)
        initial = book.end[:, t - 1 : t] if t else np.zeros((len(actual), 1), int)
        remaining = initial.copy()
        for step in range(lead):
            remaining = np.maximum(
                remaining + receipts[:, t + step : t + step + 1] - paths[:, :, step], 0
            )
        forecast = paths[:, :, -1]
        projected = np.minimum(forecast, remaining + book.order[:, t : t + 1])
        obs = observations[t]
        require(
            obs
            == Arrival(
                t,
                u,
                int(projected[slow].sum()),
                int(forecast[slow].sum()),
                int(book.filled[slow, u].sum()),
                int(actual[slow, u].sum()),
            ),
            "Wrong forecast or arrival attribution",
        )
        # Reconstruct the input using order indices, independently of the feedback queue.
        earlier = observations[max(0, t - lead - 4) : max(0, t - lead)]
        requested = BASE
        if len(earlier) == 4 and all(z.units and z.projected_units for z in earlier):
            forecast_units = sum(
                Fraction(z.units * z.projected_served, z.projected_units) for z in earlier
            )
            correction = (
                100
                * (forecast_units - sum(z.served for z in earlier))
                / sum(z.units for z in earlier)
            )
            requested = max(55, min(85, round(70 + correction)))
            require(
                decision.last_arrival == t - 1 and decision.last_order == t - lead - 1,
                "The newest matched event has the wrong age",
            )
            require(decision.correction == correction, "Correction differs")
        require(decision.request == requested == book.plans[t].target, "Incorrect request")
        require(book.plans[t].applied <= requested, "Dispatch increased the request")


def archive(panel, name):
    prefix = "regional_" if panel.name == "export" else ""
    with (ROOT / "results" / (prefix + name + ".csv")).open(encoding="utf8", newline="") as f:
        return [
            r
            for r in csv.DictReader(f)
            if r["panel"] == panel.name
            and r["stage"] == STAGE
            and r["scenario"] == "main"
            and r["method"] in COMPARATORS
        ]


def verify_controls(panel, controls):
    """Reconcile each comparison with the original evidence before scoring feedback."""
    left, right = panel.period(STAGE)
    weeks = list(map(int, panel.weeks[left:right]))
    demand = panel.x[:, left:right]
    stored = {r["method"]: r for r in archive(panel, "summary")}
    weekly = {(r["method"], int(r["week"])): r for r in archive(panel, "weeks")}
    forecasts = {
        (r["method"], int(r["week"]), r["group"]): r for r in archive(panel, "projection")
    }
    for m, b in controls.items():
        local = summary(panel, STAGE, Setting(), m, b)
        for key in ("cost", "served", "lost", "holding", "orders", "zero_service", "relaxed"):
            require(int(stored[m][key]) == local[key], f"Archived {m} {key}")
        for t, w in enumerate(weeks):
            row = weekly[m, w]
            for field, arr in (
                ("orders", b.order),
                ("holding", b.end),
                ("served", b.filled),
                ("received", b.received),
                ("units", demand),
            ):
                require(int(row[field]) == int(arr[:, t].sum()), f"Weekly {field} for {m}")
        if m == "pooled":
            continue
        same, _, _ = replay(panel, fixed=int(m[-2:]))
        for field in ("order", "received", "filled", "end"):
            require(
                np.array_equal(getattr(b, field), getattr(same, field)), f"Fixed loop for {m}"
            )
        for t, plan in enumerate(b.plans[:-1]):
            for g, group in enumerate(GROUPS):
                old = forecasts[m, weeks[t], group]
                mask = panel.groups == g
                for key, value in dict(
                    arrival=weeks[t + 1],
                    requested=plan.target,
                    applied=plan.applied,
                    projected_demand_sum=plan.expected_demand_sum[g],
                    projected_filled_sum=plan.expected_filled_sum[g],
                    units=demand[mask, t + 1].sum(),
                    served=b.filled[mask, t + 1].sum(),
                ).items():
                    require(int(old[key]) == int(value), f"Archived {m} {group} {key}")


def service_errors(observations):
    valid = [a for a in observations if a.error() is not None]
    units = sum(a.units for a in valid)
    if not units:
        return dict(
            paired_arrivals=0 if observations else None,
            signed_error_pp=None,
            absolute_error_pp=None,
        )
    errors = [a.error() * a.units for a in valid]
    return dict(
        paired_arrivals=len(valid),
        signed_error_pp=float(100 * sum(errors) / units),
        absolute_error_pp=float(100 * sum(map(abs, errors)) / units),
    )


def totals(panel, m, b, observations):
    s = summary(panel, STAGE, Setting(), m, b)
    slow = next(group_results(panel, STAGE, Setting(), m, b))
    require(
        slow["group"] == "slow" and slow["units"] > 0, "Need a defined slow-group fill rate"
    )
    return dict(
        panel=panel.name,
        method=m,
        weeks=b.order.shape[1],
        cost=s["cost"],
        lost=s["lost"],
        holding=s["holding"],
        orders=s["orders"],
        fill=s["fill"],
        slow_units=slow["units"],
        slow_served=slow["served"],
        slow_fill=slow["fill"],
        reached_70=int(slow["served"] * 100 >= 70 * slow["units"]),
        slow_unserved_items=slow["zero_service"],
        relaxed=s["relaxed"] if m != "pooled" else None,
        **service_errors(observations),
    )


def comparison(new, base):
    delta = new["cost"] - base["cost"]
    units = new["slow_served"] - base["slow_served"]
    require(new["slow_units"] == base["slow_units"], "Different service denominators")
    require(
        delta == 4 * (new["lost"] - base["lost"]) + new["holding"] - base["holding"],
        "Incorrect loss decomposition",
    )
    return dict(
        panel=new["panel"],
        reference=base["method"],
        cost_change=delta,
        relative_cost_pct=100 * delta / base["cost"],
        lost_change=new["lost"] - base["lost"],
        holding_change=new["holding"] - base["holding"],
        slow_served_change=units,
        slow_fill_change_pp=100 * units / new["slow_units"],
        slow_unserved_change=new["slow_unserved_items"] - base["slow_unserved_items"],
        joint_gain=int(delta <= 0 and units >= 0 and (delta < 0 or units > 0)),
    )


def trace(panel, b, decisions, observations, fixed70):
    left, right = panel.period(STAGE)
    weeks = list(map(int, panel.weeks[left:right]))
    _, caps = limits(panel, STAGE, Setting())
    for t, (dec, obs) in enumerate(zip(decisions, observations, strict=True)):
        changes = b.order[:, t] - fixed70.order[:, t]
        yield dict(
            panel=panel.name,
            order_week=weeks[t],
            arrival_week=weeks[obs.arrived],
            status=dec.mode,
            latest_input_order=weeks[dec.last_order] if dec.last_order is not None else None,
            latest_input_arrival=(
                weeks[dec.last_arrival] if dec.last_arrival is not None else None
            ),
            correction_pp=float(dec.correction) if dec.correction is not None else None,
            request=dec.request,
            applied=b.plans[t].applied,
            capacity=int(caps[t]),
            orders=int(b.order[:, t].sum()),
            items_ordered_differently_vs70=int(np.count_nonzero(changes)),
            order_l1_vs70=int(np.abs(changes).sum()),
            slow_projected_units_sum=obs.projected_units,
            slow_projected_served_sum=obs.projected_served,
            slow_actual_units=obs.units,
            slow_actual_served=obs.served,
        )


def challenge_clock(panel, book, decisions):
    """Change every demand entry from each decision onwards, including that week."""
    for t in range(len(decisions)):
        x = panel.x.copy()
        suffix = x[:, panel.evaluation + t :]
        suffix[:] = suffix == 0
        changed, alt, _ = replay(replace(panel, x=x))
        cut = t + 1
        require(alt[:cut] == decisions[:cut], "Unobserved requests changed a correction")
        require(
            np.array_equal(book.order[:, :cut], changed.order[:, :cut]),
            "Order used future requests",
        )
        require(np.array_equal(book.end[:, :t], changed.end[:, :t]), "Starting stock changed")
    print(f"{panel.name} | passed {len(decisions)} demand suffix changes")


def analyse(panel, *, stress=False):
    controls = run(panel, STAGE, names=COMPARATORS)
    verify_controls(panel, controls)
    book, decisions, observations = replay(panel)
    check_feedback(panel, Setting(), book, decisions, observations)
    if stress:
        challenge_clock(panel, book, decisions)
    new = totals(panel, "feedback", book, observations)
    rows = [new]
    left, right = panel.period(STAGE)
    mask = panel.groups == 0
    for m, control in controls.items():
        past = [
            Arrival(
                i,
                i + 1,
                int(p.expected_filled_sum[0]),
                int(p.expected_demand_sum[0]),
                int(control.filled[mask, i + 1].sum()),
                int(panel.x[mask, left + i + 1].sum()),
            )
            for i, p in enumerate(control.plans)
            if p is not None
        ]
        rows.append(totals(panel, m, control, past))
    return (
        rows,
        [comparison(new, r) for r in rows[1:]],
        list(trace(panel, book, decisions, observations, controls["floor70"])),
    )


def encode(rows):
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, list(rows[0]), lineterminator="\n")
    writer.writeheader()
    for row in rows:
        writer.writerow(
            {k: f"{v:.10f}" if isinstance(v, float) else v for k, v in row.items()}
        )
    return buffer.getvalue().encode("utf8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--output", type=Path)
    group.add_argument("--verify", type=Path)
    parser.add_argument(
        "--stress",
        action="store_true",
        help="Perturb current and future requests at every decision",
    )
    args = parser.parse_args()
    tables = {
        name: []
        for name in (
            "calibration_summary.csv",
            "calibration_pairs.csv",
            "calibration_trace.csv",
        )
    }
    for panel in (load("uk"), load("weekly"), load_export()):
        rows, contrasts, events = analyse(panel, stress=args.stress)
        for dest, records in zip(tables.values(), (rows, contrasts, events), strict=True):
            dest.extend(records)
        changed = sum(r["request"] != BASE for r in events)
        print(
            f"{panel.name} | adjustments {changed}/{len(events)} | "
            f"feedback cost {rows[0]['cost']} | slow fill {rows[0]['slow_fill']:.2%}"
        )
    for name, rows in tables.items():
        content = encode(rows)
        if args.verify:
            require(
                (args.verify / name).read_bytes().replace(b"\r\n", b"\n") == content,
                f"Different result for {name}",
            )
        elif args.output:
            args.output.mkdir(parents=True, exist_ok=True)
            with (args.output / name).open("xb") as dest:
                dest.write(content)
    print(
        "Verified trajectories, arrival dates, service projections and all fixed comparisons."
    )


if __name__ == "__main__":
    main()
