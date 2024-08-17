"""Structures through the CLI: every structure leaf answers."""

from __future__ import annotations

import unittest

from railora_fixtures import DAY
from test_structures import StructureTestCase


class StructureCliTests(StructureTestCase):
    def add_bridge(self) -> dict[str, object]:
        return self.cli_ok(
            "structure",
            "add",
            "BRG1",
            "--kind",
            "bridge",
            "--name",
            "River Bridge",
            "--section-from",
            "ALP",
            "--section-to",
            "BRK",
            "--chainage-m",
            "3000",
            "--length-m",
            "120",
            "--span-m",
            "90",
            "--clearance-mm",
            "4800",
            "--max-axle-tenths-t",
            "225",
            "--watercourse",
            "River Test",
            "--built",
            "1960-05-01",
        )

    def add_tunnel(self) -> dict[str, object]:
        return self.cli_ok(
            "structure",
            "add",
            "TUN1",
            "--kind",
            "tunnel",
            "--name",
            "Hill Tunnel",
            "--section-from",
            "ALP",
            "--section-to",
            "BRK",
            "--chainage-m",
            "8000",
            "--length-m",
            "2400",
            "--clearance-mm",
            "5200",
            "--width-mm",
            "9000",
            "--max-axle-tenths-t",
            "250",
        )

    def inspect_bridge(
        self, regime: str, severity: str, findings: str, *extra: str
    ) -> dict[str, object]:
        return self.cli_ok(
            "structure",
            "inspect",
            "BRG1",
            "--regime",
            regime,
            "--date",
            "2026-12-01",
            "--inspector",
            "Ivy Engineer",
            "--condition",
            "poor",
            "--severity",
            severity,
            "--findings",
            findings,
            *extra,
        )

    def test_register_and_inspection_leaves(self) -> None:
        added = self.add_bridge()
        self.assertEqual(added["max_axle_load_t"], 22.5)
        shown = self.cli_ok("structure", "show", "BRG1", "--on", DAY)
        self.assertEqual(shown["section"], "ALP-BRK")
        listing = self.cli_ok("structure", "list", "--kind", "bridge", "--on", DAY)
        self.assertEqual(len(listing), 1)  # type: ignore[arg-type]
        examination = self.inspect_bridge(
            "detailed",
            "major",
            "Bearing corrosion",
            "--defect-category",
            "corrosion",
            "--defect-grade",
            "4",
        )
        reference = str(examination["reference"])
        self.assertEqual(
            self.cli_ok("structure", "inspection-show", reference)["regime"], "detailed"
        )
        inspections = self.cli_ok("structure", "inspections", "--structure", "BRG1")
        self.assertEqual(len(inspections), 1)  # type: ignore[arg-type]
        due = self.cli_partial("structure", "inspections-due", "--on", DAY)
        self.assertTrue(due["due"])
        defects = self.cli_ok(
            "structure", "defects", "--structure", "BRG1", "--on", DAY
        )
        defect_ref = str(defects[0]["reference"])  # type: ignore[index]
        self.assertEqual(
            self.cli_ok("structure", "defect-show", defect_ref)["grade"], 4
        )
        monitored = self.cli_ok("structure", "defect-monitor", defect_ref)
        self.assertEqual(monitored["status"], "monitoring")
        planned = self.cli_ok("structure", "defect-planned", defect_ref)
        self.assertEqual(planned["status"], "remedial_planned")
        reopened = self.cli_ok("structure", "defect-reopen", defect_ref)
        self.assertEqual(reopened["status"], "open")
        closed = self.cli_ok(
            "structure",
            "defect-close",
            defect_ref,
            "--on",
            DAY,
            "--note",
            "Bearings replaced",
        )
        self.assertEqual(closed["status"], "closed")

    def test_defect_and_work_leaves(self) -> None:
        self.add_tunnel()
        defect = self.cli_ok(
            "structure",
            "defect-report",
            "TUN1",
            "--category",
            "leakage",
            "--grade",
            "3",
            "--description",
            "Water ingress at ring 40",
            "--date",
            "2026-12-10",
        )
        work = self.cli_ok(
            "structure",
            "work-plan",
            "TUN1",
            "--kind",
            "remedial",
            "--title",
            "Grout lining rings",
            "--date",
            "2027-01-10",
            "--defect",
            str(defect["reference"]),
            "--estimate",
            "8500.00",
            "--contractor",
            "Acme Civils",
        )
        work_ref = str(work["reference"])
        self.assertEqual(work["estimated"], "8500.00")
        self.assertEqual(
            self.cli_ok("structure", "work-show", work_ref)["kind"], "remedial"
        )
        works = self.cli_ok("structure", "works", "--structure", "TUN1")
        self.assertEqual(len(works), 1)  # type: ignore[arg-type]
        code, _payload = self.run_cli("structure", "work-approve", work_ref)
        self.assertEqual(code, 1)
        approved = self.cli_ok_as("pat", "structure", "work-approve", work_ref)
        self.assertEqual(approved["status"], "approved")
        started = self.cli_ok("structure", "work-start", work_ref)
        self.assertEqual(started["status"], "in_progress")
        completed = self.cli_ok(
            "structure",
            "work-complete",
            work_ref,
            "--on",
            "2027-01-12",
            "--actual",
            "8200.00",
            "--close-defect",
        )
        self.assertEqual(completed["status"], "completed")
        cancelled_work = self.cli_ok(
            "structure",
            "work-plan",
            "TUN1",
            "--kind",
            "preventive",
            "--title",
            "Repaint portal",
            "--date",
            "2027-03-01",
        )
        cancelled = self.cli_ok(
            "structure", "work-cancel", str(cancelled_work["reference"])
        )
        self.assertEqual(cancelled["status"], "cancelled")

    def cli_ok_as(self, actor: str, *argv: str) -> dict[str, object]:
        code, payload = self.run_cli(*argv, actor=actor)
        self.assertEqual(code, 0, payload)
        return payload

    def test_tunnel_system_leaves(self) -> None:
        self.add_tunnel()
        for kind, name, extra in (
            ("ventilation", "Main fans", []),
            ("lighting", "Walkway lights", []),
            ("fire_detection", "Linear heat cable", []),
            ("cross_passage", "Evacuation passages", ["--spacing-m", "500"]),
        ):
            added = self.cli_ok(
                "structure",
                "system-add",
                "TUN1",
                "--system",
                kind,
                "--name",
                name,
                "--installed",
                "2026-12-01",
                *extra,
            )
            self.assertEqual(added["system"], kind)
        shown = self.cli_ok(
            "structure", "system-show", "TUN1", "ventilation", "Main fans"
        )
        self.assertEqual(shown["status"], "operational")
        tested = self.cli_ok(
            "structure",
            "system-test",
            "TUN1",
            "--system",
            "ventilation",
            "--name",
            "Main fans",
            "--date",
            DAY,
            "--tester",
            "Ivy Engineer",
            "--result",
            "pass",
            "--measured-value",
            "42",
            "--measured-unit",
            "m3/s",
        )
        self.assertEqual(tested["result"], "pass")
        tests = self.cli_ok("structure", "system-tests", "--structure", "TUN1")
        self.assertEqual(len(tests), 1)  # type: ignore[arg-type]
        systems = self.cli_ok(
            "structure", "systems", "--structure", "TUN1", "--on", DAY
        )
        self.assertEqual(len(systems), 4)  # type: ignore[arg-type]
        readiness = self.cli_ok("structure", "evacuation", "TUN1", "--on", DAY)
        self.assertTrue(readiness["ready"])
        degraded = self.cli_ok(
            "structure",
            "system-status",
            "TUN1",
            "lighting",
            "Walkway lights",
            "degraded",
            "--reason",
            "Two fittings awaiting parts",
        )
        self.assertEqual(degraded["status"], "degraded")

    def test_strike_watch_and_restriction_leaves(self) -> None:
        self.add_bridge()
        strike = self.cli_ok(
            "structure",
            "strike",
            "BRG1",
            "--date",
            DAY,
            "--at",
            "10:00",
            "--vehicle",
            "lorry",
            "--vehicle-height-mm",
            "5100",
            "--damage",
            "minor",
            "--road-closed",
            "--delay-min",
            "20",
            "--description",
            "Parapet scraped by the load",
        )
        strike_ref = str(strike["reference"])
        self.assertEqual(strike["over_height_mm"], 300)
        self.assertEqual(
            self.cli_ok("structure", "strike-show", strike_ref)["damage"], "minor"
        )
        strikes = self.cli_ok("structure", "strikes", "--structure", "BRG1")
        self.assertEqual(len(strikes), 1)  # type: ignore[arg-type]
        investigating = self.cli_ok("structure", "strike-investigate", strike_ref)
        self.assertEqual(investigating["status"], "investigating")
        closed = self.cli_ok("structure", "strike-close", strike_ref)
        self.assertEqual(closed["status"], "closed")

        watch = self.cli_ok(
            "structure",
            "watch",
            "BRG1",
            "--kind",
            "scour",
            "--level",
            "warning",
            "--starts",
            DAY,
            "--ends",
            "2026-12-27",
            "--action",
            "Inspect piers daily",
            "--river-level-mm",
            "3200",
            "--threshold-mm",
            "3000",
        )
        watch_ref = str(watch["reference"])
        self.assertEqual(watch["effective_level"], "alarm")
        self.assertEqual(
            self.cli_ok("structure", "watch-show", watch_ref)["kind"], "scour"
        )
        watches = self.cli_ok("structure", "watches", "--on", DAY)
        self.assertEqual(len(watches), 1)  # type: ignore[arg-type]
        board = self.cli_partial("structure", "watch-board", "--on", DAY)
        self.assertEqual(board["alarms"], 1)
        stood_down = self.cli_ok(
            "structure", "watch-stand-down", watch_ref, "--on", "2026-12-27"
        )
        self.assertEqual(stood_down["status"], "stood_down")

        self.inspect_bridge("general", "minor", "Paint failure and corrosion")
        restriction = self.cli_ok(
            "structure",
            "restrict",
            "BRG1",
            "--kind",
            "speed",
            "--limit-kmh",
            "40",
            "--imposed",
            "2026-12-20",
            "--expires",
            "2027-01-20",
            "--reason",
            "Deck defect over the river span",
        )
        restriction_ref = str(restriction["reference"])
        limits = self.cli_partial("structure", "limits", "ALP", "BRK", "--on", DAY)
        self.assertEqual(limits["effective_kmh"], 40)
        restrictions = self.cli_ok("structure", "restrictions", "--on", DAY)
        self.assertEqual(len(restrictions), 1)  # type: ignore[arg-type]
        self.assertEqual(
            self.cli_ok("structure", "restriction-show", restriction_ref)["kind"],
            "speed",
        )
        lifted = self.cli_ok_as(
            "pat",
            "structure",
            "restriction-lift",
            restriction_ref,
            "--on",
            DAY,
            "--note",
            "Deck plated",
        )
        self.assertEqual(lifted["status"], "lifted")

    def test_report_leaves_and_unit_check(self) -> None:
        self.add_bridge()
        self.cli_ok(
            "stock",
            "add",
            "DMU1",
            "--kind",
            "dmu",
            "--power",
            "diesel",
            "--home",
            "ALP",
            "--axle-load-tenths-t",
            "200",
            "--height-mm",
            "3900",
        )
        verdict = self.cli_ok("structure", "check-unit", "BRG1", "DMU1")
        self.assertTrue(verdict["ok"])
        status = self.cli_ok(
            "structure", "status", "BRG1", "restricted", "--reason", "Inspection access"
        )
        self.assertEqual(status["status"], "restricted")
        self.cli_ok("structure", "status", "BRG1", "active")
        health = self.cli_partial("structure", "health-index", "BRG1", "--on", DAY)
        self.assertIn("health_index", health)
        register = self.cli_partial("structure", "health-register", "--on", DAY)
        self.assertEqual(len(register["structures"]), 1)  # type: ignore[arg-type]
        plan = self.cli_ok("structure", "plan", "--on", DAY, "--horizon-days", "365")
        self.assertTrue(plan["examinations"])
        report = self.cli_ok(
            "structure", "report", "--from", "2026-12-01", "--to", "2026-12-31"
        )
        self.assertEqual(report["register"][0]["structures"], 1)  # type: ignore[index]
        snapshot = self.cli_ok("structure", "snapshot", "--on", DAY)
        self.assertEqual(snapshot["structures"], 1)

    def test_reference_leaves(self) -> None:
        handbook = self.cli_ok("structure", "handbook")
        self.assertIn("bridge_strike", handbook["topics"])
        entry = self.cli_ok("structure", "handbook", "--topic", "scour_watch")
        self.assertEqual(entry["topic"], "scour_watch")
        found = self.cli_ok("structure", "handbook", "--search", "evacuation")
        self.assertGreaterEqual(found["match_count"], 1)
        glossary = self.cli_ok("structure", "glossary", "--term", "axle_load")
        self.assertEqual(glossary["register"], "structures")
        standards = self.cli_ok("structure", "standards", "--standard", "defects")
        self.assertEqual(standards["standard"], "defects")
        whole = self.cli_ok("structure", "standards")
        self.assertEqual(len(whole["standards"]), 4)

    def test_analytics_leaves(self) -> None:
        self.add_bridge()
        ageing = self.cli_ok("structure", "defect-ageing", "--on", DAY)
        self.assertEqual(ageing["open_defects"], 0)
        compliance = self.cli_partial(
            "structure", "examination-compliance", "--on", DAY
        )
        self.assertEqual(compliance["structures"], 1)
        profile = self.cli_ok(
            "structure", "strike-profile", "--from", "2026-12-01", "--to", "2026-12-31"
        )
        self.assertEqual(profile["strikes"], 0)
        burden = self.cli_ok(
            "structure",
            "restriction-burden",
            "--from",
            "2026-12-01",
            "--to",
            "2026-12-31",
        )
        self.assertEqual(burden["restriction_days"], 0)
        board = self.cli_ok("structure", "readiness-board", "--on", DAY)
        self.assertEqual(board["tunnels"], 0)
        history = self.cli_ok(
            "structure", "watch-history", "--from", "2026-12-01", "--to", "2026-12-31"
        )
        self.assertEqual(history["watches"], 0)


if __name__ == "__main__":
    unittest.main()
