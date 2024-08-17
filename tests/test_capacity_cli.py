"""Capacity CLI, export contract, health and migration upgrade."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

from railora import (
    capacity_contract,
    capacity_reports,
    interchange,
    observability,
    values,
)
from railora.errors import ValidationError
from railora_fixtures import DAY, ServiceTestCase, table_names, upgraded_store


class CapacityCliTest(ServiceTestCase):
    def submit_path(self, kind: str, desired: str) -> dict[str, object]:
        argv = (
            "capacity path-submit ALP CRD --kind "
            + kind
            + " --date "
            + DAY
            + " --earliest 08:00 --latest 12:00 --desired "
            + desired
        )
        return self.cli_ok(*argv.split())

    def test_profile_utilisation_and_headway_round_trip(self) -> None:
        created = self.cli_ok(
            "capacity",
            "profile-create",
            "PEAK1",
            "--section-from",
            "ALP",
            "--section-to",
            "BRK",
            "--period",
            "peak",
            "--valid-from",
            "2026-01-01",
            "--valid-to",
            "2027-12-31",
            "--window-start",
            "07:00",
            "--window-end",
            "10:00",
            "--headway",
            "10",
        )
        self.assert_fields(created, code="PEAK1", status="draft", section="ALP-BRK")
        code, payload = self.run_cli(
            "capacity", "profile-activate", "PEAK1", actor="pat"
        )
        self.assertEqual(code, 0, payload)
        board = self.cli_ok(
            "capacity", "utilisation", "ALP", "BRK", "--date", DAY, "--period", "peak"
        )
        self.assert_fields(board, paths_available=36, paths_used=1, utilisation_bp=278)
        headway = self.cli_ok("capacity", "headway", "BRK", "CRD", "--date", DAY)
        self.assert_fields(headway, traversals=1, gaps_measured=0, min_gap_min=None)
        profiles = self.cli_ok("capacity", "profiles", "--status", "active")
        self.assertEqual(len(profiles), 1)  # type: ignore[arg-type]

    def test_path_request_flow_through_cli(self) -> None:
        submitted = self.submit_path("freight", "09:00")
        self.assertEqual(submitted["status"], "conflicted")
        reference = str(submitted["reference"])
        assessed = self.cli_partial("capacity", "path-assess", reference)
        self.assertEqual(assessed["verdict"], "blocked")
        retimed = self.cli_ok(
            "capacity", "path-retime", reference, "--desired", "08:48"
        )
        self.assertEqual(retimed["status"], "submitted")
        code, accepted = self.run_cli("capacity", "path-accept", reference, actor="pat")
        self.assertEqual(code, 0, accepted)
        self.assertEqual(accepted["status"], "accepted")
        board = self.cli_ok("capacity", "request-board", "--on", DAY)
        self.assertEqual(board["accepted_paths"], 1)

    def test_allocation_robustness_proposal_access_cli(self) -> None:
        allocation = self.cli_ok(
            "capacity",
            "allocation-create",
            "ALP",
            "BRK",
            "--date",
            DAY,
            "--window-start",
            "07:00",
            "--window-end",
            "10:00",
            "--passenger",
            "10",
            "--freight",
            "4",
            "--reserve",
            "2",
        )
        reference = str(allocation["reference"])
        detail = self.cli_ok("capacity", "allocation", reference)
        self.assertEqual(detail["unallocated_paths"], 44)
        code, approved = self.run_cli(
            "capacity", "allocation-approve", reference, actor="pat"
        )
        self.assertEqual(code, 0, approved)
        robustness = self.cli_ok("capacity", "robustness", "IC1", DAY)
        self.assert_fields(robustness, rating="tight", total_buffer_min=11)
        delayed = self.cli_partial(
            "capacity", "robustness", "IC1", DAY, "--delay", "20"
        )
        self.assertEqual(delayed["arrival_delay_min"], 9)
        proposal = self.cli_ok(
            "capacity",
            "proposal-create",
            "LOOP1",
            "--title",
            "Passing loop",
            "--kind",
            "passing_loop",
            "--added-paths",
            "2",
            "--cost",
            "500000.00",
            "--benefit",
            "80000.00",
            "--section-from",
            "BRK",
            "--section-to",
            "CRD",
        )
        self.assertEqual(proposal["benefit_cost_bp"], 1600)
        self.cli_ok("capacity", "proposal-appraise", "LOOP1")
        code, approved_proposal = self.run_cli(
            "capacity", "proposal-approve", "LOOP1", actor="pat"
        )
        self.assertEqual(code, 0, approved_proposal)
        access = self.cli_ok(
            "capacity",
            "access-plan",
            "BRK",
            "CRD",
            "--date",
            DAY,
            "--start",
            "09:00",
            "--end",
            "11:00",
            "--reason",
            "rail renewal",
        )
        self.assertEqual(access["paths_displaced"], 1)
        digest = self.cli_partial("capacity", "digest", "--on", DAY)
        self.assertIn("unallocated_sections", digest)

    def test_snapshot_contract_and_export(self) -> None:
        self.submit_path("empty", "11:00")
        snapshot = self.cli_ok("capacity", "snapshot")
        self.assertEqual(snapshot["format"], "railora-capacity")
        counts = snapshot["counts"]
        assert isinstance(counts, dict)
        self.assertEqual(counts["path_requests"], 1)
        self.assertEqual(counts["path_request_legs"], 2)
        check = self.cli_ok("capacity", "contract-check")
        self.assert_fields(check, valid=True, violation_count=0)
        contract = self.cli_ok("capacity", "contract")
        self.assertIn("capacity_profiles", json.dumps(contract))
        code, _payload = self.run_cli("capacity", "export", "path_requests")
        self.assertEqual(code, 0)
        self.assertIn(
            "reference,kind", capacity_reports.export_csv(self.store, "path_requests")
        )

    def test_contract_schema_file_matches(self) -> None:
        path = (
            Path(__file__).resolve().parent.parent
            / "schemas"
            / "railora-capacity.schema.json"
        )
        on_disk = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(on_disk, capacity_contract.contract_schema())

    def test_health_and_metrics_carry_capacity(self) -> None:
        self.submit_path("freight", "09:00")
        health = observability.health(self.store, on_date=DAY)
        warnings = health["warnings"]
        assert isinstance(warnings, dict)
        self.assertEqual(warnings["conflicted_path_requests"], 1)
        self.assertIn("unappraised_enhancement_proposals", warnings)
        metrics = observability.metrics_text(self.store)
        self.assertIn("railora_path_requests_by_status", metrics)
        self.assertIn("railora_path_requests_by_kind", metrics)

    def test_schema_64_upgrades_a_version_63_database(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = upgraded_store(tmp, upto=63)
            try:
                self.assertGreaterEqual(store.schema_version, 64)
                self.assertTrue(set(capacity_reports.REGISTERS) <= table_names(store))
            finally:
                store.close()


class GradeFindingsTest(ServiceTestCase):
    """Verified v0.71.0 grade findings, fixed and pinned."""

    def test_sql_identifier_allowlist_refuses_injection(self) -> None:
        self.store.require_table_columns("stations", ("code", "name"))
        for table, columns in (
            ("stations; DROP TABLE stations", ("code",)),
            ("stations", ("code;--",)),
            ("no_such_table", ("code",)),
            ("stations", ("status",)),
        ):
            with self.assertRaises(ValidationError) as caught:
                self.store.require_table_columns(table, columns)
            self.assertEqual(caught.exception.code, "sql_identifier_not_allowed")

    def test_reimport_is_idempotent_but_changed_row_conflicts(self) -> None:
        payload = interchange.export_network(self.store)
        again = interchange.import_network(self.store, "pat", payload)
        self.assertFalse(again["partial"])
        skipped = again["skipped"]
        assert isinstance(skipped, dict)
        self.assertEqual(skipped["stations"], 3)
        self.assertEqual(skipped["sections"], 2)
        changed = {
            "format": "railora-export",
            "version": 1,
            "stations": [{"code": "ALP", "name": "Different", "platforms": 9}],
        }
        result = interchange.import_network(self.store, "pat", changed)
        self.assertTrue(result["partial"])
        errors = result["errors"]
        assert isinstance(errors, list)
        self.assertIn("station_exists", errors[0]["error"])

    def test_report_decorators_fail_loudly_on_renamed_parameters(self) -> None:
        def renamed_range(store: object, begins: str, finishes: str) -> values.Report:
            return {}

        with self.assertRaises(TypeError):
            values.range_report(renamed_range)

        def renamed_day(store: object, when: str) -> values.Report:
            return {}

        with self.assertRaises(TypeError):
            values.dated_report(renamed_day)
