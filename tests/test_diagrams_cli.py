"""Diagram CLI leaves, interchange contract and healthcheck probe."""

from __future__ import annotations

import contextlib
import io
import json
import unittest
from pathlib import Path

from railora import interchange
from railora.cli import main
from railora_fixtures import DAY, ServiceTestCase

ROOT = Path(__file__).resolve().parent.parent


class DiagramCliTests(ServiceTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.add_dmu("DMU1", seats=120)
        self.add_dmu("DMU2", seats=80)
        from railora import depots

        depots.add_depot(
            self.store, "sam", "DEP1", station_code="ALP", name="Alpine depot"
        )

    def create_diagram(self) -> str:
        payload = self.cli_ok(
            "diagram",
            "create",
            "DMU1",
            DAY,
            "--start",
            "ALP",
            "--depot",
            "DEP1",
            "--required-seats",
            "100",
        )
        return str(payload["reference"])

    def test_diagram_lifecycle_through_cli(self) -> None:
        diagram_lifecycle_through_reference = self.create_diagram()
        diagram_lifecycle_through_leg = self.cli_ok(
            "diagram",
            "leg",
            diagram_lifecycle_through_reference,
            "service",
            "--service",
            "IC1",
            "--planned-seats",
            "100",
        )
        self.assertEqual(diagram_lifecycle_through_leg["service"], "IC1")
        diagram_lifecycle_through_published = self.cli_ok(
            "diagram", "publish", diagram_lifecycle_through_reference
        )
        self.assertEqual(diagram_lifecycle_through_published["status"], "published")
        shown = self.cli_ok("diagram", "show", diagram_lifecycle_through_reference)
        self.assertEqual(shown["unit"], "DMU1")
        diagram_lifecycle_through_listing = self.run_cli(
            "diagram", "list", "--on", DAY
        )[1]
        self.assertIsInstance(diagram_lifecycle_through_listing, list)
        diagram_lifecycle_through_feasibility = self.cli_partial(
            "diagram", "feasibility", diagram_lifecycle_through_reference
        )
        self.assertTrue(diagram_lifecycle_through_feasibility["feasible"])
        diagram_lifecycle_through_efficiency = self.cli_ok(
            "diagram", "efficiency", diagram_lifecycle_through_reference
        )
        self.assertEqual(diagram_lifecycle_through_efficiency["revenue_min"], 30)
        diagram_lifecycle_through_board = self.cli_partial(
            "diagram", "board", "--on", DAY
        )
        self.assertEqual(diagram_lifecycle_through_board["count"], 1)
        diagram_lifecycle_through_snapshot = self.cli_ok(
            "diagram", "snapshot", "--on", DAY
        )
        self.assertEqual(diagram_lifecycle_through_snapshot["diagrams"], 1)
        diagram_lifecycle_through_plan = self.cli_ok("diagram", "plan", "--on", DAY)
        self.assertIn("draft_diagrams", diagram_lifecycle_through_plan)
        diagram_lifecycle_through_report = self.cli_ok(
            "diagram", "report", "--from", DAY, "--to", DAY
        )
        self.assertEqual(diagram_lifecycle_through_report["diagrams"], 1)
        handbook = self.cli_ok("diagram", "handbook", "--topic", "building_a_diagram")
        self.assertIn("title", handbook)
        glossary = self.cli_ok("diagram", "glossary", "--term", "unit_diagram")
        self.assertEqual(glossary["term"], "unit diagram")
        overnight = self.cli_ok("diagram", "handbook", "--topic", "overnight_stabling")
        self.assertIn("stabling", str(overnight["title"]).lower())
        step_up = self.cli_ok("diagram", "glossary", "--term", "step_up")
        self.assertEqual(step_up["register"], "diagram_swaps")
        standards = self.cli_ok("diagram", "standards", "--standard", "turnaround")
        self.assertEqual(standards["default_min"], 8)
        diagram_lifecycle_through_completed = self.cli_ok(
            "diagram", "complete", diagram_lifecycle_through_reference
        )
        self.assertEqual(diagram_lifecycle_through_completed["status"], "completed")

    def test_window_swap_short_and_crew_through_cli(self) -> None:
        window_swap_short_reference = self.create_diagram()
        self.cli_ok(
            "diagram", "leg", window_swap_short_reference, "service", "--service", "IC1"
        )
        self.cli_ok("diagram", "publish", window_swap_short_reference)
        window_swap_short_window = self.cli_ok(
            "diagram",
            "window",
            "DMU1",
            "DEP1",
            "wash",
            "--starts-on",
            DAY,
            "--starts-at",
            "20:00",
            "--ends-on",
            DAY,
            "--ends-at",
            "21:00",
        )
        self.assertEqual(window_swap_short_window["starts"], "20:00")
        self.assertEqual(window_swap_short_window["duration_min"], 60)
        window_ref = str(window_swap_short_window["reference"])
        self.cli_ok("diagram", "window-book", window_ref)
        window_swap_short_windows = self.run_cli("diagram", "windows", "--on", DAY)[1]
        self.assertIsInstance(window_swap_short_windows, list)
        self.assign_unit("DMU1")
        window_swap_short_swap = self.cli_ok(
            "diagram",
            "swap",
            "IC1",
            DAY,
            "DMU1",
            "DMU2",
            "--reason",
            "failure",
            "--diagram",
            window_swap_short_reference,
            "--notice",
        )
        swap_ref = str(window_swap_short_swap["reference"])
        window_swap_short_applied = self.cli_ok("diagram", "swap-apply", swap_ref)
        self.assertEqual(window_swap_short_applied["status"], "applied")
        self.assertEqual(window_swap_short_applied["seats_delta"], -40)
        shown_swap = self.cli_ok("diagram", "swap-show", swap_ref)
        self.assertEqual(shown_swap["out_unit"], "DMU1")
        self.assertEqual(shown_swap["in_unit"], "DMU2")
        self.assertEqual(shown_swap["service"], "IC1")
        window_swap_short_short = self.cli_ok(
            "diagram",
            "short",
            "IC1",
            DAY,
            "--cause",
            "stock_failure",
            "--planned-seats",
            "100",
            "--diagram",
            window_swap_short_reference,
        )
        short_ref = str(window_swap_short_short["reference"])
        self.assertEqual(window_swap_short_short["actual_seats"], 80)
        window_swap_short_mitigated = self.cli_ok(
            "diagram",
            "short-mitigate",
            short_ref,
            "--mitigation",
            "accept",
            "--notice",
        )
        self.assertEqual(window_swap_short_mitigated["status"], "mitigated")
        window_swap_short_detected = self.cli_partial(
            "diagram", "short-detect", "--on", DAY
        )
        self.assertEqual(window_swap_short_detected["count"], 1)
        self.add_driver("DRV1")
        self.assign_crew("DRV1")
        window_swap_short_link = self.cli_ok(
            "diagram",
            "crew-link",
            window_swap_short_reference,
            "DRV1",
            "--role",
            "driver",
            "--from-seq",
            "1",
            "--to-seq",
            "1",
        )
        self.assertEqual(window_swap_short_link["crew"], "DRV1")
        window_swap_short_linkage = self.cli_ok(
            "diagram", "crew-linkage", window_swap_short_reference
        )
        self.assertTrue(window_swap_short_linkage["linked"], window_swap_short_linkage)


class InterchangeContractTests(ServiceTestCase):
    def test_diagram_export_import_round_trip(self) -> None:
        self.add_dmu("DMU1", seats=120)
        from railora import diagram_legs, diagrams

        diagram_export_import_diagram = diagrams.create_diagram(
            self.store, "sam", "DMU1", DAY, start_station="ALP", required_seats=100
        )
        diagram_legs.add_leg(
            self.store,
            "sam",
            diagram_export_import_diagram.reference,
            "service",
            service_code="IC1",
            planned_seats=100,
        )
        diagram_export_import_payload = interchange.export_network(self.store)
        self.assertEqual(len(diagram_export_import_payload["unit_diagrams"]), 1)  # type: ignore[arg-type]
        self.assertEqual(len(diagram_export_import_payload["diagram_legs"]), 1)  # type: ignore[arg-type]
        diagram_export_import_validation = interchange.validate_import(
            diagram_export_import_payload
        )
        self.assertTrue(
            diagram_export_import_validation["valid"], diagram_export_import_validation
        )
        # Import into the same database: identical rows are skipped
        # idempotently, so a retried import is a no-op, not an error.
        diagram_export_import_result = interchange.import_network(
            self.store, "sam", diagram_export_import_payload
        )
        imported = diagram_export_import_result["imported"]
        assert isinstance(imported, dict)
        self.assertEqual(imported["unit_diagrams"], 0)
        skipped = diagram_export_import_result["skipped"]
        assert isinstance(skipped, dict)
        self.assertEqual(skipped["unit_diagrams"], 1)
        self.assertFalse(diagram_export_import_result["partial"])

    def test_contract_reports_diagram_problems(self) -> None:
        contract_reports_diagram_payload = {
            "format": "railora-export",
            "version": 1,
            "unit_diagrams": [
                {
                    "unit_code": "DMU1",
                    "diagram_date": DAY,
                    "start_station": "ALP",
                    "kind": "contingency",
                },
                {
                    "unit_code": "DMU1",
                    "diagram_date": DAY,
                    "start_station": "ALP",
                    "kind": "contingency",
                    "disruption_reference": "D123",
                },
            ],
            "diagram_legs": [
                {
                    "unit_code": "DMU1",
                    "diagram_date": DAY,
                    "leg_kind": "service",
                    "starts_min": 600,
                    "ends_min": 500,
                },
                {"unit_code": "DMU1", "diagram_date": DAY, "leg_kind": "stabling"},
            ],
        }
        contract_reports_diagram_validation = interchange.validate_import(
            contract_reports_diagram_payload
        )
        self.assertFalse(contract_reports_diagram_validation["valid"])
        contract_reports_diagram_problems = contract_reports_diagram_validation[
            "problems"
        ]
        assert isinstance(contract_reports_diagram_problems, list)
        fields = {
            (problem["array"], problem["field"])
            for problem in contract_reports_diagram_problems
        }
        self.assertIn(("unit_diagrams", "disruption_reference"), fields)
        self.assertIn(("diagram_legs", "service_code"), fields)
        self.assertIn(("diagram_legs", "depot_code"), fields)

    def test_import_schema_matches_published_file(self) -> None:
        import_schema_matches_schema = interchange.import_schema()
        import_schema_matches_published = json.loads(
            (ROOT / "schemas" / "railora-export.schema.json").read_text(
                encoding="utf-8"
            )
        )
        self.assertEqual(import_schema_matches_schema, import_schema_matches_published)
        properties = import_schema_matches_schema["properties"]
        assert isinstance(properties, dict)
        self.assertIn("unit_diagrams", properties)
        self.assertIn("diagram_legs", properties)
        import_schema_code, import_schema_matches_payload = self.run_cli(
            "import-schema"
        )
        self.assertEqual(import_schema_code, 0)
        self.assertEqual(
            import_schema_matches_payload["title"], "Railora network export"
        )

    def test_healthcheck_probe_and_structured_log_fields(self) -> None:
        healthcheck_probe_and_payload = self.cli_ok("healthcheck", "--on", DAY)
        self.assertEqual(healthcheck_probe_and_payload["status"], "ok")
        self.assertFalse(healthcheck_probe_and_payload["partial"])
        checks = healthcheck_probe_and_payload["checks"]
        assert isinstance(checks, list)
        self.assertEqual(checks[0]["check"], "integrity")
        healthcheck_probe_and_out, healthcheck_probe_and_err = (
            io.StringIO(),
            io.StringIO(),
        )
        with contextlib.redirect_stderr(healthcheck_probe_and_err):
            healthcheck_probe_and_code = main(
                [
                    "--db",
                    str(self.store.path),
                    "--actor",
                    "sam",
                    "--log-level",
                    "info",
                    "--json",
                    "healthcheck",
                ],
                out=healthcheck_probe_and_out,
                err=healthcheck_probe_and_err,
            )
        self.assertEqual(
            healthcheck_probe_and_code, 0, healthcheck_probe_and_err.getvalue()
        )
        log_line = json.loads(
            healthcheck_probe_and_err.getvalue().strip().splitlines()[-1]
        )
        self.assertEqual(log_line["command"], "healthcheck")
        self.assertEqual(log_line["actor"], "sam")
        self.assertEqual(log_line["service"], "railora")
        self.assertIn("timestamp", log_line)
        self.assertIn("version", log_line)


if __name__ == "__main__":
    unittest.main()
