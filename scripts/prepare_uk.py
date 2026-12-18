"""Rebuild and verify an aggregate UK weekly panel from two official UCI archives.

Only the optional source replay needs openpyxl. The study uses the bundled CSV.
The workbook parser never exports transaction rows.
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import csv
from dataclasses import dataclass
from datetime import date, datetime, timedelta
import hashlib
from io import BytesIO, StringIO
import json
import math
from pathlib import Path
import re
from urllib.request import urlopen
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
START = date(2009, 12, 7)
SEAM = date(2010, 12, 1)
OVERLAP_END = date(2010, 12, 10)
WEEKS = 104
TRAIN_WEEKS = 52
STOP = START + timedelta(weeks=WEEKS)
PRODUCT = re.compile(r"[0-9]{5}[A-Z]{0,2}")
LARGE_LINE = 5_000
CSV_DIGEST = "2353a7a135d6f75c97b8db047fe0b621d63ff0e64021360d3d9381b0a41cee5b"


@dataclass(frozen=True)
class Archive:
    dataset: int
    title: str
    year: int
    doi: str
    url: str
    archive_hash: str
    workbook: str
    workbook_hash: str
    sheets: tuple[str, ...]

    def metadata(self):
        return {
            "title": self.title,
            "author": "Daqing Chen",
            "year": self.year,
            "doi": "https://doi.org/" + self.doi,
            "url": self.url,
            "archive_sha256": self.archive_hash,
            "workbook": self.workbook,
            "workbook_sha256": self.workbook_hash,
        }


PRIMARY = Archive(
    502,
    "Online Retail II",
    2012,
    "10.24432/C5CG6D",
    "https://archive.ics.uci.edu/static/public/502/online+retail+ii.zip",
    "572e36277c2390fbfde10664750731e0a86f55e33470d91919085f0408e67bfb",
    "online_retail_II.xlsx",
    "bcbe73b35f5b7babf197fb0cb983a11f5d9ff929078d4aa53d171b1f2df2e980",
    ("Year 2009-2010", "Year 2010-2011"),
)
CHECK = Archive(
    352,
    "Online Retail",
    2015,
    "10.24432/C5BW33",
    "https://archive.ics.uci.edu/static/public/352/online+retail.zip",
    "f5385cbb54bbebf7196389109c6b0621faab0c304e3702548165e71c84aede8b",
    "Online Retail.xlsx",
    "43465a06f2ccf7c8b5bd2892bc7defb52f97487934fe93b16ae4c3936424676d",
    ("Online Retail",),
)


def checked(payload: bytes, expected: str) -> bytes:
    if hashlib.sha256(payload).hexdigest() != expected:
        raise ValueError("Unexpected bytes. Check for a source revision before rebuilding.")
    return payload


def workbook_bytes(spec: Archive, cache: Path, download: bool) -> BytesIO:
    path = cache / f"{spec.dataset}.zip"
    if not path.exists():
        if not download:
            raise FileNotFoundError(f"Supply {path.name} in the cache or use --download")
        with urlopen(spec.url, timeout=180) as response:
            payload = checked(response.read(), spec.archive_hash)
        cache.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as output:
            output.write(payload)
    with ZipFile(BytesIO(checked(path.read_bytes(), spec.archive_hash))) as archive:
        raw = archive.read(spec.workbook)
    return BytesIO(checked(raw, spec.workbook_hash))


@dataclass(frozen=True, slots=True)
class Line:
    day: date
    code: str
    quantity: int
    price: float
    country: str
    cancelled: bool

    @property
    def product(self) -> str:
        return self.code.strip().upper()


def read_lines(sheet):
    headers = next(sheet.values)
    expected = (
        ("Invoice", "InvoiceNo"),
        ("StockCode",),
        ("Description",),
        ("Quantity",),
        ("InvoiceDate",),
        ("Price", "UnitPrice"),
        ("Customer ID", "CustomerID"),
        ("Country",),
    )
    if len(headers) != len(expected) or any(a not in b for a, b in zip(headers, expected)):
        raise ValueError("Unexpected spreadsheet schema")
    for order, code, _, qty, stamp, price, _, country in sheet.iter_rows(
        min_row=2, values_only=True
    ):
        if not isinstance(stamp, datetime) or not order:
            raise ValueError("Missing date or cancellation status")
        if not isinstance(qty, int) or not math.isfinite(price):
            raise ValueError("Expected whole units and finite prices")
        cancelled = str(order).strip().upper().startswith("C")
        yield Line(stamp.date(), str(code), qty, price, country, cancelled)


def reason(line: Line, earlier: bool) -> str:
    """Disjoint exclusions, in the order recorded in the audit."""
    if (line.day < SEAM) != earlier:
        return "other_sheet"
    if not START <= line.day < STOP:
        return "partial_week"
    if line.country != "United Kingdom":
        return "outside_uk"
    if line.cancelled:
        return "cancellation"
    if line.quantity <= 0:
        return "nonpositive_units"
    if line.price <= 0:
        return "nonpositive_price"
    if not PRODUCT.fullmatch(line.product):
        return "other_code"
    return "accepted"


def week(day: date) -> int:
    if not START <= day < STOP:
        raise ValueError("Outside the complete calendar weeks")
    return (day - START).days // 7


class Panel:
    """Audit all codes and export only those with a sale in the first 52 weeks."""

    def __init__(self):
        self.products = set()
        self.units = defaultdict(lambda: [0] * WEEKS)
        self.forms = defaultdict(set)
        self.days = [set() for _ in range(WEEKS)]
        self.largest = defaultdict(int)
        self.large_positive = Counter()
        self.large_negative = Counter()

    def observe(self, line: Line, status: str) -> None:
        if status in ("other_sheet", "partial_week"):
            return
        index = week(line.day)
        self.days[index].add(line.day)
        code = line.product
        if status == "accepted":
            if index < TRAIN_WEEKS:
                self.products.add(code)
            self.units[code][index] += line.quantity
            self.largest[code] = max(self.largest[code], line.quantity)
            self.forms[code].add(line.code)
            if line.quantity >= LARGE_LINE:
                self.large_positive[line.day, code, line.quantity, line.price] += 1
        elif status == "cancellation" and line.quantity <= -LARGE_LINE:
            self.large_negative[line.day, code, -line.quantity, line.price] += 1

    def encode(self) -> bytes:
        text = StringIO(newline="")
        writer = csv.writer(text, lineterminator="\n")
        writer.writerow(["product", *(f"W{j}" for j in range(WEEKS))])
        for product in sorted(self.products):
            writer.writerow([product, *self.units[product]])
        return text.getvalue().encode("utf-8")

    def audit(self):
        chosen = [self.units[k] for k in self.products]
        large = self.large_positive
        counters = large & self.large_negative
        missing = [i for i, days in enumerate(self.days) if not days]
        return {
            "calendar": {
                "first_monday": START.isoformat(),
                "last_sunday": (STOP - timedelta(days=1)).isoformat(),
                "weeks": WEEKS,
                "cohort_weeks": TRAIN_WEEKS,
                "cohort_end_inclusive": (START + timedelta(weeks=TRAIN_WEEKS, days=-1)).isoformat(),
                "empty_all_country_weeks": missing,
                "days_with_source_rows_by_week": list(map(len, self.days)),
            },
            "cohort": {
                "all_eligible_products": len(self.units),
                "products": len(chosen),
                "later_only_products": len(self.units) - len(chosen),
                "no_second_half_record": sum(not any(q[TRAIN_WEEKS:]) for q in chosen),
                "units_first_half": sum(sum(q[:TRAIN_WEEKS]) for q in chosen),
                "units_second_half": sum(sum(q[TRAIN_WEEKS:]) for q in chosen),
                "units_excluded_later_only": sum(
                    sum(q) for k, q in self.units.items() if k not in self.products
                ),
                "cells": len(chosen) * WEEKS,
                "positive_cells": sum(sum(x > 0 for x in q) for q in chosen),
                "max_units_in_cell": max(map(max, chosen), default=0),
                "all_eligible_codes_with_multiple_spellings": sum(
                    len(values) > 1 for values in self.forms.values()
                ),
            },
            "large_lines": {
                "threshold_inclusive": LARGE_LINE,
                "all_eligible_lines_at_threshold_or_above": sum(large.values()),
                "cohort_lines_at_threshold_or_above": sum(
                    n for (_, code, _, _), n in large.items() if code in self.products
                ),
                "same_day_equal_price_opposite_cancellations": sum(counters.values()),
                "largest_quantity_before_cohort_selection": max(self.largest.values(), default=0),
                "largest_quantity_in_cohort": max(
                    (self.largest[k] for k in self.products), default=0
                ),
            },
        }


def summarize(sheet, earlier: bool, panel: Panel | None):
    status = Counter()
    dates = Counter()
    overlap = Counter()
    day_units = Counter()
    accepted = 0
    for line in read_lines(sheet):
        dates[line.day] += 1
        if SEAM <= line.day < OVERLAP_END:
            overlap[
                line.day, line.product, line.quantity, line.price, line.country, line.cancelled
            ] += 1
        why = reason(line, earlier)
        status[why] += 1
        if panel is not None:
            panel.observe(line, why)
        if why == "accepted":
            accepted += line.quantity
            if not earlier:
                day_units[line.day, line.product] += line.quantity
    return (
        {
            "sheet": sheet.title,
            "rows": sum(dates.values()),
            "start": min(dates).isoformat(),
            "end": max(dates).isoformat(),
            "row_counts": dict(sorted(status.items())),
            "accepted_units": accepted,
        },
        overlap,
        day_units,
    )


def build(cache: Path, download: bool = False) -> dict[str, bytes]:
    from openpyxl import load_workbook

    panel = Panel()
    reports = []
    for spec in (PRIMARY, CHECK):
        stream = workbook_bytes(spec, cache, download)
        book = load_workbook(stream, read_only=True, data_only=True)
        try:
            if tuple(book.sheetnames) != spec.sheets:
                raise ValueError("Unexpected worksheet names")
            for name in spec.sheets:
                earlier = name == PRIMARY.sheets[0]
                collector = panel if spec == PRIMARY else None
                reports.append(summarize(book[name], earlier, collector))
        finally:
            book.close()
            stream.close()
    (a, overlap_a, _), (b, overlap_b, later), (control, _, comparison) = reports
    if overlap_a != overlap_b or not overlap_a:
        raise ValueError("The overlap projection differs between the two sheets")
    if later != comparison or not comparison:
        raise ValueError("The separate one-year release disagrees on UK product-day units")
    if a["rows"] + b["rows"] != 1_067_371 or control["rows"] != 541_909:
        raise ValueError("Row counts differ from the UCI catalogue")
    if a["accepted_units"] + b["accepted_units"] != sum(map(sum, panel.units.values())):
        raise ValueError("Filtered units do not reconcile")
    data = checked(panel.encode(), CSV_DIGEST)
    info = {
        "source": PRIMARY.metadata(),
        "licence": "https://creativecommons.org/licenses/by/4.0/",
        "archive_retrieved": "2026-12-18",
        "sheets": [a, b],
        "second_sheet_from": SEAM.isoformat(),
        "overlap_projected_lines_per_sheet": sum(overlap_a.values()),
        "accepted_code_pattern": PRODUCT.pattern,
        "cross_check": {
            "source": CHECK.metadata(),
            "reported_sheet": control,
            "matching_nonempty_product_days": len(comparison),
            "matching_units": sum(comparison.values()),
            "different_product_days": 0,
        },
        **panel.audit(),
        "uk_weekly_sha256": CSV_DIGEST,
    }
    return {
        "uk_weekly.csv": data,
        "uk_source.json": (json.dumps(info, indent=2, allow_nan=False) + "\n").encode("utf-8"),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--cache", type=Path, required=True, help="External directory for 502.zip and 352.zip"
    )
    parser.add_argument(
        "--download", action="store_true", help="Fetch missing official UCI archives"
    )
    parser.add_argument("--output", type=Path, help="Save aggregates in a new external directory")
    args = parser.parse_args()
    if args.cache.resolve().is_relative_to(ROOT):
        parser.error("Keep raw archives outside the project")
    if args.output and (args.output.exists() or args.output.resolve().is_relative_to(ROOT)):
        parser.error("Choose a new external directory for the aggregate copy")
    payloads = build(args.cache, args.download)
    if args.output:
        args.output.mkdir(parents=True, exist_ok=False)
        for name, content in payloads.items():
            (args.output / name).write_bytes(content)
    else:
        for name, content in payloads.items():
            if (ROOT / "data" / name).read_bytes() != content:
                raise ValueError(f"Rebuild differs from {name}")
    print("Checked both UCI workbooks and reconstructed the weekly sales panel.")


if __name__ == "__main__":
    main()
