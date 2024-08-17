"""Revenue protection: shifts, checks, penalties, repeats, faults, coverage."""

from __future__ import annotations

import tempfile
import unittest
from io import StringIO
from json import loads as json_loads
from typing import Any

from railora import (
    certifications,
    crew,
    inspection_checks,
    inspection_faults,
    inspection_reports,
    inspections,
    passes,
    penalties,
)
from railora.cli import main
from railora_fixtures import DAY, TicketingTestCase, table_names, upgraded_store


class InspectionTests(TicketingTestCase):
    seats = 20

    def setUp(self) -> None:
        super().setUp()
        self.add_inspector("INS1")

    def add_inspector(
        self, code: str, *, certify: bool = True, qualify: bool = True
    ) -> None:
        crew.add_member(
            self.store,
            "sam",
            code,
            f"Inspector {code}",
            role="conductor",
            home_station="ALP",
        )
        if qualify:
            for station in ("ALP", "BRK", "CRD"):
                crew.qualify(self.store, "sam", code, station)
        if certify:
            for kind in ("medical", "safety", "first_aid"):
                certifications.grant_certification(
                    self.store,
                    "sam",
                    code,
                    kind,
                    issued_on="2026-01-01",
                    valid_days=730,
                    issuer="Clinic",
                )

    def shift(
        self, *, start: int = 540, end: int = 570, **kwargs: Any
    ) -> inspections.InspectionShift:
        kwargs.setdefault("service_code", "IC1")
        kwargs.setdefault("service_date", DAY)
        planned = inspections.plan_shift(
            self.store, "sam", "INS1", starts_min=start, ends_min=end, **kwargs
        )
        return inspections.transition_shift(
            self.store, "sam", planned.reference, "active"
        )

    def check(self, shift: inspections.InspectionShift, **kwargs: Any) -> Any:
        kwargs.setdefault("passenger_name", "Jo Bloggs")
        kwargs.setdefault("result", "no_ticket")
        kwargs.setdefault("outcome", "warning")
        return inspection_checks.record_check(
            self.store, "sam", shift.reference, **kwargs
        )

    def plan(self, code: str = "INS1", **kwargs: Any) -> inspections.InspectionShift:
        kwargs.setdefault("starts_min", 540)
        kwargs.setdefault("ends_min", 570)
        kwargs.setdefault("service_code", "IC1")
        kwargs.setdefault("service_date", DAY)
        return inspections.plan_shift(self.store, "sam", code, **kwargs)

    def station_plan(
        self, code: str = "INS1", **kwargs: Any
    ) -> inspections.InspectionShift:
        kwargs.setdefault("station_code", "ALP")
        kwargs.setdefault("shift_date", DAY)
        return self.plan(code, service_code=None, service_date=None, **kwargs)

    def penalty_check(
        self, shift: inspections.InspectionShift, passenger: str = "Al Evader"
    ) -> Any:
        return self.check(
            shift,
            passenger_name=passenger,
            outcome="penalty",
            fare_code="STD",
            origin="ALP",
            destination="CRD",
            station_code="BRK",
        )

    def test_shift_requires_certified_qualified_conductor(self) -> None:
        self.add_crew("DRV9", "driver")
        with self.assert_error("inspector_not_conductor"):
            self.plan("DRV9")
        self.add_inspector("INS2", certify=False)
        with self.assert_error("inspector_not_certified"):
            self.plan("INS2")
        self.add_inspector("INS3", qualify=False)
        with self.assert_error("inspector_not_qualified"):
            self.station_plan("INS3", station_code="BRK")

    def test_shift_target_window_and_overlap(self) -> None:
        with self.assert_error("inspection_shift_target"):
            self.plan(station_code="ALP")
        with self.assert_error("inspection_shift_window"):
            self.station_plan(ends_min=550)
        onboard = self.shift()
        self.assertEqual((onboard.kind, onboard.status), ("onboard", "active"))
        with self.assert_error("inspection_shift_overlap"):
            self.station_plan(starts_min=560, ends_min=620, kind="gateline")
        later = self.station_plan(starts_min=570, ends_min=630, kind="gateline")
        self.assertEqual(later.kind, "gateline")
        self.assertEqual(len(inspections.list_shifts(self.store, on_date=DAY)), 2)
        self.assertEqual(
            inspections.list_shifts(self.store, station_code="ALP")[0].reference,
            later.reference,
        )

    def test_shift_lifecycle_and_cancel_with_checks(self) -> None:
        planned = self.station_plan()
        with self.assert_error("inspection_shift_not_active"):
            self.check(planned)
        active = inspections.transition_shift(
            self.store, "sam", planned.reference, "active"
        )
        self.check(active)
        with self.assert_error("inspection_shift_has_checks"):
            inspections.transition_shift(
                self.store, "sam", planned.reference, "cancelled"
            )
        done = inspections.transition_shift(
            self.store, "sam", planned.reference, "completed"
        )
        self.assertEqual(done.status, "completed")
        detail = inspection_checks.shift_detail(self.store, planned.reference)
        self.assertEqual((detail["checked"], detail["invalid"]), (1, 1))

    def test_valid_ticket_and_pass_checks(self) -> None:
        shift = self.shift()
        ticket = self.sell()
        seen = self.check(
            shift, result="valid", outcome="none", ticket_reference=ticket.reference
        )
        self.assertEqual(seen.station_code, "ALP")
        season = passes.sell_pass(
            self.store, "sam", "STD", "ALP", "CRD", valid_from=DAY, duration_days=30
        )
        passed = self.check(
            shift,
            passenger_name="Pat Pass",
            result="valid",
            outcome="none",
            pass_reference=season.reference,
            origin="ALP",
            destination="CRD",
        )
        self.assertEqual(passed.pass_reference, season.reference)
        with self.assert_error("inspection_already_checked"):
            self.check(
                shift, result="valid", outcome="none", ticket_reference=ticket.reference
            )
        with self.assert_error("inspection_document"):
            self.check(shift, passenger_name="No Doc", result="valid", outcome="none")
        with self.assert_error("inspection_pass"):
            self.check(
                shift,
                passenger_name="Wrong Leg",
                result="valid",
                outcome="none",
                pass_reference=season.reference,
                origin="ALP",
                destination="BRK",
            )

    def test_penalty_check_issues_notice_atomically(self) -> None:
        shift = self.shift()
        caught = self.penalty_check(shift, passenger="Jo Bloggs")
        notice = penalties.get_notice(self.store, caught.penalty_reference or "")
        self.assertEqual(
            (notice.amount_cents, notice.reason, notice.station_code),
            (2200, "no_ticket", "BRK"),
        )
        self.assertEqual(caught.prior_offences, 0)
        with self.assert_error("inspection_outcome_shape"):
            self.check(shift, passenger_name="Shape Case", outcome="none")
        with self.assert_error("inspection_prosecution_first"):
            self.check(shift, passenger_name="First Timer", outcome="prosecution")

    def test_station_shift_penalty_names_service(self) -> None:
        shift = self.shift(
            start=480,
            end=540,
            service_code=None,
            service_date=None,
            station_code="BRK",
            shift_date=DAY,
        )
        with self.assert_error("inspection_penalty_service"):
            self.check(
                shift,
                outcome="penalty",
                fare_code="STD",
                origin="ALP",
                destination="CRD",
            )
        caught = self.check(
            shift,
            outcome="penalty",
            fare_code="STD",
            origin="ALP",
            destination="CRD",
            service_code="IC1",
            service_date=DAY,
        )
        self.assertIsNotNone(caught.penalty_reference)
        with self.assert_error("inspection_station_mismatch"):
            self.check(shift, passenger_name="Elsewhere", station_code="ALP")

    def test_repeat_offender_escalation_and_appeal_feedback(self) -> None:
        first = self.shift(start=480, end=510)
        self.check(first, passenger_name="Al Evader")
        second = self.shift(start=510, end=540)
        penalty = self.penalty_check(second, passenger="al evader")
        self.assertEqual(penalty.prior_offences, 1)
        third = self.shift(start=540, end=570)
        with self.assert_error("inspection_repeat_warning"):
            self.check(third, passenger_name="Al Evader")
        prosecuted = self.check(
            third, passenger_name="Al Evader", outcome="prosecution"
        )
        self.assertEqual(prosecuted.prior_offences, 2)
        repeats = inspection_reports.repeat_offenders(self.store, DAY, DAY)
        rows = repeats["repeat_offenders"]
        self.assertEqual(rows[0]["offences"], 3)  # type: ignore[index]
        # Appeal cancels the penalty: that offence stops counting.
        penalties.appeal_notice(
            self.store,
            "jo",
            penalty.penalty_reference or "",
            reason="had a pass",
            on_date=DAY,
        )
        penalties.decide_appeal(
            self.store,
            "pat",
            penalty.penalty_reference or "",
            decision="cancelled",
            on_date=DAY,
        )
        after = inspection_reports.repeat_offenders(self.store, DAY, DAY)
        self.assertEqual(after["repeat_offenders"][0]["offences"], 2)  # type: ignore[index]

    def test_validator_fault_lifecycle(self) -> None:
        shift = self.shift(
            start=480,
            end=540,
            service_code=None,
            service_date=None,
            station_code="ALP",
            shift_date=DAY,
        )
        fault = inspection_faults.report_fault(
            self.store,
            "sam",
            "ALP",
            "VAL1",
            kind="validator",
            fault="card reader dead",
            reported_on=DAY,
            shift_reference=shift.reference,
        )
        with self.assert_error("inspection_fault_open"):
            inspection_faults.report_fault(
                self.store,
                "sam",
                "ALP",
                "VAL1",
                kind="validator",
                fault="still dead",
                reported_on=DAY,
            )
        with self.assert_error("inspection_fault_date_order"):
            inspection_faults.repair_fault(
                self.store, "sam", fault.reference, on_date="2026-12-23"
            )
        repaired = inspection_faults.repair_fault(
            self.store,
            "sam",
            fault.reference,
            on_date="2026-12-25",
            note="reader swapped",
        )
        self.assertEqual(repaired.status, "repaired")
        self.assertEqual(inspection_faults.list_faults(self.store, status="open"), [])

    def test_coverage_report(self) -> None:
        shift = self.shift()
        ticket = self.sell()
        self.check(
            shift, result="valid", outcome="none", ticket_reference=ticket.reference
        )
        caught = self.penalty_check(shift, passenger="Al Evader")
        penalties.pay_notice(
            self.store, "pat", caught.penalty_reference or "", on_date="2026-12-25"
        )
        inspection_faults.report_fault(
            self.store,
            "sam",
            "BRK",
            "GATE2",
            kind="gate",
            fault="paddle stuck",
            reported_on=DAY,
        )
        report = inspection_reports.coverage_report(self.store, DAY, DAY)
        self.assertEqual(report["coverage_percent"], 100.0)
        self.assertEqual(report["invalid_rate_percent"], 50.0)
        self.assertEqual(report["penalty_recovery_percent"], 100.0)
        self.assertEqual(report["penalty_paid_cents"], 2200)
        self.assertEqual(report["open_faults"], 1)
        empty = inspection_reports.coverage_report(
            self.store, "2026-12-25", "2026-12-25"
        )
        self.assertIsNone(empty["coverage_percent"])
        self.assertIsNone(empty["invalid_rate_percent"])

    def test_daily_board(self) -> None:
        shift = self.shift()
        self.check(shift, passenger_name="Al Evader")
        inspection_faults.report_fault(
            self.store,
            "sam",
            "ALP",
            "VAL9",
            kind="validator",
            fault="screen blank",
            reported_on="2026-12-20",
        )
        board = inspection_reports.daily_board(self.store, DAY)
        self.assertEqual(board["inspectors"], 1)
        self.assertEqual(board["checks"], 1)
        self.assertEqual(board["invalid"], 1)
        row = board["shifts"][0]  # type: ignore[index]
        self.assertEqual(row["service"], "IC1")
        self.assertEqual(row["starts"], "09:00")
        self.assertEqual(row["invalid_rate_percent"], 100.0)
        self.assertEqual(board["open_faults"][0]["age_days"], 4)  # type: ignore[index]
        self.assertTrue(board["partial"])
        quiet = inspection_reports.daily_board(self.store, "2026-12-19")
        self.assertEqual(quiet["shifts"], [])
        self.assertFalse(quiet["partial"])

    def test_cli_inspection_flow(self) -> None:
        db = str(self.store.path)

        def run(*argv: str) -> Any:
            out, err = StringIO(), StringIO()
            code = main(["--db", db, "--json", *argv], out=out, err=err)
            self.assertEqual(code, 0, err.getvalue())
            return json_loads(out.getvalue())

        planned = run(
            "--actor",
            "sam",
            "inspection",
            "shift-plan",
            "INS1",
            "--start",
            "09:00",
            "--end",
            "09:30",
            "--service",
            "IC1",
            "--date",
            DAY,
        )
        run("--actor", "sam", "inspection", "shift-start", planned["reference"])
        checked = run(
            "--actor",
            "sam",
            "inspection",
            "check-record",
            planned["reference"],
            "--passenger",
            "Al Evader",
            "--result",
            "no_ticket",
            "--outcome",
            "penalty",
            "--fare",
            "STD",
            "--origin",
            "ALP",
            "--destination",
            "CRD",
            "--station",
            "BRK",
        )
        self.assertTrue(checked["penalty_reference"].startswith("P"))
        report = run("inspection", "report", "--from", DAY, "--to", DAY)
        self.assertEqual(report["checks"], 1)
        listed = run("inspection", "check-list", "--outcome", "penalty")
        self.assertEqual(len(listed), 1)

    def test_schema_44_upgrade_from_43(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            store = upgraded_store(directory, upto=43)
            try:
                self.assertGreaterEqual(store.schema_version, 44)
                self.assertTrue(
                    {"inspection_shifts", "ticket_inspections", "validator_faults"}
                    <= table_names(store)
                )
            finally:
                store.close()


if __name__ == "__main__":
    unittest.main()
