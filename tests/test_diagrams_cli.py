"""Diagram CLI leaves, interchange contract and healthcheck probe."""

from __future__ import annotations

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

        depots.add_depot(self.store, "sam", "DEP1", station_code="ALP", name="Alpine depot")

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
        reference = self.create_diagram()
        leg = self.cli_ok(
            "diagram", "leg", reference, "service", "--service", "IC1", "--planned-seats", "100"
        )
        self.assertEqual(leg["service"], "IC1")
        published = self.cli_ok("diagram", "publish", reference)
        self.assertEqual(published["status"], "published")
        shown = self.cli_ok("diagram", "show", reference)
        self.assertEqual(shown["unit"], "DMU1")
        listing = self.run_cli("diagram", "list", "--on", DAY)[1]
        self.assertIsInstance(listing, list)
        feasibility = self.cli_partial("diagram", "feasibility", reference)
        self.assertTrue(feasibility["feasible"])
        efficiency = self.cli_ok("diagram", "efficiency", reference)
        self.assertEqual(efficiency["revenue_min"], 30)
        board = self.cli_partial("diagram", "board", "--on", DAY)
        self.assertEqual(board["count"], 1)
        snapshot = self.cli_ok("diagram", "snapshot", "--on", DAY)
        self.assertEqual(snapshot["diagrams"], 1)
        plan = self.cli_partial("diagram", "plan", "--on", DAY)
        self.assertIn("draft_diagrams", plan)
        report = self.cli_ok("diagram", "report", "--from", DAY, "--to", DAY)
        self.assertEqual(report["diagrams"], 1)
        handbook = self.cli_ok("diagram", "handbook", "--topic", "building_a_diagram")
        self.assertIn("title", handbook)
        glossary = self.cli_ok("diagram", "glossary", "--term", "unit_diagram")
        self.assertEqual(glossary["term"], "unit diagram")
        standards = self.cli_ok("diagram", "standards", "--standard", "turnaround")
        self.assertEqual(standards["default_min"], 8)
        completed = self.cli_ok("diagram", "complete", reference)
        self.assertEqual(completed["status"], "completed")

    def test_window_swap_short_and_crew_through_cli(self) -> None:
        reference = self.create_diagram()
        self.cli_ok("diagram", "leg", reference, "service", "--service", "IC1")
        self.cli_ok("diagram", "publish", reference)
        window = self.cli_ok(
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
        window_ref = str(window["reference"])
        self.cli_ok("diagram", "window-book", window_ref)
        windows = self.run_cli("diagram", "windows", "--on", DAY)[1]
        self.assertIsInstance(windows, list)
        self.assign_unit("DMU1")
        swap = self.cli_ok(
            "diagram",
            "swap",
            "IC1",
            DAY,
            "DMU1",
            "DMU2",
            "--reason",
            "failure",
            "--diagram",
            reference,
            "--notice",
        )
        swap_ref = str(swap["reference"])
        applied = self.cli_ok("diagram", "swap-apply", swap_ref)
        self.assertEqual(applied["status"], "applied")
        short = self.cli_ok(
            "diagram",
            "short",
            "IC1",
            DAY,
            "--cause",
            "stock_failure",
            "--planned-seats",
            "100",
            "--diagram",
            reference,
        )
        short_ref = str(short["reference"])
        self.assertEqual(short["actual_seats"], 80)
        mitigated = self.cli_ok(
            "diagram", "short-mitigate", short_ref, "--mitigation", "accept", "--notice"
        )
        self.assertEqual(mitigated["status"], "mitigated")
        detected = self.cli_partial("diagram", "short-detect", "--on", DAY)
        self.assertEqual(detected["count"], 1)
        self.add_driver("DRV1")
        self.assign_crew("DRV1")
        link = self.cli_ok(
            "diagram",
            "crew-link",
            reference,
            "DRV1",
            "--role",
            "driver",
            "--from-seq",
            "1",
            "--to-seq",
            "1",
        )
        self.assertEqual(link["crew"], "DRV1")
        linkage = self.cli_ok("diagram", "crew-linkage", reference)
        self.assertTrue(linkage["linked"], linkage)


class InterchangeContractTests(ServiceTestCase):
    def test_diagram_export_import_round_trip(self) -> None:
        self.add_dmu("DMU1", seats=120)
        from railora import diagram_legs, diagrams

        diagram = diagrams.create_diagram(
            self.store, "sam", "DMU1", DAY, start_station="ALP", required_seats=100
        )
        diagram_legs.add_leg(
            self.store, "sam", diagram.reference, "service", service_code="IC1", planned_seats=100
        )
        payload = interchange.export_network(self.store)
        self.assertEqual(len(payload["unit_diagrams"]), 1)  # type: ignore[arg-type]
        self.assertEqual(len(payload["diagram_legs"]), 1)  # type: ignore[arg-type]
        validation = interchange.validate_import(payload)
        self.assertTrue(validation["valid"], validation)
        # Import into the same database: diagram row conflicts by
        # unit-day and is reported, leg attaches to the draft.
        result = interchange.import_network(self.store, "sam", payload)
        imported = result["imported"]
        assert isinstance(imported, dict)
        self.assertEqual(imported["unit_diagrams"], 0)
        self.assertTrue(result["partial"])

    def test_contract_reports_diagram_problems(self) -> None:
        payload = {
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
        validation = interchange.validate_import(payload)
        self.assertFalse(validation["valid"])
        problems = validation["problems"]
        assert isinstance(problems, list)
        fields = {(problem["array"], problem["field"]) for problem in problems}
        self.assertIn(("unit_diagrams", "disruption_reference"), fields)
        self.assertIn(("diagram_legs", "service_code"), fields)
        self.assertIn(("diagram_legs", "depot_code"), fields)

    def test_import_schema_matches_published_file(self) -> None:
        schema = interchange.import_schema()
        published = json.loads(
            (ROOT / "schemas" / "railora-export.schema.json").read_text(encoding="utf-8")
        )
        self.assertEqual(schema, published)
        properties = schema["properties"]
        assert isinstance(properties, dict)
        self.assertIn("unit_diagrams", properties)
        self.assertIn("diagram_legs", properties)
        code, payload = self.run_cli("import-schema")
        self.assertEqual(code, 0)
        self.assertEqual(payload["title"], "Railora network export")

    def test_healthcheck_probe_and_structured_log_fields(self) -> None:
        payload = self.cli_ok("healthcheck", "--on", DAY)
        self.assertEqual(payload["status"], "ok")
        self.assertFalse(payload["partial"])
        checks = payload["checks"]
        assert isinstance(checks, list)
        self.assertEqual(checks[0]["check"], "integrity")
        out, err = io.StringIO(), io.StringIO()
        code = main(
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
            out=out,
            err=err,
        )
        self.assertEqual(code, 0, err.getvalue())
        log_line = json.loads(err.getvalue().strip().splitlines()[-1])
        self.assertEqual(log_line["command"], "healthcheck")
        self.assertEqual(log_line["actor"], "sam")
        self.assertEqual(log_line["service"], "railora")
        self.assertIn("timestamp", log_line)
        self.assertIn("version", log_line)


if __name__ == "__main__":
    unittest.main()
