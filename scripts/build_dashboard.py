"""Compile a self-contained, offline bilingual viewer from reference tables."""

from pathlib import Path
import argparse
import json
import sys

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from retail_lab.capacity import queue, take, grouped_example
from retail_lab.data import weekly
from retail_lab.orders import RATIOS, POLICIES, next_period

REPORTS = ROOT / "reports"


def read(rel):
    return pd.read_csv(REPORTS / (rel + ".csv"))


def records(d):
    return json.loads(d.to_json(orient="records", double_precision=9))


def panel():
    source = weekly(ROOT / "data/public_weekly.csv")
    tab = next_period(source)
    counts = read("public/next_period")
    pd.testing.assert_frame_equal(
        tab, counts, check_dtype=False, check_exact=False, atol=1e-8, rtol=0
    )
    priorities = queue(tab["mean"].to_numpy(), max(RATIOS))
    # A common weight gives the same marginal priority sequence for all five
    # ratios. Changes to the ratio only affect the length of its useful prefix.
    for k in RATIOS:
        q = tab[f"q_{k}"].to_numpy()
        np.testing.assert_array_equal(take(priorities, len(q), int(q.sum())), q)
    limit = int(source.iloc[:, -4:].to_numpy().sum()) // 4
    pd.testing.assert_frame_equal(
        grouped_example(tab, 3, limit),
        read("public/capacity_group_example"),
        check_dtype=False,
        check_exact=False,
        atol=1e-8,
        rtol=0,
    )
    if not tab.item.str.fullmatch("P[0-9]+").all():
        raise ValueError("Expected UCI numeric product identifiers")
    table = tab[
        ["item", "mean", "previous_12_mean", "previous_12_zeros", *[f"q_{k}" for k in RATIOS]]
    ]
    values = json.loads(table.to_json(orient="values", double_precision=6))
    for row, tail in zip(values, source.iloc[:, -12:].to_numpy().tolist()):
        row.append(tail)
    return dict(plan=values, queue=priorities.tolist(), limit=limit, ratios=RATIOS)


def build():
    data = panel()

    def report(k, path, cols=None):
        df = read(path)
        data[k] = records(df if cols is None else df[cols.split()])

    report(
        "summary",
        "public/summary",
        "policy ratio n actual planned short excess loss coverage less_than point_rmse point_mae point_bias",
    )
    report("weekly", "public/weekly", "policy ratio week loss")
    report("bands", "public/bands", "policy ratio band n loss coverage")
    report("dev", "public/development", "policy loss")
    report("fixed", "public/fixed_action")
    report("intervals", "public/stability")
    report("cap", "public/capacity_bands")
    report("capWeek", "public/capacity_band_weeks", "week percent method loss")
    report("empCap", "public/capacity")
    report("depth", "archive/history_depth")
    report("support", "archive/history_depth_support", "period history median_prior_rows")
    report("stores", "sample/summary")
    data["names"] = {k: v[0] for k, v in POLICIES.items()}
    ties = read("public/tie_checks")
    data["ties"] = ties.groupby("convention").total_loss.sum().to_dict()
    data["flat"] = int(ties.query("convention=='lower'").tied_ranges.sum())
    data["wins"] = json.loads((REPORTS / "public/win_counts.json").read_text())
    data["stress"] = json.loads((REPORTS / "sample/pricing_support.json").read_text())[
        "bounded_stress"
    ]
    arc = (
        read("archive/coverage_check")
        .query("segment=='all'")
        .rename(
            columns=dict(rmse="mean_rmse", mae="mean_mae", wape="pooled_wape", bias="pooled_bias")
        )
    )
    data["stores"] += records(arc.assign(period="archive"))
    data["folds"] = records(
        read("sample/comparison").query(
            "phase=='later' and segment=='all' and model in ['H0','H9','M4','P9','P1']"
        )[["model", "origin", "rmse"]]
    )
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "index.html")
    parser.add_argument("--language", choices=["en", "zh"], default="en")
    args = parser.parse_args()
    template = (ROOT / "scripts/dashboard.template.html").read_text(encoding="utf8")
    data = json.dumps(build(), separators=(",", ":"), allow_nan=False, ensure_ascii=False).replace(
        "<", "\\u003c"
    )
    if template.count("/*PAYLOAD*/") != 1:
        raise ValueError("Template marker missing")
    output = template.replace("/*PAYLOAD*/", data).replace("__LANG__", args.language)
    args.out.write_text(output, encoding="utf8", newline="\n")
    print("Built", args.out.name, len(output.encode("utf8")), "bytes")


if __name__ == "__main__":
    main()
