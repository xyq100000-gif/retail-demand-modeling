"""Offline regression tests for the geographic aggregate."""

import csv
from dataclasses import replace
from datetime import timedelta
import io
import json
import unittest

from scripts import prepare_export as ex
from scripts import prepare_uk as uk


class ExportSelectionTests(unittest.TestCase):
    def setUp(self):
        self.sale = uk.Line(uk.START, "12345A", 4, 0.50, "France", False)

    def test_residence_partition(self):
        for label in ("", None, "  ", "Unspecified", " unspecified  ", "European Community"):
            self.assertEqual(
                ex.reason(replace(self.sale, country=label), True), "unknown_or_community"
            )
        for label in ("United Kingdom", " united kingdom "):
            self.assertEqual(ex.reason(replace(self.sale, country=label), True), "domestic")
        for label in ("France", "Channel Islands", "West Indies"):
            sample = replace(self.sale, country=label)
            self.assertEqual(ex.reason(sample, True), "accepted")
            self.assertEqual(uk.reason(sample, True), "outside_uk")

    def test_same_boundaries_and_sales_rules(self):
        for changes in (
            {},
            dict(day=uk.START - timedelta(days=1)),
            dict(day=uk.STOP),
            dict(day=uk.SEAM),
            dict(day=uk.SEAM - timedelta(days=1)),
            dict(cancelled=True),
            dict(quantity=0),
            dict(price=-1),
            dict(code="POST"),
            dict(code=" 12345xy "),
        ):
            sample = replace(self.sale, **changes)
            counterpart = replace(sample, country="United Kingdom")
            for earlier in (True, False):
                self.assertEqual(ex.reason(sample, earlier), uk.reason(counterpart, earlier))

    def test_local_catalogue_does_not_depend_on_uk_or_future_purchases(self):
        cohort, domestic = uk.Panel(), uk.Panel()
        for row in (
            self.sale,
            replace(self.sale, country="United Kingdom", code="22222"),
            replace(self.sale, day=uk.START + timedelta(weeks=52), code="22222"),
            replace(self.sale, country="Unspecified", code="33333"),
        ):
            earlier = row.day < uk.SEAM
            cohort.observe(row, ex.reason(row, earlier))
            domestic.observe(row, uk.reason(row, earlier))
        self.assertEqual(cohort.products, {"12345A"})
        self.assertEqual(domestic.products, {"22222"})
        self.assertEqual(ex.initial_coverage(cohort, domestic)["also_in_uk_cohort"], 0)


class ExportPanelTests(unittest.TestCase):
    def setUp(self):
        self.data = uk.ROOT / "data"
        self.report = json.loads((self.data / "export_source.json").read_bytes())
        self.reference = json.loads((self.data / "uk_source.json").read_bytes())

    def test_archive_and_calendar_alignment(self):
        for field in (
            "calendar",
            "source",
            "accepted_code_pattern",
            "second_sheet_from",
            "overlap_projected_lines_per_sheet",
        ):
            self.assertEqual(self.report[field], self.reference[field])
        for here, there in zip(self.report["sheets"], self.reference["sheets"]):
            self.assertEqual(here["rows"], there["rows"])
            self.assertEqual(here["rows"], sum(here["row_counts"].values()))
            self.assertEqual(
                here["rows"]
                - sum(
                    here["row_counts"].get(k, 0)
                    for k in ("domestic", "partial_week", "other_sheet")
                ),
                there["row_counts"]["outside_uk"],
            )
        check = self.report["cross_check"]
        self.assertEqual(check["different_product_days"], 0)
        self.assertEqual(check["matching_nonempty_product_days"], 37_587)
        self.assertEqual(check["matching_units"], self.report["sheets"][1]["accepted_units"])
        self.assertEqual(
            check["reconstructed_uk_weekly_sha256"], self.reference["uk_weekly_sha256"]
        )

    def test_public_schema_and_membership(self):
        raw = (self.data / "export_weekly.csv").read_bytes()
        self.assertEqual(uk.checked(raw, ex.CSV_DIGEST), raw)
        self.assertEqual(ex.CSV_DIGEST, self.report["export_weekly_sha256"])
        self.assertNotIn(b"\r", raw)
        reader = csv.reader(io.StringIO(raw.decode("utf-8")))
        self.assertEqual(next(reader), ["product", *(f"W{t}" for t in range(104))])
        rows = list(reader)
        keys = [r[0] for r in rows]
        self.assertEqual(keys, sorted(set(keys)))
        self.assertEqual(len(keys), 2865)
        for row in rows:
            self.assertTrue(uk.PRODUCT.fullmatch(row[0]))
            self.assertEqual(len(row), 105)
            self.assertTrue(all(x.isascii() and x.isdigit() for x in row[1:]))
        matrix = [list(map(int, r[1:])) for r in rows]
        self.assertTrue(all(any(r[:52]) for r in matrix))
        with (self.data / "uk_weekly.csv").open(encoding="utf8") as f:
            reader = csv.reader(f)
            next(reader)
            domestic = {r[0] for r in reader}
        info = self.report["initial_coverage"]
        self.assertEqual(len(domestic.intersection(keys)), info["also_in_uk_cohort"])
        freq = [sum(x > 0 for x in r[:52]) for r in matrix]
        self.assertEqual(sum(freq), info["positive_cells"])
        self.assertEqual(
            info["products_by_initial_frequency"],
            {
                "slow": sum(f <= 13 for f in freq),
                "middle": sum(14 <= f <= 38 for f in freq),
                "regular": sum(f >= 39 for f in freq),
            },
        )
        self.assertTrue(all(r[3] == r[55] == 0 for r in matrix))
        cohort = self.report["cohort"]
        self.assertEqual(sum(sum(r[:52]) for r in matrix), cohort["units_first_half"])
        self.assertEqual(sum(sum(r[52:]) for r in matrix), cohort["units_second_half"])
        self.assertEqual(
            sum(sum(r) for r in matrix) + cohort["units_excluded_later_only"],
            sum(s["accepted_units"] for s in self.report["sheets"]),
        )
