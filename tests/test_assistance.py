"""Passenger assistance booking lifecycle and station day list."""

from __future__ import annotations

import unittest

from railora import assistance, assistance_reports, ticket_changes
from railora.errors import RailoraError
from railora_fixtures import DAY, TicketingTestCase


class AssistanceTests(TicketingTestCase):
    seats = 10

    def request(self, **overrides: object) -> assistance.AssistanceBooking:
        request_options: dict[str, object] = {
            "passenger_name": "Mina Member",
            "from_station": "ALP",
            "to_station": "CRD",
            "requested_on": DAY,
        }
        request_options.update(overrides)
        return assistance.request_assistance(
            self.store,
            "sam",
            self.sell().reference,
            "ramp",
            **request_options,  # type: ignore[arg-type]
        )

    def book(
        self, reference: str, kind: str, to_station: str = "BRK"
    ) -> assistance.AssistanceBooking:
        return assistance.request_assistance(
            self.store,
            "sam",
            reference,
            kind,
            passenger_name="Mina Member",
            from_station="ALP",
            to_station=to_station,
            requested_on=DAY,
        )

    def test_request_and_confirm_assigns_staff(self) -> None:
        booking = self.request()
        self.assertEqual(booking.status, "requested")
        self.assertTrue(booking.reference.startswith("A"))
        with self.assertRaises(RailoraError):
            assistance.transition_booking(
                self.store, "pat", booking.reference, status="confirmed"
            )
        confirmed = assistance.transition_booking(
            self.store,
            "pat",
            booking.reference,
            status="confirmed",
            staff="Platform team 2",
        )
        self.assertEqual(confirmed.assigned_staff, "Platform team 2")
        completed = assistance.transition_booking(
            self.store, "pat", booking.reference, status="completed"
        )
        self.assertEqual(completed.completed_by, "pat")

    def test_stations_must_be_on_leg_in_travel_direction(self) -> None:
        with self.assertRaises(RailoraError):
            self.request(from_station="CRD", to_station="ALP")
        short = self.sell("ALP", "BRK")
        with self.assertRaises(RailoraError):
            self.book(short.reference, "guidance", "CRD")

    def test_duplicate_live_kind_and_refunded_ticket_refused(self) -> None:
        held_ticket = self.sell()
        self.book(held_ticket.reference, "luggage", "BRK")
        with self.assertRaises(RailoraError) as caught:
            self.book(held_ticket.reference, "luggage", "BRK")
        self.assertEqual(caught.exception.code, "assistance_duplicate")
        refunded = self.sell()
        ticket_changes.refund_ticket(self.store, "sam", refunded.reference)
        with self.assertRaises(RailoraError) as caught:
            self.book(refunded.reference, "ramp", "CRD")
        self.assertEqual(caught.exception.code, "assistance_ticket_refunded")

    def test_station_day_list_and_pending(self) -> None:
        self.request()
        alp_list = assistance.station_day_list(self.store, "ALP", DAY)
        self.assertEqual(len(alp_list["boardings"]), 1)  # type: ignore[arg-type]
        self.assertEqual(alp_list["unconfirmed"], 1)
        crd_list = assistance.station_day_list(self.store, "CRD", DAY)
        self.assertEqual(len(crd_list["alightings"]), 1)  # type: ignore[arg-type]
        pending = assistance_reports.upcoming_unconfirmed(self.store, on_date=DAY)
        self.assertEqual(pending["count"], 1)

    def test_report_completion_rate(self) -> None:
        served = self.request()
        assistance.transition_booking(
            self.store,
            "pat",
            served.reference,
            status="confirmed",
            staff="Sam",
        )
        assistance.transition_booking(
            self.store, "pat", served.reference, status="completed"
        )
        summary = assistance_reports.assistance_report(self.store, DAY, DAY)
        self.assertEqual(summary["completed"], 1)
        self.assertEqual(summary["completion_rate_percent"], 100.0)
        listed = assistance.list_bookings(self.store, status="completed")
        self.assertEqual(len(listed), 1)


if __name__ == "__main__":
    unittest.main()
