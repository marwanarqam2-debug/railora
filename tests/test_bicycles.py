"""Bicycle capacity, overlapping-leg resale and lifecycle."""

from __future__ import annotations

import unittest

from railora import bicycles
from railora.errors import RailoraError
from railora_fixtures import DAY, TicketingTestCase


class BicycleTests(TicketingTestCase):
    seats = 10

    def setUp(self) -> None:
        super().setUp()
        bicycles.set_capacity(self.store, "sam", "IC1", DAY, spaces=1)

    def reserve(
        self, origin: str = "ALP", destination: str = "CRD"
    ) -> bicycles.BikeReservation:
        return bicycles.reserve_bike(
            self.store, "sam", self.sell(origin, destination).reference, booked_on=DAY
        )

    def move(self, reference: str, status: str) -> bicycles.BikeReservation:
        return bicycles.transition_reservation(
            self.store, "pat", reference, status=status
        )

    def test_capacity_must_be_set_and_not_below_bookings(self) -> None:
        capacity = bicycles.capacity_view(self.store, "IC1", DAY)
        self.assertEqual(capacity["spaces"], 1)
        self.reserve()
        with self.assertRaises(RailoraError) as caught:
            bicycles.set_capacity(self.store, "sam", "IC1", DAY, spaces=0)
        self.assertEqual(caught.exception.code, "bike_capacity_below_bookings")

    def test_full_leg_refused_but_freed_segment_resold(self) -> None:
        self.reserve("ALP", "BRK")
        second_half = self.reserve("BRK", "CRD")
        self.assertEqual(second_half.status, "reserved")
        with self.assertRaises(RailoraError) as caught:
            self.reserve("ALP", "CRD")
        self.assertEqual(caught.exception.code, "bike_full")

    def test_cancel_releases_space_and_check_in_locks(self) -> None:
        cancelled_booking = self.reserve()
        self.move(cancelled_booking.reference, "cancelled")
        replacement = self.reserve()
        checked = self.move(replacement.reference, "checked_in")
        self.assertEqual(checked.status, "checked_in")
        with self.assertRaises(RailoraError):
            self.move(replacement.reference, "cancelled")

    def test_duplicate_ticket_refused(self) -> None:
        bike_ticket = self.sell()
        bicycles.reserve_bike(self.store, "sam", bike_ticket.reference, booked_on=DAY)
        bicycles.set_capacity(self.store, "sam", "IC1", DAY, spaces=2)
        with self.assertRaises(RailoraError) as caught:
            bicycles.reserve_bike(
                self.store, "sam", bike_ticket.reference, booked_on=DAY
            )
        self.assertEqual(caught.exception.code, "bike_duplicate")

    def test_report_and_full_services(self) -> None:
        self.reserve()
        fee_summary = bicycles.bike_report(self.store, DAY, DAY)
        self.assertEqual(fee_summary["live_fee_cents"], 300)
        full_list = bicycles.full_services(self.store, on_date=DAY)
        self.assertEqual(full_list["count"], 1)
        reservations = bicycles.list_reservations(self.store, service_code="IC1")
        self.assertEqual(len(reservations), 1)
        picture = bicycles.service_bike_summary(self.store, "IC1", DAY)
        self.assertEqual(picture["by_status"], {"reserved": 1})
        self.assertEqual(picture["live_fee_cents"], 300)

    def test_unset_capacity_and_no_show_release(self) -> None:
        self.assertIsNone(bicycles.capacity_of(self.store, "IC1", "2026-12-25"))
        absent_booking = self.reserve()
        self.move(absent_booking.reference, "no_show")
        freed = bicycles.capacity_view(self.store, "IC1", DAY)
        self.assertEqual(freed["live_reservations"], 0)
        again = self.reserve()
        self.assertEqual(again.fee_cents, bicycles.DEFAULT_FEE_CENTS)

    def test_leg_availability_counts_overlap_only(self) -> None:
        self.reserve("ALP", "BRK")
        first_leg = bicycles.leg_availability(self.store, "IC1", DAY, "ALP", "BRK")
        self.assertEqual(first_leg["free_on_leg"], 0)
        second_leg = bicycles.leg_availability(self.store, "IC1", DAY, "BRK", "CRD")
        self.assertEqual(second_leg["free_on_leg"], 1)
        through = bicycles.leg_availability(self.store, "IC1", DAY, "ALP", "CRD")
        self.assertEqual(through["taken_on_leg"], 1)


if __name__ == "__main__":
    unittest.main()
