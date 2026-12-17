"""Independently reaggregate input streams and compare this study's aggregate exports."""

import argparse
import collections
import csv
import math
import sys
from pathlib import Path
import statistics as st

sys.dont_write_bytecode = True


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    for key in ["project", "course", "workbook", "directory"]:
        ap.add_argument(key, type=Path)
    args = ap.parse_args()
    sys.path.insert(0, str(args.project.resolve()))
    from retail_lab.provenance import verify

    _, archived = verify(args.course, args.workbook)
    with args.course.open(encoding="utf-8-sig", newline="") as h:
        sample = [
            (int(r["WEEK_END_DATE"]), int(r["STORE_NUM"]), int(r["UPC"]), int(r["UNITS"]))
            for r in csv.DictReader(h)
        ]
    observed = (
        archived[["WEEK_END_DATE", "STORE_NUM", "UPC", "UNITS"]].to_records(index=False).tolist()
    )

    def read(suffix):
        with (args.directory / ("history_depth" + suffix + ".csv")).open(encoding="utf-8") as f:
            return list(csv.DictReader(f))

    starts = min(t[0] for t in sample)
    metrics = {(d["period"], d["model"]): d for d in read("")}
    robust = {(d["period"], d["candidate"]): d for d in read("_pairs")}
    combined = collections.defaultdict(list)
    for origin, end in ((96, 108), (108, 120), (120, 132), (132, 156)):
        boundary = starts + 7 * (origin - 1)
        dest = starts + 7 * (end - 1)
        test = [r for r in sample if boundary < r[0] <= dest]
        s = archived.loc[archived.WEEK_END_DATE <= boundary]
        print(
            "origin",
            origin,
            "positive archive rows",
            len(s),
            "missing either price",
            int(s[["PRICE", "BASE_PRICE"]].isna().any(axis=1).sum()),
        )
        for code, rows in (("A", sample), ("B", observed), ("C", observed)):
            counts = collections.defaultdict(float)
            totals = collections.defaultdict(float)
            for stamp, store, sku, units in rows:
                if stamp <= boundary:
                    weight = 1.0 if code != "C" else 0.5 ** ((boundary - stamp) / 91)
                    for target in ((store, sku), sku, None):
                        counts[target] += weight
                        totals[target] += weight * units
            for stamp, store, sku, units in test:
                key = next(k for k in ((store, sku), sku, None) if k in counts)
                prediction = totals[key] / counts[key]
                combined["W%d-%d" % (origin + 1, end), code].append(
                    (stamp, prediction - units, units)
                )
                if end <= 132:
                    combined["W97-132", code].append((stamp, prediction - units, units))
    for idx, records in combined.items():
        row = metrics[idx]
        assert len(records) == int(row["n"])
        e = [q[1] for q in records]
        y = sum(q[2] for q in records)
        new = dict(
            rmse=math.sqrt(st.mean(t * t for t in e)),
            mae=st.mean(map(abs, e)),
            wape=sum(map(abs, e)) / y,
            bias=sum(e) / y,
        )
        assert all(abs(score - float(row[k])) < 1e-8 for k, score in new.items())
    for idx, entry in robust.items():
        orig = combined[idx[0], entry["comparator"]]
        new = combined[idx]
        weeks = sorted(set(q[0] for q in orig))
        blocks = [weeks[j : j + 4] for j in range(0, len(weeks), 4)]

        def delta(group):
            return math.sqrt(st.mean(e * e for t, e, _ in orig if t in group)) - math.sqrt(
                st.mean(e * e for t, e, _ in new if t in group)
            )

        assert sum(delta([t]) > 0 for t in weeks) == int(entry["weekly_wins"])
        assert sum(delta(g) > 0 for g in blocks) == int(entry["block_wins"])
        omitted = [delta(set(weeks) - set(g)) for g in blocks]
        assert abs(min(omitted) - float(entry["omit_one_block_min"])) < 1e-8
        assert abs(max(omitted) - float(entry["omit_one_block_max"])) < 1e-8
    print("Independent implementation matched all 15 metric records and 10 sensitivity records.")


if __name__ == "__main__":
    main()
