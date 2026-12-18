"""Optional reconstruction of the non-UK geographic panel from UCI sales.

The domestic and non-UK aggregates use separate customer residence filters.
Only the latter is exported. The former is reconstructed as a consistency check.
"""

from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path

if __package__:
    from . import prepare_uk as uk
else:
    import prepare_uk as uk


EXCLUDED = ("", "Unspecified", "European Community")
PLACEHOLDERS = frozenset(label.casefold() for label in EXCLUDED)
CSV_DIGEST = "de29c0859473396dac52986dcac192a184a6d0d390c0da576c809f17e89ee2dd"


def reason(line: uk.Line, earlier: bool) -> str:
    if (line.day < uk.SEAM) != earlier:
        return "other_sheet"
    if not uk.START <= line.day < uk.STOP:
        return "partial_week"
    market = (line.country or "").strip().casefold()
    if market == "united kingdom":
        return "domestic"
    if market in PLACEHOLDERS:
        return "unknown_or_community"
    if line.cancelled:
        return "cancellation"
    if line.quantity <= 0:
        return "nonpositive_units"
    if line.price <= 0:
        return "nonpositive_price"
    return "accepted" if uk.PRODUCT.fullmatch(line.product) else "other_code"


def read_sheet(sheet, earlier, market, domestic):
    counts = Counter()
    overlap = Counter()
    by_day = Counter()
    accepted = 0
    for row in uk.read_lines(sheet):
        status = reason(row, earlier)
        counts[status] += 1
        if uk.SEAM <= row.day < uk.OVERLAP_END:
            overlap[row.day, row.product, row.quantity, row.price, row.country, row.cancelled] += 1
        if market is not None:
            market.observe(row, status)
            if status == "domestic":
                domestic.observe(row, uk.reason(row, earlier))
        if status == "accepted":
            accepted += row.quantity
            if not earlier:
                by_day[row.day, row.product] += row.quantity
    report = {
        "sheet": sheet.title,
        "rows": sum(counts.values()),
        "row_counts": dict(sorted(counts.items())),
        "accepted_units": accepted,
    }
    return report, overlap, by_day


def initial_coverage(market: uk.Panel, domestic: uk.Panel) -> dict:
    sizes = Counter()
    positive = 0
    for code in market.products:
        k = sum(x > 0 for x in market.units[code][: uk.TRAIN_WEEKS])
        if not k:
            raise ValueError("Catalogue includes a code with no initial sale")
        positive += k
        label = (
            "slow"
            if 4 * k <= uk.TRAIN_WEEKS
            else "regular" if 4 * k >= 3 * uk.TRAIN_WEEKS else "middle"
        )
        sizes[label] += 1
    return {
        "products_by_initial_frequency": dict(sorted(sizes.items())),
        "positive_cells": positive,
        "also_in_uk_cohort": len(market.products & domestic.products),
    }


def build(cache: Path, download: bool = False) -> dict[str, bytes]:
    from openpyxl import load_workbook

    market, domestic = uk.Panel(), uk.Panel()
    reports = []
    for archive in (uk.PRIMARY, uk.CHECK):
        with uk.workbook_bytes(archive, cache, download) as file:
            book = load_workbook(file, read_only=True, data_only=True)
            try:
                if tuple(book.sheetnames) != archive.sheets:
                    raise ValueError("Unexpected worksheet names")
                for name in archive.sheets:
                    first = name == uk.PRIMARY.sheets[0]
                    collector = market if archive == uk.PRIMARY else None
                    reports.append(read_sheet(book[name], first, collector, domestic))
            finally:
                book.close()
    (a, overlap_a, _), (b, overlap_b, later), (control, _, comparison) = reports
    if not overlap_a or overlap_a != overlap_b:
        raise ValueError("The overlap projections do not agree")
    if not comparison or later != comparison:
        raise ValueError("The separate one-year release disagrees on non-UK product-day units")
    if a["rows"] + b["rows"] != 1_067_371 or control["rows"] != 541_909:
        raise ValueError("Source row counts disagree with UCI")
    if a["accepted_units"] + b["accepted_units"] != sum(map(sum, market.units.values())):
        raise ValueError("Filtered sales do not reconcile")
    uk.checked(domestic.encode(), uk.CSV_DIGEST)
    data = uk.checked(market.encode(), CSV_DIGEST)
    report = {
        "source": uk.PRIMARY.metadata(),
        "licence": "https://creativecommons.org/licenses/by/4.0/",
        "archive_retrieved": "2026-12-18",
        "excluded_residence_labels": ["United Kingdom", *EXCLUDED],
        "second_sheet_from": uk.SEAM.isoformat(),
        "overlap_projected_lines_per_sheet": sum(overlap_a.values()),
        "accepted_code_pattern": uk.PRODUCT.pattern,
        "sheets": [a, b],
        "cross_check": {
            "source": uk.CHECK.metadata(),
            "reported_sheet": control,
            "matching_nonempty_product_days": len(comparison),
            "matching_units": sum(comparison.values()),
            "different_product_days": 0,
            "reconstructed_uk_weekly_sha256": uk.CSV_DIGEST,
        },
        **market.audit(),
        "initial_coverage": initial_coverage(market, domestic),
        "export_weekly_sha256": CSV_DIGEST,
    }
    return {
        "export_weekly.csv": data,
        "export_source.json": (json.dumps(report, indent=2, allow_nan=False) + "\n").encode(
            "utf-8"
        ),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--cache", type=Path, required=True, help="External cache for UCI 502.zip and 352.zip"
    )
    parser.add_argument("--download", action="store_true", help="Fetch missing official archives")
    parser.add_argument("--output", type=Path, help="Write aggregates to a new external directory")
    args = parser.parse_args()
    if args.cache.resolve().is_relative_to(uk.ROOT):
        parser.error("Keep raw archives outside the project")
    if args.output and (args.output.exists() or args.output.resolve().is_relative_to(uk.ROOT)):
        parser.error("Choose a new directory outside the project")
    files = build(args.cache, args.download)
    if args.output:
        args.output.mkdir(parents=True, exist_ok=False)
        for name, body in files.items():
            (args.output / name).write_bytes(body)
    else:
        for name, body in files.items():
            if (uk.ROOT / "data" / name).read_bytes() != body:
                raise ValueError(f"Rebuild differs from {name}")
    print("Verified both UCI workbooks and reconstructed the non-UK panel.")


if __name__ == "__main__":
    main()
