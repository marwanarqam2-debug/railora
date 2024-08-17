"""Complaints: intake links, SLA clocks, recovery outcomes, reporting."""

from __future__ import annotations

import tempfile
import unittest
from io import StringIO
from json import loads as json_loads

from railora import (
    compensation,
    complaint_notes,
    complaint_recovery,
    complaint_reports,
    complaints,
    loyalty,
    loyalty_vouchers,
    observability,
    tickets,
)
from railora.cli import main
from railora.errors import RailoraError
from railora_fixtures import DAY, TicketingTestCase, table_names, upgraded_store


class ComplaintTestCase(TicketingTestCase):
    seats = 6

    def file(self, **overrides: object) -> complaints.Complaint:
        fields: dict[str, object] = {
            "channel": "email",
            "category": "delay",
            "severity": "standard",
            "complainant_name": "Jo Passenger",
            "complainant_contact": "jo@example.test",
            "summary": "train was very late",
            "filed_on": DAY,
            "station_code": "ALP",
        }
        fields.update(overrides)
        return complaints.file_complaint(self.store, "sam", **fields)  # type: ignore[arg-type]

    def triaged(self, **overrides: object) -> complaints.Complaint:
        complaint = self.file(**overrides)
        return complaints.triage_complaint(
            self.store, "sam", complaint.reference, assigned_to="pat", on_date=DAY
        )

    def resolve(
        self, complaint: complaints.Complaint, outcome: str, **kwargs: object
    ) -> complaints.Complaint:
        return complaint_recovery.resolve_complaint(
            self.store,
            str(kwargs.pop("actor", "pat")),
            complaint.reference,
            outcome=outcome,
            on_date=str(kwargs.pop("on_date", "2026-12-27")),
            **kwargs,  # type: ignore[arg-type]
        )

    def on_ticket(
        self, ticket: tickets.Ticket, **overrides: object
    ) -> complaints.Complaint:
        """A triaged complaint linked to one ticket (and maybe incident)."""
        return self.triaged(
            station_code=None, ticket_reference=ticket.reference, **overrides
        )

    def triage(
        self, complaint: complaints.Complaint, **kwargs: object
    ) -> complaints.Complaint:
        fields: dict[str, object] = {"assigned_to": "pat", "on_date": DAY}
        fields.update(kwargs)
        return complaints.triage_complaint(
            self.store,
            "sam",
            complaint.reference,
            **fields,  # type: ignore[arg-type]
        )

    def note(
        self,
        complaint: complaints.Complaint,
        text: str,
        on_date: str,
        kind: str = "investigation",
    ) -> complaints.ComplaintNote:
        return complaint_notes.add_note(
            self.store,
            "pat",
            complaint.reference,
            note=text,
            on_date=on_date,
            kind=kind,
        )

    def enrol(self, code: str, email: str) -> None:
        loyalty.enrol_member(
            self.store, "sam", code, code.title(), email=email, joined_on="2026-01-01"
        )

    def reopen(
        self, complaint: complaints.Complaint, on_date: str, reason: str
    ) -> complaints.Complaint:
        return complaint_recovery.reopen_complaint(
            self.store, "sam", complaint.reference, on_date=on_date, reason=reason
        )


class IntakeTests(ComplaintTestCase):
    def test_severity_clocks_frozen_at_intake(self) -> None:
        expected = {
            "critical": ("2026-12-25", "2026-12-27"),
            "high": ("2026-12-25", "2026-12-31"),
            "standard": ("2026-12-27", "2027-01-07"),
            "low": ("2026-12-29", "2027-01-21"),
        }
        for severity, dues in expected.items():
            with self.subTest(severity=severity):
                filed = self.file(
                    severity=severity, complainant_contact=f"{severity}@x.test"
                )
                self.assertEqual(
                    (filed.first_response_due_on, filed.resolution_due_on), dues
                )
                self.assertEqual(filed.status, "received")
                self.assertTrue(filed.reference.startswith("CMP"))

    def test_ticket_and_incident_links_fix_the_service(self) -> None:
        linked_ticket = self.sell()
        incident = self.report("signal", "major", 75, "points failure")
        linked = self.file(
            station_code=None,
            ticket_reference=linked_ticket.reference,
            incident_id=incident.id,
        )
        self.assertEqual((linked.service_code, linked.service_date), ("IC1", DAY))
        with self.assert_error("complaint_link_mismatch"):
            self.file(
                ticket_reference=linked_ticket.reference,
                service_code="IC1",
                service_date="2026-12-25",
            )
        with self.assert_error("complaint_link_mismatch"):
            self.file(
                incident_id=incident.id, service_code="IC1", service_date="2026-12-25"
            )

    def test_unlinked_and_half_linked_complaints_refused(self) -> None:
        with self.assert_error("complaint_unlinked"):
            self.file(station_code=None)
        with self.assert_error("complaint_service_pair"):
            self.file(service_code="IC1")
        with self.assert_error("station_not_found"):
            self.file(station_code="ZZZ")

    def test_open_duplicate_on_same_ticket_refused(self) -> None:
        duplicated_ticket = self.sell()
        self.file(station_code=None, ticket_reference=duplicated_ticket.reference)
        with self.assert_error("complaint_duplicate"):
            self.file(station_code=None, ticket_reference=duplicated_ticket.reference)
        other_category = self.file(
            station_code=None,
            ticket_reference=duplicated_ticket.reference,
            category="crowding",
        )
        self.assertEqual(other_category.category, "crowding")

    def test_bad_choices_and_blank_text_refused(self) -> None:
        for overrides in (
            {"channel": "smoke_signal"},
            {"category": "weather"},
            {"severity": "urgent"},
            {"summary": "   "},
            {"complainant_contact": ""},
        ):
            with self.subTest(overrides=overrides), self.assertRaises(RailoraError):
                self.file(**overrides)


class TriageAndNotesTests(ComplaintTestCase):
    def test_triage_assigns_and_raising_severity_tightens_clocks(self) -> None:
        complaint = self.file(severity="low")
        triaged = self.triage(complaint, on_date="2026-12-26", severity="critical")
        self.assertEqual(triaged.assigned_to, "pat")
        self.assertEqual(triaged.resolution_due_on, "2026-12-27")
        with self.assert_error("illegal_transition"):
            self.triage(complaint, assigned_to="kim")

    def test_triage_never_lowers_severity_or_predates_filing(self) -> None:
        complaint = self.file(severity="high")
        with self.assert_error("complaint_severity_lowered"):
            self.triage(complaint, severity="low")
        with self.assert_error("complaint_date_order"):
            self.triage(complaint, on_date="2026-12-20")

    def test_notes_append_and_response_stamps_first_response(self) -> None:
        noted_complaint = self.triaged()
        complaints.investigate_complaint(
            self.store, "pat", noted_complaint.reference, on_date="2026-12-26"
        )
        self.note(noted_complaint, "checked the signalling log", "2026-12-26")
        self.note(
            noted_complaint, "wrote to the passenger", "2026-12-28", kind="response"
        )
        detail = complaint_notes.complaint_detail(self.store, noted_complaint.reference)
        self.assertEqual(detail["first_responded_on"], "2026-12-28")
        self.assertEqual(
            [n["kind"] for n in detail["notes"]], ["investigation", "response"]
        )  # type: ignore[union-attr]
        self.assertEqual(
            len(complaint_notes.list_notes(self.store, noted_complaint.reference)), 2
        )

    def test_list_filters(self) -> None:
        self.file(category="delay")
        self.file(category="staff", station_code="BRK", complainant_contact="a@b.test")
        self.assertEqual(len(complaints.list_complaints(self.store)), 2)
        by_category = complaints.list_complaints(self.store, category="staff")
        self.assertEqual([c.station_code for c in by_category], ["BRK"])
        self.assertEqual(complaints.list_complaints(self.store, status="resolved"), [])


class RecoveryTests(ComplaintTestCase):
    def test_apology_and_explanation_carry_no_money(self) -> None:
        apology_complaint = self.triaged()
        with self.assert_error("complaint_outcome_amount"):
            self.resolve(apology_complaint, "apology", amount_cents=100)
        resolved = self.resolve(apology_complaint, "apology", note="sorry for the wait")
        self.assertEqual((resolved.status, resolved.outcome), ("resolved", "apology"))
        self.assertEqual(resolved.first_responded_on, "2026-12-27")
        closed = complaint_recovery.close_complaint(
            self.store, "pat", apology_complaint.reference, on_date="2026-12-28"
        )
        self.assertEqual(closed.status, "closed")

    def test_resolve_before_triage_refused(self) -> None:
        complaint = self.file()
        with self.assert_error("illegal_transition"):
            self.resolve(complaint, "explanation")

    def test_refund_capped_at_recoverable_ticket_money(self) -> None:
        refund_ticket = self.sell()
        refund_complaint = self.on_ticket(refund_ticket)
        with self.assert_error("complaint_refund_exceeds_ticket"):
            self.resolve(
                refund_complaint,
                "refund",
                amount_cents=refund_ticket.net_paid_cents + 1,
            )
        paid = self.resolve(refund_complaint, "refund", amount_cents=400)
        self.assertEqual(paid.outcome_amount_cents, 400)
        second = self.triaged(
            station_code=None,
            ticket_reference=refund_ticket.reference,
            complainant_contact="other@x.test",
        )
        with self.assert_error("complaint_refund_exceeds_ticket"):
            self.resolve(
                second, "refund", amount_cents=refund_ticket.net_paid_cents - 399
            )
        remainder = self.resolve(
            second, "refund", amount_cents=refund_ticket.net_paid_cents - 400
        )
        self.assertEqual(remainder.outcome, "refund")

    def test_refund_needs_ticket_and_unrefunded_ticket(self) -> None:
        station_only = self.triaged()
        with self.assert_error("complaint_no_ticket"):
            self.resolve(station_only, "refund", amount_cents=100)

    def test_voucher_outcome_mints_a_spendable_loyalty_voucher(self) -> None:
        self.enrol("MEM1", "jo@example.test")
        complaint = self.triaged(loyalty_member_code="MEM1")
        resolved = self.resolve(complaint, "voucher", amount_cents=1500)
        assert resolved.voucher_reference is not None
        voucher = loyalty_vouchers.get_voucher(self.store, resolved.voucher_reference)
        self.assertEqual((voucher.member_code, voucher.value_cents), ("MEM1", 1500))
        voucher_ticket = self.sell()
        applied = loyalty_vouchers.apply_voucher(
            self.store,
            "sam",
            voucher.reference,
            voucher_ticket.reference,
            applied_on="2027-01-05",
        )
        self.assertEqual(applied["discount_cents"], voucher_ticket.net_paid_cents)

    def test_voucher_needs_active_member(self) -> None:
        no_member = self.triaged()
        with self.assert_error("complaint_no_member"):
            self.resolve(no_member, "voucher", amount_cents=500)
        self.enrol("MEM2", "kim@example.test")
        loyalty.set_member_status(self.store, "sam", "MEM2", status="suspended")
        suspended = self.triaged(
            loyalty_member_code="MEM2", complainant_contact="kim@example.test"
        )
        with self.assert_error("loyalty_member_suspended"):
            self.resolve(suspended, "voucher", amount_cents=500)

    def test_compensation_outcome_creates_approved_ladder_claim(self) -> None:
        delayed_ticket = self.sell()
        delay_incident = self.report("signal", "major", 75, "points failure")
        compensation_complaint = self.on_ticket(
            delayed_ticket, incident_id=delay_incident.id
        )
        with self.assert_error("complaint_compensation_amount"):
            self.resolve(compensation_complaint, "compensation", amount_cents=999)
        resolved = self.resolve(
            compensation_complaint, "compensation", amount_cents=550
        )
        assert resolved.compensation_claim_id is not None
        claim = compensation.get_claim(self.store, resolved.compensation_claim_id)
        self.assertEqual(
            (claim.status, claim.amount_cents, claim.percent), ("approved", 550, 50)
        )
        paid = compensation.transition_claim(self.store, "kim", claim.id, "paid")
        self.assertEqual(paid.status, "paid")

    def test_compensation_refused_when_claim_already_live(self) -> None:
        claimed_ticket = self.sell()
        incident = self.report("crew", "major", 130, "no driver")
        compensation.file_claim(
            self.store, "sam", incident.id, claimed_ticket.reference
        )
        second_complaint = self.on_ticket(claimed_ticket, incident_id=incident.id)
        with self.assert_error("claim_already_filed"):
            self.resolve(
                second_complaint,
                "compensation",
                amount_cents=claimed_ticket.net_paid_cents,
            )

    def test_large_payout_segregated_from_filer_and_assignee(self) -> None:
        tickets.add_fare(
            self.store,
            "sam",
            "BIG",
            "Big fare",
            base_cents=9000,
            per_zone_cents=0,
            first_class_percent=100,
        )
        ticket = tickets.sell_ticket(self.store, "sam", "IC1", DAY, "BIG", "ALP", "CRD")
        complaint = self.on_ticket(ticket)
        with self.assert_error("segregation_of_duties"):
            self.resolve(complaint, "refund", amount_cents=6000, actor="sam")
        with self.assert_error("segregation_of_duties"):
            self.resolve(complaint, "refund", amount_cents=6000, actor="pat")
        settled = self.resolve(complaint, "refund", amount_cents=6000, actor="kim")
        self.assertEqual(settled.resolved_by, "kim")

    def test_safety_and_critical_need_root_cause_tag(self) -> None:
        safety = self.triaged(category="safety", summary="door fault")
        with self.assert_error("complaint_root_cause_required"):
            self.resolve(safety, "explanation")
        tagged = self.resolve(
            safety,
            "explanation",
            root_cause_category="equipment",
            root_cause="door interlock wear",
        )
        self.assertEqual(tagged.root_cause_category, "equipment")
        critical = self.triaged(severity="critical", complainant_contact="c@x.test")
        with self.assert_error("complaint_root_cause_required"):
            self.resolve(critical, "apology")


class ReopenAndEscalationTests(ComplaintTestCase):
    def test_reopen_inside_window_restarts_resolution_clock(self) -> None:
        reopened_complaint = self.triaged()
        self.resolve(reopened_complaint, "apology", on_date="2026-12-27")
        reopened = self.reopen(
            reopened_complaint, "2027-01-10", "passenger replied with new evidence"
        )
        self.assertEqual((reopened.status, reopened.reopened_count), ("reopened", 1))
        self.assertEqual(reopened.resolution_due_on, "2027-01-24")
        self.assertIsNone(reopened.outcome)
        notes = complaint_notes.list_notes(self.store, reopened_complaint.reference)
        self.assertIn("reopened:", notes[-1].note)

    def test_reopen_outside_window_and_after_payout_refused(self) -> None:
        stale_complaint = self.triaged()
        self.resolve(stale_complaint, "explanation", on_date="2026-12-27")
        with self.assert_error("complaint_reopen_window"):
            self.reopen(stale_complaint, "2027-02-01", "too late")
        paid_ticket = self.sell()
        paid = self.triaged(
            station_code=None,
            ticket_reference=paid_ticket.reference,
            complainant_contact="paid@x.test",
        )
        self.resolve(paid, "refund", amount_cents=200)
        with self.assert_error("complaint_reopen_paid"):
            self.reopen(paid, "2026-12-30", "more please")

    def test_escalation_one_level_a_day_to_the_cap(self) -> None:
        complaint = self.triaged(severity="critical")
        first = complaint_recovery.escalate_overdue(
            self.store, "sam", on_date="2026-12-28"
        )
        self.assertEqual(len(first["escalated"]), 1)  # type: ignore[arg-type]
        again = complaint_recovery.escalate_overdue(
            self.store, "sam", on_date="2026-12-28"
        )
        self.assertEqual(again["escalated"], [])
        for day in ("2026-12-29", "2026-12-30", "2026-12-31"):
            complaint_recovery.escalate_overdue(self.store, "sam", on_date=day)
        capped = complaints.get_complaint(self.store, complaint.reference)
        self.assertEqual(capped.escalation_level, complaints.MAX_ESCALATION_LEVEL)
        self.assertTrue(first["partial"])

    def test_sla_board_flags_breaches(self) -> None:
        breached = self.triaged(severity="critical")
        self.file(severity="low", complainant_contact="low@x.test")
        board = complaint_recovery.sla_board(self.store, on_date="2026-12-30")
        self.assertEqual((board["open"], board["breached"]), (2, 2))
        worst = board["complaints"][0]  # type: ignore[index]
        self.assertTrue(worst["resolution_breached"])
        self.assertEqual(worst["days_overdue"], 3)
        self.assertEqual(worst["reference"], breached.reference)


class ReportAndCliTests(ComplaintTestCase):
    def test_report_volume_sla_payouts_and_repeats(self) -> None:
        report_ticket = self.sell()
        refunded = self.on_ticket(report_ticket)
        self.resolve(refunded, "refund", amount_cents=300, on_date="2026-12-26")
        late = self.triaged(category="staff", severity="critical")
        self.resolve(
            late,
            "apology",
            on_date="2027-01-05",
            root_cause_category="human_factors",
            root_cause="rostering gap",
        )
        self.file(category="staff", station_code="BRK")
        report = complaint_reports.complaints_report(self.store, DAY, "2027-01-31")
        self.assertEqual(report["filed"], 3)
        self.assertEqual(report["total_payout_cents"], 300)
        sla = report["sla"]  # type: ignore[assignment]
        self.assertEqual(sla["resolution_judged"], 2)
        self.assertEqual(sla["resolution_attainment_percent"], 50.0)
        repeats = report["repeat_complainants"]  # type: ignore[assignment]
        self.assertEqual(repeats[0]["complaints"], 3)
        categories = {row["label"]: row["complaints"] for row in report["by_category"]}  # type: ignore[union-attr]
        self.assertEqual(categories, {"delay": 1, "staff": 2})
        causes = {row["label"]: row["complaints"] for row in report["root_causes"]}  # type: ignore[union-attr]
        self.assertEqual(causes["human_factors"], 1)

    def test_health_warnings_and_metrics_name_complaints(self) -> None:
        overdue = self.triaged(severity="critical")
        self.file(complainant_contact="waiting@x.test")
        health = observability.health(self.store, on_date="2026-12-30")
        warnings = health["warnings"]  # type: ignore[assignment]
        self.assertEqual(warnings["open_complaints"], 2)
        self.assertEqual(warnings["complaints_past_resolution_sla"], 1)
        self.assertEqual(warnings["untriaged_complaints"], 1)
        self.assertEqual(overdue.severity, "critical")
        metrics = observability.metrics_text(self.store)
        self.assertIn('railora_complaints_by_status{status="triaged"} 1', metrics)
        self.assertIn('railora_complaints_by_status{status="received"} 1', metrics)

    def test_cli_round_trip(self) -> None:
        db = str(self.store.path)
        out, err = StringIO(), StringIO()
        code = main(
            [
                "--db",
                db,
                "--actor",
                "sam",
                "--json",
                "complaint",
                "file",
                "--channel",
                "station",
                "--category",
                "facilities",
                "--severity",
                "high",
                "--name",
                "Jo",
                "--contact",
                "jo@x.test",
                "--summary",
                "lift out of order",
                "--on",
                DAY,
                "--station",
                "ALP",
            ],
            out=out,
            err=err,
        )
        self.assertEqual(code, 0, err.getvalue())
        reference = json_loads(out.getvalue())["reference"]
        for argv in (
            ["complaint", "triage", reference, "--assign", "pat", "--on", DAY],
            ["complaint", "note", reference, "--note", "engineer booked", "--on", DAY],
            [
                "complaint",
                "resolve",
                reference,
                "--outcome",
                "apology",
                "--on",
                "2026-12-26",
            ],
            ["complaint", "show", reference],
            ["complaint", "list", "--status", "resolved"],
            ["complaint", "sla", "--on", "2026-12-26"],
            ["complaint", "report", "--from", DAY, "--to", DAY],
        ):
            loop_out, loop_err = StringIO(), StringIO()
            code = main(
                ["--db", db, "--actor", "sam", "--json", *argv],
                out=loop_out,
                err=loop_err,
            )
            self.assertEqual(code, 0, f"{argv}: {loop_err.getvalue()}")


class ComplaintMigrationTests(unittest.TestCase):
    def test_schema_43_upgrade_from_42(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = upgraded_store(tmp, upto=42)
            self.assertGreaterEqual(store.schema_version, 43)
            self.assertTrue({"complaints", "complaint_notes"} <= table_names(store))
            store.close()


if __name__ == "__main__":
    unittest.main()
