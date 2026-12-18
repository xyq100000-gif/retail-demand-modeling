"""Recompute the aggregate cancellation sensitivity from the pinned UCI 502 archive.

Run python scripts/matched_offsets.py --archive ../uk-source/502.zip.
The check uses the optional openpyxl dependency. Nothing is downloaded or written.
"""

import argparse
from array import array
from collections import Counter
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZipFile

if __package__:
    from . import check_range as sim
    from . import prepare_export
    from . import prepare_uk as uk
else:
    import check_range as sim
    import prepare_export
    import prepare_uk as uk


THRESHOLDS = (5000, 1000, 1)


def matches(path):
    """Use only the projected sale attributes. Discard matches after aggregation."""
    from openpyxl import load_workbook

    if not path.is_file():
        raise ValueError("Supply a local copy of the UCI 502 archive")
    with ZipFile(BytesIO(uk.checked(path.read_bytes(), uk.PRIMARY.archive_hash))) as archive:
        payload = uk.checked(archive.read(uk.PRIMARY.workbook), uk.PRIMARY.workbook_hash)
    gross = {"uk": Counter(), "export": Counter()}
    sales, cancelled = Counter(), Counter()
    book = load_workbook(BytesIO(payload), read_only=True, data_only=True)
    try:
        sim.check(tuple(book.sheetnames) == uk.PRIMARY.sheets, "source sheets")
        for j, sheet in enumerate(uk.PRIMARY.sheets):
            for row in uk.read_lines(book[sheet]):
                domestic = row.country == "United Kingdom"
                status = uk.reason(row, j == 0) if domestic else prepare_export.reason(row, j == 0)
                if status == "accepted":
                    region = "uk" if domestic else "export"
                    gross[region][row.product, uk.week(row.day)] += row.quantity
                    counter = sales
                elif status == "cancellation" and row.quantity < 0 and row.price > 0:
                    counter = cancelled
                else:
                    continue
                key = (row.day, row.product, row.price, abs(row.quantity), row.country)
                counter[key] += 1
    finally:
        book.close()

    offsets = {market: {limit: Counter() for limit in THRESHOLDS} for market in gross}
    # Multiset intersection prevents reuse of either side of a possible reversal.
    for (day, code, price, size, country), copies in (sales & cancelled).items():
        region = "uk" if country == "United Kingdom" else "export"
        for limit in THRESHOLDS:
            if size >= limit:
                offsets[region][limit][code, uk.week(day)] += size * copies
    return gross, offsets


def fixed_orders(trace, requests):
    """Retain initial stock and every actual order. Recompute sales and stock."""
    updated = []
    for w, demand in zip(trace, requests):
        available = [a + b for a, b in zip(w.received, updated[-1].end)] if updated else w.received
        updated.append(sim.settle(w.order, w.received, available, demand))
    return updated


def rescore(panel, ledgers, removed):
    windows = (("initial", 0, 52), ("development", 52, 78), ("evaluation", 78, 104))
    amounts = {
        phase: sum(n for (_, w), n in removed.items() if lo <= w < hi) for phase, lo, hi in windows
    }
    original = panel.by_week[sim.LEFT :]
    adjusted = []
    for t, column in enumerate(original, sim.LEFT):
        week = sim.WEEKS[t]
        adjusted.append(array("I", (x - removed[k, week] for k, x in zip(panel.codes, column))))
    gross, remaining = sum(map(sum, original)), sum(map(sum, adjusted))
    sim.check(gross - remaining == amounts["evaluation"], "removed units")
    policies = {}
    for rule in (*sim.RULES, "protected"):
        trace = ledgers["original", rule, "pooled"]
        revised = fixed_orders(trace, adjusted)
        base = sim.score(panel, "original", trace, original)
        updated = sim.score(panel, "original", revised, adjusted)
        if amounts["evaluation"] == 0:
            sim.check(updated == base, "no matched evaluation sales")
        policies[rule] = {
            "cost": updated["cost"],
            "delta_cost": updated["cost"] - base["cost"],
            "served": updated["served"],
            "original_served": updated["original_served"],
            "holding": updated["holding"],
            "zero_service": updated["zero_service"],
            "fill": round(updated["fill"], 10),
            "delta_fill": round(updated["fill"] - base["fill"], 10),
        }
    return {
        "offsets_by_window": amounts,
        "evaluation_gross": gross,
        "evaluation_adjusted": remaining,
        "evaluation_fraction_removed": round((gross - remaining) / gross, 10),
        "policies": policies,
    }


def calculate(path):
    gross, offsets = matches(path)
    result = {}
    for region in ("uk", "export"):
        panel = sim.Panel(region)
        source = gross[region]
        sim.check(sum(source.values()) == sum(map(sum, panel.rows)), "raw source reconciliation")
        sim.check(
            all(
                r[t] == source[k, w]
                for k, r in zip(panel.codes, panel.rows)
                for t, w in enumerate(sim.WEEKS)
            ),
            "weekly source counts",
        )
        records = sim.replay(panel)
        sim.verify_table(panel, records)
        result[region] = {str(k): rescore(panel, records, offsets[region][k]) for k in THRESHOLDS}
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True, help="UCI Online Retail II ZIP file")
    args = parser.parse_args()
    saved = json.loads((sim.ROOT / "results/offsets.json").read_bytes())
    result = calculate(args.archive)
    sim.check(result == saved, "cancellation sensitivity")
    for market, table in result.items():
        print(
            f"{market} matched all three thresholds. "
            f"The broadest check removed {table['1']['evaluation_fraction_removed']:.3%} of evaluation units."
        )


if __name__ == "__main__":
    main()
