"""Replay the exploratory target screen on development prefixes only.

By default, check the bundled CSV. Use --out path/to/new.csv for a new file.
Prices, lead time, portfolio caps and starting receipts follow the primary
design. Neither evaluation suffix is included in either working matrix.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from stocklab.targets import _rounded, _tsb_mean, targets

# Each name denotes a screen entry. Different entries can coincide on one panel.
ALIASES = {
    "short_1": "mean4",
    "long_1": "mean24",
    "tsb_1": "tsb",
    "tsb_0.75": "tsb75",
    "seas_tsb_0.75": "season_tsb",
    "seas_robust_0.75": "season_trim",
}
LEVEL_SCALES = (0.5, 0.75, 1, 1.25, 1.5)
REPLAY_SCALES = np.array(
    [0, 0.2, 0.4, 0.55, 0.7, 0.85, 1.0, 1.15, 1.3, 1.5, 1.75, 2.0, 2.5, 3.0]
)


def read_prefix(panel):
    """Select only the allowed calendar columns. Labels fix the rounding order."""
    if panel == "uk":
        filename, key, stop, start = "uk_weekly.csv", "product", 78, 52
    elif panel == "uci":
        filename, key, stop, start = "public_weekly.csv", "Product_Code", 40, 28
    else:
        raise ValueError("Unknown panel")
    fields = [key] + [f"W{j}" for j in range(stop)]
    table = pd.read_csv(ROOT / "data" / filename, usecols=fields, dtype={key: str})[
        fields
    ]
    if not table[key].is_unique or table.isna().any().any():
        raise ValueError("Input must be complete with unique identifiers")
    raw = table.sort_values(key).set_index(key).to_numpy()
    if not np.isfinite(raw).all() or (raw < 0).any() or (raw != np.floor(raw)).any():
        raise ValueError("Invalid quantities")
    raw = raw.astype(np.int64)
    rate = np.count_nonzero(raw[:, :start], axis=1) / start
    group = np.where(rate <= 0.25, 0, np.where(rate >= 0.75, 2, 1))
    if panel == "uk":
        if np.any(raw[:, [3, 55]]):
            raise ValueError("Expected two empty weeks")
        raw = np.delete(raw, [3, 55], axis=1)
        start -= 1
    return raw, start, group


def volume(x):
    """Prior-year two-week average blended with the trailing six-week median."""
    total = x.sum(axis=0)
    last = np.median(total[-6:])
    if x.shape[1] >= 51:
        archive = x[:, -51:-49]
        return 0.65 * archive.sum() / 2 + 0.35 * last, archive.mean(axis=1)
    return last, x[:, -12:].mean(axis=1)


def level_screen(x):
    """Sixteen levels at five scales, then two discounts for six levels."""
    month = x[:, -12:]
    ordered = np.sort(month, axis=1)
    short = x[:, -4:].mean(axis=1)
    base = month.mean(axis=1)
    smooth = 0.65 * base + 0.35 * short
    wins = (ordered[:, :-1].sum(axis=1) + ordered[:, -2]) / 12
    robust = 0.75 * wins + 0.25 * smooth
    tsb = _tsb_mean(x)
    seasonal, prior = volume(x)
    share = seasonal * (month / np.maximum(month.sum(axis=0), 1)).mean(axis=1)
    levels = dict(
        short=short,
        base=base,
        long=x[:, -24:].mean(axis=1),
        tsb=tsb,
        prior=prior,
        smooth=smooth,
        share=share,
        shift=smooth * seasonal / max(smooth.sum(), 1),
        trim=ordered[:, :-1].mean(axis=1),
        wins=wins,
        robust=robust,
        median=np.median(month, axis=1),
        seas_tsb=tsb * seasonal / max(tsb.sum(), 1),
        seas_robust=robust * seasonal / max(smooth.sum(), 1),
        seas_wins=wins * seasonal / max(wins.sum(), 1),
        seas_blend=0.4 * prior + 0.6 * share,
    )
    for name, value in levels.items():
        for k in LEVEL_SCALES:
            yield f"{name}_{k}", _rounded(2 * value * k)
    activity = (month > 0).mean(axis=1)
    cv = month.std(axis=1) / (base + 0.5)
    for name in ("smooth", "tsb", "share", "wins", "seas_tsb", "seas_wins"):
        yield name + "_decay", _rounded(
            2 * levels[name] * np.minimum(1, 1.5 * activity)
        )
        yield name + "_cv", _rounded(
            2 * levels[name] * np.clip(1.5 - 0.55 * cv, 0.05, 1.3)
        )


def replay_features(x):
    """Construct four base forecasts and six groupings as of this origin."""
    month = x[:, -12:]
    base = month.mean(axis=1)
    smooth = 0.65 * base + 0.35 * month[:, -4:].mean(axis=1)
    top = np.partition(month, -2, axis=1)[:, -2:]
    wins = base - (top[:, -1] - top[:, -2]) / 12
    tsb = _tsb_mean(month)
    future, _ = volume(x)
    scaled = dict(
        wins=wins * future / max(wins.sum(), 1),
        smooth=smooth * future / max(smooth.sum(), 1),
        truncated=(0.75 * wins + 0.25 * smooth) * future / max(smooth.sum(), 1),
        tsb=tsb * future / max(tsb.sum(), 1),
    )
    a = np.digitize((month > 0).mean(axis=1), [0.01, 0.25, 0.5, 0.75, 0.99])
    b = np.digitize(
        month.std(axis=1) / (base + 0.1), [0.25, 0.5, 0.75, 1.0, 1.5, 2.0, 3.0]
    )
    c = np.digitize(base, [1, 5, 20, 100])
    buckets = dict(
        cv=b, active=a, level=c, cvx=b * 5 + c, actx=a * 5 + c, all=np.zeros_like(a)
    )
    return scaled, buckets


def replay_screen(x):
    """Compare constant multipliers using a short internal inventory replay."""
    cut = max(12, x.shape[1] - 24)
    states = [replay_features(x[:, :j]) for j in range(cut, x.shape[1] + 1)]
    latest, groups = states[-1]
    for method, current in latest.items():
        # Each column is a separate constant-multiplier policy. Its losses are
        # grouped by the information available when the relevant order was made.
        available = np.zeros((len(x), len(REPLAY_SCALES)))
        inbound = np.rint(x[:, cut - 8 : cut].mean(axis=1, keepdims=True))
        scores = {name: np.zeros((40, len(REPLAY_SCALES))) for name in groups}
        for j in range(len(states) - 1):
            available += inbound
            goal = _rounded(2 * states[j][0][method][:, None] * REPLAY_SCALES)
            inbound = np.maximum(0, goal - available)
            balance = available - x[:, cut + j, None]
            loss = np.maximum(balance, -4 * balance)
            available = np.maximum(0, balance)
            if j < 3:
                continue
            for name, indices in states[j - 1][1].items():
                for k in range(len(REPLAY_SCALES)):
                    scores[name][:, k] += np.bincount(indices, loss[:, k], minlength=40)
        for name, index in groups.items():
            chosen = REPLAY_SCALES[scores[name].argmin(axis=1)]
            yield method + "_" + name, _rounded(2 * current * chosen[index])


def issue(x):
    """Retain all screening entries and check their aliases at every origin."""
    formal = targets(x, 1, 4)
    for variant, goal in level_screen(x):
        key = ALIASES.get(variant, "")
        if key:
            np.testing.assert_array_equal(goal, formal[key])
        yield ("levels", variant, key), goal
    for variant, goal in replay_screen(x):
        yield ("replay", variant, ""), goal
    for variant, speed in (("tsb_half", 0.5), ("tsb_double", 2.0)):
        yield ("smoothing", variant, ""), _rounded(
            2 * _tsb_mean(x, 0.15 * speed, 0.20 * speed)
        )
    for name, goal in formal.items():
        if name not in ALIASES.values():
            yield ("reference", name, name), goal


def allocate(request, limit):
    """Proportional allocation with largest remainders in stable item order."""
    denominator = int(request.sum())
    if denominator <= limit:
        return request
    base, rem = np.divmod(request * limit, denominator)
    remaining = int(limit - base.sum())
    base[np.argsort(-rem, kind="stable")[:remaining]] += 1
    return base


def evaluate(matrix, start, group, positions, capped):
    """Development replay at lead one and a loss ratio of four."""
    actual = matrix[:, start:]
    balance = np.zeros(len(matrix), dtype=np.int64)
    inbound = np.rint(matrix[:, start - 8 : start].mean(axis=1)).astype(np.int64)
    served = np.zeros_like(actual)
    held = 0
    for j, demand in enumerate(actual.T):
        balance += inbound
        if j + 1 < actual.shape[1]:
            requested = np.maximum(0, positions[:, j] - balance)
            limit = int(matrix[:, start + j - 4 : start + j].sum() // 4)
            inbound = allocate(requested, limit) if capped else requested
        served[:, j] = np.minimum(balance, demand)
        balance -= served[:, j]
        held += int(balance.sum())
    short = int((actual - served).sum())
    error = actual[:, :-1] + actual[:, 1:] - positions
    protection = int(np.maximum(4 * error, -error).sum())
    service = []
    for k in range(3):
        amount = actual[group == k].sum()
        service.append(served[group == k].sum() / amount if amount else np.nan)
    return dict(
        capacity="base" if capped else "uncapped",
        cost=4 * short + held,
        short=short,
        held=held,
        ending=int(balance.sum()),
        fill=served.sum() / actual.sum(),
        slow=service[0],
        middle=service[1],
        fast=service[2],
        protection_loss=protection,
        active_unserved=int(
            ((actual.sum(axis=1) > 0) & (served.sum(axis=1) == 0)).sum()
        ),
    )


def screen():
    records = []
    for label in ("uk", "uci"):
        matrix, start, group = read_prefix(label)
        panel = {}
        for origin in range(start, matrix.shape[1] - 1):
            for key, vector in issue(matrix[:, :origin].astype(float)):
                panel.setdefault(key, []).append(vector)
        for (stage, variant, name), vectors in panel.items():
            positions = np.column_stack(vectors)
            for capped in (True, False):
                score = evaluate(matrix, start, group, positions, capped)
                records.append(
                    dict(
                        stage=stage,
                        variant=variant,
                        official_key=name,
                        panel=label,
                        **score,
                    )
                )
    frame = pd.DataFrame(records)
    if (
        len(frame) != 496
        or frame.duplicated(["panel", "capacity", "stage", "variant"]).any()
    ):
        raise AssertionError("Unexpected screening grid")
    return frame


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, help="Write the table to a new CSV")
    path = parser.parse_args().out
    frame = screen()
    if path is None:
        ref = pd.read_csv(ROOT / "results/forecast_screen.csv", keep_default_na=False)
        pd.testing.assert_frame_equal(frame, ref, rtol=0, atol=1e-10)
        print(f"Verified {len(frame)} development records")
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        frame.to_csv(
            path, mode="x", index=False, float_format="%.12g", lineterminator="\n"
        )
        print(f"Wrote {len(frame)} development records")


if __name__ == "__main__":
    main()
