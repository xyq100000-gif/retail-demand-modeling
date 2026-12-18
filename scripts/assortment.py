"""Audit how much eligible volume a first-year catalogue can cover.

Use a local, verified copy of both UCI archives. No network or Excel library
is needed. Outputs contain weekly product counts and six aggregate records.
"""

from __future__ import annotations

import argparse
from collections import Counter
import csv
import hashlib
from datetime import datetime, timedelta
from io import StringIO
import json
from pathlib import Path
import sys
import xml.etree.ElementTree as ET
from zipfile import ZipFile

PERIODS = (("training", 0, 52), ("development", 52, 78), ("evaluation", 78, 104))
MARKETS = ("uk", "export")
DIGEST = {
    "uk": "0c48b959efac26d397d580ab25658cb8472c4066c20f45df56d41f1023f69ae0",
    "export": "4a2dd03d5a944b77f4dc9915236d4029c30748a3dcc1626643179cdffbd78a07",
}
NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
EPOCH = datetime(1899, 12, 30)


def rows(stream, strings):
    """Read the eight-column layout of the two pinned XLSX files only."""
    row_tag, data_tag, value_tag = (NS + k for k in ("row", "sheetData", "v"))
    data = None
    for event, node in ET.iterparse(stream, events=("start", "end")):
        if node.tag == data_tag and event == "start":
            data = node
        if node.tag != row_tag or event != "end":
            continue
        header = node.get("r") == "1"
        values = [None] * 8
        for cell in node:
            index = ord(cell.get("r")[0]) - ord("A")
            if not header and index in (2, 6):
                continue
            raw = cell.findtext(value_tag)
            if not raw:
                continue
            kind = cell.get("t", "n")
            if kind == "s":
                value = strings[int(raw)]
            elif kind != "n":
                raise ValueError("Unexpected cell type")
            elif index == 4:
                value = EPOCH + timedelta(milliseconds=round(float(raw) * 86_400_000))
            else:
                value = int(raw) if raw.lstrip("-").isdigit() else float(raw)
            values[index] = value
        data.clear()
        yield tuple(values)


class Sheet:
    """Expose the two read-only calls used by prepare_uk.read_lines."""

    def __init__(self, stream, strings):
        self.values = rows(stream, strings)

    def iter_rows(self, min_row, values_only):
        if min_row != 2 or not values_only:
            raise ValueError("Expected data rows after a single header")
        return self.values


def read_book(uk, spec, cache):
    with uk.workbook_bytes(spec, cache, False) as source, ZipFile(source) as book:
        meta = ET.fromstring(book.read("xl/workbook.xml"))
        if tuple(x.get("name") for x in meta.iter(NS + "sheet")) != spec.sheets:
            raise ValueError("Unexpected worksheet names")
        strings = [
            "".join(s.itertext()) for s in ET.fromstring(book.read("xl/sharedStrings.xml"))
        ]
        for i, name in enumerate(spec.sheets, 1):
            with book.open(f"xl/worksheets/sheet{i}.xml") as stream:
                yield name, uk.read_lines(Sheet(stream, strings))


def reconstruct(project, cache):
    """Use the same row filters and catalogue builder as each public extract."""
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(project / "scripts"))
    import prepare_export as export
    import prepare_uk as uk

    panels = {m: uk.Panel() for m in MARKETS}
    reasons = {"uk": uk.reason, "export": export.reason}
    reports = {
        m: json.loads((project / "data" / f"{m}_source.json").read_text(encoding="utf-8"))
        for m in MARKETS
    }
    overlap = Counter()
    daily = Counter()
    for source in (uk.PRIMARY, uk.CHECK):
        primary = source == uk.PRIMARY
        for i, (name, lines) in enumerate(read_book(uk, source, cache)):
            early = name == uk.PRIMARY.sheets[0]
            exclusions = {m: Counter() for m in MARKETS}
            for line in lines:
                if primary and uk.SEAM <= line.day < uk.OVERLAP_END:
                    key = (
                        line.day,
                        line.product,
                        line.quantity,
                        line.price,
                        line.country,
                        line.cancelled,
                    )
                    overlap[key] += 1 if early else -1
                for market in MARKETS:
                    status = reasons[market](line, early)
                    exclusions[market][status] += 1
                    if primary:
                        panels[market].observe(line, status)
                    if not early and status == "accepted":
                        daily[market, line.day, line.product] += (
                            line.quantity if primary else -line.quantity
                        )
            for market, report in reports.items():
                entry = (
                    report["sheets"][i] if primary else report["cross_check"]["reported_sheet"]
                )
                if exclusions[market] != entry["row_counts"]:
                    raise ValueError("Row eligibility differs from the source audit")
    if not overlap or any(overlap.values()) or not daily or any(daily.values()):
        raise ValueError("Source overlap or product-day cross-check failed")
    for market, panel in panels.items():
        digest = uk.CSV_DIGEST if market == "uk" else export.CSV_DIGEST
        uk.checked(panel.encode(), digest)
        uk.checked((project / "data" / f"{market}_weekly.csv").read_bytes(), digest)
        if panel.audit()["cohort"] != reports[market]["cohort"]:
            raise ValueError("Catalogue totals differ from the source audit")
    return panels


def additions(panel, market):
    """Mirror the public panel encoding for codes without a training-period sale."""
    text = StringIO(newline="")
    writer = csv.writer(text, lineterminator="\n")
    writer.writerow(["product", *(f"W{j}" for j in range(104))])
    for code in sorted(set(panel.units) - panel.products):
        row = panel.units[code]
        if len(row) != 104 or any(row[:52]) or not any(row[52:]):
            raise ValueError("Invalid later-only product")
        writer.writerow([code, *row])
    raw = text.getvalue().encode("utf-8")
    if hashlib.sha256(raw).hexdigest() != DIGEST[market]:
        raise ValueError("Later-product reconstruction differs")
    return raw


def pooled_totals(project):
    """Use actual integer numerators rather than rounding reported fill rates."""
    totals = {}
    for name in ("summary.csv", "regional_summary.csv"):
        with (project / "results" / name).open(encoding="utf-8", newline="") as f:
            for row in csv.DictReader(f):
                if (
                    row["panel"] not in MARKETS
                    or row["method"] != "pooled"
                    or row["scenario"] != "main"
                ):
                    continue
                key = row["panel"], row["stage"]
                if key in totals:
                    raise ValueError("Duplicate main pooled score")
                totals[key] = tuple(int(row[k]) for k in ("active", "units", "served"))
    expected = {("uk", "development"), ("uk", "evaluation"), ("export", "evaluation")}
    if set(totals) != expected:
        raise ValueError("Missing or unexpected pooled stage")
    return totals


def fraction(value, total):
    return f"{value / total:.10f}" if total else ""


def describe(record, label, codes, sales):
    """Shares use the period in sales, including its own active-product count."""
    value = sum(sales[code] for code in codes)
    record[label + "_products"] = len(codes) if sales else ""
    record[label + "_units"] = value if sales else ""
    record[label + "_product_share"] = fraction(len(codes), len(sales))
    record[label + "_unit_share"] = fraction(value, sum(sales.values()))


def periods(market, panels, pooled):
    """Partition active codes by presence, independently in each geography."""
    from prepare_uk import week

    panel = panels[market]
    other = panels["export" if market == "uk" else "uk"]
    fixed = panel.products
    paired = panel.large_positive & panel.large_negative
    seen, previous = set(), {}
    for stage, left, right in PERIODS:
        sales = {
            code: sum(row[left:right])
            for code, row in panel.units.items()
            if any(row[left:right])
        }
        active = set(sales)
        total = sum(sales.values())
        covered = sum(sales[k] for k in active & fixed)
        omitted = active - fixed
        prior = omitted & seen
        local_gain = sum(sales[k] for k in prior)
        other_gain = sum(sales[k] for k in omitted & other.products)
        row = dict(
            panel=market,
            stage=stage,
            first_week=left,
            last_week=right - 1,
            active_products=len(active),
            all_units=total,
            fixed_products=len(fixed),
            fixed_active_products=len(active & fixed),
            fixed_units=covered,
            omitted_products=len(omitted),
            omitted_units=total - covered,
            fixed_ceiling=fraction(covered, total),
            refreshed_ceiling=fraction(covered + local_gain, total),
            other_training_units=other_gain,
            joint_training_ceiling=fraction(covered + other_gain, total),
        )
        # Training defines the baseline, so there is no earlier phase to compare.
        base = sales if previous else {}
        continuing = active & fixed & previous.keys()
        returning = (active & fixed) - previous.keys() if previous else set()
        first_seen = active - seen if previous else set()
        describe(row, "continuing", continuing, base)
        describe(row, "returning", returning, base)
        describe(row, "prior_entrant", prior, base)
        describe(row, "first_seen", first_seen, base)
        describe(row, "lapsed", previous.keys() - active, previous)
        if previous and (
            continuing | returning | prior | first_seen != active
            or len(continuing) + len(returning) + len(prior) + len(first_seen) != len(active)
        ):
            raise ValueError("Active-product partition does not reconcile")
        row["omitted_large_opposite_units"] = sum(
            n * qty
            for (day, code, qty, _), n in paired.items()
            if code in omitted and left <= week(day) < right
        )
        if (market, stage) in pooled:
            count, units, served = pooled[market, stage]
            if count != len(active & fixed) or units != covered or not 0 <= served <= units:
                raise ValueError("Fixed-panel replay does not reconcile")
            row.update(
                pooled_served=served,
                pooled_fixed_fill=fraction(served, covered),
                pooled_zero_outside_fill=fraction(served, total),
            )
        else:
            row.update(pooled_served="", pooled_fixed_fill="", pooled_zero_outside_fill="")
        yield row
        seen.update(active)
        previous = sales


def build(project, cache):
    panels = reconstruct(project, cache)
    scores = pooled_totals(project)
    records = [row for m in MARKETS for row in periods(m, panels, scores)]
    text = StringIO(newline="")
    writer = csv.DictWriter(text, fieldnames=list(records[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(records)
    return {
        "results/assortment.csv": text.getvalue().encode("utf-8"),
        **{
            f"data/{market}_additions.csv": additions(panel, market)
            for market, panel in panels.items()
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--project",
        type=Path,
        default=Path(__file__).resolve().parents[1],
        help="Root containing scripts, data and results",
    )
    parser.add_argument(
        "--cache", type=Path, help="External directory containing 502.zip and 352.zip"
    )
    parser.add_argument(
        "--out", type=Path, help="Write three files to a new directory instead of verifying"
    )
    args = parser.parse_args()
    root = args.project.resolve()
    cache = args.cache.resolve() if args.cache else root.parent / "uk-source"
    if cache.is_relative_to(root):
        parser.error("Use an external archive cache")
    if args.out and (args.out.exists() or args.out.resolve().is_relative_to(root)):
        parser.error("Choose a new external directory")
    files = build(root, cache)
    if args.out:
        args.out.mkdir(parents=True, exist_ok=False)
    for name, data in files.items():
        if args.out:
            with (args.out / Path(name).name).open("xb") as output:
                output.write(data)
        elif (root / name).read_bytes() != data:
            raise ValueError(f"Reconstruction differs from {name}")
    print("Rebuilt both later-product panels and six market-period summaries.")


if __name__ == "__main__":
    main()
