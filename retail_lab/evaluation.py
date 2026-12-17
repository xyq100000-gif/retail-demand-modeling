"""Rolling selection, later confirmation and replay. No per-row outputs are written."""

import json
from pathlib import Path

import numpy as np
import pandas as pd
from threadpoolctl import threadpool_limits

from .data import ROOT, audit, digest, panel, query
from .models import MODELS, predict, BLENDS


def save_json(path, obj):
    path.write_text(
        json.dumps(obj, indent=2, ensure_ascii=False, allow_nan=False) + "\n",
        encoding="utf8",
        newline="\n",
    )


def save_table(path, df):
    df.to_csv(path, index=False, float_format="%.9f", lineterminator="\n")


def scoring_rows(train, test, codes, horizon=None):
    rows = []
    for code in codes:
        spec = MODELS[code]
        fitted = predict(train, test[spec.inputs], code)
        rows.append(
            test[["units", "week", "promo"]].assign(
                origin=int(train.week.max()),
                horizon=horizon or int(test.week.nunique()),
                track=spec.track,
                model=code,
                fitted=fitted,
            )
        )
    return pd.concat(rows, ignore_index=True)


def evaluate(scores):
    return query(scores, "scores", "evaluation.sql")


def weekly_errors(scores):
    d = scores.assign(err=scores.fitted - scores.units)
    d = d.assign(sae=d.err.abs(), sse=d.err**2)
    return d.groupby(["origin", "week", "model"], sort=True, as_index=False).agg(
        actual=("units", "sum"),
        predicted=("fitted", "sum"),
        sae=("sae", "sum"),
        sse=("sse", "sum"),
        n=("units", "size"),
    )


def paired_blocks(week_stats, candidate, legacy, length=3, seed=617, draws=3000):
    """Paired circular block resampling within each origin. A sensitivity range only."""
    rng = np.random.default_rng(seed)
    delta = np.zeros(draws)
    base = []
    challenger = []
    for origin, df in week_stats.groupby("origin"):
        a = df[df.model == candidate].sort_values("week")
        b = df[df.model == legacy].sort_values("week")
        if not np.array_equal(a.week, b.week) or not np.array_equal(a.n, b.n):
            raise ValueError("Unmatched samples")
        size = len(a)
        starts = rng.integers(size, size=(draws, int(np.ceil(size / length))))
        loc = (starts[..., None] + np.arange(length)) % size
        loc = loc.reshape(draws, -1)[:, :size]

        def rmse(rows):
            return np.sqrt(rows.sse.to_numpy()[loc].sum(1) / rows.n.to_numpy()[loc].sum(1))

        delta += rmse(a) - rmse(b)
        base.append(np.sqrt(b.sse.sum() / b.n.sum()))
        challenger.append(np.sqrt(a.sse.sum() / a.n.sum()))
    delta /= len(base)
    return dict(
        candidate=candidate,
        comparator=legacy,
        weeks=len(week_stats.week.unique()),
        block_weeks=length,
        draws=draws,
        delta_rmse=float(np.mean(challenger) - np.mean(base)),
        p025=float(np.quantile(delta, 0.025)),
        p975=float(np.quantile(delta, 0.975)),
    )


def scenario_audit(train, test, code):
    """Stress-test conditional predictions. Hold observed labels fixed for sensitivity only."""
    out = []
    for label, depth in [
        ("as_recorded", test.discount),
        ("minus_5pp", test.discount - 0.05),
        ("plus_5pp", test.discount + 0.05),
        ("round_to_5pp", np.round(test.discount * 20) / 20),
    ]:
        x = test[MODELS[code].inputs].copy()
        x["discount"] = depth
        x["price"] = x.base * (1 - depth)
        if (x.price <= 0).any():
            raise ValueError("Price stress produced nonpositive inputs")
        q = predict(train, x, code)
        err = q - test.units.to_numpy()
        out.append(
            dict(
                model=code,
                scenario=label,
                mean_prediction=q.mean(),
                bias=err.sum() / test.units.sum(),
                rmse=np.sqrt(np.mean(err**2)),
            )
        )
    return pd.DataFrame(out)


def grocery_study(path, out, development_only=False):
    out = Path(out)
    out.mkdir(exist_ok=True, parents=True)
    config = json.loads((ROOT / "docs/sample_lock.json").read_text(encoding="utf8"))
    if config["plan_sha"] != digest(ROOT / "docs/protocol.md"):
        raise ValueError("Protocol file has changed. Check line endings or relock deliberately.")
    if config["blend"] != json.loads(json.dumps(BLENDS)) or set(config["candidates"]) != set(
        MODELS
    ) - {config["diagnostic"]}:
        raise ValueError("Model list or blend has changed")
    for k, v in config["candidates"].items():
        if v != MODELS[k].config():
            raise ValueError(f"Locked model {k} has changed")
    df = panel(path)
    if df.week.max() < 156 and not (development_only and df.week.max() >= 96):
        raise ValueError("Expected at least 156 weeks or a 96-week development prefix")
    df = df.loc[df.week <= (96 if development_only else 156)].copy()
    save_json(out / "panel_audit.json", audit(df))
    early = config["early_origins"]
    later = config["later_origins"]
    h, c = config["history"], config["conditional"]
    shortlist = list(dict.fromkeys(["H0", "H1", "H2", h, "D1", "M3", "M4", "M5", "P1", "P4", c]))
    reports = []
    weekly = []
    with threadpool_limits(limits=1):
        for end in early + ([] if development_only else later + [132]):
            train = df[df.week <= end]
            n = 24 if end == 132 else 12
            test = df[df.week.between(end + 1, end + n)]
            if test.week.nunique() != n:
                raise ValueError("Missing a scoring week")
            codes = list(config["candidates"]) + ["D1"] if end in early else shortlist
            s = scoring_rows(train, test, codes)
            reports.append(evaluate(s))
            weekly.append(weekly_errors(s[s.model.isin(shortlist)]))
            if end == 132:
                save_table(out / "price_stress.csv", scenario_audit(train, test, c))
    table = pd.concat(reports, ignore_index=True)
    weeks = pd.concat(weekly, ignore_index=True)
    table["phase"] = np.where(
        table.origin.isin(early),
        "development",
        np.where(table.origin.isin(later), "later", "replay"),
    )
    subset = table[
        (table.phase == "development") & (table.segment == "all") & (table.model != "D1")
    ]
    ranking = subset.groupby(["track", "model"], as_index=False).agg(
        mean_rmse=("rmse", "mean"), mean_mae=("mae", "mean"), worst_fold_rmse=("rmse", "max")
    )
    save_table(out / "development.csv", ranking.sort_values(["track", "mean_rmse"]))
    save_table(out / "comparison.csv", table)
    save_table(out / "weeks.csv", weeks)
    if development_only:
        return
    groups = dict(later=later, legacy_bridge=[72, 84, *later], replay=[132])
    summaries = []
    intervals = []
    for label, origins in groups.items():
        block = table[
            (table.segment == "all") & table.origin.isin(origins) & table.model.isin(shortlist)
        ]
        for (track, model), p in block.groupby(["track", "model"]):
            summaries.append(
                dict(
                    period=label,
                    track=track,
                    model=model,
                    n=int(p.n.sum()),
                    windows=len(p),
                    mean_rmse=p.rmse.mean(),
                    pooled_rmse=np.sqrt(p.sse.sum() / p.n.sum()),
                    mean_mae=p.mae.mean(),
                    pooled_wape=p.sae.sum() / p.actual.sum(),
                    pooled_bias=(p.predicted.sum() - p.actual.sum()) / p.actual.sum(),
                )
            )
        if label != "legacy_bridge":
            for m, base in [(h, "H0"), (h, "H1"), (c, "M4")]:
                for length in [2, 3, 6]:
                    interval = paired_blocks(weeks[weeks.origin.isin(origins)], m, base, length)
                    intervals.append(dict(period=label, **interval))
    save_table(out / "summary.csv", pd.DataFrame(summaries))
    save_table(out / "block_sensitivity.csv", pd.DataFrame(intervals))
