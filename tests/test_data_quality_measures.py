"""Magnitude coherence: negative measures and impossible percents.

A section whose speed limit is below zero and a discount larger
than the fare are both values no domain path writes, yet neither
is a dangling reference or an impossible date. These suites store
each shape past the guards and expect a warning, not an error:
only the owning register can say whether a signed correction was
intended, so the report must not turn partial over them.
"""

from __future__ import annotations

from railora import data_quality
from railora_fixtures import ServiceTestCase
from test_data_quality_refs import findings_for


class NegativeMeasureTests(ServiceTestCase):
    def test_negative_speed_limit_is_a_warning(self) -> None:
        self.corrupt()
        self.store.execute(
            "UPDATE sections SET max_speed_kmh = -40 WHERE from_code = 'ALP'"
        )
        negative = data_quality.report(self.store)
        findings = findings_for(negative, "negative_measure")
        self.assertEqual(findings[0]["issues"], 1)
        self.assertEqual(findings[0]["table"], "sections")
        self.assertEqual(findings[0]["column"], "max_speed_kmh")
        self.assertEqual(findings[0]["severity"], "warning")
        self.assertFalse(negative["partial"])

    def test_seeded_measures_are_all_magnitudes(self) -> None:
        self.assertEqual(
            data_quality.negative_measure_checks(
                self.store, data_quality._schema(self.store)
            ),
            [],
        )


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
        self.assertEqual(
            data_quality.percent_checks(self.store, data_quality._schema(self.store)),
            [],
        )

    def test_negative_percent_is_a_warning(self) -> None:
        self.seed_fare(-25)
        findings = findings_for(data_quality.report(self.store), "percent_out_of_range")
        self.assertEqual(
            [finding["column"] for finding in findings], ["first_class_percent"]
        )
        self.assertEqual(findings[0]["severity"], "warning")

    def test_bounded_percent_columns_are_named(self) -> None:
        self.assertIn("discount_percent", data_quality.BOUNDED_PERCENT_COLUMNS)
        self.assertIn("score_percent", data_quality.BOUNDED_PERCENT_COLUMNS)


class NegativeScaledMeasureTests(ServiceTestCase):
    """A feeder must not generate negative milli-kilowatt-hours."""

    def test_negative_scaled_measures_are_warnings(self) -> None:
        self.store.execute(
            "CREATE TABLE scratch_energy (cumulative_milli_kwh INTEGER, "
            "carbon_grams INTEGER, snow_cm INTEGER, voltage_v INTEGER)"
        )
        self.store.execute("INSERT INTO scratch_energy VALUES (-5, -10, 3, -750)")
        self.store.execute("INSERT INTO scratch_energy VALUES (100, 0, NULL, 750)")
        report = data_quality.report(self.store, check="negative_scaled_measure")
        found = [f for f in report["findings"] if f["table"] == "scratch_energy"]  # type: ignore[union-attr]
        self.assertEqual(
            {f["column"] for f in found},
            {"cumulative_milli_kwh", "carbon_grams", "voltage_v"},
        )
        self.assertFalse(report["partial"])

    def test_quantity_milli_stays_with_the_quantity_family(self) -> None:
        self.store.execute(
            "CREATE TABLE scratch_qty (quantity_milli INTEGER, expected_milli INTEGER)"
        )
        self.store.execute("INSERT INTO scratch_qty VALUES (-1, -2)")
        scaled = data_quality.report(self.store, check="negative_scaled_measure")[
            "findings"
        ]
        self.assertEqual([f["column"] for f in scaled], ["expected_milli"])  # type: ignore[union-attr]
        quantity = data_quality.report(self.store, check="negative_quantity")[
            "findings"
        ]
        self.assertEqual([f["column"] for f in quantity], ["quantity_milli"])  # type: ignore[union-attr]

    def test_seeded_scaled_measures_are_magnitudes(self) -> None:
        self.assertEqual(
            data_quality.report(self.store, check="negative_scaled_measure")[
                "findings"
            ],
            [],
        )


class NegativeTallyTests(ServiceTestCase):
    def test_negative_entries_and_paths_warn(self) -> None:
        self.store.execute(
            "CREATE TABLE scratch_gates (entries INTEGER, exits INTEGER, empty_paths INTEGER)"
        )
        self.store.execute(
            "INSERT INTO scratch_gates VALUES (-3, 40, -1), (0, NULL, 2)"
        )
        found = [
            f
            for f in findings_for(data_quality.report(self.store), "negative_tally")
            if f["table"] == "scratch_gates"
        ]
        self.assertEqual({f["column"] for f in found}, {"entries", "empty_paths"})

    def test_seeded_tallies_are_coherent(self) -> None:
        report = data_quality.report(self.store)
        self.assertEqual(findings_for(report, "negative_tally"), [])
