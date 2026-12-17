"""Train-only design matrices and fixed-origin count predictors."""

from __future__ import annotations

from dataclasses import dataclass, asdict

import numpy as np
import pandas as pd
from scipy import sparse
from scipy.optimize import minimize
from sklearn.ensemble import HistGradientBoostingRegressor

from .data import KEY, FLAGS


@dataclass(frozen=True)
class Model:
    code: str
    track: str
    family: str = "glm"
    calendar: str = "linear"
    pool: float = 0.0
    response: str = "common"
    strength: float = 0.0
    store: bool = True
    complexity: int = 2

    half_life: float = 0.0
    dispersion: float = 0.0

    maker_pool: float = 0.0
    cap: float = 0.0

    @property
    def inputs(self):
        if self.track == "history":
            return list(KEY)
        if self.track == "conditional":
            if self.response == "flags":
                return KEY + FLAGS
            return KEY + ["price", "base", "discount", *FLAGS]
        raise ValueError("Invalid information set")

    def config(self):
        return asdict(self)


H = "history"
C = "conditional"
MODELS = {
    m.code: m
    for m in [
        Model("H0", H, "mean", complexity=0),
        Model("H1", H, calendar="none", complexity=1),
        Model("H2", H, complexity=2),
        Model("H3", H, calendar="none", pool=90, complexity=2),
        Model("H4", H, calendar="cyclic", pool=200, complexity=3),
        Model("H5", H, "tree", complexity=6),
        Model("D1", C, response="flags", complexity=2),  # fixed signal audit only
        Model("M3", C, store=False, complexity=1),
        Model("M4", C, complexity=2),
        Model("M5", C, response="display", complexity=3),
        Model("P1", C, pool=90, complexity=3),
        Model("P2", C, pool=110, response="item", strength=80, complexity=4),
        Model("P3", C, pool=160, response="smooth", strength=250, complexity=5),
        Model("P4", C, "tree", complexity=6),
        # Stage 2. Compare trend damping, recency, variance weighting and fixed blends.
        Model("H6", H, calendar="cyclic", complexity=1),
        Model("H7", H, calendar="cyclic", pool=350, half_life=40, complexity=4),
        Model("H8", H, calendar="none", pool=250, half_life=26, complexity=3),
        Model("H9", H, calendar="cyclic", pool=250, dispersion=0.20, complexity=4),
        Model("H10", H, family="blend", complexity=8),
        Model("P5", C, calendar="cyclic", pool=120, complexity=3),
        Model("P6", C, calendar="cyclic", pool=160, response="item", strength=400, complexity=4),
        Model(
            "P7",
            C,
            calendar="cyclic",
            pool=120,
            response="item",
            strength=200,
            half_life=45,
            complexity=5,
        ),
        Model("P8", C, calendar="linear", pool=120, dispersion=0.12, complexity=4),
        Model(
            "P9",
            C,
            calendar="cyclic",
            pool=160,
            response="item",
            strength=300,
            dispersion=0.12,
            complexity=5,
        ),
        Model("P10", C, family="blend", complexity=8),
        Model("P11", C, family="blend", complexity=8),
        # Stage 3. Nested shrinkage and ablations on the variance / trend assumptions.
        Model("H11", H, calendar="cyclic", pool=765, maker_pool=207, complexity=3),
        Model("H12", H, calendar="cyclic", pool=765, maker_pool=207, dispersion=0.20, complexity=4),
        Model("H13", H, calendar="cyclic", dispersion=0.20, complexity=2),
        Model(
            "P12",
            C,
            calendar="cyclic",
            pool=255,
            maker_pool=69,
            dispersion=0.12,
            strength=300,
            response="item",
            complexity=6,
        ),
        Model("P13", C, calendar="cyclic", pool=160, dispersion=0.12, complexity=3),
        Model(
            "P14",
            C,
            calendar="cyclic",
            dispersion=0.12,
            response="item",
            strength=300,
            complexity=4,
        ),
        Model(
            "P15",
            C,
            calendar="cyclic",
            pool=160,
            dispersion=0.12,
            response="item",
            strength=300,
            cap=0.995,
            complexity=6,
        ),
        Model(
            "P16",
            C,
            calendar="cyclic",
            pool=160,
            dispersion=0.12,
            response="item",
            strength=300,
            complexity=6,
            half_life=45,
        ),
        Model(
            "P17",
            C,
            calendar="linear",
            pool=160,
            dispersion=0.12,
            response="item",
            strength=300,
            complexity=5,
        ),
    ]
}


BLENDS = {
    "H10": [("H4", 0.5), ("H5", 0.5)],
    "P10": [("P1", 0.75), ("P4", 0.25)],
    "P11": [("P2", 0.75), ("P4", 0.25)],
}


def _historical_mean(train, future):
    means = train.groupby(["store", "item"]).units.mean()
    keys = pd.MultiIndex.from_frame(future[["store", "item"]])
    by_pair = means.reindex(keys).to_numpy()
    by_item = future["item"].map(train.groupby("item").units.mean()).fillna(train.units.mean())
    return np.where(np.isnan(by_pair), by_item.to_numpy(), by_pair)


def _blocks(train, future, spec):
    """Group effects use training levels only. An unseen effect has zero loading."""
    n = len(train)
    x = pd.concat([train[spec.inputs], future[spec.inputs]], ignore_index=True)

    def cat(key):
        a = pd.Index(x[key].iloc[:n].unique()).get_indexer(x[key])
        valid = a >= 0
        return sparse.csr_matrix(
            (np.ones(valid.sum()), (np.flatnonzero(valid), a[valid])),
            shape=(len(x), int(a.max()) + 1),
        )

    blocks = []
    penalties = []

    def add(block, cost=0.0):
        arr = sparse.csr_matrix(block)
        blocks.append(arr)
        penalties.extend([cost] * arr.shape[1])

    add(np.ones((len(x), 1)))
    prod = cat("item")
    # Symmetric near-zero regularisation resolves the intercept / group alias.
    add(prod, 1e-5)
    if spec.store:
        add(cat("store"), 1e-5)
    if spec.maker_pool:
        mapping = train.drop_duplicates("item").set_index("item").maker
        x["maker"] = x["item"].map(mapping).fillna("__UNSEEN__")
        x["store_maker"] = pd.MultiIndex.from_frame(x[["store", "maker"]]).to_flat_index()
        add(cat("store_maker"), spec.maker_pool)
    if spec.pool:
        x["pair"] = pd.MultiIndex.from_frame(x[["store", "item"]]).to_flat_index()
        add(cat("pair"), spec.pool)
    t = x.week.to_numpy(dtype=float)
    if spec.calendar == "linear":
        add(((t - t[:n].mean()) / 52)[:, None])
    if spec.calendar != "none":
        for j in (1, 2):
            z = t * (2 * np.pi * j / 52)
            add(np.column_stack([np.sin(z), np.cos(z)]))
    if spec.track == C and spec.response == "flags":
        add(x[FLAGS].to_numpy(dtype=float))
    elif spec.track == C:
        price = np.log(x.base.to_numpy())
        price = (price - price[:n].mean()) / 0.25
        depth = x.discount.to_numpy() * 5
        flags = x[FLAGS].to_numpy(dtype=float)
        add(np.column_stack([price, depth, flags]))
        if spec.response == "display":
            add(np.column_stack([price, depth]) * flags[:, 0:1])
        elif spec.response in {"item", "smooth"}:
            # Product-specific deviations around pooled effects.
            for term in [depth, flags[:, 0], flags[:, 1], flags[:, 2]]:
                add(prod.multiply(term[:, None]), spec.strength)
            if spec.response == "smooth":
                add(
                    np.column_stack(
                        [np.maximum(0, depth - k) for k in [0.5, 1.0, 1.5, 2.0]]
                        + [depth * flags[:, 0], depth * flags[:, 1], flags[:, 0] * flags[:, 1]]
                    ),
                    spec.strength * 0.5,
                )
    X = sparse.hstack(blocks, format="csr")
    return X[:n], X[n:], np.array(penalties)


def _logmean(train, future, spec):
    """Penalised Poisson mean or NB2 working likelihood with fixed dispersion."""
    a, b, r = _blocks(train, future, spec)
    y = train.units.to_numpy(float)
    baseline = max(1.0e-7, y.mean())
    scale = np.sqrt(np.maximum(0.01, baseline * np.asarray(a.power(2).sum(axis=0)).ravel() + r))
    x = a.multiply(1 / scale).tocsr()
    pen = r / (scale * scale)
    obs = np.ones(len(y))
    if spec.half_life:
        obs = np.exp2((train.week.to_numpy() - train.week.max()) / spec.half_life)
        obs /= obs.mean()
    alpha = spec.dispersion
    if alpha:
        # Keep penalty scale comparable near the grand mean.
        obs *= 1 + alpha * baseline

    def loss(v):
        u = x @ v
        if u.max() > 50:  # safe bound for rejected line-search proposals
            return 1e75 + np.sum(v * v), 2 * v
        mu = np.exp(u)
        if alpha:
            ll = (y + 1 / alpha) * np.log1p(alpha * mu) - y * u
            grad = (mu - y) / (1 + alpha * mu)
        else:
            ll = mu - y * u
            grad = mu - y
        return (obs @ ll + 0.5 * pen @ (v * v), x.T @ (obs * grad) + pen * v)

    v0 = np.zeros(a.shape[1])
    v0[0] = np.log(baseline) * scale[0]
    res = minimize(
        loss,
        v0,
        method="L-BFGS-B",
        jac=True,
        options={"maxiter": 1200, "ftol": 1e-14, "gtol": 2e-7, "maxls": 50},
    )
    if not res.success:
        raise RuntimeError(f"{spec.code} optimiser failed: {res.message}")
    prediction = np.exp(b @ (res.x / scale))
    return np.minimum(prediction, np.quantile(y, spec.cap)) if spec.cap else prediction


def _tree(train, future, spec):
    """Boosted Poisson loss, categorical splits, no shuffled early-stopping validation."""
    x = pd.concat([train[spec.inputs], future[spec.inputs]], ignore_index=True)
    n = len(train)
    for key in ("store", "item"):
        x[key] = pd.Index(x[key].iloc[:n].unique()).get_indexer(x[key])
    phi = x.pop("week") * 2 * np.pi / 52
    for j in (1, 2):
        x[f"sin{j}"] = np.sin(phi * j)
        x[f"cos{j}"] = np.cos(phi * j)
    model = HistGradientBoostingRegressor(
        loss="poisson",
        learning_rate=0.055,
        max_iter=125,
        max_leaf_nodes=10,
        min_samples_leaf=35,
        l2_regularization=25.0,
        categorical_features=["store", "item"],
        early_stopping=False,
        random_state=41,
    )
    model.fit(x.iloc[:n], train.units.to_numpy())
    return model.predict(x.iloc[n:])


def predict(train, future, code):
    spec = MODELS[code]
    if train.week.max() >= future.week.min():
        raise ValueError("Training and forecast periods overlap")
    if "units" in future:
        raise ValueError("Remove outcomes from the prediction interface")
    x = future[spec.inputs].copy()
    if spec.family == "blend":
        fitted = sum(weight * predict(train, x, name) for name, weight in BLENDS[code])
    elif spec.family == "mean":
        fitted = _historical_mean(train, x)
    elif spec.family == "glm":
        fitted = _logmean(train, x, spec)
    elif spec.family == "tree":
        fitted = _tree(train, x, spec)
    else:
        raise ValueError(f"Unknown family {spec.family}")
    if not np.isfinite(fitted).all() or (fitted < 0).any():
        raise ValueError("Invalid count prediction")
    return np.asarray(fitted)
