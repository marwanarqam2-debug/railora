"""Magnitude coherence: negative measures and impossible percents.

A section whose speed limit is below zero and a discount larger
than the fare are both values no domain path writes, yet neither
is a dangling reference or an impossible date. These suites store
each shape past the guards and expect a warning, not an error:
only the owning register can say whether a signed correction was
intended, so the report must not turn partial over them.
"""

from __future__ import annotations

import unittest

from railora import data_quality
from railora_fixtures import ServiceTestCase
from test_data_quality_refs import findings_for


class NegativeMeasureTests(ServiceTestCase):
    def test_negative_speed_limit_is_a_warning(self) -> None:
        self.corrupt()
        self.store.execute("UPDATE sections SET max_speed_kmh = -40 WHERE from_code = 'ALP'")
        negative = data_quality.report(self.store)
        findings = findings_for(negative, "negative_measure")
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0]["table"], "sections")
        self.assertEqual(findings[0]["column"], "max_speed_kmh")
        self.assertEqual(findings[0]["severity"], "warning")
        self.assertFalse(negative["partial"])

    def test_seeded_measures_are_all_magnitudes(self) -> None:
        schema = data_quality._schema(self.store)
        self.assertEqual(data_quality.negative_measure_checks(self.store, schema), [])


class PercentTests(ServiceTestCase):
    def seed_fare(self, first_class_percent: int) -> None:
        self.corrupt()
        self.store.execute(
            "INSERT INTO fare_products "
            "(code, name, base_cents, per_zone_cents, first_class_percent, "
            "created_by, created_at) "
            "VALUES ('STD', 'Standard', 500, 300, ?, 'sam', '2026-12-24T08:00:00+00:00')",
            (first_class_percent,),
        )

    def test_first_class_over_a_hundred_percent_is_legitimate(self) -> None:
        self.seed_fare(150)
        schema = data_quality._schema(self.store)
        self.assertEqual(data_quality.percent_checks(self.store, schema), [])

    def test_negative_percent_is_a_warning(self) -> None:
        self.seed_fare(-25)
        findings = findings_for(data_quality.report(self.store), "percent_out_of_range")
        self.assertEqual([finding["column"] for finding in findings], ["first_class_percent"])
        self.assertEqual(findings[0]["severity"], "warning")

    def test_bounded_percent_columns_are_named(self) -> None:
        self.assertIn("discount_percent", data_quality.BOUNDED_PERCENT_COLUMNS)
        self.assertIn("score_percent", data_quality.BOUNDED_PERCENT_COLUMNS)


if __name__ == "__main__":
    unittest.main()
