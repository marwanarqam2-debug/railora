"""Penalty fares: pricing floors/multiples, appeals, late fees, revenue."""

from __future__ import annotations

import unittest
from typing import Any

from railora import network, penalties, reports, tickets
from railora_fixtures import DAY, TicketingTestCase


class PenaltyFareTests(TicketingTestCase):
    seats = 10

    def issue(self, **kwargs: Any) -> penalties.PenaltyNotice:
        station = kwargs.pop("station", "BRK")
        kwargs.setdefault("reason", "no_ticket")
        kwargs.setdefault("passenger_name", "Jo Bloggs")
        return penalties.issue_notice(
            self.store, "sam", "IC1", DAY, station, "STD", "ALP", "CRD", **kwargs
        )

    def test_pricing_floor_and_multiple(self) -> None:
        # ALP-CRD standard fare is 1100; no_ticket pays the greater of
        # the 2000 floor and twice the fare.
        notice = self.issue()
        self.assertEqual((notice.fare_cents, notice.amount_cents), (1100, 2200))
        self.assertEqual(notice.due_on, "2027-01-14")
        self.assertTrue(notice.reference.startswith("P"))
        # ALP-BRK fare is 800; wrong_class floor 1000 beats 1x fare.
        short = penalties.issue_notice(
            self.store,
            "sam",
            "IC1",
            DAY,
            "BRK",
            "STD",
            "ALP",
            "BRK",
            reason="wrong_class",
            passenger_name="Jo Bloggs",
        )
        self.assertEqual(short.amount_cents, 1000)
        self.assertEqual(penalties.penalty_amount_cents("expired_pass", 100), 1500)
        self.assertEqual(penalties.penalty_amount_cents("overstay", 5000), 5000)

    def test_issue_guards(self) -> None:
        self.issue()
        with self.assert_error("penalty_already_issued"):
            self.issue()
        with self.assert_error("validation_error"):
            self.issue(reason="jaywalking", passenger_name="Other Person")

    def test_station_must_be_a_stop(self) -> None:
        network.add_station(self.store, "sam", "ZZZ", "Nowhere", platforms=1)
        with self.assert_error("penalty_station_not_served"):
            self.issue(station="ZZZ")

    def test_appeal_window_and_decision_segregation(self) -> None:
        appealed_notice = self.issue()
        with self.assert_error("penalty_appeal_closed"):
            penalties.appeal_notice(
                self.store,
                "jo",
                appealed_notice.reference,
                reason="had a pass",
                on_date="2027-01-08",
            )
        appealed = penalties.appeal_notice(
            self.store,
            "jo",
            appealed_notice.reference,
            reason="had a pass",
            on_date="2027-01-07",
        )
        self.assertEqual(appealed.status, "appealed")
        with self.assert_error("penalty_not_payable"):
            penalties.pay_notice(
                self.store, "jo", appealed_notice.reference, on_date="2027-01-07"
            )
        with self.assert_error("segregation_of_duties"):
            penalties.decide_appeal(
                self.store,
                "sam",
                appealed_notice.reference,
                decision="upheld",
                on_date="2027-01-10",
            )
        upheld = penalties.decide_appeal(
            self.store,
            "pat",
            appealed_notice.reference,
            decision="upheld",
            on_date="2027-01-10",
            note="pass was expired",
        )
        self.assertEqual(upheld.status, "upheld")
        # Due date extends to fourteen days after the decision.
        self.assertEqual(upheld.due_on, "2027-01-24")

    def test_cancelled_appeal_cannot_be_paid(self) -> None:
        notice = self.issue()
        penalties.appeal_notice(
            self.store, "jo", notice.reference, reason="machine was broken", on_date=DAY
        )
        cancelled = penalties.decide_appeal(
            self.store, "pat", notice.reference, decision="cancelled", on_date=DAY
        )
        self.assertEqual(cancelled.status, "cancelled")
        with self.assert_error("penalty_not_payable"):
            penalties.pay_notice(self.store, "jo", notice.reference, on_date=DAY)
        # A fresh notice for the same passenger/reason may now be issued.
        self.assertEqual(self.issue().status, "issued")

    def test_pay_on_time_and_late_fee(self) -> None:
        paid_notice = self.issue()
        paid = penalties.pay_notice(
            self.store, "jo", paid_notice.reference, on_date="2027-01-14"
        )
        self.assertEqual(
            (paid.status, paid.late_fee_cents, paid.total_cents), ("paid", 0, 2200)
        )
        late = self.issue(passenger_name="Late Payer")
        overdue = penalties.overdue_notices(self.store, "2027-01-20")
        self.assertEqual([item["reference"] for item in overdue], [late.reference])
        self.assertEqual(overdue[0]["days_overdue"], 6)
        self.assertEqual(overdue[0]["late_fee_if_paid_cents"], 1100)
        paid_late = penalties.pay_notice(
            self.store, "jo", late.reference, on_date="2027-01-20"
        )
        self.assertEqual(paid_late.total_cents, 3300)

    def test_large_payment_needs_second_person(self) -> None:
        tickets.add_fare(
            self.store, "sam", "BIG", "Big fare", base_cents=4000, per_zone_cents=0
        )
        notice = penalties.issue_notice(
            self.store,
            "sam",
            "IC1",
            DAY,
            "BRK",
            "BIG",
            "ALP",
            "CRD",
            reason="no_ticket",
            passenger_name="Jo Bloggs",
        )
        self.assertEqual(notice.amount_cents, 8000)
        with self.assert_error("segregation_of_duties"):
            penalties.pay_notice(self.store, "sam", notice.reference, on_date=DAY)
        paid = penalties.pay_notice(self.store, "pat", notice.reference, on_date=DAY)
        self.assertEqual(paid.status, "paid")

    def test_report_and_revenue_stream(self) -> None:
        reported_notice = self.issue()
        penalties.pay_notice(
            self.store, "jo", reported_notice.reference, on_date="2027-01-20"
        )
        self.issue(passenger_name="Still Owes", reason="overstay")
        report = penalties.penalty_report(self.store, DAY, DAY)
        self.assertEqual(report["notices"], 2)
        self.assertEqual(report["paid_cents"], 3300)
        self.assertEqual(report["outstanding_cents"], 1100)
        revenue = reports.revenue_range(self.store, DAY, DAY)
        self.assertEqual(revenue["totals_cents"]["penalties"], 3300)
        self.assertEqual(revenue["days"][0]["penalties_cents"], 3300)
        self.assertEqual(len(penalties.list_notices(self.store, status="paid")), 1)
        self.assertEqual(len(penalties.list_notices(self.store, service_code="IC1")), 2)


if __name__ == "__main__":
    unittest.main()
