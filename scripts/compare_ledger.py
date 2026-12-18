"""Compare every order, receipt, fill and stock entry in the independent replay.

Run from the project root with python scripts/compare_ledger.py. This
additional check requires the normal numerical dependencies.
"""

from collections import Counter
import sys
import numpy as np

if __package__:
    from . import independent as ref
else:
    import independent as ref

    sys.path.insert(0, str(ref.ROOT))

from stocklab import engine, panels
from stocklab.targets import targets


def compare():
    counts = Counter()
    for panel, phase, left, right, levels, traces, caps in ref.cases():
        source = panels.load(panel.name, development_only=phase == "development")
        check = ref.check
        context = panel.name, phase

        def same(expected, actual, field):
            check(np.array_equal(expected, actual), (*context, field))

        same(panel.codes, source.products, "products")
        same(panel.weeks[:right], source.weeks, "calendar")
        same(panel.groups, source.groups, "initial groups")
        same([r[:right] for r in panel.rows], source.x, "panel")
        same((left, right), source.period(phase), "study window")
        opening, limits = engine.limits(source, phase, engine.Setting())
        same(traces["mean4"][0].received, opening[:, 0], "opening inventory")
        same(caps, limits, "network limits")

        observed = []

        def checked_targets(history, lead, ratio):
            t = history.shape[1]
            observed.append(t)
            check((lead, ratio) == (1, 4), "main setting")
            same(history, source.x[:, :t], "input history")
            actual = targets(history, lead, ratio)
            for name, expected in levels[t].items():
                same(expected, actual[name], (name, t, "target"))
                counts["targets"] += len(expected)
            return actual

        books = engine.run(source, phase, names=list(traces), predictor=checked_targets)
        same(observed, range(left, right - 1), "target origins")
        for name, trace in traces.items():
            ledger = books[name]
            for field in ("order", "received", "filled", "end"):
                expected = [getattr(w, field) for w in trace]
                same(expected, getattr(ledger, field).T, (name, field))
            counts["item_weeks"] += len(trace) * len(panel.codes)
            if name == "adaptive":
                check([w.choice for w in trace] == ledger.choices, (*context, "expert selection"))
                counts["choices"] += (len(trace) - 1) * len(ref.GROUPS)
            actual = engine.summary(source, phase, engine.Setting(), name, ledger)
            for field, value in ref.score(panel, left, right, trace, caps).items():
                check(actual[field] == value, (*context, name, field))
            counts["summaries"] += 1
    print(
        f"Matched {counts['summaries']:,} summaries, {counts['targets']:,} targets, "
        f"{counts['item_weeks']:,} product-week inventory records and "
        f"{counts['choices']:,} group expert choices."
    )


if __name__ == "__main__":
    compare()
