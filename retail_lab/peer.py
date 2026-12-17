"""Frozen lightweight challengers for sampled retail-panel units.

Uses only training labels. Input data frames contain STORE_NUM, UPC, MANUFACTURER
and numeric ordinal week from the same origin. WEEK_END_DATE is not accepted as a
week index (it is a 7-day step serial date). The conditional variant additionally
requires five same-week covariates. No fitting on future rows, even for scaling.
"""
import numpy as np
import pandas as pd
from scipy import sparse
from scipy.optimize import minimize

_BASE = ["STORE_NUM", "UPC", "MANUFACTURER"]
_PLAN = ["BASE_PRICE", "PRICE", "DISPLAY", "FEATURE", "TPR_ONLY"]


def _encoded(train_values, score_values):
    categories = pd.Index(pd.unique(train_values))

    def transform(column):
        code = categories.get_indexer(column)
        rows = np.flatnonzero(code >= 0)
        return sparse.csr_matrix((np.ones(len(rows)), (rows, code[rows])),
                                 shape=(len(code), len(categories)))

    return transform(train_values), transform(score_values)


def fit_predict(train, future, plan=False, week_col="wk", *, cap_override=None):
    """Predict on a fixed horizon after train. Non-plan needs no future plan fields.

    Returns a one-dimensional NumPy array aligned to the supplied future rows.
    cap_override=False is solely for a sensitivity check of the conditional fit.
    """
    if len(train) == 0 or len(future) == 0:
        raise ValueError("Both partitions must be nonempty")
    if train[week_col].max() >= future[week_col].min():
        raise ValueError("Every score row must follow the training interval")
    cols = [week_col] + _BASE + (_PLAN if plan else [])
    a = train[cols].reset_index(drop=True)
    b = future[cols].reset_index(drop=True)
    if a.isna().any().any() or b.isna().any().any():
        raise ValueError("Missing model fields")
    y = train["UNITS"].to_numpy(float)
    if not np.isfinite(y).all() or min(y) < 0 or y.mean() <= 0:
        raise ValueError("Expected nonnegative units with positive mean")
    blocks, penalties = [], []

    def term(planes, penalty):
        u, v = planes
        if not sparse.issparse(u):
            u = sparse.csr_matrix(np.asarray(u, dtype=float).reshape(len(a), -1))
            v = sparse.csr_matrix(np.asarray(v, dtype=float).reshape(len(b), -1))
        blocks.append((u, v))
        penalties.extend([penalty] * u.shape[1])

    term((np.ones(len(a)), np.ones(len(b))), 0.)
    for col, weight in (("UPC", 1.5), ("STORE_NUM", 5.)):
        term(_encoded(a[col], b[col]), weight)
    if plan:
        t0 = a[week_col].max()
        term(tuple((d[week_col].to_numpy() - t0) / 52. for d in (a, b)), 20.)
    for k in (1, 2):
        for f in (np.sin, np.cos):
            term(tuple(f(2*np.pi*k*d[week_col].to_numpy() / 52.) for d in (a, b)), 30.)
    # Sparse groups shrink more. The history-only setting uses stronger pooling
    # because promotion-driven demand variation is largely unobserved there.
    shrink = 3. if plan else 9.
    for col, weight in (("MANUFACTURER", 23.), ("UPC", 85.)):
        # MultiIndex avoids string delimiter collisions in category labels.
        left, right = [pd.MultiIndex.from_frame(d[["STORE_NUM", col]]) for d in (a, b)]
        term(_encoded(left, right), weight * shrink)
    if plan:
        if min(a.BASE_PRICE.min(), b.BASE_PRICE.min()) <= 0:
            raise ValueError("Regular prices must be positive")
        mu = np.log(a.BASE_PRICE).mean()
        term(tuple((np.log(d.BASE_PRICE.to_numpy()) - mu) / .1 for d in (a, b)), 1.)
        term(tuple((1 - d.PRICE.to_numpy() / d.BASE_PRICE.to_numpy()) / .2 for d in (a, b)), 1.)
        for col in _PLAN[2:]:
            term((a[col].to_numpy(float), b[col].to_numpy(float)), 1.)

    x, z = (sparse.hstack(planes, format="csr") for planes in zip(*blocks))
    p = np.asarray(penalties)
    offset = np.log(y.mean())
    # Diagonal reparameterisation speeds up L-BFGS without changing the objective.
    scale = np.maximum(1., np.sqrt(x.power(2).T @ np.maximum(y, 2.) + p))
    x = x.multiply(1./scale).tocsr()
    p = p/(scale*scale)

    def objective(theta):
        eta = offset + x @ theta
        mu = np.exp(eta)
        loss = (mu - y * eta).sum() + .5 * ((theta * theta) @ p)
        grad = x.T @ (mu-y) + p*theta
        return loss, grad

    result = minimize(objective, np.zeros(x.shape[1]), method="L-BFGS-B", jac=True,
                      options={"maxiter": 1200, "gtol": 1e-6, "ftol": 1e-13, "maxcor": 20})
    if not result.success:
        raise RuntimeError(str(result.message))
    pred = np.exp(offset + z @ (result.x / scale))
    if not np.isfinite(pred).all():
        raise FloatingPointError("Non-finite score")
    if plan and cap_override is not False:
        pred = np.minimum(pred, np.quantile(y, .995))
    return pred

