"""Group bookings: reservation, discount, bulk tickets, cancellation."""

from __future__ import annotations

import unittest
from datetime import datetime, timezone

from railora import group_lifecycle, groups, tickets, timetable
from railora_fixtures import DAY, TicketingTestCase


class GroupBookingTests(TicketingTestCase):
    seats = 30

    def group(self, seats: int = 10) -> groups.GroupBooking:
        return groups.create_group(
            self.store,
            "sam",
            "IC1",
            "Jo Organiser",
            DAY,
            "STD",
            "ALP",
            "CRD",
            group_name="School trip",
            seats=seats,
        )

    def named_group(self, seats: int = 10) -> groups.GroupBooking:
        created = self.group(seats=seats)
        for index in range(seats):
            groups.add_member(
                self.store, "sam", created.reference, f"Traveller {index}"
            )
        return created

    def paid_group(self, seats: int = 10) -> groups.GroupBooking:
        created = self.named_group(seats=seats)
        self.confirm(created)
        return group_lifecycle.pay_group(self.store, "pat", created.reference)

    def confirm(self, created: groups.GroupBooking) -> groups.GroupBooking:
        return groups.confirm_group(self.store, "sam", created.reference, on_date=DAY)

    def availability(self) -> dict[str, object]:
        service = timetable.get_service(self.store, "IC1", DAY)
        return tickets.seat_availability(self.store, service)

    def test_discount_tiers(self) -> None:
        self.assertEqual(groups.discount_percent(9), 0)
        self.assertEqual(groups.discount_percent(10), 10)
        self.assertEqual(groups.discount_percent(20), 20)
        self.assertEqual(groups.discount_percent(50), 30)
        discounted = self.group(seats=10)
        self.assertEqual(discounted.price_cents, 1100)
        self.assertEqual(discounted.gross_cents, 11000)
        self.assertEqual(discounted.total_cents, 9900)

    def test_members_named_once_and_capped(self) -> None:
        created = self.group(seats=2)
        groups.add_member(self.store, "sam", created.reference, "Ada Lovelace")
        with self.assert_error("group_member_duplicate"):
            groups.add_member(self.store, "sam", created.reference, "ada lovelace")
        groups.add_member(self.store, "sam", created.reference, "Grace Hopper")
        with self.assert_error("group_full"):
            groups.add_member(self.store, "sam", created.reference, "Alan Turing")
        detail = groups.remove_member(
            self.store, "sam", created.reference, "Grace Hopper"
        )
        self.assertEqual(len(detail["members"]), 1)  # type: ignore[arg-type]
        with self.assert_error("group_member_not_found"):
            groups.remove_member(self.store, "sam", created.reference, "Grace Hopper")

    def test_confirm_reserves_against_individual_sales(self) -> None:
        created = self.group(seats=25)
        self.confirm(created)
        reserved_availability = self.availability()
        self.assertEqual(reserved_availability["group_reserved"], 25)
        self.assertEqual(reserved_availability["available"], 5)
        occupancy = groups.group_occupancy(self.store, "IC1", DAY)
        self.assertEqual(occupancy["confirmed_groups"], 1)
        self.assertEqual(occupancy["available"], 5)

    def test_confirm_refuses_when_block_does_not_fit(self) -> None:
        created = self.group(seats=31)
        with self.assert_error("group_seats_unavailable"):
            self.confirm(created)

    def test_pay_issues_member_tickets_at_discount(self) -> None:
        paid = self.paid_group(seats=10)
        self.assertEqual(paid.status, "paid")
        self.assertEqual(paid.paid_cents, 9900)
        detail = groups.group_detail(self.store, paid.reference)
        references = [member["ticket_reference"] for member in detail["members"]]  # type: ignore[index]
        self.assertEqual(len(set(references)), 10)
        availability = self.availability()
        self.assertEqual(availability["sold"], 10)
        self.assertEqual(availability["group_reserved"], 0)
        paid_occupancy = groups.group_occupancy(self.store, "IC1", DAY)
        self.assertEqual(paid_occupancy["group_paid_seats"], 10)
        self.assertEqual(paid_occupancy["sold_individually"], 0)

    def test_pay_needs_every_seat_named_and_second_person(self) -> None:
        unnamed = self.group(seats=10)
        self.confirm(unnamed)
        with self.assert_error("group_members_incomplete"):
            group_lifecycle.pay_group(self.store, "pat", unnamed.reference)
        for index in range(10):
            groups.add_member(self.store, "sam", unnamed.reference, f"Person {index}")
        with self.assert_error("segregation_of_duties"):
            group_lifecycle.pay_group(self.store, "sam", unnamed.reference)

    def test_cancel_paid_group_refunds_tickets(self) -> None:
        cancelled_group = self.paid_group(seats=10)
        cancelled = group_lifecycle.cancel_group(
            self.store, "pat", cancelled_group.reference
        )
        self.assertEqual(cancelled.status, "cancelled")
        self.assertEqual(self.availability()["sold"], 0)
        with self.assert_error("group_cancelled"):
            group_lifecycle.cancel_group(self.store, "pat", cancelled_group.reference)

    def test_check_in_and_report(self) -> None:
        checked_group = self.paid_group(seats=10)
        moment = datetime(2026, 12, 24, 8, 50, tzinfo=timezone.utc)
        result = group_lifecycle.check_in_group(
            self.store, "sam", checked_group.reference, at=moment
        )
        self.assertEqual(result["count"], 10)
        report = groups.group_report(self.store, DAY, DAY)
        self.assertEqual(report["groups"], 1)
        self.assertEqual(report["seats"], 10)
        self.assertEqual(report["paid_cents"], 9900)
        self.assertEqual(len(groups.list_groups(self.store, status="paid")), 1)


if __name__ == "__main__":
    unittest.main()
