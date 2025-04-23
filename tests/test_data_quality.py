"""Data-quality checks: clean registers pass, corruption is counted."""

from __future__ import annotations

import unittest

from railora import data_quality, tickets
from railora.errors import ValidationError
from railora_fixtures import ServiceTestCase


class DataQualityTests(ServiceTestCase):
    def test_seeded_network_is_coherent(self) -> None:
        report = data_quality.report(self.store)
        self.assertEqual(report["errors"], 0)
        self.assertEqual(report["warnings"], 0)
        self.assertEqual(report["issues"], 0)
        self.assertFalse(report["partial"])
        self.assertEqual(report["findings"], [])
        self.assertGreater(int(report["tables_scanned"]), 200)
        self.assertGreater(int(report["columns_scanned"]), 2000)
        self.assertEqual(report["checks_run"], len(data_quality.FAMILIES) + 1)

    def test_blank_code_and_status_are_errors(self) -> None:
        # Corruption is written raw on purpose: no domain path
        # produces it, which is exactly what the check exists for.
        # A hand-edited database: foreign keys off, as an external
        # editor would leave it, is how such rows come to exist.
        self.store.execute("PRAGMA foreign_keys = OFF")
        self.store.execute("PRAGMA ignore_check_constraints = ON")
        self.store.execute("UPDATE stations SET code = '  ' WHERE code = 'CRD'")
        self.store.execute("UPDATE services SET status = '' WHERE code = 'IC1'")
        report = data_quality.report(self.store)
        self.assertTrue(report["partial"])
        by_check = {f["check"]: f for f in report["findings"]}  # type: ignore[attr-defined]
        self.assertEqual(by_check["blank_code"]["table"], "stations")
        self.assertEqual(by_check["blank_code"]["severity"], "error")
        self.assertEqual(by_check["blank_status"]["table"], "services")
        self.assertGreaterEqual(int(report["errors"]), 2)

    def test_orphan_station_reference_is_an_error(self) -> None:
        self.store.execute("PRAGMA foreign_keys = OFF")
        self.store.execute(
            "INSERT INTO crowd_counts (reference, station_code, area, counted_on, "
            "counted_min, headcount, capacity, source, counted_by, created_at) VALUES "
            "('CC-ZZZ', 'ZZZ', 'concourse', '2026-12-24', 480, 12, 400, 'manual', "
            "'sam', '2026-12-24T08:00:00+00:00')"
        )
        report = data_quality.report(self.store)
        orphans = [f for f in report["findings"] if f["check"] == "orphan_station_code"]  # type: ignore[attr-defined]
        self.assertEqual(len(orphans), 1)
        self.assertEqual(orphans[0]["table"], "crowd_counts")
        self.assertEqual(orphans[0]["issues"], 1)
        self.assertTrue(report["partial"])

    def test_negative_never_negative_money_is_a_warning(self) -> None:
        tickets.add_fare(
            self.store,
            "sam",
            "STD",
            "Standard",
            base_cents=500,
            per_zone_cents=300,
            first_class_percent=150,
        )
        # CHECK constraints refuse this through any normal path;
        # ignore_check_constraints simulates the restored/hand-edited
        # database the warning family exists to catch.
        self.store.execute("PRAGMA ignore_check_constraints = ON")
        self.store.execute("UPDATE fare_products SET per_zone_cents = -500 WHERE code = 'STD'")
        self.store.execute("PRAGMA ignore_check_constraints = OFF")
        report = data_quality.report(self.store)
        warnings = [f for f in report["findings"] if f["check"] == "negative_money"]  # type: ignore[attr-defined]
        self.assertTrue(warnings)
        self.assertTrue(all(f["severity"] == "warning" for f in warnings))
        # A warning alone does not make the answer partial.
        self.assertEqual(report["errors"], 0)
        self.assertFalse(report["partial"])

    def test_min_severity_error_filters_findings_not_totals(self) -> None:
        tickets.add_fare(
            self.store,
            "sam",
            "STD",
            "Standard",
            base_cents=500,
            per_zone_cents=300,
            first_class_percent=150,
        )
        self.store.execute("PRAGMA ignore_check_constraints = ON")
        self.store.execute("UPDATE fare_products SET per_zone_cents = -500 WHERE code = 'STD'")
        self.store.execute("PRAGMA ignore_check_constraints = OFF")
        report = data_quality.report(self.store, min_severity="error")
        self.assertEqual(report["findings"], [])
        self.assertGreater(int(report["warnings"]), 0)
        self.assertEqual(report["min_severity"], "error")

    def test_unknown_severity_is_a_validation_error(self) -> None:
        with self.assertRaises(ValidationError):
            data_quality.report(self.store, min_severity="fatal")

    def test_signed_money_columns_are_not_flagged(self) -> None:
        # amount_cents is a signed column by name; a negative
        # allocation line is a correction, not incoherence.
        columns = [
            column
            for _table, cols in data_quality._schema(self.store).items()
            for column in cols
            if column.endswith("_cents")
            and any(token in column for token in data_quality.NEVER_NEGATIVE_TOKENS)
        ]
        self.assertNotIn("amount_cents", columns)
        self.assertIn("price_cents", columns)


class DataQualityReferenceTests(ServiceTestCase):
    """The reference families: orphan services and foreign keys."""

    def test_orphan_service_reference_is_an_error(self) -> None:
        self.store.execute("PRAGMA foreign_keys = OFF")
        self.store.execute(
            "INSERT INTO bike_capacity (service_code, service_date, spaces) "
            "VALUES ('ZZ9', '2026-12-24', 4)"
        )
        report = data_quality.report(self.store)
        orphans = [
            finding
            for finding in report["findings"]  # type: ignore[attr-defined]
            if finding["check"] == "orphan_service_code"
        ]
        self.assertEqual(len(orphans), 1)
        self.assertEqual(orphans[0]["table"], "bike_capacity")
        self.assertEqual(orphans[0]["severity"], "error")
        self.assertTrue(report["partial"])

    def test_foreign_key_violation_is_grouped_by_table(self) -> None:
        self.store.execute("PRAGMA foreign_keys = OFF")
        self.store.execute(
            "INSERT INTO crowd_counts (reference, station_code, area, counted_on, "
            "counted_min, headcount, capacity, source, counted_by, created_at) VALUES "
            "('CC-FK', 'ZZZ', 'concourse', '2026-12-24', 480, 1, 400, 'manual', "
            "'sam', '2026-12-24T08:00:00+00:00')"
        )
        violations = data_quality.foreign_key_violations(self.store)
        by_table = {entry["table"]: entry["issues"] for entry in violations}
        self.assertGreaterEqual(by_table.get("crowd_counts", 0), 1)

    def test_findings_are_worst_first_within_a_family(self) -> None:
        self.store.execute("PRAGMA foreign_keys = OFF")
        for reference in ("CC-A", "CC-B"):
            self.store.execute(
                "INSERT INTO crowd_counts (reference, station_code, area, counted_on, "
                "counted_min, headcount, capacity, source, counted_by, created_at) "
                "VALUES (?, 'ZZZ', 'concourse', '2026-12-24', 480, 1, "
                "400, 'manual', 'sam', '2026-12-24T08:00:00+00:00')",
                (reference,),
            )
        report = data_quality.report(self.store)
        station_orphans = [
            finding
            for finding in report["findings"]  # type: ignore[attr-defined]
            if finding["check"] == "orphan_station_code"
        ]
        self.assertEqual(station_orphans[0]["issues"], 2)


if __name__ == "__main__":
    unittest.main()
