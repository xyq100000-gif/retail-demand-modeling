"""Dynamic leakage test for the weekly public forecast only.
python -I -B scripts/verify_no_future.py .
"""

import sys

sys.dont_write_bytecode = True
from pathlib import Path

root = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(root))
from retail_lab import orders
import numpy as np
import pandas as pd
from threadpoolctl import threadpool_limits


def evaluate(frame, history, cut):
    options = orders.prediction_options(history, frame, cut, names=list(orders.POLICIES))
    results = {}
    with threadpool_limits(limits=1):
        for name, (mu, decision) in sorted(options.items()):
            actions = np.stack([decision(r / (r + 1)) for r in orders.RATIOS])
            assert (
                (actions >= 0).all()
                and np.isfinite(actions).all()
                and np.array_equal(actions, np.floor(actions))
            )
            assert (np.diff(actions, axis=0) >= 0).all()
            results[name] = np.vstack([mu, actions])
    return results


def main():
    panel = orders.weekly(root / "data" / "public_weekly.csv")
    n, weeks = panel.shape
    reference = orders.features(panel)
    assert list(reference.columns) == [
        "item",
        "week",
        "prev",
        "mean4",
        "mean12",
        "second12",
        "zeros12",
        "past_mean",
        "history_length",
    ]
    assert len(reference) == n * weeks
    # Check every non-trivial label-free feature entry directly.
    for t in range(1, weeks):
        x = panel.iloc[:, :t].to_numpy()
        design = reference[reference.week == t]
        assert np.array_equal(design.item, panel.index)
        assert np.array_equal(design.prev, x[:, -1])
        assert np.array_equal(design.mean4, x[:, -4:].mean(axis=1))
        assert np.array_equal(design.mean12, x[:, -12:].mean(axis=1))
        assert np.array_equal(design.zeros12, (x[:, -12:] == 0).sum(axis=1))
        assert np.array_equal(design.second12, (x[:, -12:] ** 2).mean(axis=1))
        assert np.array_equal(design.past_mean, x.mean(axis=1))
        assert np.all(design.history_length == t)
    print("SQL entries verified", (weeks - 1) * n, flush=True)
    for t in (28, 40, 51):
        suffix = panel.copy()
        suffix.iloc[:, t:] = 100000 + np.arange(n * (weeks - t), dtype=int).reshape(n, -1)
        assert (suffix.iloc[:, t:].values != panel.iloc[:, t:].values).all()
        poisoned = orders.features(suffix)
        pd.testing.assert_frame_equal(
            reference.iloc[: n * (t + 1)], poisoned.iloc[: n * (t + 1)], check_exact=True
        )
        assert (
            not reference.iloc[n * (t + 1) :].equals(poisoned.iloc[n * (t + 1) :]) or t == weeks - 1
        )
        base = evaluate(reference, panel.iloc[:, :t].to_numpy(float), t)
        changed = evaluate(poisoned, suffix.iloc[:, :t].to_numpy(float), t)
        assert len(base) == 15
        for name in base:
            assert np.array_equal(base[name], changed[name]), name
        forecast = orders.next_period(panel.iloc[:, :t])
        assert np.array_equal(forecast.item, panel.index)
        assert np.all(forecast.target_week == t)
        pred = forecast[["mean"] + ["q_%d" % r for r in orders.RATIOS]].to_numpy().T
        assert np.array_equal(pred, base["boost_blend"])
        try:
            orders.prediction_options(
                panel.iloc[:, : t + 1].to_numpy(float), reference, t, ["emp12"]
            )
        except ValueError:
            pass
        else:
            raise ValueError("Model accepted labels in history")
        print(
            "W%d" % t,
            "unchanged forecast entries",
            sum(x.size for x in base.values()),
            "next_period matches, extra labels rejected",
            flush=True,
        )


if __name__ == "__main__":
    with threadpool_limits(limits=1):
        main()
