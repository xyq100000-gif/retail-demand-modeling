"""Counterfactual catalogue updates with matched inventory and order limits."""

import csv
from pathlib import Path

import numpy as np

from .dispatch import apportion, counts
from .engine import Ledger
from .evidence import save
from .panels import ROOT, load
from .regional import load_export
from .selection import digest
from .targets import targets

METHODS = ("pooled", "emp12", "mean4", "season_trim")
RULES = ("frozen", "once", "rolling")
CHECKSUM = {
    "uk": "0c48b959efac26d397d580ab25658cb8472c4066c20f45df56d41f1023f69ae0",
    "export": "4a2dd03d5a944b77f4dc9915236d4029c30748a3dcc1626643179cdffbd78a07",
}


def full_range(name):
    panel = {"uk": lambda: load("uk"), "export": load_export}[name]()
    file = ROOT / "data" / (name + "_additions.csv")
    if digest(file) != CHECKSUM[name]:
        raise ValueError("Unexpected additions file")
    with file.open(encoding="utf8", newline="") as f:
        lines = csv.reader(f)
        head = next(lines)
        codes = tuple(r[0] for r in lines)
    if head != ["product"] + [f"W{i}" for i in range(104)] or len(
        set(codes + panel.products)
    ) != len(codes) + len(panel.products):
        raise ValueError("Overlapping product lists or incorrect calendar")
    extra = counts(
        np.loadtxt(file, dtype=np.int64, delimiter=",", skiprows=1, usecols=range(1, 105)), 2
    )
    if (
        extra.shape != (len(codes), 104)
        or extra[:, :52].any()
        or extra[:, 55].any()
        or not extra.any(axis=1).all()
    ):
        raise ValueError("Unexpected new product activity")
    order = np.argsort(panel.products + codes, kind="stable")
    full = np.concatenate([panel.x, extra[:, panel.weeks]])[order]
    return full, panel.start, panel.evaluation


def simulate(x, train, start, predict=targets):
    """Training end and evaluation start refer to operating weeks. Order after receipts."""
    x = counts(x, 2)
    n, stop = x.shape
    if not 0 < train < start < stop - 1 or start < 8:
        raise ValueError("Check the history and evaluation boundaries")
    fixed = x[:, :train].any(axis=1)
    initial = x[:, :start].any(axis=1)
    opening = np.where(fixed, np.rint(x[:, start - 8 : start].mean(axis=1)), 0).astype(
        np.int64
    )[:, None]
    orders = {"original": [], "expanded": []}
    books = {
        (c, r, m): Ledger.new(n, stop - start, opening)
        for c in orders
        for r in RULES
        for m in METHODS
    }
    for j, t in enumerate(range(start, stop)):
        history = x[:, :t]
        orders["original"].append(int(history[fixed, -4:].sum()) // 4)
        orders["expanded"].append(int(history[:, -4:].sum()) // 4)
        rules = {"frozen": fixed, "once": initial, "rolling": history.any(axis=1)}
        for rule, eligible in rules.items():
            fits = (
                predict(np.ascontiguousarray(history[eligible]), 1, 4) if t + 1 < stop else {}
            )
            for c, caps in orders.items():
                for m in METHODS:
                    ledger = books[c, rule, m]
                    on_hand = ledger.received[:, j] + (ledger.end[:, j - 1] if j else 0)
                    if t + 1 < stop:
                        request = np.maximum(fits[m] - on_hand[eligible], 0)
                        ledger.order[eligible, j] = apportion(request, caps[-1])
                        ledger.received[:, j + 1] = ledger.order[:, j]
                    ledger.filled[:, j] = np.minimum(on_hand, x[:, t])
                    ledger.end[:, j] = on_hand - ledger.filled[:, j]
    for (c, r, m), ledger in books.items():
        ledger.verify(x[:, start:], opening, np.array(orders[c]), 1)
        outside = ~{"frozen": fixed, "once": initial, "rolling": np.ones(n, bool)}[r]
        if ledger.order[outside].any():
            raise ArithmeticError("Orders placed for an excluded item")
        if (
            r == "rolling"
            and ((ledger.order > 0) & (x.cumsum(axis=1)[:, start - 1 : stop - 1] == 0)).any()
        ):
            raise ArithmeticError("An order predates first observation")
    return books, orders


def protected(x, train, start, reference, caps, predict=targets):
    """Rebuild orders from pre-decision history. Reference is used only after the loop."""
    fixed = x[:, :train].any(axis=1)
    opening = np.where(fixed, np.rint(x[:, start - 8 : start].mean(axis=1)), 0).astype(
        np.int64
    )[:, None]
    b = Ledger.new(len(x), x.shape[1] - start, opening)
    for j, t in enumerate(range(start, x.shape[1])):
        stock = b.received[:, j] + (b.end[:, j - 1] if j else 0)
        if t + 1 < x.shape[1]:
            h = x[:, :t]
            base = predict(np.ascontiguousarray(h[fixed]), 1, 4)["pooled"]
            old = apportion(np.maximum(base - stock[fixed], 0), caps[j])
            b.order[fixed, j] = old
            eligible = h.any(axis=1)
            additions = eligible & ~fixed
            requested = predict(np.ascontiguousarray(h[eligible]), 1, 4)["pooled"][
                ~fixed[eligible]
            ]
            new = apportion(
                np.maximum(requested - stock[additions], 0), caps[j] - int(old.sum())
            )
            b.order[additions, j] = new
            b.received[:, j + 1] = b.order[:, j]
        b.filled[:, j] = np.minimum(stock, x[:, t])
        b.end[:, j] = stock - b.filled[:, j]
    b.verify(x[:, start:], opening, np.array(caps), 1)
    for key in ("order", "received", "filled", "end"):
        if not np.array_equal(getattr(b, key)[fixed], getattr(reference, key)[fixed]):
            raise ArithmeticError("Incumbent trajectory changed")
    return b


def report(name):
    x, train, start = full_range(name)
    d = x[:, start:]
    fixed = x[:, :train].any(axis=1)
    added = ~fixed & x[:, :start].any(axis=1)
    recent = ~(fixed | added)
    books, orders = simulate(x, train, start)
    books["original", "protected", "pooled"] = protected(
        x, train, start, books["original", "frozen", "pooled"], orders["original"]
    )
    ref = ROOT / "results" / ("summary.csv" if name == "uk" else "regional_summary.csv")
    with ref.open(encoding="utf8", newline="") as f:
        main = {
            r["method"]: r
            for r in csv.DictReader(f)
            if r["panel"] == name and r["scenario"] == "main" and r["stage"] == "evaluation"
        }
    for (c, rule, m), book in books.items():
        units = int(d.sum())
        sold = int(book.filled.sum())
        holding = int(book.end.sum())
        never = int((d.any(axis=1) & ~book.filled.any(axis=1)).sum())
        cost = 4 * (units - sold) + holding
        if c == "original" and rule == "frozen":
            original = main[m]
            if (
                cost != int(original["cost"]) + 4 * int(d[~fixed].sum())
                or sold != int(original["served"])
                or int(book.order.sum()) != int(original["orders"])
            ):
                raise ValueError("Different fixed-cohort replay")
        yield dict(
            panel=name,
            budget=c,
            rule=rule,
            method=m,
            capacity=sum(orders[c][:-1]),
            orders=int(book.order.sum()),
            units=units,
            served=sold,
            fill=sold / units,
            holding=holding,
            cost=cost,
            active=int(d.any(axis=1).sum()),
            zero_service=never,
            original_units=int(d[fixed].sum()),
            original_served=int(book.filled[fixed].sum()),
            development_units=int(d[added].sum()),
            development_served=int(book.filled[added].sum()),
            recent_units=int(d[recent].sum()),
            recent_served=int(book.filled[recent].sum()),
        )


def replay_range(out: Path):
    save(out / "range.csv", (row for name in ("uk", "export") for row in report(name)))
