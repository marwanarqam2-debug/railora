"""Power through the CLI and interchange: every leaf answers."""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from typing import Any

from railora import interchange
from railora_fixtures import DAY
from test_power import PowerTestCase


class PowerCliTests(PowerTestCase):
    def cli_ok_as(self, actor: str, *argv: str) -> dict[str, object]:
        code, payload = self.run_cli(*argv, actor=actor)
        self.assertEqual(code, 0, payload)
        return payload

    def add_feeder_and_ole(self) -> None:
        feeder = self.cli_ok(
            "power",
            "feeder-add",
            "FDR1",
            "--name",
            "Alpine feeder",
            "--station",
            "ALP",
            "--voltage-v",
            "25000",
            "--capacity-kw",
            "20000",
            "--firm-kw",
            "12000",
            "--commissioned",
            "2020-01-01",
        )
        self.assertEqual(feeder["firm_percent"], 60.0)
        ole = self.cli_ok(
            "power",
            "section-add",
            "OLE1",
            "--kind",
            "overhead",
            "--name",
            "Alpine OLE",
            "--section-from",
            "ALP",
            "--section-to",
            "BRK",
            "--start-m",
            "0",
            "--end-m",
            "9000",
            "--feeder",
            "FDR1",
            "--voltage-v",
            "25000",
            "--max-current-a",
            "2000",
            "--contact-height-mm",
            "5600",
        )
        self.assertTrue(ole["live"])
        self.cli_ok(
            "power",
            "section-add",
            "NEU1",
            "--kind",
            "neutral",
            "--name",
            "Neutral gap",
            "--section-from",
            "ALP",
            "--section-to",
            "BRK",
            "--start-m",
            "9000",
            "--end-m",
            "9200",
        )

    def test_register_leaves(self) -> None:
        self.add_feeder_and_ole()
        register_leaves_feeders = self.cli_ok("power", "feeders", "--status", "active")
        self.assertEqual(len(register_leaves_feeders), 1)  # type: ignore[arg-type]
        register_leaves_shown = self.cli_ok("power", "feeder-show", "FDR1")
        self.assertEqual(register_leaves_shown["electrical_sections"], 1)
        register_leaves_sections = self.cli_ok(
            "power", "sections", "--kind", "overhead", "--on", DAY
        )
        self.assertEqual(len(register_leaves_sections), 1)  # type: ignore[arg-type]
        register_leaves_section = self.cli_ok(
            "power", "section-show", "OLE1", "--on", DAY
        )
        self.assertEqual(register_leaves_section["length_m"], 9000)
        register_leaves_degraded = self.cli_ok(
            "power",
            "feeder-status",
            "FDR1",
            "degraded",
            "--reason",
            "one transformer out",
        )
        self.assertEqual(register_leaves_degraded["status"], "degraded")
        self.cli_ok("power", "feeder-status", "FDR1", "active")
        register_leaves_isolated = self.cli_ok(
            "power", "section-status", "OLE1", "isolated", "--reason", "planned work"
        )
        self.assertEqual(register_leaves_isolated["status"], "isolated")
        self.cli_ok("power", "section-status", "OLE1", "energised")

    def test_check_unit_and_clearance_leaves(self) -> None:
        self.add_feeder_and_ole()
        self.emu()
        check_unit_answer = self.cli_ok("power", "check-unit", "OLE1", "EMU1")
        self.assertTrue(check_unit_answer["ok"])
        code, payload = self.run_cli("power", "check-unit", "NEU1", "EMU1")
        self.assertEqual(code, 1)
        self.assertTrue(payload["partial"])
        check_unit_clearance = self.cli_ok("power", "clearance", "OLE1")
        self.assertTrue(check_unit_clearance["ok"])

    def test_permit_leaves(self) -> None:
        self.add_feeder_and_ole()
        permit_leaves_possession = self.approved_possession()
        permit_leaves_permit = self.cli_ok(
            "power",
            "permit-request",
            "OLE1",
            str(permit_leaves_possession.id),
            "--reason",
            "wire renewal",
        )
        permit_leaves_reference = str(permit_leaves_permit["reference"])
        code, _permit_leaves_payload = self.run_cli(
            "power", "permit-approve", permit_leaves_reference
        )
        self.assertEqual(code, 1)
        permit_leaves_approved = self.cli_ok_as(
            "pat", "power", "permit-approve", permit_leaves_reference
        )
        self.assertEqual(permit_leaves_approved["status"], "approved")
        permit_leaves_active = self.cli_ok(
            "power",
            "permit-activate",
            permit_leaves_reference,
            "--earth-points",
            "3",
            "--on",
            DAY,
            "--at",
            "22:05",
        )
        self.assertEqual(permit_leaves_active["earth_points"], 3)
        permit_leaves_permits = self.cli_ok(
            "power", "permits", "--electrical", "OLE1", "--status", "active"
        )
        self.assertEqual(len(permit_leaves_permits), 1)  # type: ignore[arg-type]
        permit_leaves_shown = self.cli_ok(
            "power", "permit-show", permit_leaves_reference
        )
        self.assertEqual(permit_leaves_shown["isolated_at"], "22:05")
        permit_leaves_surrendered = self.cli_ok_as(
            "pat",
            "power",
            "permit-surrender",
            permit_leaves_reference,
            "--on",
            DAY,
            "--at",
            "23:00",
        )
        self.assertEqual(permit_leaves_surrendered["status"], "surrendered")
        permit_leaves_second = self.cli_ok(
            "power",
            "permit-request",
            "OLE1",
            str(permit_leaves_possession.id),
            "--reason",
            "more work",
        )
        permit_leaves_cancelled = self.cli_ok(
            "power", "permit-cancel", str(permit_leaves_second["reference"])
        )
        self.assertEqual(permit_leaves_cancelled["status"], "cancelled")

    def test_event_and_degraded_leaves(self) -> None:
        self.add_feeder_and_ole()
        event_and_event = self.cli_ok(
            "power",
            "event",
            "OLE1",
            "--kind",
            "dewirement",
            "--date",
            DAY,
            "--at",
            "09:05",
            "--severity",
            "critical",
            "--delay-min",
            "45",
            "--description",
            "Contact wire down",
        )
        event_and_reference = str(event_and_event["reference"])
        event_and_board = self.cli_partial("power", "degraded", "--on", DAY)
        self.assertEqual(event_and_board["count"], 1)
        event_and_events = self.cli_ok("power", "events", "--kind", "dewirement")
        self.assertEqual(len(event_and_events), 1)  # type: ignore[arg-type]
        event_and_shown = self.cli_ok("power", "event-show", event_and_reference)
        self.assertEqual(event_and_shown["occurred_at"], "09:05")
        self.cli_ok("power", "event-investigate", event_and_reference)
        event_and_restored = self.cli_ok(
            "power", "event-restore", event_and_reference, "--on", DAY, "--at", "11:05"
        )
        self.assertEqual(event_and_restored["outage_minutes"], 120)
        event_and_closed = self.cli_ok("power", "event-close", event_and_reference)
        self.assertEqual(event_and_closed["status"], "closed")

    def test_capacity_and_regen_leaves(self) -> None:
        self.add_feeder_and_ole()
        self.emu()
        self.electric_service()
        from railora import stock

        stock.assign_unit(self.store, "sam", "IC1", DAY, "EMU1")
        self.record_regen(250_000, 50_000)
        capacity_and_demand = self.cli_ok("power", "feeder-demand", "FDR1", "--on", DAY)
        self.assertEqual(capacity_and_demand["peak_demand_kw"], 3000)
        capacity_and_section_demand = self.cli_ok(
            "power", "section-demand", "OLE1", "--on", DAY
        )
        self.assertEqual(capacity_and_section_demand["peak_current_a"], 120)
        capacity_and_board = self.cli_ok("power", "capacity-board", "--on", DAY)
        self.assertEqual(capacity_and_board["count"], 1)
        capacity_and_regen = self.cli_ok("power", "regen", "--from", DAY, "--to", DAY)
        self.assertEqual(capacity_and_regen["regen_share_percent"], 20.0)

    def test_pantograph_leaves(self) -> None:
        self.emu()
        pantograph_leaves_due = self.cli_partial("power", "pantograph-due", "--on", DAY)
        self.assertEqual(pantograph_leaves_due["count"], 1)
        pantograph_leaves_inspection = self.cli_ok(
            "power",
            "pantograph",
            "EMU1",
            "--date",
            DAY,
            "--inspector",
            "Ivy Engineer",
            "--carbon-tenths-mm",
            "85",
            "--uplift-n",
            "90",
            "--condition",
            "good",
            "--result",
            "pass",
        )
        self.assertEqual(pantograph_leaves_inspection["carbon_mm"], 8.5)
        pantograph_leaves_listed = self.cli_ok("power", "pantographs", "--unit", "EMU1")
        self.assertEqual(len(pantograph_leaves_listed), 1)  # type: ignore[arg-type]
        pantograph_leaves_shown = self.cli_ok(
            "power", "pantograph-show", str(pantograph_leaves_inspection["reference"])
        )
        self.assertEqual(pantograph_leaves_shown["result"], "pass")
        pantograph_leaves_due = self.cli_ok("power", "pantograph-due", "--on", DAY)
        self.assertEqual(pantograph_leaves_due["count"], 0)

    def test_report_and_reference_leaves(self) -> None:
        self.add_feeder_and_ole()
        report_and_health = self.cli_ok("power", "health-index", "OLE1", "--on", DAY)
        self.assertIn("health_index", report_and_health)
        report_and_register = self.cli_ok("power", "health-register", "--on", DAY)
        self.assertEqual(report_and_register["count"], 2)
        report_and_snapshot = self.cli_ok("power", "snapshot", "--on", DAY)
        self.assertEqual(report_and_snapshot["feeders"], 1)
        report_and_condition = self.cli_ok("power", "condition-profile", "--on", DAY)
        self.assertIn("by_condition", report_and_condition)
        report_and_plan = self.cli_ok(
            "power", "plan", "--on", DAY, "--horizon-days", "30"
        )
        self.assertEqual(report_and_plan["horizon_days"], 30)
        report_and_report = self.cli_ok("power", "report", "--from", DAY, "--to", DAY)
        self.assertEqual(report_and_report["events"], 0)
        report_and_profile = self.cli_ok(
            "power", "event-profile", "--from", DAY, "--to", DAY
        )
        self.assertEqual(report_and_profile["count"], 0)
        report_and_handbook = self.cli_ok("power", "handbook")
        self.assertIn("isolation_permits", report_and_handbook["topics"])  # type: ignore[operator]
        report_and_topic = self.cli_ok(
            "power", "handbook", "--topic", "isolation_permits"
        )
        self.assertIn("guidance", report_and_topic)
        report_and_found = self.cli_ok("power", "handbook", "--search", "earth")
        self.assertGreaterEqual(int(report_and_found["match_count"]), 1)
        report_and_glossary = self.cli_ok(
            "power", "glossary", "--term", "firm_capacity"
        )
        self.assertIn("definition", report_and_glossary)
        report_and_searched = self.cli_ok("power", "glossary", "--search", "neutral")
        self.assertGreaterEqual(int(report_and_searched["match_count"]), 1)
        report_and_standards = self.cli_ok(
            "power", "standards", "--standard", "pantograph_carbon"
        )
        self.assertEqual(report_and_standards["fail_below_tenths_mm"], 30)
        report_and_all_standards = self.cli_ok("power", "standards")
        self.assertIn("standards", report_and_all_standards)


class InterchangePowerTests(PowerTestCase):
    def payload(self) -> dict[str, Any]:
        self.ole()
        self.neutral()
        return interchange.export_network(self.store)

    def test_export_carries_power_registers(self) -> None:
        payload = self.payload()
        self.assertEqual(len(payload["feeder_stations"]), 1)
        self.assertEqual(len(payload["electrical_sections"]), 2)
        export_carries_answer = interchange.validate_import(payload)
        self.assertTrue(
            export_carries_answer["valid"], export_carries_answer["problems"]
        )
        self.assertFalse(export_carries_answer["partial"])

    def test_import_round_trip_into_fresh_network(self) -> None:
        payload = self.payload()
        payload["stations"] = []
        payload["sections"] = []
        import_round_fresh = PowerTestCase(methodName="run")
        import_round_fresh.setUp()
        try:
            import_round_result = interchange.import_network(
                import_round_fresh.store, "sam", payload
            )
            self.assertFalse(
                import_round_result["partial"], import_round_result["errors"]
            )
            import_round_imported = import_round_result["imported"]
            self.assertEqual(import_round_imported["feeder_stations"], 1)  # type: ignore[index]
            self.assertEqual(import_round_imported["electrical_sections"], 2)  # type: ignore[index]
        finally:
            import_round_fresh.tearDown()

    def test_contract_rejects_bad_rows_by_field(self) -> None:
        payload = self.payload()
        payload["feeder_stations"][0]["commissioned_on"] = 20200101
        payload["feeder_stations"][0]["firm_capacity_kw"] = 99999
        contract_rejects_by_code = {
            contract_rejects_row["code"]: contract_rejects_row
            for contract_rejects_row in payload["electrical_sections"]
        }
        contract_rejects_by_code["OLE1"]["voltage_v"] = 15000
        contract_rejects_by_code["NEU1"]["feeder_code"] = "FDR1"
        payload["electrical_sections"].append(dict(contract_rejects_by_code["OLE1"]))
        payload["mystery"] = []
        contract_rejects_answer = interchange.validate_import(payload)
        self.assertFalse(contract_rejects_answer["valid"])
        self.assertTrue(contract_rejects_answer["partial"])
        contract_rejects_problems = str(contract_rejects_answer["problems"])
        self.assertIn("must be a JSON text", contract_rejects_problems)
        self.assertIn("firm capacity exceeds", contract_rejects_problems)
        self.assertIn("does not match feeder", contract_rejects_problems)
        self.assertIn("neutral section is dead", contract_rejects_problems)
        self.assertIn("duplicate code", contract_rejects_problems)
        self.assertIn("unknown top-level field", contract_rejects_problems)

    def test_contract_rejects_wrong_types_and_missing(self) -> None:
        payload: dict[str, Any] = {
            "format": "railora-export",
            "version": 1,
            "stations": [{"code": "ALP", "platforms": True, "bogus": 1}],
            "sections": "not-an-array",
        }
        contract_rejects_answer = interchange.validate_import(payload)
        contract_rejects_problems = str(contract_rejects_answer["problems"])
        self.assertIn("required field is missing", contract_rejects_problems)
        self.assertIn("must be a JSON int, got bool", contract_rejects_problems)
        self.assertIn("unknown field", contract_rejects_problems)
        self.assertIn("must be an array", contract_rejects_problems)

    def test_validate_import_cli_leaf(self) -> None:
        payload = self.payload()
        path = Path(self.tmp.name) / "export.json"
        path.write_text(json.dumps(payload), encoding="utf-8")
        validate_import_answer = self.cli_ok("validate-import", str(path))
        self.assertTrue(validate_import_answer["valid"])
        for validate_import_row in payload["electrical_sections"]:
            if validate_import_row["code"] == "OLE1":
                validate_import_row["end_chainage_m"] = 0
        path.write_text(json.dumps(payload), encoding="utf-8")
        code, validate_import_bad = self.run_cli("validate-import", str(path))
        self.assertEqual(code, 1)
        self.assertTrue(validate_import_bad["partial"])


if __name__ == "__main__":
    unittest.main()
