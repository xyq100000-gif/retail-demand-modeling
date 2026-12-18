"""Offline checks. The optional workbook reader is not required."""

from collections import Counter
import csv
from datetime import date, timedelta
import io
import json
from pathlib import Path
import unittest

from scripts import prepare_uk as uk

DATA = Path(__file__).resolve().parents[1] / "data"


def line(day, code="12345b", quantity=3, price=1.5, country="United Kingdom", cancelled=False):
    return uk.Line(day, code, quantity, price, country, cancelled)


class UKRulesTests(unittest.TestCase):
    def test_week_and_sheet_boundaries(self):
        self.assertEqual(uk.START.weekday(), 0)
        self.assertEqual(uk.STOP.weekday(), 0)
        for day, expected in (
            (date(2009, 12, 7), 0),
            (date(2009, 12, 13), 0),
            (date(2009, 12, 14), 1),
            (date(2010, 11, 30), 51),
            (date(2010, 12, 1), 51),
            (date(2010, 12, 5), 51),
            (date(2010, 12, 6), 52),
            (date(2011, 12, 4), 103),
        ):
            self.assertEqual(uk.week(day), expected)
            earlier = day < date(2010, 12, 1)
            self.assertEqual(uk.reason(line(day), earlier), "accepted")
            self.assertEqual(uk.reason(line(day), not earlier), "other_sheet")

        for day in (date(2009, 12, 6), date(2011, 12, 5)):
            self.assertEqual(uk.reason(line(day), day < uk.SEAM), "partial_week")
            with self.assertRaises(ValueError):
                uk.week(day)

    def test_filters_preserve_stock_variants(self):
        for code in ("12345", "12345a", " 12345bl "):
            self.assertEqual(uk.reason(line(uk.START, code), True), "accepted")
        for code in ("POST", "M", "1234", "123456", "12345ABC", "=12345", "GIFT_0001_20"):
            self.assertEqual(uk.reason(line(uk.START, code), True), "other_code")
        for params, why in (
            (dict(quantity=-2), "nonpositive_units"),
            (dict(quantity=0), "nonpositive_units"),
            (dict(price=0), "nonpositive_price"),
            (dict(price=-1), "nonpositive_price"),
            (dict(cancelled=True), "cancellation"),
            (dict(country="France"), "outside_uk"),
        ):
            self.assertEqual(uk.reason(line(uk.START, **params), True), why)

    def test_mixed_case_and_repeats_do_not_collapse_lines(self):
        panel = uk.Panel()
        for code in ("12345b", "12345B", "12345B", "12345A"):
            entry = line(uk.START, code)
            panel.observe(entry, uk.reason(entry, True))
        self.assertEqual(panel.products, {"12345A", "12345B"})
        self.assertEqual(panel.units["12345B"][0], 9)
        self.assertEqual(panel.units["12345A"][0], 3)
        report = panel.audit()
        self.assertEqual(report["cohort"]["max_units_in_cell"], 9)
        self.assertEqual(report["large_lines"]["largest_quantity_in_cohort"], 3)

    def test_activity_is_checked_before_geography_and_sale_filters(self):
        panel = uk.Panel()
        for entry in (
            line(uk.START, country="France"),
            line(uk.START + timedelta(weeks=1), quantity=-1),
        ):
            panel.observe(entry, uk.reason(entry, True))
        self.assertFalse(panel.products)
        counts = panel.audit()["calendar"]["days_with_source_rows_by_week"]
        self.assertEqual(counts[:3], [1, 1, 0])

    def test_large_cancellations_are_flags_and_do_not_offset_positive_sales(self):
        panel = uk.Panel()
        for entry in (
            line(uk.START, quantity=5_000),
            line(uk.START, quantity=-5_000, cancelled=True),
            line(uk.START, quantity=-5_000, cancelled=True),
            line(date(2010, 12, 6), code="22222", quantity=10_000),
        ):
            panel.observe(entry, uk.reason(entry, entry.day < uk.SEAM))
        self.assertEqual(panel.units["12345B"][0], 5_000)
        report = panel.audit()["large_lines"]
        self.assertEqual(report["largest_quantity_before_cohort_selection"], 10_000)
        self.assertEqual(report["largest_quantity_in_cohort"], 5_000)
        self.assertEqual(report["same_day_equal_price_opposite_cancellations"], 1)

    def test_membership_is_unchanged_by_future_activity(self):
        panel = uk.Panel()
        for day, code in ((uk.START, "11111"), (date(2010, 12, 5), "22222")):
            entry = line(day, code)
            panel.observe(entry, uk.reason(entry, day < uk.SEAM))
        before = panel.products.copy()
        for day, code in ((date(2010, 12, 6), "33333"), (date(2011, 12, 4), "22222")):
            entry = line(day, code, quantity=100_000)
            panel.observe(entry, uk.reason(entry, False))
        self.assertEqual(before, {"11111", "22222"})
        self.assertEqual(panel.products, before)
        exported = list(csv.reader(io.StringIO(panel.encode().decode())))
        self.assertEqual([row[0] for row in exported[1:]], sorted(before))
        self.assertEqual(sum(map(int, exported[1][53:])), 0)
        self.assertEqual(int(exported[2][-1]), 100_000)

    def test_source_hash_mismatch_fails_before_parsing(self):
        with self.assertRaises(ValueError):
            uk.checked(b"unexpected bytes", uk.PRIMARY.archive_hash)


class UKExtractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.payload = (DATA / "uk_weekly.csv").read_bytes()
        cls.audit = json.loads((DATA / "uk_source.json").read_text(encoding="utf-8"))
        reader = csv.reader(io.StringIO(cls.payload.decode("utf-8")))
        cls.header = next(reader)
        cls.rows = list(reader)

    def test_public_schema_and_bytes(self):
        self.assertEqual(uk.checked(self.payload, uk.CSV_DIGEST), self.payload)
        self.assertEqual(self.audit["uk_weekly_sha256"], uk.CSV_DIGEST)
        self.assertNotIn(b"\r", self.payload)
        self.assertEqual(self.header, ["product"] + [f"W{j}" for j in range(104)])
        codes = [r[0] for r in self.rows]
        self.assertEqual(codes, sorted(set(codes)))
        self.assertEqual(len(codes), 4_013)
        for row in self.rows:
            self.assertTrue(uk.PRODUCT.fullmatch(row[0]))
            self.assertEqual(len(row), 105)
            self.assertTrue(all(s.isascii() and s.isdigit() for s in row[1:]))

    def test_observed_calendar_and_units(self):
        data = [list(map(int, row[1:])) for row in self.rows]
        summary = self.audit["cohort"]
        self.assertTrue(all(any(q[:52]) for q in data))
        self.assertEqual(sum(not any(q[52:]) for q in data), summary["no_second_half_record"])
        self.assertEqual(sum(sum(q[:52]) for q in data), summary["units_first_half"])
        self.assertEqual(sum(sum(q[52:]) for q in data), summary["units_second_half"])
        self.assertEqual(sum(sum(x > 0 for x in q) for q in data), summary["positive_cells"])
        self.assertEqual(max(map(max, data)), summary["max_units_in_cell"])
        observed = self.audit["calendar"]["days_with_source_rows_by_week"]
        empty = [i for i, n in enumerate(observed) if not n]
        self.assertEqual(empty, [3, 55])
        self.assertEqual(empty, [j for j, col in enumerate(zip(*data)) if not any(col)])
        self.assertEqual(len(observed), uk.WEEKS)
        self.assertEqual(uk.START + timedelta(weeks=52), date(2010, 12, 6))

    def test_release_reconciliation(self):
        a, b = self.audit["sheets"]
        comparison = self.audit["cross_check"]
        c = comparison["reported_sheet"]
        self.assertEqual(a["rows"] + b["rows"], 1_067_371)
        self.assertEqual(c["rows"], 541_909)
        for sheet in (a, b, c):
            self.assertEqual(sheet["rows"], sum(sheet["row_counts"].values()))
        self.assertEqual(a["row_counts"]["other_sheet"], 22_523)
        self.assertEqual(b["accepted_units"], c["accepted_units"])
        self.assertEqual(Counter(b["row_counts"]) - Counter(c["row_counts"]), {"partial_week": 1})
        self.assertEqual(comparison["matching_nonempty_product_days"], 253_263)
        self.assertEqual(comparison["different_product_days"], 0)
        cohort = self.audit["cohort"]
        self.assertEqual(
            a["accepted_units"] + b["accepted_units"],
            cohort["units_first_half"]
            + cohort["units_second_half"]
            + cohort["units_excluded_later_only"],
        )
