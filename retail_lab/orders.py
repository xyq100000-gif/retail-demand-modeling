"""A separate one-period planning experiment on the UCI weekly product matrix."""

from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import nbinom, poisson
from sklearn.ensemble import HistGradientBoostingRegressor
from threadpoolctl import threadpool_limits

from .data import ROOT, weekly, query, digest
from .capacity import explore, activity
from .evaluation import save_json, save_table

RATIOS = [1, 2, 3, 5, 9]
PRIMARY = 3
BANDS = ["low", "middle", "high"]
POLICIES = {
    "mean4": ("Four-week mean", 0),
    "emp4": ("Four-week quantile", 1),
    "emp12": ("Twelve-week quantile", 1),
    "emp24": ("Twenty-four-week quantile", 1),
    "pois4": ("Four-week Poisson", 2),
    "pois12": ("Twelve-week Poisson", 2),
    "gamma12": ("Gamma–Poisson", 3),
    "scaled": ("Level-adjusted Poisson", 3),
    "mix": ("Blended level adjustment", 4),
    "residual": ("Pooled scaled residuals", 5),
    "boost": ("Boosted Poisson", 6),
    "boost_cal": ("Boosted + calibrated residuals", 7),
    "boost_blend": ("Boosted + level adjustment", 7),
    "level_cal": ("Level-adjusted + calibrated residuals", 5),
    "recent_cal": ("Short-window + calibrated residuals", 5),
}


def features(mat):
    # Cross-sectional product order is fixed across weeks.
    w, n = mat.shape[1], mat.shape[0]
    frame = pd.DataFrame(
        {
            "item": np.tile(mat.index.to_numpy(), w),
            "week": np.repeat(np.arange(w), n),
            "units": mat.to_numpy().T.ravel(),
        }
    )
    hist = query(frame, "weekly", "weekly_features.sql")
    if not np.array_equal(hist.item.to_numpy(), frame.item.to_numpy()):
        raise ValueError("Input must be ordered by unique Product_Code")
    if not np.array_equal(hist.history_length, hist.week):
        raise ValueError("UCI history requires consecutive one-week steps")
    return hist


def percentile(y, tau):
    """Smallest integer with empirical CDF at least tau; observations are columns."""
    j = max(0, math.ceil(tau * y.shape[1]) - 1)
    return np.partition(y, j, axis=1)[:, j]


def level(history):
    """Rescale product means by a common movement in recent portfolio volume."""
    recent = history[:, -4:].mean(axis=1)
    base = history[:, -12:].mean(axis=1)
    factor = recent.sum() / base.sum() if base.sum() > 0 else 1.0
    return base * factor


def _poisson(mu, tau):
    return poisson.ppf(tau, np.maximum(mu, 0.0))


def _pooled(history, mu):
    """Only earlier out-of-time residuals. No use of the scored week."""
    residuals = []
    bands = []
    for j in range(max(12, history.shape[1] - 12), history.shape[1]):
        m = level(history[:, :j])
        residuals.append((history[:, j] - m) / np.sqrt(1 + m))
        bands.append(activity(m))
    r = np.concatenate(residuals)
    g = np.concatenate(bands)
    now = activity(mu)

    def decision(tau):
        q = mu.copy()
        for band in BANDS:
            mask = now == band
            ref = r[g == band]
            score = percentile((ref if len(ref) >= 25 else r)[None, :], tau)[0]
            q[mask] += score * np.sqrt(1 + mu[mask])
        return np.maximum(0, np.floor(q + 0.5))

    return decision


def _boost(y, design, w):
    n = len(y)
    X = design.iloc[w * n : (w + 1) * n]
    columns = ["prev", "mean4", "mean12", "zeros12", "second12", "past_mean"]
    Xtr = design.iloc[12 * n : w * n][columns].to_numpy()
    ytr = y[:, 12:].T.ravel()
    reg = HistGradientBoostingRegressor(
        loss="poisson",
        learning_rate=0.07,
        max_iter=65,
        max_leaf_nodes=9,
        l2_regularization=15.0,
        min_samples_leaf=55,
        early_stopping=False,
        random_state=617,
    )
    reg.fit(Xtr, ytr)
    fit = reg.predict(X[columns].to_numpy())
    return fit


def _calibrated(history, current, score_at, lookback):
    """Use only errors of forecasts issued before the current observation."""
    residuals = []
    groups = []
    edges = np.array([1.0, 3.0, 8.0, 18.0])
    for j in range(history.shape[1] - lookback, history.shape[1]):
        earlier = score_at(j)
        residuals.append((history[:, j] - earlier) / np.sqrt(1 + earlier))
        groups.append(np.searchsorted(edges, earlier, side="right"))
    r = np.concatenate(residuals)
    g = np.concatenate(groups)
    now = np.searchsorted(edges, current, side="right")

    def decision(tau):
        q = current.copy()
        for band in np.unique(now):
            ref = r[g == band]
            delta = percentile((ref if len(ref) >= 25 else r)[None, :], tau)[0]
            q[now == band] += delta * np.sqrt(1 + current[now == band])
        return np.maximum(0, np.floor(q + 0.5))

    return decision


def prediction_options(y, design, w, names, cache=None):
    """Only past y is passed; the target week appears in the lag matrix, never in y."""
    n, d = y.shape
    if d != w or w < 24:
        raise ValueError("Require a history matrix truncated immediately before the target")
    X = design.iloc[w * n : (w + 1) * n]
    recent = X.mean4.to_numpy()
    base = X.mean12.to_numpy()
    scaled = level(y)
    models = {}

    def put(key, mean, fn):
        if key in names:
            models[key] = (mean, fn)

    put("mean4", recent, lambda t: np.floor(recent + 0.5))
    for length in (4, 12, 24):
        z = y[:, -length:]
        put("emp" + str(length), z.mean(axis=1), lambda t, z=z: percentile(z, t))
    put("pois4", recent, lambda t: _poisson(recent, t))
    put("pois12", base, lambda t: _poisson(base, t))
    shape = y[:, -12:].sum(axis=1) + 0.5
    put("gamma12", shape / 12.0, lambda t: nbinom.ppf(t, shape, 12 / 13))
    put("scaled", scaled, lambda t: _poisson(scaled, t))
    blend = 0.7 * scaled + 0.3 * recent
    put("mix", blend, lambda t: _poisson(blend, t))
    if "residual" in names:
        put("residual", scaled, _pooled(y, scaled))
    if any(tag.startswith("boost") for tag in names):
        cached = {} if cache is None else cache

        def score_at(j):
            if j not in cached:
                cached[j] = _boost(y[:, :j], design, j)
            return cached[j]

        fitted = score_at(w)
        put("boost", fitted, lambda t: _poisson(fitted, t))
        combined = 0.6 * fitted + 0.4 * scaled
        put("boost_blend", combined, lambda t: _poisson(combined, t))
        if "boost_cal" in names:
            put("boost_cal", fitted, _calibrated(y, fitted, score_at, 8))
    if "level_cal" in names:
        put("level_cal", scaled, _calibrated(y, scaled, lambda j: level(y[:, :j]), 8))
    if "recent_cal" in names:
        put("recent_cal", recent, _calibrated(y, recent, lambda j: y[:, j - 4 : j].mean(axis=1), 8))
    if set(models) != set(names):
        raise ValueError("Unknown policy")
    return models


def summarise(frame, by):
    s = frame.groupby(by, as_index=False).agg(
        n=("actual", "size"),
        actual=("actual", "sum"),
        planned=("q", "sum"),
        short=("short", "sum"),
        excess=("excess", "sum"),
        strict=("strict", "sum"),
        covered=("covered", "sum"),
        sqerr=("sqerr", "sum"),
        abserr=("abserr", "sum"),
        point_sum=("mu", "sum"),
    )
    s["loss"] = s.ratio * s.short + s.excess
    s["loss_per_row"] = s.loss / s.n
    s["point_rmse"] = np.sqrt(s.sqerr / s.n)
    s["point_mae"] = s.abserr / s.n
    s["point_bias"] = (s.point_sum - s.actual) / s.actual.replace(0, np.nan)
    s["less_than"] = s.strict / s.n
    s["coverage"] = s.covered / s.n
    s["target"] = s.ratio / (s.ratio + 1)
    return s


def simulate(mat, window, names, ratios):
    window = list(window)
    m = mat.iloc[:, : max(window) + 1]
    y = m.to_numpy(float)
    feats = features(m)
    pieces = []
    cache = {}
    with threadpool_limits(limits=1):
        for w in window:
            hist = y[:, :w]
            models = prediction_options(hist, feats, w, names, cache=cache)
            actual = y[:, w].astype(int)
            bands = activity(hist[:, -12:].mean(axis=1))
            for key, (mu, decide) in models.items():
                for ratio in ratios:
                    tau = ratio / (ratio + 1.0)
                    q = decide(tau)
                    if (
                        (q < 0).any()
                        or not np.isfinite(q).all()
                        or not np.array_equal(q, np.rint(q))
                    ):
                        raise ValueError("Invalid one-period decision")
                    q = q.astype(int)
                    pieces.append(
                        pd.DataFrame(
                            dict(
                                policy=key,
                                week=w,
                                item=m.index.to_numpy(),
                                ratio=ratio,
                                band=bands,
                                actual=actual,
                                mu=mu,
                                q=q,
                                short=np.maximum(actual - q, 0),
                                excess=np.maximum(q - actual, 0),
                                strict=(actual < q).astype(int),
                                covered=(actual <= q).astype(int),
                                sqerr=(mu - actual) ** 2,
                                abserr=np.abs(mu - actual),
                            )
                        )
                    )
    return pd.concat(pieces, ignore_index=True)


def choose(dev):
    a = dev[dev.ratio == PRIMARY].copy()
    near = a[a.loss <= a.loss.min() * 1.005].copy()
    near["complexity"] = near.policy.map(lambda z: POLICIES[z][1])
    return near.sort_values(["complexity", "loss", "policy"]).iloc[0].policy


def next_period(mat, ratios=RATIOS):
    """Unscored planning example: prepare next week's quantities without mock labels."""
    if len(mat.columns) < 28:
        raise ValueError("Need at least 28 complete weeks")
    n, w = mat.shape
    # A sentinel future row only requests lagged features. No label is given to the model.
    extended = mat.copy()
    extended[f"W{w}"] = 0
    hist = features(extended)
    with threadpool_limits(limits=1):
        mu, rule = prediction_options(mat.to_numpy(float), hist, w, ["boost_blend"])["boost_blend"]
    tab = pd.DataFrame(
        {
            "item": mat.index.to_numpy(),
            "target_week": w,
            "mean": mu,
            "previous_12_mean": mat.iloc[:, -12:].mean(axis=1).to_numpy(),
            "previous_12_zeros": mat.iloc[:, -12:].eq(0).sum(axis=1).to_numpy(),
        }
    )
    for c in ratios:
        tab[f"q_{c}"] = rule(c / (1.0 + c)).astype(int)
    return tab


def decision_range(week_table, policy, reference="emp12"):
    rows = []
    for r in RATIOS:
        d = week_table.loc[week_table.ratio.eq(r)].pivot(
            index="week", columns="policy", values="loss"
        )
        a = d[policy].to_numpy()
        b = d[reference].to_numpy()
        for size in [1, 2, 3, 4]:
            rng = np.random.default_rng(568)
            starts = rng.integers(len(d), size=(3000, math.ceil(len(d) / size)))
            loc = ((starts[:, :, None] + np.arange(size)) % len(d)).reshape(3000, -1)[:, : len(d)]
            gain = 1 - a[loc].sum(1) / b[loc].sum(1)
            rows.append(
                dict(
                    ratio=r,
                    block=size,
                    replicates=3000,
                    weeks_won=int((a < b).sum()),
                    gain=1 - a.sum() / b.sum(),
                    p025=np.quantile(gain, 0.025),
                    p975=np.quantile(gain, 0.975),
                )
            )
    return pd.DataFrame(rows)


def public_study(path, out):
    """Reproduce the frozen study and export only aggregate scores plus public SKU examples."""
    config = json.loads((ROOT / "docs/public_lock.json").read_text(encoding="utf8"))
    if config["input_sha256"] != digest(path) or config["protocol_sha256"] != digest(
        ROOT / "docs/protocol.md"
    ):
        raise ValueError("Frozen data or protocol fingerprint changed.")
    all_policies = config["stage1"] + config["stage2"]
    if (
        set(all_policies) != set(POLICIES)
        or len(all_policies) != len(POLICIES)
        or config["primary_ratio"] != PRIMARY
        or config["ratios"] != RATIOS
        or config["alternative"] != "emp12"
        or config["naive"] != "mean4"
        or config["development"] != list(range(28, 40))
        or config["evaluation"] != list(range(40, 52))
    ):
        raise ValueError("Benchmark definition differs from the local lock.")
    mat = weekly(path)
    out = Path(out)
    out.mkdir(exist_ok=True, parents=True)
    dev = simulate(mat.iloc[:, :40], config["development"], all_policies, [PRIMARY])
    s = summarise(dev, ["policy", "ratio"])
    select = choose(s)
    save_table(out / "development.csv", s.sort_values("loss"))
    observed = dict(zip(s.policy, s.loss.astype(int)))
    if observed != config["development_primary_losses"]:
        raise ValueError(
            "Development losses differ from the locked study. Check versions and numerical environment."
        )
    if select != config["selected"]:
        raise ValueError(
            f"Frozen benchmark selected {config['selected']}, this run selected {select}. "
            "Use the bundled input and reference dependencies."
        )
    evaluation = simulate(mat, config["evaluation"], all_policies, RATIOS)
    if evaluation.duplicated(["item", "week", "ratio", "policy"]).any():
        raise ValueError("Duplicate decisions")
    for key, part in [("summary", []), ("weekly", ["week"]), ("bands", ["band"])]:
        table = summarise(evaluation, ["policy", "ratio", *part])
        save_table(out / (key + ".csv"), table)
        if key == "weekly":
            save_table(out / "stability.csv", decision_range(table, select))
    # Fixed 3:1 action scored as if costs changed, separate from re-optimised ratios.
    check = evaluation[(evaluation.policy == select) & (evaluation.ratio == PRIMARY)]
    save_table(
        out / "fixed_action.csv",
        pd.DataFrame(
            [
                dict(ratio=k, primary_policy_loss=int(k * check.short.sum() + check.excess.sum()))
                for k in RATIOS
            ]
        ),
    )
    # Post-lock diagnostic, not used to change the selected policy.
    # With n*tau an integer, the next order statistic is also an empirical optimum.
    # The primary protocol uses the smallest optimum even in this case.
    tie_pieces = []
    tau = PRIMARY / (1.0 + PRIMARY)
    for week in config["evaluation"]:
        z = mat.iloc[:, week - 12 : week].to_numpy()
        ordered = np.sort(z, axis=1)
        lo = ordered[:, math.ceil(12 * tau) - 1]
        hi = ordered[:, math.floor(12 * tau)]
        actual = mat.iloc[:, week].to_numpy()
        for label, q in [("lower", lo), ("mid_half_up", (lo + hi + 1) // 2), ("upper", hi)]:
            cost = PRIMARY * np.maximum(actual - q, 0) + np.maximum(q - actual, 0)
            tie_pieces.append(
                dict(
                    week=week,
                    convention=label,
                    total_loss=int(cost.sum()),
                    tied_ranges=int(np.sum(lo != hi)),
                    n=len(z),
                )
            )
    save_table(out / "tie_checks.csv", pd.DataFrame(tie_pieces))
    paired = evaluation.loc[
        (evaluation.ratio == PRIMARY) & evaluation.policy.isin([select, "emp12"])
    ].copy()
    paired["loss"] = PRIMARY * paired.short + paired.excess
    diffs = paired.pivot(index=["week", "item"], columns="policy", values="loss")
    changes = diffs[select] - diffs["emp12"]

    def direction(x):
        return dict(improved=int((x < 0).sum()), tied=int((x == 0).sum()), worse=int((x > 0).sum()))

    save_json(
        out / "win_counts.json",
        dict(
            rows=direction(changes),
            products=direction(changes.groupby(level="item").sum()),
            weeks=direction(changes.groupby(level="week").sum()),
        ),
    )

    plan = next_period(mat)
    save_table(out / "next_period.csv", plan)
    explore(mat, check, plan, out, PRIMARY)
    save_json(
        out / "panel.json",
        dict(
            products=len(mat),
            weeks=mat.shape[1],
            recorded=int(mat.size),
            zeros=int((mat.to_numpy() == 0).sum()),
            evaluation_n=len(check),
            evaluation_units=int(check.actual.sum()),
            selected=select,
            primary_ratio=PRIMARY,
        ),
    )
    return select
