"""Reconstruct the published inventory evidence, with no network calls."""

from collections import defaultdict
from pathlib import Path
import csv

import numpy as np

from .dispatch import GROUPS
from .engine import SETTINGS, limits, run, summary, group_results, divide
from .oracle import oracle
from .panels import CATALOGUES, load
from .selection import stress_methods, validate


def save(path, records):
    rows = list(records)
    if not rows:
        raise ValueError("No rows")
    with Path(path).open("x", encoding="utf8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=tuple(rows[0]), lineterminator="\n")
        writer.writeheader()
        for row in rows:
            if tuple(row) != tuple(rows[0]):
                raise ValueError("Inconsistent result schema")
            writer.writerow(
                {k: f"{v:.10f}" if isinstance(v, float) else v for k, v in row.items()}
            )


def pair_checks(cost, base):
    """Compare sums on the same evaluation weeks, leaving physical states fixed."""
    total = int(base.sum())
    n = len(base)
    delta = base - cost
    leave_out = (delta.sum() - delta) / (total - base)
    rng = np.random.default_rng(9031)
    blocks = rng.integers(0, n, (2000, (n + 3) // 4))
    ix = ((blocks[:, :, None] + np.arange(4)) % n).reshape(2000, -1)[:, :n]
    draw = delta[ix].sum(axis=1) / base[ix].sum(axis=1)
    return dict(
        improvement=divide(int(delta.sum()), total),
        wins=int((delta > 0).sum()),
        ties=int((delta == 0).sum()),
        losses=int((delta < 0).sum()),
        omit_min=float(leave_out.min()),
        omit_max=float(leave_out.max()),
        block_low=float(np.quantile(draw, 0.025)),
        block_high=float(np.quantile(draw, 0.975)),
    )


def analyse(panel, stage, cfg, choices, tables):
    left, right = panel.period(stage)
    d = panel.x[:, left:right]
    opening, caps = limits(panel, stage, cfg)
    key = dict(panel=panel.name, stage=stage, scenario=cfg.label)
    names = None if cfg.label == "main" else stress_methods(choices)
    books = run(panel, stage, cfg, names)
    lower = oracle(d, opening, caps, cfg.lead, cfg.ratio)
    cost_rows = {}
    for i, j in enumerate(panel.weeks[left:right]):
        tables["certificates"].append(
            dict(
                **key,
                week=int(j),
                lead=cfg.lead,
                ratio=cfg.ratio,
                cap_percent=cfg.percent,
                capacity=int(caps[i]),
                incoming_limit=int(lower["arrival_caps"][i]),
                needs=int(lower["residual"][i]),
                price=int(lower["dual"][i]),
                opening_hold=lower["fixed_holding"] if i == 0 else 0,
                perfect_cost=lower["cost"],
                perfect_lost=lower["lost"],
                perfect_hold=lower["holding"],
            )
        )
    for method, book in books.items():
        s = summary(panel, stage, cfg, method, book)
        if s["cost"] < lower["cost"]:
            raise ArithmeticError("Policy beats fully informed optimum")
        tables["summary"].append(dict(**s, perfect_cost=lower["cost"]))
        by_group = list(group_results(panel, stage, cfg, method, book))
        tables["groups"].extend(by_group[:-1])
        if cfg.label != "main":
            continue
        losses = (d - book.filled).sum(axis=0)
        hold = book.end.sum(axis=0)
        costs = losses * cfg.ratio + hold
        cost_rows[method] = costs
        for t, w in enumerate(panel.weeks[left:right]):
            tag = dict(**key, method=method, week=int(w))
            n = int(d[:, t].sum())
            sold = n - int(losses[t])
            tables["weeks"].append(
                dict(
                    **tag,
                    units=n,
                    served=sold,
                    lost=int(losses[t]),
                    holding=int(hold[t]),
                    cost=int(costs[t]),
                    capacity=int(caps[t]),
                    orders=int(book.order[:, t].sum()),
                    received=int(book.received[:, t].sum()),
                    fill=divide(sold, n),
                )
            )
            if book.choices[t] is not None:
                tables["switches"].append(dict(**tag, **dict(zip(GROUPS, book.choices[t]))))
            plan = book.plans[t]
            if plan is not None:
                for g, group in enumerate(GROUPS):
                    idx = panel.groups == g
                    a = t + cfg.lead
                    actual = int(d[idx, a].sum())
                    got = int(book.filled[idx, a].sum())
                    tables["projection"].append(
                        dict(
                            **tag,
                            arrival=int(panel.weeks[left + a]),
                            group=group,
                            requested=plan.target,
                            applied=plan.applied,
                            minimum_order=plan.minimum_units,
                            paths=plan.path_count,
                            projected_demand_sum=int(plan.expected_demand_sum[g]),
                            projected_filled_sum=int(plan.expected_filled_sum[g]),
                            projected_fill=plan.fills()[g],
                            units=actual,
                            served=got,
                            fill=divide(got, actual),
                        )
                    )
    if cfg.label == "main" and stage == "evaluation":
        for base in sorted(
            {
                "mean4",
                "mean24",
                "emp12",
                "tsb",
                choices["cost"],
                choices["simple"],
                choices["robust"],
            }
        ):
            for method, cost in cost_rows.items():
                if method != base:
                    tables["paired"].append(
                        dict(
                            **key,
                            method=method,
                            baseline=base,
                            **pair_checks(cost, cost_rows[base]),
                        )
                    )


def replay(output):
    choices = validate()
    print("Development lock verified.", choices, flush=True)
    main = SETTINGS[0]
    tables = defaultdict(list)
    for name in CATALOGUES:
        panel = load(name)
        analyse(panel, "development", main, choices, tables)
        for cfg in SETTINGS:
            if cfg.label == "calendar" and name != "uk":
                continue
            print("Replay", name, cfg.label, flush=True)
            view = load(name, calendar=True) if cfg.label == "calendar" else panel
            analyse(view, "evaluation", cfg, choices, tables)
    for filename, records in tables.items():
        save(output / (filename + ".csv"), records)
    return sorted(tables)
