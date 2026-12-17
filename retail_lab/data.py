"""Data boundaries and a deterministic synthetic input for the private track."""

from __future__ import annotations

import hashlib
import sqlite3
from contextlib import closing
from pathlib import Path
import math

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
FIELDS = {
    "BASE_PRICE": "base",
    "PRICE": "price",
    "WEEK_END_DATE": "stamp",
    "STORE_NUM": "store",
    "UPC": "item",
    "MANUFACTURER": "maker",
    "DISPLAY": "display",
    "FEATURE": "feature",
    "TPR_ONLY": "tpr",
    "UNITS": "units",
}
FLAGS = ["display", "feature", "tpr"]
KEY = ["store", "item", "week"]


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def query(df, name, filename):
    """Only bundled SQL statements are accepted. No SQL is read from input rows."""
    with closing(sqlite3.connect(":memory:")) as db:
        db.create_function("sqrt", 1, math.sqrt)
        df.to_sql(name, db, index=False)
        return pd.read_sql_query((ROOT / "sql" / filename).read_text(encoding="utf-8"), db)


def panel(path):
    frame = pd.read_csv(path, dtype={"STORE_NUM": str, "UPC": str, "MANUFACTURER": str})
    if not set(FIELDS).issubset(frame):
        raise ValueError("Grocery schema mismatch. See data/README.md")
    d = frame[list(FIELDS)].rename(columns=FIELDS).copy()
    if d.isna().any().any() or d.empty:
        raise ValueError("Missing value or empty input")
    for col in ["store", "item", "maker"]:
        d[col] = d[col].astype(str).str.strip()
        if d[col].eq("").any():
            raise ValueError("Blank ID")
    for col in ["base", "price", "stamp", "units", *FLAGS]:
        d[col] = pd.to_numeric(d[col], errors="raise")
        if not np.isfinite(d[col]).all():
            raise ValueError("Non-finite value")
    if (d[["price", "base"]] <= 0).any().any() or not d[FLAGS].isin([0, 1]).all().all():
        raise ValueError("Non-positive price or invalid indicator")
    if (d.units < 0).any() or (d.units % 1 != 0).any():
        raise ValueError("Expected non-negative integer counts")
    if (d.stamp % 1 != 0).any() or not np.all(np.diff(sorted(d.stamp.unique())) == 7):
        raise ValueError("Week markers must be integers spaced seven units apart")
    d["week"] = 1 + ((d.stamp - d.stamp.min()) // 7).astype(int)
    if d.duplicated(KEY).any():
        raise ValueError("Duplicate store/item/week")
    if d.groupby("item").maker.nunique().max() > 1:
        raise ValueError("Inconsistent manufacturer within item")
    d["promo"] = d[FLAGS].max(axis=1).astype(int)
    d["discount"] = 1 - d.price / d.base
    return d.sort_values(["week", "store", "item"]).reset_index(drop=True)


def audit(d):
    row = query(d, "sales", "panel_audit.sql").iloc[0]
    out = {k: int(v) for k, v in row.items()}
    out["grid_share"] = out["rows"] / (out["weeks"] * out["items"] * out["stores"])
    gaps = d.groupby(["store", "item"]).week.diff().dropna()
    out["median_gap"] = float(gaps.median()) if len(gaps) else None
    out["median_pair_rows"] = float(d.groupby(["store", "item"]).size().median())
    return out


def synthetic(seed=1729):
    """Independent artificial process; never estimates parameters from coursework."""
    rng = np.random.default_rng(seed)
    ns, ni, nw = 42, 9, 156
    grid = np.indices((nw, ns, ni)).reshape(3, -1).T
    week, store, item = grid[rng.random(len(grid)) < 0.145].T
    n = len(week)
    base = np.round(rng.uniform(3, 8, ni)[item] + 0.003 * week + rng.normal(0, 0.10, n), 2)
    ad = rng.binomial(1, 0.15, n)
    dsp = rng.binomial(1, 0.07 + 0.45 * ad, n)
    tpr = (ad + dsp == 0) * rng.binomial(1, 0.12, n)
    cut = np.minimum(0.5, (0.04 + 0.29 * rng.random(n)) * (ad + dsp + tpr > 0))
    price = np.round(base * (1 - cut), 2)
    eta = (
        1.9
        + rng.normal(0, 0.35, ns)[store]
        + rng.normal(0, 0.28, ni)[item]
        + rng.normal(0, 0.19, (ns, ni))[store, item]
        + 0.12 * np.sin(week * 2 * np.pi / 52)
        + cut * rng.uniform(0.9, 3.8, ni)[item]
        + 0.36 * ad
        + 0.30 * dsp
    )
    units = rng.poisson(rng.gamma(6, np.exp(eta) / 6))
    data = pd.DataFrame(
        {
            "BASE_PRICE": base,
            "PRICE": price,
            "WEEK_END_DATE": 49000 + week * 7,
            "STORE_NUM": [f"S{i:03}" for i in store],
            "UPC": [f"P{i:03}" for i in item],
            "MANUFACTURER": [f"M{i%3}" for i in item],
            "DISPLAY": dsp,
            "FEATURE": ad,
            "TPR_ONLY": tpr.astype(int),
            "UNITS": units,
        }
    )
    return data.loc[data.UNITS > 0].reset_index(drop=True)


def weekly(path):
    keys = ["Product_Code"] + [f"W{k}" for k in range(52)]
    d = pd.read_csv(path, dtype={"Product_Code": str}, usecols=keys)[keys]
    if d.isna().any().any() or d.Product_Code.duplicated().any() or d.empty:
        raise ValueError("Expected a complete one-row-per-product matrix")
    if d.Product_Code.str.match(r"^\s*[=+@-]|^\s*$").any():
        raise ValueError("Use safe non-empty product codes")
    if d.Product_Code.str.contains(r"[\r\n\t]").any():
        raise ValueError("Product codes must fit on one line")
    mat = d.sort_values("Product_Code").set_index("Product_Code")
    a = mat.to_numpy(float)
    if not np.isfinite(a).all() or (a < 0).any() or (a % 1 != 0).any():
        raise ValueError("Invalid weekly quantity")
    return mat.astype(int)
