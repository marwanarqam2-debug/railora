"""Inspection dispatch through the CLI: shifts, checks, faults.

Revenue protection had domain coverage but no suite driving its
own dispatch table. These tests plan and run a station shift
through the CLI, record ticket checks against it, and walk a
validator fault from report to repair.
"""

from __future__ import annotations

from railora import certifications
from railora_fixtures import DAY, ServiceTestCase


class InspectionCliTests(ServiceTestCase):
    def seed_inspector(self) -> None:
        self.add_crew("INS7", "conductor")
        for kind in ("medical", "safety", "first_aid"):
            certifications.grant_certification(
                self.store,
                "sam",
                "INS7",
                kind,
                issued_on="2026-02-01",
                valid_days=730,
                issuer="Rail Clinic",
            )

    def plan_shift(self) -> dict[str, object]:
        self.seed_inspector()
        return self.cli_ok(
            "inspection",
            "shift-plan",
            "INS7",
            "--start",
            "08:15",
            "--end",
            "10:45",
            "--station",
            "BRK",
            "--on",
            DAY,
        )

    def test_shift_lifecycle_and_board(self) -> None:
        planned = self.plan_shift()
        self.assert_fields(
            planned, inspector_code="INS7", station_code="BRK", status="planned"
        )
        reference = str(planned["reference"])
        shown = self.cli_ok("inspection", "shift-show", reference)
        self.assert_fields(shown, reference=reference, inspector_code="INS7")
        started = self.cli_ok("inspection", "shift-start", reference)
        self.assertEqual(started["status"], "active")
        listed = self.cli_list(
            "inspection", "shift-list", "--inspector", "INS7", "--on", DAY
        )
        self.assertEqual([row["reference"] for row in listed], [reference])
        board = self.cli_ok("inspection", "board", "--on", DAY)
        self.assertIn(reference, str(board))
        completed = self.cli_ok("inspection", "shift-complete", reference)
        self.assert_fields(completed, status="completed", inspector_code="INS7")

    def test_checks_repeat_offenders_and_report(self) -> None:
        reference = str(self.plan_shift()["reference"])
        self.cli_ok("inspection", "shift-start", reference)
        warned = self.cli_ok(
            "inspection",
            "check-record",
            reference,
            "--passenger",
            "Ana Warned",
            "--result",
            "invalid",
            "--outcome",
            "warning",
            "--station",
            "BRK",
            "--reason",
            "expired_pass",
        )
        self.assert_fields(warned, passenger_name="Ana Warned", result="invalid")
        caught = self.cli_ok(
            "inspection",
            "check-record",
            reference,
            "--passenger",
            "Eve Evader",
            "--result",
            "no_ticket",
            "--outcome",
            "warning",
            "--station",
            "BRK",
        )
        shown = self.cli_ok("inspection", "check-show", str(caught["reference"]))
        self.assertEqual(shown["passenger_name"], "Eve Evader")
        checks = self.cli_list("inspection", "check-list", "--shift", reference)
        self.assertEqual(len(checks), 2)
        # The same passenger caught again on the next day's shift
        # is what makes her a repeat offender, not a second check
        # on one shift, which the register refuses.
        self.cli_ok("inspection", "shift-complete", reference)
        tomorrow = self.cli_ok(
            "inspection",
            "shift-plan",
            "INS7",
            "--station",
            "CRD",
            "--on",
            "2026-12-25",
            "--start",
            "16:20",
            "--end",
            "18:05",
        )
        self.cli_ok("inspection", "shift-start", str(tomorrow["reference"]))
        self.cli_ok(
            "inspection",
            "check-record",
            str(tomorrow["reference"]),
            "--station",
            "CRD",
            "--outcome",
            "warning",
            "--result",
            "no_ticket",
            "--passenger",
            "Eve Evader",
            "--detail",
            "second day running",
        )
        repeat = self.cli_ok(
            "inspection",
            "repeat",
            "--from",
            DAY,
            "--to",
            "2026-12-25",
            "--min-offences",
            "2",
        )
        self.assertIn("EVE EVADER", str(repeat))
        report = self.cli_ok(
            "inspection", "report", "--from", DAY, "--to", "2026-12-25"
        )
        self.assertIn("INS7", str(report) + str(checks))

    def test_validator_fault_report_and_repair(self) -> None:
        fault = self.cli_ok(
            "inspection",
            "fault-report",
            "CRD",
            "GATE4",
            "--kind",
            "gate",
            "--fault",
            "paddle jammed shut",
            "--on",
            DAY,
        )
        self.assert_fields(
            fault, station_code="CRD", device_code="GATE4", status="open"
        )
        open_faults = self.cli_list("inspection", "fault-list", "--station", "CRD")
        self.assertEqual(
            [row["reference"] for row in open_faults], [fault["reference"]]
        )
        repaired = self.cli_ok(
            "inspection",
            "fault-repair",
            str(fault["reference"]),
            "--on",
            "2026-12-25",
            "--note",
            "paddle motor replaced",
        )
        self.assertEqual(repaired["status"], "repaired")
        still_open = self.cli_list("inspection", "fault-list", "--status", "open")
        self.assertEqual(still_open, [])
