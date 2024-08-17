"""Delay-compensation claims: ladder, eligibility, segregation, reports."""

from __future__ import annotations

import unittest

from railora import compensation, incidents, tickets
from railora_fixtures import DAY, TicketingTestCase, build_service


class CompensationTests(TicketingTestCase):
    seats = 4

    def incident(self, delay: int) -> incidents.Incident:
        return self.report("signal", "major", delay, "points failure")

    def claim(self, delay: int = 60) -> compensation.CompensationClaim:
        return compensation.file_claim(
            self.store, "sam", self.incident(delay).id, self.sell().reference
        )

    def test_ladder_amounts_from_net_paid(self) -> None:
        for delay, percent, amount in ((30, 25, 275), (75, 50, 550), (180, 100, 1100)):
            with self.subTest(delay=delay):
                claim = self.claim(delay)
                self.assertEqual((claim.percent, claim.amount_cents), (percent, amount))
                self.assertEqual(
                    claim.to_dict()["amount"], f"{amount // 100}.{amount % 100:02d}"
                )

    def test_below_threshold_and_wrong_service_refused(self) -> None:
        refused_ticket = self.sell()
        with self.assert_error("claim_below_threshold"):
            compensation.file_claim(
                self.store, "sam", self.incident(29).id, refused_ticket.reference
            )
        build_service(self.store, "IC2", day="2026-12-25", publish=True)
        other = incidents.report_incident(
            self.store,
            "sam",
            "IC2",
            "2026-12-25",
            category="crew",
            severity="minor",
            delay_min=90,
            description="no driver",
        )
        with self.assert_error("claim_wrong_service"):
            compensation.file_claim(
                self.store, "sam", other.id, refused_ticket.reference
            )

    def test_one_live_claim_and_refile_after_rejection(self) -> None:
        ticket = self.sell()
        incident = self.incident(60)
        claim = compensation.file_claim(
            self.store, "sam", incident.id, ticket.reference
        )
        with self.assert_error("claim_already_filed"):
            compensation.file_claim(self.store, "sam", incident.id, ticket.reference)
        compensation.transition_claim(
            self.store, "pat", claim.id, "rejected", note="duplicate"
        )
        refiled = compensation.file_claim(
            self.store, "sam", incident.id, ticket.reference
        )
        self.assertEqual(refiled.status, "filed")
        self.assertNotEqual(refiled.id, claim.id)

    def test_approve_pay_flow_and_illegal_jumps(self) -> None:
        claim = self.claim()
        with self.assert_error("illegal_transition"):
            compensation.transition_claim(self.store, "pat", claim.id, "paid")
        approved = compensation.transition_claim(
            self.store, "pat", claim.id, "approved"
        )
        self.assertEqual(approved.decided_by, "pat")
        paid = compensation.transition_claim(self.store, "sam", claim.id, "paid")
        self.assertEqual(paid.paid_by, "sam")

    def test_large_claim_needs_second_person_twice(self) -> None:
        tickets.add_fare(
            self.store, "sam", "EXP", "Expensive", base_cents=6000, per_zone_cents=0
        )
        ticket = tickets.sell_ticket(self.store, "sam", "IC1", DAY, "EXP", "ALP", "CRD")
        claim = compensation.file_claim(
            self.store, "sam", self.incident(180).id, ticket.reference
        )
        self.assertEqual(claim.amount_cents, 6000)
        with self.assert_error("segregation_of_duties"):
            compensation.transition_claim(self.store, "sam", claim.id, "approved")
        compensation.transition_claim(self.store, "pat", claim.id, "approved")
        with self.assert_error("segregation_of_duties"):
            compensation.transition_claim(self.store, "pat", claim.id, "paid")
        compensation.transition_claim(self.store, "sam", claim.id, "paid")

    def test_report_separates_exposure_commitment_and_paid(self) -> None:
        incident = self.incident(60)
        first = compensation.file_claim(
            self.store, "sam", incident.id, self.sell().reference
        )
        second = compensation.file_claim(
            self.store, "sam", incident.id, self.sell().reference
        )
        compensation.file_claim(self.store, "sam", incident.id, self.sell().reference)
        compensation.transition_claim(self.store, "pat", first.id, "approved")
        compensation.transition_claim(self.store, "pat", second.id, "approved")
        compensation.transition_claim(self.store, "sam", second.id, "paid")
        report = compensation.compensation_report(self.store, DAY, DAY)
        self.assertEqual(report["exposure_cents"], 550)
        self.assertEqual(report["committed_cents"], 550)
        self.assertEqual(report["paid_cents"], 550)
        summary = incidents.incident_summary(self.store, DAY, DAY)
        self.assertEqual(summary["claims"], 3)
        self.assertEqual(summary["compensation_paid_cents"], 550)


if __name__ == "__main__":
    unittest.main()
