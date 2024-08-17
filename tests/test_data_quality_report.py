"""The coherence report's own shape: catalogue, roll-up, filters.

Findings alone force a reader to infer clean families from
absence. The report now states every family at zero, rolls the
findings up by table, and can narrow the findings list to one
family without narrowing the totals.
"""

from __future__ import annotations

import unittest

from railora import data_quality
from railora.errors import ValidationError
from railora_fixtures import ServiceTestCase


class ByCheckTests(ServiceTestCase):
    def test_catalogue_states_every_family_at_zero(self) -> None:
        seeded_catalogue = data_quality.report(self.store)
        catalogue = seeded_catalogue["by_check"]
        self.assertIsInstance(catalogue, list)
        names = [entry["check"] for entry in catalogue]  # type: ignore[attr-defined]
        self.assertEqual(names, list(data_quality.check_names()))
        self.assertTrue(all(entry["issues"] == 0 for entry in catalogue))  # type: ignore[attr-defined]
        severities = {entry["check"]: entry["severity"] for entry in catalogue}  # type: ignore[attr-defined]
        self.assertEqual(severities["invalid_date"], "error")
        self.assertEqual(severities["negative_minutes"], "warning")
        self.assertEqual(severities["foreign_key"], "error")

    def test_worst_tables_roll_up_by_register(self) -> None:
        self.corrupt()
        self.store.execute(
            "UPDATE sections SET to_code = 'ZZZ' WHERE from_code = 'ALP'"
        )
        self.store.execute("UPDATE stops SET departure_min = -5 WHERE seq = 1")
        corrupted_rollup = data_quality.report(self.store)
        worst = corrupted_rollup["worst_tables"]
        self.assertIsInstance(worst, list)
        by_table = {entry["table"]: entry for entry in worst}  # type: ignore[attr-defined]
        # The dangling section end is both an orphan reference
        # and a foreign-key violation, so it counts twice.
        self.assertGreaterEqual(by_table["sections"]["errors"], 1)
        self.assertEqual(by_table["stops"]["warnings"], 1)
        # Errors rank ahead of warnings whatever the totals say.
        self.assertEqual(worst[0]["table"], "sections")  # type: ignore[index]

    def test_clean_report_has_no_worst_tables(self) -> None:
        self.assertEqual(data_quality.report(self.store)["worst_tables"], [])


class CheckFilterTests(ServiceTestCase):
    def corrupt_two_families(self) -> None:
        self.corrupt()
        self.store.execute(
            "UPDATE sections SET to_code = 'ZZZ' WHERE from_code = 'ALP'"
        )
        self.store.execute("UPDATE stops SET departure_min = -5 WHERE seq = 1")

    def test_check_filter_narrows_findings_not_totals(self) -> None:
        self.corrupt_two_families()
        filtered = data_quality.report(self.store, check="negative_minutes")
        findings = filtered["findings"]
        self.assertIsInstance(findings, list)
        self.assertEqual(
            {finding["check"] for finding in findings}, {"negative_minutes"}
        )  # type: ignore[attr-defined]
        self.assertGreaterEqual(int(filtered["errors"]), 1)
        self.assertEqual(filtered["check"], "negative_minutes")
        catalogue = {entry["check"]: entry["issues"] for entry in filtered["by_check"]}  # type: ignore[attr-defined]
        self.assertGreaterEqual(catalogue["orphan_route_station"], 1)

    def test_unknown_check_is_a_validation_error(self) -> None:
        with self.assertRaises(ValidationError):
            data_quality.report(self.store, check="everything")

    def test_cli_check_filter_and_refusal(self) -> None:
        self.corrupt_two_families()
        status, payload = self.run_cli(
            "data-quality", "--check", "orphan_route_station"
        )
        self.assertEqual(status, 1)  # errors exist, so the answer is partial
        findings = payload["findings"]
        self.assertIsInstance(findings, list)
        self.assertTrue(
            all(finding["check"] == "orphan_route_station" for finding in findings)  # type: ignore[attr-defined]
        )
        status, _payload = self.run_cli("data-quality", "--check", "everything")
        self.assertEqual(status, 2)


if __name__ == "__main__":
    unittest.main()
