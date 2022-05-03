"""Fare pricing, ticket capacity, refund ladder, freight capacity."""

from __future__ import annotations

import unittest
from datetime import datetime, timedelta, timezone

from railora import freight, scheduling, tickets
from railora.errors import ConflictError, StateError
from railora_fixtures import DAY, TicketingTestCase, build_freight_service


class TicketFreightTests(TicketingTestCase):
    def book_freight(
        self, *, weight_kg: int = 6000, commodity: str = "timber", rate: int = 12
    ) -> freight.Consignment:
        return freight.book_consignment(
            self.store,
            "sam",
            "FR1",
            DAY,
            "ALP",
            "CRD",
            commodity=commodity,
            weight_kg=weight_kg,
            rate_cents_per_kg=rate,
        )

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
        with self.assert_error("service_full"):
            self.sell(destination="BRK")

    def test_wrong_direction_and_unserved_stop(self) -> None:
        with self.assert_error("wrong_direction"):
            self.sell("CRD", "ALP")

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
        with self.assert_error("segregation_of_duties"):
            tickets.refund_ticket(
                self.store, "sam", ticket.reference, now=departure - timedelta(hours=72)
            )
        refunded = tickets.refund_ticket(
            self.store, "pat", ticket.reference, now=departure - timedelta(hours=72)
        )
        self.assertEqual(refunded.refund_cents, 18000)

    def test_freight_booking_capacity_and_lifecycle(self) -> None:
        build_freight_service(self.store, through_to_crd=True)
        consignment = self.book_freight()
        self.assertEqual(consignment.price_cents, 72000)
        with self.assert_error("freight_capacity_exceeded"):
            self.book_freight(weight_kg=5000, commodity="steel", rate=10)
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

    def test_freight_events_amend_and_report(self) -> None:
        build_freight_service(self.store, through_to_crd=True)
        consignment = self.book_freight(weight_kg=6000)
        # Growing to the full 10t wagon fits because the old 6t is replaced,
        # not double-counted; one more kilo does not.
        amended = freight.amend_weight(
            self.store, "pat", consignment.reference, 10000, note="reweighed"
        )
        self.assertEqual(amended.price_cents, 120000)
        with self.assert_error("freight_capacity_exceeded"):
            freight.amend_weight(self.store, "pat", consignment.reference, 10001)
        freight.transition_consignment(
            self.store, "sam", consignment.reference, "loaded", note="bay 2"
        )
        with self.assert_error("consignment_not_amendable"):
            freight.amend_weight(self.store, "pat", consignment.reference, 9000)
        events = freight.consignment_events(self.store, consignment.reference)
        self.assertEqual([event.status for event in events], ["booked", "amended", "loaded"])
        self.assertEqual(events[1].actor, "pat")
        self.assertIn("6000kg->10000kg", events[1].note)
        self.assertEqual(events[2].note, "bay 2")
        report = freight.freight_report(self.store, DAY, DAY)
        self.assertEqual(report["consignments"], 1)
        self.assertEqual(report["weight_kg"], 10000)
        self.assertEqual(report["revenue_cents"], 120000)
        self.assertEqual(report["groups"][0]["status"], "loaded")

    def test_freight_report_excludes_cancelled_revenue(self) -> None:
        build_freight_service(self.store, through_to_crd=True)
        kept = self.book_freight(weight_kg=1000)
        dropped = self.book_freight(weight_kg=2000, commodity="steel", rate=10)
        freight.transition_consignment(self.store, "sam", dropped.reference, "cancelled")
        report = freight.freight_report(self.store, DAY, DAY)
        self.assertEqual(report["consignments"], 2)
        self.assertEqual(report["weight_kg"], 3000)
        self.assertEqual(report["revenue_cents"], kept.price_cents)

    def test_freight_transition_refuses_impossible_service_state(self) -> None:
        build_freight_service(self.store, through_to_crd=True)
        consignment = self.book_freight(weight_kg=1000)
        scheduling.transition_service(self.store, "sam", "FR1", DAY, "completed")
        with self.assert_error("service_not_ready"):
            freight.transition_consignment(self.store, "sam", consignment.reference, "loaded")


if __name__ == "__main__":
    unittest.main()
