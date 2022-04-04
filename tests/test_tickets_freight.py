"""Fare pricing, ticket capacity, refund ladder, freight capacity."""

from __future__ import annotations

import unittest
from datetime import datetime, timedelta, timezone

from railora import freight, stock, tickets, timetable
from railora.errors import ConflictError, StateError
from railora.values import parse_clock
from railora_fixtures import DAY, RailoraTestCase, build_network, build_service


class TicketFreightTests(RailoraTestCase):
    def setUp(self) -> None:
        super().setUp()
        build_network(self.store)
        build_service(self.store, "IC1", dep="09:00", publish=True)
        stock.add_unit(
            self.store, "sam", "DMU1", kind="dmu", power="diesel", home_station="ALP", seats=2
        )
        stock.assign_unit(self.store, "sam", "IC1", DAY, "DMU1")
        tickets.add_fare(
            self.store,
            "sam",
            "STD",
            "Standard",
            base_cents=500,
            per_zone_cents=300,
            first_class_percent=150,
        )

    def test_zone_pricing_and_first_class(self) -> None:
        # ALP zone1 -> CRD zone2 = 2 zones: 500 + 2*300 = 1100; first = 1650.
        quote = tickets.quote(self.store, "STD", "ALP", "CRD")
        self.assertEqual(quote["zones"], 2)
        self.assertEqual(quote["price_cents"], 1100)
        first = tickets.quote(self.store, "STD", "ALP", "CRD", "first")
        self.assertEqual(first["price_cents"], 1650)

    def test_sell_until_full_then_refuse(self) -> None:
        first = tickets.sell_ticket(self.store, "sam", "IC1", DAY, "STD", "ALP", "CRD")
        self.assertEqual(first.price_cents, 1100)
        self.assertEqual(first.status, "sold")
        tickets.sell_ticket(self.store, "sam", "IC1", DAY, "STD", "ALP", "BRK")
        self.assert_error_code(
            "service_full",
            tickets.sell_ticket,
            self.store,
            "sam",
            "IC1",
            DAY,
            "STD",
            "ALP",
            "CRD",
        )

    def test_wrong_direction_and_unserved_stop(self) -> None:
        self.assert_error_code(
            "wrong_direction",
            tickets.sell_ticket,
            self.store,
            "sam",
            "IC1",
            DAY,
            "STD",
            "CRD",
            "ALP",
        )

    def test_refund_ladder(self) -> None:
        self.assertEqual(tickets.refund_percent(72 * 60), 90)
        self.assertEqual(tickets.refund_percent(30 * 60), 75)
        self.assertEqual(tickets.refund_percent(5 * 60), 50)
        self.assertEqual(tickets.refund_percent(30), 0)
        ticket = tickets.sell_ticket(self.store, "sam", "IC1", DAY, "STD", "ALP", "CRD")
        departure = datetime(2026, 12, 24, 9, 0, tzinfo=timezone.utc)
        refunded = tickets.refund_ticket(
            self.store, "sam", ticket.reference, now=departure - timedelta(hours=72)
        )
        self.assertEqual(refunded.refund_cents, 990)
        self.assertEqual(refunded.status, "refunded")
        with self.assertRaises(StateError):
            tickets.refund_ticket(self.store, "sam", ticket.reference)

    def test_large_refund_needs_second_person(self) -> None:
        tickets.add_fare(self.store, "sam", "EXP", "Expensive", base_cents=20000, per_zone_cents=0)
        ticket = tickets.sell_ticket(self.store, "sam", "IC1", DAY, "EXP", "ALP", "CRD")
        departure = datetime(2026, 12, 24, 9, 0, tzinfo=timezone.utc)
        self.assert_error_code(
            "segregation_of_duties",
            tickets.refund_ticket,
            self.store,
            "sam",
            ticket.reference,
            now=departure - timedelta(hours=72),
        )
        refunded = tickets.refund_ticket(
            self.store, "pat", ticket.reference, now=departure - timedelta(hours=72)
        )
        self.assertEqual(refunded.refund_cents, 18000)

    def build_freight(self) -> None:
        timetable.create_service(self.store, "sam", "FR1", DAY, kind="freight")
        timetable.add_stop(self.store, "sam", "FR1", DAY, "ALP", departure_min=parse_clock("20:00"))
        timetable.add_stop(
            self.store,
            "sam",
            "FR1",
            DAY,
            "BRK",
            arrival_min=parse_clock("20:20"),
            departure_min=parse_clock("20:30"),
        )
        timetable.add_stop(self.store, "sam", "FR1", DAY, "CRD", arrival_min=parse_clock("20:50"))
        timetable.transition_service(self.store, "sam", "FR1", DAY, "published")
        stock.add_unit(
            self.store,
            "sam",
            "WAG1",
            kind="wagon",
            power="none",
            home_station="ALP",
            capacity_kg=10000,
        )
        stock.assign_unit(self.store, "sam", "FR1", DAY, "WAG1")

    def test_freight_booking_capacity_and_lifecycle(self) -> None:
        self.build_freight()
        consignment = freight.book_consignment(
            self.store,
            "sam",
            "FR1",
            DAY,
            "ALP",
            "CRD",
            commodity="timber",
            weight_kg=6000,
            rate_cents_per_kg=12,
        )
        self.assertEqual(consignment.price_cents, 72000)
        self.assert_error_code(
            "freight_capacity_exceeded",
            freight.book_consignment,
            self.store,
            "sam",
            "FR1",
            DAY,
            "ALP",
            "CRD",
            commodity="steel",
            weight_kg=5000,
            rate_cents_per_kg=10,
        )
        with self.assertRaises(StateError):
            freight.transition_consignment(self.store, "sam", consignment.reference, "delivered")
        for target in ("loaded", "in_transit", "delivered"):
            consignment = freight.transition_consignment(
                self.store, "sam", consignment.reference, target
            )
        self.assertEqual(consignment.status, "delivered")

    def test_freight_on_passenger_service_refused(self) -> None:
        with self.assertRaises(ConflictError):
            freight.book_consignment(
                self.store,
                "sam",
                "IC1",
                DAY,
                "ALP",
                "CRD",
                commodity="timber",
                weight_kg=10,
                rate_cents_per_kg=1,
            )


if __name__ == "__main__":
    unittest.main()
