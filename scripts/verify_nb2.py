"""Numerical cross-check for H9 and P9, independent of the main design builder.
Inputs use source column names plus ordinal wk. Requires seen store/item levels.
No rerun is needed to use the main package. This verification only reads data.
"""

from pathlib import Path
import argparse
import numpy as np
import pandas as pd
from scipy import sparse
from scipy.sparse.linalg import spsolve
from threadpoolctl import threadpool_limits


def shadow(train, future, profile):
    conditional = profile == "P9"
    alpha = 0.12 if conditional else 0.20
    pool = 160 if conditional else 250
    w = 1 + alpha * train.UNITS.mean()
    y = train.UNITS.to_numpy(float)
    n = len(train)
    d = pd.concat([train, future], ignore_index=True)
    penalty = []
    blocks = []

    def add(z, cost=0):
        if not sparse.issparse(z):
            z = sparse.csr_matrix(np.asarray(z).reshape(len(d), -1))
        blocks.append(z)
        penalty.extend([cost] * z.shape[1])

    def onehot(idx, drop=True, assert_known=True):
        ix = pd.Index(pd.unique(idx[:n])).get_indexer(idx)
        if assert_known:
            assert np.min(ix) >= 0
        pos = np.where(ix >= int(drop))[0]
        return sparse.csr_matrix(
            (np.ones(len(pos)), (pos, ix[pos] - int(drop))),
            shape=(len(ix), int(ix.max()) + 1 - int(drop)),
        )

    add(np.ones(len(d)))
    add(onehot(d.UPC))
    add(onehot(d.STORE_NUM))
    pair = pd.MultiIndex.from_frame(d[["STORE_NUM", "UPC"]])
    add(onehot(pair, False, False), pool)
    for k in (1, 2):
        t = d.wk.to_numpy() * 2 * np.pi * k / 52
        add(np.sin(t))
        add(np.cos(t))
    if conditional:
        add((np.log(d.BASE_PRICE) - np.log(train.BASE_PRICE).mean()) / 0.25)
        features = [
            (1.0 - d.PRICE.to_numpy() / d.BASE_PRICE.to_numpy()) * 5,
            d.DISPLAY.to_numpy(),
            d.FEATURE.to_numpy(),
            d.TPR_ONLY.to_numpy(),
        ]
        for col in features:
            add(col)
        full = onehot(d.UPC, False)
        for col in features:
            add(full.multiply(col[:, None]), 300)
    X = sparse.hstack(blocks, format="csr")
    P = np.asarray(penalty) / w
    mat = X[:n]
    b = np.zeros(len(P))
    b[0] = np.log(y.mean())

    def obj(theta):
        eta = mat @ theta
        return (
            np.sum((y + 1.0 / alpha) * np.logaddexp(0.0, np.log(alpha) + eta) - y * eta)
            + 0.5 * (P * theta) @ theta
        )

    for i in range(100):
        mu = np.exp(mat @ b)
        score = mat.T @ ((mu - y) / (1.0 + alpha * mu)) + P * b
        f = mu / (1.0 + alpha * mu)
        h = mat.T @ mat.multiply(f[:, None]) + sparse.diags(P)
        delta = spsolve(h.tocsc(), score)
        mult = 1.0
        while obj(b - mult * delta) > obj(b) + 1e-9:
            mult *= 0.5
            if mult < 2**-20:
                raise ValueError("line search failed")
        b -= mult * delta
        if np.max(abs(delta)) < 5.0e-8:
            break
    assert i < 99
    return np.exp(X[n:] @ b), i


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source_csv", type=Path)
    parser.add_argument("comparison_csv", type=Path)
    args = parser.parse_args()
    ref = pd.read_csv(args.comparison_csv)
    ref = ref.loc[ref.segment == "all"].copy()
    x = pd.read_csv(args.source_csv, dtype={"STORE_NUM": str, "UPC": str})
    x["wk"] = 1 + ((x.WEEK_END_DATE - x.WEEK_END_DATE.min()) // 7).astype(int)
    d = x[x.wk <= 132].sort_values(["wk", "STORE_NUM", "UPC"]).reset_index(drop=True)
    if d.wk.nunique() != 132:
        raise ValueError("Expected 132 complete weekly positions for this audit")
    anchors = (60, 72, 84, 96, 108, 120)
    diffs = []
    for t in anchors:
        a = d[d.wk <= t]
        b = d[(d.wk > t) & (d.wk <= t + 12)]
        for code in ("H9", "P9"):
            pred, iters = shadow(a, b.drop(columns="UNITS"), code)
            errors = pred - b.UNITS.to_numpy()
            match = ref.loc[(ref.origin == t) & (ref.model == code)]
            if len(match) != 1:
                raise ValueError(f"Expected one forecast summary for {code} at {t}")
            actual = match[["rmse", "mae"]].to_numpy(float).ravel()
            estimate = np.array([np.sqrt(np.mean(errors**2)), np.mean(np.abs(errors))])
            err = np.abs(estimate - actual)
            diffs.extend(err)
            print(
                f"{t} {code} {iters+1} updates, RMSE {estimate[0]:.6f}, MAE {estimate[1]:.6f}, max abs diff {err.max():.2e}"
            )
    print(f"Maximum difference across {len(diffs)} summary statistics {max(diffs):.2e}")
    if max(diffs) > 1e-4:
        raise RuntimeError("Metrics deviate from the fitted reference")


if __name__ == "__main__":
    with threadpool_limits(limits=1):
        main()
