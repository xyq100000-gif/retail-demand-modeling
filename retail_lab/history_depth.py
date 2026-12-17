"""Exploratory sensitivity to the availability of past positive sales.

Separate from the frozen archive assessment. Feed this function a course panel
from panel(path) and the *unnormalised* source returned by verify(path, xlsx).
No contemporaneous predictors, future fields or archive test outcomes enter fit.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

PAIR = ["store", "item"]
KEY = PAIR + ["week"]
ORIGINS = ((96, 108), (108, 120), (120, 132), (132, 156))
METHODS = ("A", "B", "C")
HALF_LIFE = 13.0


def _prior_rows(course, source, origin):
    """Extract each prefix before inspecting sales. Never append the course to the archive."""
    a = course.loc[course.week.between(1, origin), KEY + ["units"]].copy()
    if a.empty:
        raise ValueError("Empty course history")
    starts = course.loc[course.week == 1, "stamp"].unique()
    if len(starts) != 1:
        raise ValueError("Invalid first week in course panel")
    first_stamp = int(starts[0])
    keep = source.WEEK_END_DATE.between(first_stamp, first_stamp + 7 * (origin - 1))
    b = source.loc[keep, ["STORE_NUM", "UPC", "WEEK_END_DATE", "UNITS"]].copy()
    b.columns = ["store", "item", "stamp", "units"]
    if ((b.stamp - first_stamp) % 7 != 0).any():
        raise ValueError("Calendar mismatch")
    b["week"] = ((b.pop("stamp") - first_stamp) // 7 + 1).astype(int)
    for col in PAIR:
        # The reference sheet stores the numeric identifiers as spreadsheet numbers.
        b[col] = b[col].astype("int64").astype(str)
    for data in (a, b):
        if data.empty or data.duplicated(KEY).any() or not data.week.between(1, origin).all():
            raise ValueError("Invalid training prefix")
        if not np.isfinite(data.units).all() or not data.units.gt(0).all():
            raise ValueError("Expected recorded positive sales")
    # Check that course history has not been double counted or assigned to wrong weeks.
    common = a.merge(b, on=KEY, how="inner", suffixes=("_a", "_b"), validate="one_to_one")
    if len(common) != len(a) or not common.units_a.eq(common.units_b).all():
        raise ValueError("Course training prefix differs from the verified archive")
    return a, b


def _predict(prefix, queries, origin, half_life=None):
    """Weighted ratio per pair, then product, then overall. No future quantity inputs."""
    if set(queries) != set(KEY):
        raise ValueError("Provide only store, item and week")
    if prefix.week.max() > origin or queries.week.min() <= origin:
        raise ValueError("Only pre-origin history and post-origin queries are allowed")
    if half_life is not None and half_life <= 0:
        raise ValueError("Half-life must be positive")
    w = (
        np.ones(len(prefix))
        if half_life is None
        else np.exp2((prefix.week.to_numpy() - origin) / half_life)
    )
    work = prefix.assign(w=w, yw=prefix.units.to_numpy() * w)
    pair_means = work.groupby(PAIR, observed=True)[["w", "yw"]].sum()
    item_means = work.groupby("item", observed=True)[["w", "yw"]].sum()
    pairs = pd.MultiIndex.from_frame(queries[PAIR])
    p = (pair_means.yw / pair_means.w).reindex(pairs).to_numpy()
    q = queries["item"].map(item_means.yw / item_means.w)
    fallback = q.fillna(work.yw.sum() / work.w.sum()).to_numpy()
    pred = np.where(np.isnan(p), fallback, p)
    if not np.isfinite(pred).all() or np.any(pred <= 0):
        raise ValueError("Invalid predicted mean")
    return pred


def _support(prefix, queries, origin):
    stats = prefix.groupby(PAIR, observed=True).week.agg(["size", "max"])
    counts = stats.reindex(pd.MultiIndex.from_frame(queries[PAIR]))
    return counts["size"].fillna(0).to_numpy(dtype=int), counts["max"].eq(origin).to_numpy()


def _forecast_block(course, source, origin, queries):
    a, b = _prior_rows(course, source, origin)
    out = pd.DataFrame({"week": queries.week.to_numpy(), "origin": origin})
    out["A"] = _predict(a, queries, origin)
    out["B"] = _predict(b, queries, origin)
    out["C"] = _predict(b, queries, origin, HALF_LIFE)
    out["count_A"], out["last_A"] = _support(a, queries, origin)
    out["count_B"], out["last_B"] = _support(b, queries, origin)
    return out, len(a), len(b)


def _summarise(frame, model):
    residual = frame[model].to_numpy() - frame.actual.to_numpy()
    volume = frame.actual.sum()
    return dict(
        n=len(frame),
        rmse=float(np.sqrt(np.mean(residual**2))),
        mae=float(np.mean(np.abs(residual))),
        wape=float(np.abs(residual).sum() / volume),
        bias=float(residual.sum() / volume),
    )


def _contrast(frame, candidate, base):
    """Paired weekly and 4-week scores. Positive reductions favour the candidate."""
    x = frame.assign(
        sse1=(frame[candidate] - frame.actual) ** 2, sse0=(frame[base] - frame.actual) ** 2
    )
    agg = x.groupby("week", sort=True).agg(
        sse0=("sse0", "sum"), sse1=("sse1", "sum"), n=("actual", "size")
    )
    if len(agg) % 4 or not np.all(np.diff(agg.index.to_numpy()) == 1):
        raise ValueError("Need consecutive weeks and complete 4-week blocks")
    blocks = agg.groupby(np.arange(len(agg)) // 4).sum()
    lo = blocks.sum() - blocks
    before = np.sqrt(agg.sse0.sum() / agg.n.sum())
    after = np.sqrt(agg.sse1.sum() / agg.n.sum())
    change = np.sqrt(lo.sse0 / lo.n) - np.sqrt(lo.sse1 / lo.n)
    return dict(
        candidate=candidate,
        comparator=base,
        n=len(frame),
        rmse_reduction=before - after,
        relative_reduction=(before - after) / before,
        weekly_wins=int((agg.sse1 < agg.sse0).sum()),
        weeks=len(agg),
        block_wins=int((blocks.sse1 < blocks.sse0).sum()),
        blocks=len(blocks),
        omit_one_block_min=change.min(),
        omit_one_block_max=change.max(),
    )


def history_depth(course, source):
    """Return aggregate DataFrames only. No model or prediction from the main study is changed."""
    pieces, size_rows = [], []
    for origin, end in ORIGINS:
        mask = course.week.between(origin + 1, end)
        query = course.loc[mask, KEY].copy()
        if query.duplicated(KEY).any() or query.week.nunique() != end - origin:
            raise ValueError("Incomplete or duplicated query set")
        predictions, n_a, n_b = _forecast_block(course, source, origin, query)
        # Read query labels only after every estimate for this block is ready.
        predictions["actual"] = course.loc[mask, "units"].to_numpy()
        if not np.isfinite(predictions.actual).all() or not predictions.actual.gt(0).all():
            raise ValueError("Expected positive evaluation observations")
        pieces.append(predictions)
        size_rows.append(dict(origin=origin, end=end, sample_history=n_a, archive_history=n_b))
    pooled = pd.concat(pieces[:3], ignore_index=True)
    metrics, contrasts, supports, bins = [], [], [], []
    for frame in [*pieces[:3], pooled, pieces[3]]:
        period = f"W{frame.week.min()}-{frame.week.max()}"
        for model in METHODS:
            metrics.append(dict(period=period, model=model, **_summarise(frame, model)))
        for model, base in (("B", "A"), ("C", "B")):
            contrasts.append(dict(period=period, **_contrast(frame, model, base)))
        for src in ("A", "B"):
            counts = frame["count_" + src]
            supports.append(
                dict(
                    period=period,
                    history=src,
                    n=len(frame),
                    median_prior_rows=float(counts.median()),
                    mean_prior_rows=float(counts.mean()),
                    pair_fallback_rows=int(counts.eq(0).sum()),
                    pair_fallback_rate=float(counts.eq(0).mean()),
                    pair_observed_at_cutoff=int(frame["last_" + src].sum()),
                    cutoff_observation_rate=float(frame["last_" + src].mean()),
                )
            )
        for label, filt in [
            ("0-4", frame.count_A.lt(5)),
            ("5-9", frame.count_A.between(5, 9)),
            ("10+", frame.count_A.ge(10)),
        ]:
            segment = frame.loc[filt]
            if len(segment) >= 20:
                for model in METHODS:
                    bins.append(
                        dict(
                            period=period,
                            sample_prior_rows=label,
                            model=model,
                            **_summarise(segment, model),
                        )
                    )
    return {
        "history_depth": pd.DataFrame(metrics),
        "history_depth_pairs": pd.DataFrame(contrasts),
        "history_depth_support": pd.DataFrame(supports),
        "history_depth_strata": pd.DataFrame(bins),
        "history_depth_counts": pd.DataFrame(size_rows),
    }


def write_history_depth(course, source, out):
    """Write five aggregate-only files. Original inputs must already be verified."""
    tables = history_depth(course, source)
    target = Path(out)
    target.mkdir(parents=True, exist_ok=True)
    for name, frame in tables.items():
        frame.to_csv(target / f"{name}.csv", index=False, float_format="%.9f", lineterminator="\n")
    return tables
