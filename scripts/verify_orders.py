"""Reconstruction by matrix operations, independent of retail_lab modules and SQL.
Use python -B verify_orders.py <path to public_weekly.csv> <results directory> <public_lock.json>.
This script makes no output file. It consumes only the public panel, lock and aggregates.
"""

from pathlib import Path
import sys, json, hashlib, math
import numpy as np
import pandas as pd
from scipy.special import pdtr, betainc
from sklearn.ensemble import HistGradientBoostingRegressor
from threadpoolctl import threadpool_limits
from collections import defaultdict


def count_q(df, tau, *, gamma=False):
    # Independent integer CDF inversion; finite bracket is tested.
    cdf = (lambda k: betainc(df, k + 1, 12 / 13)) if gamma else (lambda k: pdtr(k, df))
    left, right = np.zeros(len(df), dtype=int), np.full(len(df), 2048, dtype=int)
    assert np.all(cdf(right) >= tau)
    for _ in range(12):
        q = (left + right) // 2
        up = cdf(q) < tau
        left = np.where(up, q + 1, left)
        right = np.where(up, right, q)
    assert np.all(left == right)
    assert np.all(cdf(right) >= tau)
    assert np.all((right == 0) | (cdf(np.maximum(right - 1, 0)) < tau))
    return right


def residual_q(y, archive, t, window, edges, tau):
    point = archive[t]
    m = np.vstack([archive[j] for j in range(t - window, t)])
    residuals = (y[:, t - window : t].T - m) / np.sqrt(m + 1)
    band = np.digitize(m, edges)
    scores = []
    for i in range(len(edges) + 1):
        group = residuals[band == i]
        if group.size < 25:
            group = residuals.ravel()
        scores.append(np.quantile(group, tau, method="inverted_cdf"))
    z = np.asarray(scores)[np.digitize(point, edges)]
    return np.maximum(0, np.floor(0.5 + (point + z * np.sqrt(1 + point)))).astype(int)


def reconstruct(matrix):
    # The history of all features and forecasts is built forward in time.
    # No score-time target enters the state before all forecasts have been issued.
    n, horizon = matrix.shape
    X, ytrain, short, long, scaled, boost = [], [], {}, {}, {}, {}
    for t in range(12, horizon + 1):
        y = matrix[:, :t]
        short[t] = y[:, -4:].mean(axis=1)
        long[t] = y[:, -12:].mean(axis=1)
        scaled[t] = long[t] * (short[t].sum() / long[t].sum())
        x = np.column_stack(
            [
                y[:, -1],
                short[t],
                long[t],
                (y[:, -12:] == 0).sum(axis=1),
                (y[:, -12:] ** 2).mean(axis=1),
                y.mean(axis=1),
            ]
        )
        if t >= 20:
            reg = HistGradientBoostingRegressor(
                loss="poisson",
                learning_rate=0.07,
                max_iter=65,
                max_leaf_nodes=9,
                min_samples_leaf=55,
                l2_regularization=15.0,
                early_stopping=False,
                random_state=617,
            )
            reg.fit(np.vstack(X), np.hstack(ytrain))
            boost[t] = reg.predict(x)
        if t >= 28:
            mus = dict(
                mean4=short[t],
                emp4=short[t],
                emp12=long[t],
                emp24=y[:, -24:].mean(axis=1),
                pois4=short[t],
                pois12=long[t],
                gamma12=(y[:, -12:].sum(axis=1) + 0.5) / 12,
                scaled=scaled[t],
                mix=0.7 * scaled[t] + 0.3 * short[t],
                boost=boost[t],
                boost_blend=0.6 * boost[t] + 0.4 * scaled[t],
                residual=scaled[t],
                boost_cal=boost[t],
                recent_cal=short[t],
                level_cal=scaled[t],
            )
            pol = {}
            for r in ([3] if t < 40 else [1, 2, 3, 5, 9]):
                tau = r / (1 + r)
                act = {
                    f"emp{k}": np.quantile(y[:, -k:], tau, axis=1, method="inverted_cdf")
                    for k in [4, 12, 24]
                }
                act["mean4"] = np.floor(0.5 + short[t]).astype(int)
                act["gamma12"] = count_q(y[:, -12:].sum(axis=1) + 0.5, tau, gamma=True)
                for key in ["pois4", "pois12", "scaled", "mix", "boost", "boost_blend"]:
                    act[key] = count_q(mus[key], tau)
                act["residual"] = residual_q(y, scaled, t, 12, [1, 10], tau)
                for key, base in [
                    ("level_cal", scaled),
                    ("boost_cal", boost),
                    ("recent_cal", short),
                ]:
                    act[key] = residual_q(y, base, t, 8, [1, 3, 8, 18], tau)
                assert act.keys() == mus.keys()
                assert all(np.all(q >= 0) and np.all(q.astype(int) == q) for q in act.values())
                if pol:
                    assert all(np.all(q >= pol[max(pol)][key]) for key, q in act.items())
                pol[r] = act
            yield t, mus, pol
        if t < horizon:
            X.append(x)
            ytrain.append(matrix[:, t])


def check(file, records, key):
    ref = pd.read_csv(file).set_index(key).sort_index()
    our = pd.DataFrame(records).set_index(key).sort_index()
    pd.testing.assert_index_equal(our.index, ref.index)
    assert sorted(our.columns) == sorted(ref.columns)
    dy = (our - ref).abs()
    assert np.all(dy.to_numpy() < 1.1e-8), (file, dy.max(), (dy > 1e-8).any(1).sum())
    print(file.name, len(our), "max abs diff %.2g" % dy.max().max(), flush=True)


def main():
    src, dest, lock = map(Path, sys.argv[1:])
    config = json.loads(lock.read_text("utf-8-sig"))
    for key, path in [("input", src), ("protocol", lock.parent / "protocol.md")]:
        print(
            key,
            "sha256 match",
            hashlib.sha256(path.read_bytes()).hexdigest() == config[key + "_sha256"],
        )
    matrix = pd.read_csv(src, index_col="Product_Code").sort_index()
    assert list(matrix.columns) == ["W%d" % i for i in range(52)]
    assert matrix.index.is_unique
    data = matrix.to_numpy(dtype=int)
    units, weeks = data.shape
    assert (units, weeks) == (811, 52)
    assert (data >= 0).all() and np.all(data == matrix.values)
    assert config["development"] == list(range(28, 40)) and config["evaluation"] == list(
        range(40, 52)
    )
    assert config["ratios"] == [1, 2, 3, 5, 9] and config["primary_ratio"] == 3
    assert config["alternative"] == "emp12" and config["selected"] == "boost_blend"
    stats = defaultdict(lambda: np.zeros(10))
    tie_rows, all_losses, scores = [], defaultdict(list), {}
    for t, mus, plans in reconstruct(data):
        assert sorted(mus) == sorted(config["stage1"] + config["stage2"])
        if t == 52:
            next_period = dict(
                item=matrix.index,
                target_week=t,
                mean=mus["boost_blend"],
                previous_12_mean=mus["emp12"],
                previous_12_zeros=(data[:, -12:] == 0).sum(axis=1),
            )
            for r, act in plans.items():
                next_period["q_%d" % r] = act["boost_blend"]
            check(dest / "next_period.csv", next_period, ["item"])
            break
        y = data[:, t]
        masks = dict(low=mus["emp12"] < 1, high=mus["emp12"] >= 10)
        masks["middle"] = ~(masks["low"] | masks["high"])
        for r, act in plans.items():
            for policy, q in act.items():
                err = mus[policy] - y
                rows = np.array(
                    [
                        np.ones(len(y)),
                        y,
                        q,
                        np.clip(y - q, 0, None),
                        np.clip(q - y, 0, None),
                        y < q,
                        y <= q,
                        err**2,
                        abs(err),
                        mus[policy],
                    ]
                )
                d = rows.sum(axis=1)
                if t < 40:
                    stats[("development", policy, r, None)] += d
                else:
                    stats[("summary", policy, r, None)] += d
                    stats[("weekly", policy, r, t)] += d
                    for g, idx in masks.items():
                        stats[("bands", policy, r, g)] += rows[:, idx].sum(axis=1)
                    loss = r * rows[3] + rows[4]
                    all_losses[policy, r].append(loss)
            if t >= 40 and r == 3:
                ordered = np.sort(data[:, t - 12 : t])
                lower, upper = ordered[:, 8], ordered[:, 9]
                assert np.all(lower == act["emp12"])
                for label, q in [
                    ("lower", lower),
                    ("mid_half_up", (lower + upper + 1) // 2),
                    ("upper", upper),
                ]:
                    loss = (np.maximum(q - y, 0) + 3 * np.maximum(y - q, 0)).sum()
                    tie_rows.append(
                        dict(
                            week=t,
                            convention=label,
                            total_loss=loss,
                            tied_ranges=(lower != upper).sum(),
                            n=len(y),
                        )
                    )
    tables = defaultdict(list)
    for (file, policy, r, extra), s in stats.items():
        n, obs, plan, short, over, lt, le, sq, mae, point = s
        loss = over + r * short
        assert plan == obs + over - short and 0 <= lt <= le <= n
        d = dict(
            policy=policy,
            ratio=r,
            n=n,
            actual=obs,
            planned=plan,
            short=short,
            excess=over,
            strict=lt,
            covered=le,
            sqerr=sq,
            abserr=mae,
            point_sum=point,
            loss=loss,
            loss_per_row=loss / n,
            point_rmse=math.sqrt(sq / n),
            point_mae=mae / n,
            point_bias=point / obs - 1,
            less_than=lt / n,
            coverage=le / n,
            target=r / (1 + r),
        )
        if file == "bands":
            d["band"] = extra
        if file == "weekly":
            d["week"] = extra
        tables[file].append(d)
        if file == "development":
            scores[policy] = int(loss)
    assert scores == config["development_primary_losses"]
    print(
        "Development 0.5% simplification threshold",
        min(scores.values()) * 1.005,
        "eligible",
        [k for k, v in scores.items() if v <= min(scores.values()) * 1.005],
    )
    for file, rows in tables.items():
        check(
            dest / (file + ".csv"),
            rows,
            ["policy", "ratio"] + {"weekly": ["week"], "bands": ["band"]}.get(file, []),
        )
    calibration = []
    for r in config["ratios"]:
        s = stats[("summary", "boost_blend", 3, None)]
        calibration.append(dict(ratio=r, primary_policy_loss=r * s[3] + s[4]))
    check(dest / "fixed_action.csv", calibration, ["ratio"])
    robust = []
    for r in config["ratios"]:
        aa = np.array(all_losses["boost_blend", r])
        bb = np.array(all_losses["emp12", r])
        ranked = sorted((int(np.sum(v)), k) for (k, j), v in all_losses.items() if j == r)
        print("ratio", r, "top 4", ranked[:4], "gain %.6f%%" % (100 * (1 - aa.sum() / bb.sum())))
        a, b = aa.sum(axis=1), bb.sum(axis=1)
        for block in [1, 2, 3, 4]:
            rng = np.random.default_rng(568)
            gains = []
            # Independently sample blocks, each bootstrap week retaining its matched choices.
            for i in range(3000):
                ix = []
                for v in rng.integers(0, len(a), size=math.ceil(len(a) / block)):
                    ix.extend([(v + j) % len(a) for j in range(block)])
                ix = ix[: len(a)]
                gains.append(1 - np.sum(a[ix]) / np.sum(b[ix]))
            lo, hi = np.percentile(gains, [2.5, 97.5])
            robust.append(
                dict(
                    ratio=r,
                    block=block,
                    replicates=3000,
                    weeks_won=(a < b).sum(),
                    gain=1 - a.sum() / b.sum(),
                    p025=lo,
                    p975=hi,
                )
            )
    check(dest / "stability.csv", robust, ["ratio", "block"])
    tie_tab = pd.DataFrame(tie_rows)
    if (dest / "tie_checks.csv").is_file():
        check(dest / "tie_checks.csv", tie_rows, ["week", "convention"])
    contrasts = np.array(all_losses["boost_blend", 3]) - np.array(all_losses["emp12", 3])
    details = {}
    for axis, unit in [(None, "rows"), (0, "products"), (1, "weeks")]:
        delta = contrasts if axis is None else contrasts.sum(axis=axis)
        details[unit] = {
            k: int(np.count_nonzero(check))
            for k, check in [("improved", delta < 0), ("tied", delta == 0), ("worse", delta > 0)]
        }
    if (dest / "win_counts.json").is_file():
        assert details == json.loads((dest / "win_counts.json").read_text("utf-8-sig"))
    print(
        "Affected by empirical convention", int(tie_tab.tied_ranges.sum() / 3), "of", contrasts.size
    )
    for name, group in tie_tab.groupby("convention"):
        v = np.asarray(all_losses["boost_blend", 3]).sum(axis=1)
        print(
            name,
            group.total_loss.sum(),
            1 - v.sum() / group.total_loss.sum(),
            int((v < group.total_loss).sum()),
        )
    print("Paired differences", details)
    print("Locked-vs-emp12 weekly savings", -contrasts.sum(axis=1))
    print(
        "Locked-vs-emp12 per-product savings percentiles",
        np.percentile(-contrasts.sum(axis=0), [0, 5, 25, 50, 75, 95, 100]),
    )
    # Post-selection diagnostics only. Drop one week's score without re-fitting earlier decisions.
    by_week = pd.DataFrame(
        {k: np.sum(v, axis=1) for (k, r), v in all_losses.items() if r == 3},
        index=config["evaluation"],
    )
    minus_one = by_week.sum() - by_week
    print("Omitted week and revised rank", minus_one.rank(axis=1)["boost_blend"].to_dict())
    gains = 1 - minus_one.boost_blend / minus_one.emp12
    print("Omit-one gain range", gains.min(), gains.max())
    print(
        "Weekly mean forecast minus actual",
        [
            round(
                stats[("weekly", "boost_blend", 3, j)][9]
                - stats[("weekly", "boost_blend", 3, j)][1],
                1,
            )
            for j in config["evaluation"]
        ],
    )
    print(
        "W50 to W51 actual total and gross changes",
        data[:, -2:].sum(axis=0),
        abs(data[:, -1] - data[:, -2]).sum(),
    )


if __name__ == "__main__":
    with threadpool_limits(limits=1):
        main()
