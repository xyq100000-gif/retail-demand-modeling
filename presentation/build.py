"""Embed the public result tables in an offline, dependency-free reader."""

import argparse
import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HERE = ROOT / "presentation"
RESULTS = ROOT / "results"


def read_csv(name):
    def number(x):
        if x is None or x == "":
            return None
        try:
            return int(x)
        except ValueError:
            try:
                return float(x)
            except ValueError:
                return x

    with (RESULTS / name).open(encoding="utf-8-sig", newline="") as f:
        return [{k: number(v) for k, v in r.items()} for r in csv.DictReader(f)]


def read_json(name):
    return json.loads((RESULTS / name).read_text(encoding="utf-8"))


def payload():
    import sys

    sys.path.insert(0, str(ROOT))
    import numpy as np

    from stocklab.panels import load
    from stocklab.planner import opening_state
    from stocklab.dispatch import scenarios

    def records(label):
        return [
            r
            for prefix in ("", "regional_")
            for r in read_csv(prefix + label + ".csv")
            if r["stage"] == "evaluation"
        ]

    p = load("uk")
    stock, pipe = opening_state(p, 1)
    needs, demand = scenarios(p.x, stock, pipe, 1, 24)
    codes = [
        [
            code,
            int(p.groups[i]),
            int(stock[i]),
            int(demand[i].sum()),
            sorted(int(n) for n in needs[i] if n),
        ]
        for i, code in enumerate(p.products)
    ]
    return dict(
        summary=records("summary"),
        pairs=records("paired"),
        weeks=[
            [
                r[k]
                for k in (
                    "panel",
                    "method",
                    "week",
                    "units",
                    "served",
                    "holding",
                    "cost",
                    "orders",
                    "received",
                    "capacity",
                )
            ]
            for r in records("weeks")
        ],
        service=[
            [
                r[k]
                for k in (
                    "panel",
                    "method",
                    "group",
                    "arrival",
                    "requested",
                    "applied",
                    "projected_demand_sum",
                    "projected_filled_sum",
                    "units",
                    "served",
                )
            ]
            for r in records("projection")
            if r["method"].startswith("floor")
        ],
        ranges=read_csv("range.csv"),
        codes=codes,
        capacity=int(p.x[:, -4:].sum()) // 4,
    )


def build():
    html = (HERE / "template.html").read_text(encoding="utf-8")
    for key, name in [("APP", "views.js"), ("BASE", "common.js"), ("STYLE", "views.css")]:
        html = html.replace("__" + key + "__", (HERE / name).read_text(encoding="utf-8"))
    raw = json.dumps(payload(), ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    html = html.replace("__PAYLOAD__", raw.replace("<", "\\u003c"))
    return html.encode("utf-8")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--out", type=Path, help="Write to a new file. Default verifies index.html."
    )
    out = ap.parse_args().out
    result = build()
    if out is None:
        if result != (ROOT / "index.html").read_bytes().replace(b"\r\n", b"\n"):
            raise SystemExit("Viewer differs from index.html")
        print("Offline viewer matches.")
    else:
        with out.open("xb") as f:
            f.write(result)
        print(f"Wrote {len(result)} bytes.")
