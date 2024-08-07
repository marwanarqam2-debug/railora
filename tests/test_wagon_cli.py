"""Wagon CLI: the whole group, v61 upgrade, health signals, reports."""

from __future__ import annotations

import tempfile

from railora import observability, wagon_reports
from railora_fixtures import WagonTestCase, table_names, upgraded_store


class WagonCliTest(WagonTestCase):
    def test_register_list_and_compatibility(self) -> None:
        payload = self.cli_ok("wagon", "list")
        self.assertEqual(len(payload), 3)  # type: ignore[arg-type]
        verdict = self.cli_ok(
            "wagon",
            "compatibility",
            "WAG1",
            "--hazard",
            "flammable",
            "--weight-kg",
            "40000",
            "--brake",
            "air",
        )
        self.assertTrue(verdict["compatible"])
        partial = self.cli_partial(
            "wagon",
            "compatibility",
            "WAG3",
            "--hazard",
            "toxic",
            "--weight-kg",
            "99000",
        )
        self.assertFalse(partial["compatible"])

    def test_assignment_and_demurrage_flow(self) -> None:
        leg = self.cli_ok(
            "wagon",
            "assign",
            "WAG1",
            "ALPT",
            "CRDT",
            "--load-state",
            "loaded",
            "--commodity",
            "diesel",
            "--hazard",
            "flammable",
            "--weight-kg",
            "40000",
            "--depart",
            "2026-12-24",
            "--arrive",
            "2026-12-25",
            "--customer",
            "ACME",
        )
        reference = str(leg["reference"])
        self.cli_ok("wagon", "assignment-depart", reference, "--on", "2026-12-24")
        self.cli_ok("wagon", "assignment-arrive", reference, "--on", "2026-12-25")
        released = self.cli_ok("wagon", "assignment-release", reference, "--on", "2026-12-30")
        self.assertEqual(released["dwell_days"], 5)
        quote = self.cli_ok("wagon", "demurrage-quote", reference)
        self.assertEqual(quote["amount_cents"], 7500)
        assessed = self.cli_ok("wagon", "demurrage-assess", reference, "--on", "2026-12-31")
        self.assertEqual(assessed["amount"], "75.00")
        cycle = self.cli_ok("wagon", "cycle", "WAG1", "--from", "2026-12-01", "--to", "2026-12-31")
        self.assertEqual(cycle["legs"], 1)

    def test_slot_and_shunt_flow(self) -> None:
        slot = self.cli_ok(
            "wagon",
            "slot-create",
            "ALPT",
            "--on",
            "2026-12-24",
            "--start",
            "08:00",
            "--end",
            "12:00",
            "--kind",
            "loading",
            "--capacity",
            "2",
        )
        booking = self.cli_ok("wagon", "slot-book", str(slot["reference"]), "WAG1")
        self.assertEqual(booking["status"], "booked")
        board = self.cli_ok("wagon", "terminal-board", "ALPT", "--on", "2026-12-24")
        self.assertEqual(board["slot_booked_wagons"], 1)

    def test_dg_and_sla_flow(self) -> None:
        rules = self.cli_ok("wagon", "dg-rules", "--status", "active")
        self.assertEqual(len(rules), 4)  # type: ignore[arg-type]
        consist = self.cli_partial("wagon", "dg-consist", "explosive,none,flammable")
        self.assertFalse(consist["compliant"])
        self.run_assignment()
        sla = self.cli_ok(
            "wagon",
            "sla-create",
            "ACME",
            "--metric",
            "on_time_percent",
            "--target",
            "95.0",
            "--from",
            "2026-12-01",
            "--to",
            "2026-12-31",
            "--penalty",
            "50.00",
            "--bonus",
            "10.00",
        )
        assessed = self.cli_ok(
            "wagon",
            "sla-assess",
            str(sla["reference"]),
            "--from",
            "2026-12-01",
            "--to",
            "2026-12-31",
        )
        self.assertEqual(assessed["measured"], 100.0)
        self.assertEqual(assessed["bonus_cents"], 5000)

    def test_fitness_and_detail(self) -> None:
        board = self.cli_ok("wagon", "fitness", "--on", "2026-12-24")
        self.assertEqual(board["fit"], 3)
        detail = self.cli_ok("wagon", "detail", "WAG1", "--on", "2026-12-24")
        self.assertEqual(detail["wagon_type"], "tank")
        self.assertEqual(detail["fitness_problems"], [])

    def test_reference_leaves(self) -> None:
        handbook = self.cli_ok("wagon", "handbook", "--topic", "charging_demurrage")
        self.assertEqual(handbook["topic"], "charging_demurrage")
        glossary = self.cli_ok("wagon", "glossary", "--term", "demurrage")
        self.assertEqual(glossary["term"], "demurrage")
        standards = self.cli_ok("wagon", "standards", "--standard", "defect_clocks")
        self.assertIn("critical 1d", str(standards["value"]))

    def test_export_and_snapshot(self) -> None:
        code, text, _err = self.run_cli_text("wagon", "export", "wagon_profiles")
        self.assertEqual(code, 0)
        self.assertIn("unit_code,wagon_type", text)
        self.assertIn("WAG1,tank", text)
        snapshot = self.cli_ok("wagon", "snapshot")
        self.assertEqual(snapshot["format"], "railora-wagon")
        self.assertEqual(snapshot["schema_version"], 61)
        self.assertEqual(snapshot["counts"]["wagon_profiles"], 3)  # type: ignore[index]

    def test_health_and_metrics_carry_wagon_signals(self) -> None:
        health = observability.health(self.store, on_date="2026-12-24")
        warnings = health["warnings"]
        assert isinstance(warnings, dict)
        self.assertEqual(warnings["detained_wagons"], 0)
        self.assertEqual(warnings["unprofiled_wagons"], 0)
        metrics = observability.metrics_text(self.store)
        self.assertIn('railora_wagons_by_type{status="tank"} 1', metrics)
        self.assertIn("railora_wagon_assignments_by_status", metrics + "x")
        payload = self.cli_ok("health", "--on", "2026-12-24")
        self.assertEqual(payload["schema_version"], 61)


class WagonReportTest(WagonTestCase):
    def test_utilisation_rollups(self) -> None:
        self.run_assignment()
        report = wagon_reports.utilisation(self.store, "2026-12-24", "2026-12-30")
        self.assertEqual(report["window_days"], 7)
        self.assertEqual(report["loaded_days"], 2)
        by_type = {row["wagon_type"]: row for row in report["by_type"]}  # type: ignore[union-attr]
        self.assertEqual(by_type["tank"]["loaded_days"], 2)
        by_owner = {row["owner"]: row for row in report["by_owner"]}  # type: ignore[union-attr]
        self.assertEqual(by_owner["ACME"]["wagons"], 1)

    def test_availability_reasons(self) -> None:
        self.assign()
        report = wagon_reports.availability(self.store, "2026-12-24")
        self.assertEqual(report["available"], 2)
        wagons = {row["wagon"]: row for row in report["wagons"]}  # type: ignore[union-attr]
        self.assertFalse(wagons["WAG1"]["available"])
        self.assertEqual(wagons["WAG1"]["problems"][0]["code"], "wagon_assigned")
        typed = wagon_reports.availability(self.store, "2026-12-24", wagon_type="covered")
        self.assertEqual(typed["available"], 1)

    def test_digest_and_trend(self) -> None:
        self.run_assignment(release="2026-12-30")
        digest = wagon_reports.digest(self.store, "2026-12-01", "2026-12-31", on_date="2026-12-31")
        self.assertEqual(digest["loaded_legs"], 1)
        self.assertEqual(digest["fit_wagons"], 3)
        trend = wagon_reports.trend(self.store, "2026-12-01", "2026-12-31")
        self.assertEqual(trend["total_loaded_legs"], 1)
        self.assertGreaterEqual(len(trend["weeks"]), 4)  # type: ignore[arg-type]

    def test_schema_v61_upgrade(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            upgraded = upgraded_store(directory, upto=60)
            try:
                self.assertEqual(upgraded.schema_version, 61)
                names = table_names(upgraded)
                for table in (
                    "wagon_profiles",
                    "wagon_inspections",
                    "wagon_defects",
                    "wagon_detentions",
                    "wagon_assignments",
                    "terminal_handling_slots",
                    "terminal_slot_bookings",
                    "terminal_shunt_links",
                    "terminal_shunt_jobs",
                    "demurrage_assessments",
                    "dg_segregation_rules",
                    "freight_service_levels",
                    "freight_sla_assessments",
                ):
                    self.assertIn(table, names)
                seeded = upgraded.scalar_int(
                    "SELECT COUNT(*) AS n FROM dg_segregation_rules WHERE status = 'active'",
                    (),
                    "n",
                )
                self.assertEqual(seeded, 4)
            finally:
                upgraded.close()
