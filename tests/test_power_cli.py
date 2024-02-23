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
        feeders = self.cli_ok("power", "feeders", "--status", "active")
        self.assertEqual(len(feeders), 1)  # type: ignore[arg-type]
        shown = self.cli_ok("power", "feeder-show", "FDR1")
        self.assertEqual(shown["electrical_sections"], 1)
        sections = self.cli_ok("power", "sections", "--kind", "overhead", "--on", DAY)
        self.assertEqual(len(sections), 1)  # type: ignore[arg-type]
        section = self.cli_ok("power", "section-show", "OLE1", "--on", DAY)
        self.assertEqual(section["length_m"], 9000)
        degraded = self.cli_ok(
            "power", "feeder-status", "FDR1", "degraded", "--reason", "one transformer out"
        )
        self.assertEqual(degraded["status"], "degraded")
        self.cli_ok("power", "feeder-status", "FDR1", "active")
        isolated = self.cli_ok(
            "power", "section-status", "OLE1", "isolated", "--reason", "planned work"
        )
        self.assertEqual(isolated["status"], "isolated")
        self.cli_ok("power", "section-status", "OLE1", "energised")

    def test_check_unit_and_clearance_leaves(self) -> None:
        self.add_feeder_and_ole()
        self.emu()
        answer = self.cli_ok("power", "check-unit", "OLE1", "EMU1")
        self.assertTrue(answer["ok"])
        code, payload = self.run_cli("power", "check-unit", "NEU1", "EMU1")
        self.assertEqual(code, 1)
        self.assertTrue(payload["partial"])
        clearance = self.cli_ok("power", "clearance", "OLE1")
        self.assertTrue(clearance["ok"])

    def test_permit_leaves(self) -> None:
        self.add_feeder_and_ole()
        possession = self.approved_possession()
        permit = self.cli_ok(
            "power", "permit-request", "OLE1", str(possession.id), "--reason", "wire renewal"
        )
        reference = str(permit["reference"])
        code, _payload = self.run_cli("power", "permit-approve", reference)
        self.assertEqual(code, 1)
        approved = self.cli_ok_as("pat", "power", "permit-approve", reference)
        self.assertEqual(approved["status"], "approved")
        active = self.cli_ok(
            "power",
            "permit-activate",
            reference,
            "--earth-points",
            "3",
            "--on",
            DAY,
            "--at",
            "22:05",
        )
        self.assertEqual(active["earth_points"], 3)
        permits = self.cli_ok("power", "permits", "--electrical", "OLE1", "--status", "active")
        self.assertEqual(len(permits), 1)  # type: ignore[arg-type]
        shown = self.cli_ok("power", "permit-show", reference)
        self.assertEqual(shown["isolated_at"], "22:05")
        surrendered = self.cli_ok_as(
            "pat", "power", "permit-surrender", reference, "--on", DAY, "--at", "23:00"
        )
        self.assertEqual(surrendered["status"], "surrendered")
        second = self.cli_ok(
            "power", "permit-request", "OLE1", str(possession.id), "--reason", "more work"
        )
        cancelled = self.cli_ok("power", "permit-cancel", str(second["reference"]))
        self.assertEqual(cancelled["status"], "cancelled")

    def test_event_and_degraded_leaves(self) -> None:
        self.add_feeder_and_ole()
        event = self.cli_ok(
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
        reference = str(event["reference"])
        board = self.cli_partial("power", "degraded", "--on", DAY)
        self.assertEqual(board["count"], 1)
        events = self.cli_ok("power", "events", "--kind", "dewirement")
        self.assertEqual(len(events), 1)  # type: ignore[arg-type]
        shown = self.cli_ok("power", "event-show", reference)
        self.assertEqual(shown["occurred_at"], "09:05")
        self.cli_ok("power", "event-investigate", reference)
        restored = self.cli_ok("power", "event-restore", reference, "--on", DAY, "--at", "11:05")
        self.assertEqual(restored["outage_minutes"], 120)
        closed = self.cli_ok("power", "event-close", reference)
        self.assertEqual(closed["status"], "closed")

    def test_capacity_and_regen_leaves(self) -> None:
        self.add_feeder_and_ole()
        self.emu()
        self.electric_service()
        from railora import energy, stock

        stock.assign_unit(self.store, "sam", "IC1", DAY, "EMU1")
        energy.record_consumption(
            self.store,
            "sam",
            "IC1",
            DAY,
            "EMU1",
            quantity_milli=500_000,
            regenerated_milli=100_000,
        )
        demand = self.cli_ok("power", "feeder-demand", "FDR1", "--on", DAY)
        self.assertEqual(demand["peak_demand_kw"], 3000)
        section_demand = self.cli_ok("power", "section-demand", "OLE1", "--on", DAY)
        self.assertEqual(section_demand["peak_current_a"], 120)
        board = self.cli_ok("power", "capacity-board", "--on", DAY)
        self.assertEqual(board["count"], 1)
        regen = self.cli_ok("power", "regen", "--from", DAY, "--to", DAY)
        self.assertEqual(regen["regen_share_percent"], 20.0)

    def test_pantograph_leaves(self) -> None:
        self.emu()
        due = self.cli_partial("power", "pantograph-due", "--on", DAY)
        self.assertEqual(due["count"], 1)
        inspection = self.cli_ok(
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
        self.assertEqual(inspection["carbon_mm"], 8.5)
        listed = self.cli_ok("power", "pantographs", "--unit", "EMU1")
        self.assertEqual(len(listed), 1)  # type: ignore[arg-type]
        shown = self.cli_ok("power", "pantograph-show", str(inspection["reference"]))
        self.assertEqual(shown["result"], "pass")
        due = self.cli_ok("power", "pantograph-due", "--on", DAY)
        self.assertEqual(due["count"], 0)

    def test_report_and_reference_leaves(self) -> None:
        self.add_feeder_and_ole()
        health = self.cli_ok("power", "health-index", "OLE1", "--on", DAY)
        self.assertIn("health_index", health)
        register = self.cli_ok("power", "health-register", "--on", DAY)
        self.assertEqual(register["count"], 2)
        snapshot = self.cli_ok("power", "snapshot", "--on", DAY)
        self.assertEqual(snapshot["feeders"], 1)
        condition = self.cli_ok("power", "condition-profile", "--on", DAY)
        self.assertIn("by_condition", condition)
        plan = self.cli_ok("power", "plan", "--on", DAY, "--horizon-days", "30")
        self.assertEqual(plan["horizon_days"], 30)
        report = self.cli_ok("power", "report", "--from", DAY, "--to", DAY)
        self.assertEqual(report["events"], 0)
        profile = self.cli_ok("power", "event-profile", "--from", DAY, "--to", DAY)
        self.assertEqual(profile["count"], 0)
        handbook = self.cli_ok("power", "handbook")
        self.assertIn("isolation_permits", handbook["topics"])  # type: ignore[operator]
        topic = self.cli_ok("power", "handbook", "--topic", "isolation_permits")
        self.assertIn("guidance", topic)
        found = self.cli_ok("power", "handbook", "--search", "earth")
        self.assertGreaterEqual(int(found["match_count"]), 1)
        glossary = self.cli_ok("power", "glossary", "--term", "firm_capacity")
        self.assertIn("definition", glossary)
        searched = self.cli_ok("power", "glossary", "--search", "neutral")
        self.assertGreaterEqual(int(searched["match_count"]), 1)
        standards = self.cli_ok("power", "standards", "--standard", "pantograph_carbon")
        self.assertEqual(standards["fail_below_tenths_mm"], 30)
        all_standards = self.cli_ok("power", "standards")
        self.assertIn("standards", all_standards)


class InterchangePowerTests(PowerTestCase):
    def payload(self) -> dict[str, Any]:
        self.ole()
        self.neutral()
        return interchange.export_network(self.store)

    def test_export_carries_power_registers(self) -> None:
        payload = self.payload()
        self.assertEqual(len(payload["feeder_stations"]), 1)
        self.assertEqual(len(payload["electrical_sections"]), 2)
        answer = interchange.validate_import(payload)
        self.assertTrue(answer["valid"], answer["problems"])
        self.assertFalse(answer["partial"])

    def test_import_round_trip_into_fresh_network(self) -> None:
        payload = self.payload()
        payload["stations"] = []
        payload["sections"] = []
        fresh = PowerTestCase(methodName="run")
        fresh.setUp()
        try:
            result = interchange.import_network(fresh.store, "sam", payload)
            self.assertFalse(result["partial"], result["errors"])
            imported = result["imported"]
            self.assertEqual(imported["feeder_stations"], 1)  # type: ignore[index]
            self.assertEqual(imported["electrical_sections"], 2)  # type: ignore[index]
        finally:
            fresh.tearDown()

    def test_contract_rejects_bad_rows_by_field(self) -> None:
        payload = self.payload()
        payload["feeder_stations"][0]["commissioned_on"] = 20200101
        payload["feeder_stations"][0]["firm_capacity_kw"] = 99999
        by_code = {row["code"]: row for row in payload["electrical_sections"]}
        by_code["OLE1"]["voltage_v"] = 15000
        by_code["NEU1"]["feeder_code"] = "FDR1"
        payload["electrical_sections"].append(dict(by_code["OLE1"]))
        payload["mystery"] = []
        answer = interchange.validate_import(payload)
        self.assertFalse(answer["valid"])
        self.assertTrue(answer["partial"])
        problems = str(answer["problems"])
        self.assertIn("must be a JSON text", problems)
        self.assertIn("firm capacity exceeds", problems)
        self.assertIn("does not match feeder", problems)
        self.assertIn("neutral section is dead", problems)
        self.assertIn("duplicate code", problems)
        self.assertIn("unknown top-level field", problems)

    def test_contract_rejects_wrong_types_and_missing(self) -> None:
        payload: dict[str, Any] = {
            "format": "railora-export",
            "version": 1,
            "stations": [{"code": "ALP", "platforms": True, "bogus": 1}],
            "sections": "not-an-array",
        }
        answer = interchange.validate_import(payload)
        problems = str(answer["problems"])
        self.assertIn("required field is missing", problems)
        self.assertIn("must be a JSON int, got bool", problems)
        self.assertIn("unknown field", problems)
        self.assertIn("must be an array", problems)

    def test_validate_import_cli_leaf(self) -> None:
        payload = self.payload()
        path = Path(self.tmp.name) / "export.json"
        path.write_text(json.dumps(payload), encoding="utf-8")
        answer = self.cli_ok("validate-import", str(path))
        self.assertTrue(answer["valid"])
        for row in payload["electrical_sections"]:
            if row["code"] == "OLE1":
                row["end_chainage_m"] = 0
        path.write_text(json.dumps(payload), encoding="utf-8")
        code, bad = self.run_cli("validate-import", str(path))
        self.assertEqual(code, 1)
        self.assertTrue(bad["partial"])


if __name__ == "__main__":
    unittest.main()
