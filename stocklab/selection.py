"""Separate deterministic development from evaluation."""

import hashlib
import json

from .engine import Setting, run, select, summary
from .panels import CATALOGUES, ROOT, load


def digest(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def develop():
    rows = {}
    for name in CATALOGUES:
        panel = load(name, development_only=True)
        books = run(panel, "development")
        rows[name] = [
            summary(panel, "development", Setting(), key, book) for key, book in books.items()
        ]
    choices = select(rows["uk"])
    tables = {n: {r["method"]: r["cost"] for r in rs} for n, rs in rows.items()}
    if set(tables["uk"]) != set(tables["weekly"]):
        raise ValueError("Candidate sets must match")
    costs = tables["weekly"]
    choices["local"] = min(costs, key=lambda k: (costs[k], k))

    def worst_gap(k):
        return max(c[k] / min(c.values()) for c in tables.values())

    choices["robust"] = min(costs, key=lambda k: (worst_gap(k), k))
    source = [
        "stocklab/" + key + ".py"
        for key in ("adaptive", "carry", "engine", "dispatch", "targets", "selection", "panels")
    ]
    source += [
        "data/uk_weekly.csv",
        "data/public_weekly.csv",
        "docs/design.md",
        "docs/challenges.md",
    ]
    return dict(
        choices=choices,
        costs=tables,
        uk_slow_fill_times_1e8={
            b["method"]: int(b["slow_fill"] * 10**8 + 0.5) for b in rows["uk"]
        },
        sha256={p: digest(ROOT / p) for p in source},
    )


def validate():
    saved = json.loads((ROOT / "docs/development.json").read_text(encoding="utf8"))
    actual = develop()
    if saved != actual:
        raise ValueError("Reconstructed development scores or method hashes changed")
    return actual["choices"]


def stress_methods(choices):
    keep = [v for v in choices.values() if isinstance(v, str)]
    return sorted(
        set(keep)
        | {
            "mean4",
            "mean24",
            "emp12",
            "emp26",
            "tsb",
            "tsb75",
            "path24",
            "floor70",
            "floor85",
            "carry4",
            "adaptive",
        }
    )
