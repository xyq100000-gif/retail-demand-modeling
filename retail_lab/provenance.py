"""Read-only provenance check of a local CSV against a pinned external workbook.

No network calls. Only aggregate statistics are written to standard output.
Pass the course CSV, then the local Breakfast at the Frat workbook.
Third-party snapshot: github.com/sanyamjain15/Breakfast-At-The-Frat/tree/
c9277636425ee791700ddbd3c219d69f174bdd48/dunnhumby_Breakfast-at-the-Frat
"""

import argparse
import csv as csv_module
from decimal import Decimal
import hashlib
import json
import zipfile
from pathlib import Path
import xml.etree.ElementTree as ET
import pandas as pd

SOURCE_SHA256 = "61b1d77dd6d9298fed204cc231f2b853a4c7f79376cfc30231646e1e51d0daba"
SOURCE_URL = (
    "https://github.com/sanyamjain15/Breakfast-At-The-Frat/tree/"
    "c9277636425ee791700ddbd3c219d69f174bdd48/dunnhumby_Breakfast-at-the-Frat"
)
KEY = ["STORE_NUM", "UPC", "WEEK_END_DATE"]
FACTS = ["UNITS", "PRICE", "BASE_PRICE", "DISPLAY", "FEATURE", "TPR_ONLY", "MANUFACTURER"]
NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
TX_NAMES = "WEEK_END_DATE STORE_NUM UPC UNITS VISITS HHS SPEND PRICE BASE_PRICE FEATURE DISPLAY TPR_ONLY".split()


def sheet_rows(archive, name, strings, width):
    """Parse the pinned workbook without evaluating formulae or loading the full sheet."""
    with archive.open("xl/worksheets/" + name + ".xml") as handle:
        parent = None
        for event, row in ET.iterparse(handle, events=("start", "end")):
            if event == "start" and row.tag == NS + "sheetData":
                parent = row
            elif event == "end" and row.tag == NS + "row":
                values = [None] * width
                for c in row:
                    if c.tag != NS + "c":
                        continue
                    column = ord(c.attrib["r"][0]) - ord("A")
                    if column >= width:
                        continue
                    v = c.findtext(NS + "v")
                    if v is not None:
                        values[column] = strings[int(v)] if c.get("t") == "s" else v
                row.clear()
                if parent is not None:
                    parent.clear()
                yield values


def read_source(workbook, skus, audit=None):
    digest = hashlib.sha256(workbook.read_bytes()).hexdigest()
    if digest != SOURCE_SHA256:
        raise ValueError("The reference workbook differs from the pinned snapshot.")
    with zipfile.ZipFile(workbook) as z:
        strings = ["".join(x.itertext()) for x in ET.fromstring(z.read("xl/sharedStrings.xml"))]
        products = sheet_rows(z, "sheet3", strings, 6)
        next(products)
        assert next(products)[0:4] == ["UPC", "DESCRIPTION", "MANUFACTURER", "CATEGORY"]
        lookup = {int(p[0]): p[2] for p in products if p[0] and p[3] == "FROZEN PIZZA"}
        assert skus <= set(lookup)
        tx = sheet_rows(z, "sheet4", strings, 12)
        next(tx)
        assert next(tx) == TX_NAMES
        selected = []
        count = blanks = 0
        for row in tx:
            if row[2] is None:
                assert not any(row)
                blanks += 1
                continue
            count += 1
            if int(row[2]) in skus:
                selected.append(row)
        df = pd.DataFrame(selected, columns=TX_NAMES)
        if audit is not None:
            audit["blank_xml_rows_after_headers"] = blanks
            audit["workbook_xml_rows_header_and_title_included"] = count + blanks + 2
            audit["exact_text_source"] = df
        df = df.apply(pd.to_numeric, errors="raise")
        df["MANUFACTURER"] = df["UPC"].map(lookup)
        return count, df


def verify(csv, workbook):
    if not __debug__:
        raise RuntimeError("Archive integrity checks require normal Python mode. Remove -O.")
    csv, workbook = Path(csv), Path(workbook)
    local = pd.read_csv(csv)
    assert set(local.columns) == set(KEY + FACTS)
    stats = {}
    count, source = read_source(workbook, set(local.UPC), stats)
    rawtext = stats.pop("exact_text_source")
    assert not source.duplicated(KEY).any()
    data = source.merge(
        local, on=KEY, suffixes=("", "_local"), how="outer", validate="one_to_one", indicator=True
    )
    matches = data.loc[data["_merge"] == "both"]
    diff = {}
    for col in FACTS:
        x, y = matches[col], matches[col + "_local"]
        equal = x.eq(y) if col == "MANUFACTURER" else x.sub(y).abs().le(1e-8)
        diff[col] = int((~equal).sum())
    omitted = data.loc[data["_merge"] == "left_only"]
    full_source = source.dropna(subset=KEY + FACTS)
    full_omitted = omitted.dropna(subset=KEY + FACTS)
    weeks = sorted(source["WEEK_END_DATE"].unique())
    # Check numeric discrepancies using original XML text and CSV strings to avoid
    # rounding effects in spreadsheet or CSV readers. No private rows are exported.
    with csv.open(encoding="utf-8-sig", newline="") as fh:
        rows = {tuple(int(rec[k]) for k in KEY): rec for rec in csv_module.DictReader(fh)}

    def cents(x):
        return int((x * 100).to_integral_value())

    errors = {
        "PRICE": [],
        "BASE_PRICE": [],
        "SPEND_over_UNITS_vs_csv_PRICE": [],
        "SPEND_over_UNITS_vs_xml_PRICE": [],
    }
    cents_off = 0
    for row in rawtext.itertuples(index=False):
        key = tuple(int(getattr(row, k)) for k in KEY)
        if key not in rows:
            continue
        orig = rows[key]
        for k in ("PRICE", "BASE_PRICE"):
            errors[k].append(abs(Decimal(getattr(row, k)) - Decimal(orig[k])))
        for k in ("UNITS", "FEATURE", "DISPLAY", "TPR_ONLY"):
            assert Decimal(getattr(row, k)) == Decimal(orig[k])
        unit_price = Decimal(row.SPEND) / Decimal(row.UNITS)
        errors["SPEND_over_UNITS_vs_csv_PRICE"].append(abs(unit_price - Decimal(orig["PRICE"])))
        errors["SPEND_over_UNITS_vs_xml_PRICE"].append(abs(unit_price - Decimal(row.PRICE)))
        if cents(Decimal(row.SPEND)) != int(row.UNITS) * cents(Decimal(orig["PRICE"])):
            cents_off += 1
    precision = {}
    for field, values in errors.items():
        assert len(values) == len(matches) and all(v.is_finite() for v in values)
        precision[field] = {
            "raw_decimal_max_abs_error": str(max(values)),
            "exact_decimal_differences": sum(v != 0 for v in values),
            "differences_above_1e_minus_8": sum(v > Decimal("1e-8") for v in values),
            "differences_at_least_half_cent": sum(v >= Decimal("0.005") for v in values),
        }
    assert cents_off == 0
    prices_align = matches["SPEND"].div(matches["UNITS"]).sub(matches["PRICE"]).abs().le(1e-8)
    dates = pd.to_datetime([weeks[0], weeks[-1]], unit="D", origin="1899-12-30")
    summary = {
        "third_party_snapshot": SOURCE_URL,
        **stats,
        "course_keys_unique": bool(not local.duplicated(KEY).any()),
        "workbook_same_sku_keys_unique": bool(not source.duplicated(KEY).any()),
        "matched_row_price_precision": precision,
        "matched_rows_spend_cents_disagree_units_times_csv_price_cents": cents_off,
        "numerical_comparison_absolute_tolerance": "1e-8",
        "other_numeric_fields": "UNITS and three flags also matched in exact decimal comparisons",
        "date_convention": "Excel 1900 date system, origin 1899-12-30 for these serials",
        "workbook_sha256": SOURCE_SHA256,
        "workbook_transaction_rows_all_skus": count,
        "same_skus_in_workbook": int(source["UPC"].nunique()),
        "same_sku_rows_in_workbook": len(source),
        "same_sku_rows_nonpositive_units": int(source["UNITS"].le(0).sum()),
        "same_sku_rows_missing_by_column": {k: int(v) for k, v in source.isna().sum().items() if v},
        "same_sku_complete_required_fields": len(full_source),
        "same_sku_rows_missing_both_prices": int(
            (source.PRICE.isna() & source.BASE_PRICE.isna()).sum()
        ),
        "course_coverage_all_same_sku_positive_rows_pct": 100 * len(local) / len(source),
        "same_sku_complete_rows_positive_units": int(full_source["UNITS"].gt(0).sum()),
        "course_rows": len(local),
        "matched_keys": len(matches),
        "mismatches_by_field": diff,
        "matched_price_equals_spend_div_units": int(prices_align.sum()),
        "additional_positive_rows_same_skus": int(omitted["UNITS"].gt(0).sum()),
        "additional_complete_positive_rows": int(full_omitted["UNITS"].gt(0).sum()),
        "same_sku_complete_coverage_pct": 100 * len(local) / len(full_source),
        "same_sku_full_store_sku_week_grid": int(
            source.STORE_NUM.nunique() * source.UPC.nunique() * len(weeks)
        ),
        "first_last_week_1900_system": [dt.date().isoformat() for dt in dates],
        "complete_omitted_by_split": {
            str(lo + 1) + "-" + str(hi): int(full_omitted.WEEK_END_DATE.isin(weeks[lo:hi]).sum())
            for lo, hi in [
                (0, 72),
                (72, 84),
                (84, 96),
                (96, 108),
                (108, 120),
                (120, 132),
                (132, 156),
            ]
        },
    }
    assert len(matches) == len(local) and not any(diff.values())
    return summary, source


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("course_csv", type=Path)
    parser.add_argument("workbook", type=Path)
    args = parser.parse_args()
    summary, _ = verify(args.course_csv, args.workbook)
    print(json.dumps(summary, ensure_ascii=False, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
