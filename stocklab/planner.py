"""A worked next order, separate from the scored policies and test dates."""

import csv
import json
from pathlib import Path

import numpy as np

from .dispatch import GROUPS, allocate, scenarios, natural
from .evidence import save


def opening_state(panel, lead, path=None):
    if lead not in (0, 1, 2):
        raise ValueError("Use lead 0, 1 or 2")
    if path is None:
        usual = np.rint(panel.x[:, -8:].mean(axis=1)).astype(np.int64)
        return (usual if lead else usual * 0), np.repeat(
            usual[:, None], max(0, lead - 1), axis=1
        )
    fields = ["product", "available"] + (["due_1"] if lead == 2 else [])
    rows = {}
    allowed = set(panel.products)
    with Path(path).open(encoding="utf-8-sig", newline="") as file:
        data = csv.reader(file)
        if next(data, None) != fields:
            raise ValueError(f"Expected inventory header {','.join(fields)}")
        for row in data:
            if len(row) != len(fields) or row[0] not in allowed or row[0] in rows:
                raise ValueError("Invalid, repeated or unrecognised product")
            if any(not (s.isascii() and s.isdigit() and int(s) <= 10**7) for s in row[1:]):
                raise ValueError("Inventory needs nonnegative integer units up to ten million")
            rows[row[0]] = list(map(int, row[1:]))
    if len(rows) != len(allowed):
        raise ValueError("Inventory must cover all product codes")
    state = np.asarray([rows[k] for k in panel.products])
    return state[:, 0], state[:, 1:]


def propose(panel, capacity, lead=1, ratio=4, floor=70, inventory=None):
    if natural(capacity) > 10**8 or ratio not in (2, 4, 8):
        raise ValueError("Use a supported scenario")
    stock, pipe = opening_state(panel, lead, inventory)
    need, demand = scenarios(panel.x, stock, pipe, lead, 24)
    p = allocate(need, demand, panel.groups, capacity, ratio, floor)
    served = demand - np.maximum(need - p.order[:, None], 0)
    lines = [
        dict(
            product=code,
            group=GROUPS[panel.groups[i]],
            available=int(stock[i]),
            due_1=int(pipe[i, 0]) if pipe.shape[1] else None,
            order=int(p.order[i]),
            expected_request=float(demand[i].mean()),
            expected_filled=float(served[i].mean()),
        )
        for i, code in enumerate(panel.products)
    ]
    info = dict(
        panel=panel.name,
        method="24 recent paths",
        inventory="supplied" if inventory else "illustrative",
        lead=lead,
        ratio=ratio,
        capacity=capacity,
        requested_floor=floor,
        applied_floor=p.applied,
        minimum_units=p.minimum_units,
        ordered=int(p.order.sum()),
        expected_fills=dict(zip(GROUPS, p.fills())),
        unobserved=True,
    )
    return lines, info


def save_plan(panel, output, **kwargs):
    rows, info = propose(panel, **kwargs)
    save(output / "order.csv", rows)
    with (output / "decision.json").open("x", encoding="utf8", newline="\n") as f:
        f.write(json.dumps(info, indent=2, allow_nan=False) + "\n")
    print(
        "Units ordered",
        info["ordered"],
        "of",
        info["capacity"],
        "· modelled floor",
        info["applied_floor"],
    )
