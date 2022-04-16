"""Fare pricing, ticket capacity, refund ladder, freight capacity."""

from __future__ import annotations

import unittest
from datetime import datetime, timedelta, timezone

from railora import freight, tickets
from railora.errors import ConflictError, StateError
from railora_fixtures import DAY, TicketingTestCase, build_freight_service


class TicketFreightTests(TicketingTestCase):
    def test_zone_pricing_and_first_class(self) -> None:
        # ALP zone1 -> CRD zone2 = 2 zones: 500 + 2*300 = 1100; first = 1650.
        quote = tickets.quote(self.store, "STD", "ALP", "CRD")
        self.assertEqual(quote["zones"], 2)
        self.assertEqual(quote["price_cents"], 1100)
        first = tickets.quote(self.store, "STD", "ALP", "CRD", "first")
        self.assertEqual(first["price_cents"], 1650)

    def test_sell_until_full_then_refuse(self) -> None:
        first = self.sell()
        self.assertEqual(first.price_cents, 1100)
        self.assertEqual(first.status, "sold")
        self.sell(destination="BRK")
        self.assert_error_code("service_full", lambda: self.sell(destination="BRK"))

    def test_wrong_direction_and_unserved_stop(self) -> None:
        self.assert_error_code("wrong_direction", lambda: self.sell("CRD", "ALP"))

    def test_refund_ladder(self) -> None:
        self.assertEqual(tickets.refund_percent(72 * 60), 90)
        self.assertEqual(tickets.refund_percent(30 * 60), 75)
        self.assertEqual(tickets.refund_percent(5 * 60), 50)
        self.assertEqual(tickets.refund_percent(30), 0)
        ticket = self.sell()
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
            lambda: tickets.refund_ticket(
                self.store, "sam", ticket.reference, now=departure - timedelta(hours=72)
            ),
        )
        refunded = tickets.refund_ticket(
            self.store, "pat", ticket.reference, now=departure - timedelta(hours=72)
        )
        self.assertEqual(refunded.refund_cents, 18000)

    def test_freight_booking_capacity_and_lifecycle(self) -> None:
        build_freight_service(self.store, through_to_crd=True)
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
            lambda: freight.book_consignment(
                self.store,
                "sam",
                "FR1",
                DAY,
                "ALP",
                "CRD",
                commodity="steel",
                weight_kg=5000,
                rate_cents_per_kg=10,
            ),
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
