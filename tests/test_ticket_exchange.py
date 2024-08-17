"""Ticket exchange: fee window, departed guards, revenue, audit memory."""

from __future__ import annotations

import unittest
from datetime import timedelta

from railora import exchanges, stock, ticket_changes, tickets
from railora_fixtures import DAY, IC1_DEPARTURE, TicketingTestCase, build_service


class TicketExchangeTests(TicketingTestCase):
    def setUp(self) -> None:
        super().setUp()
        build_service(self.store, "IC2", dep="11:00", publish=True)
        stock.assign_unit(self.store, "sam", "IC2", DAY, "DMU1")

    def exchange(self, ticket: tickets.Ticket, *, hours_before: int) -> tickets.Ticket:
        return exchanges.exchange_ticket(
            self.store,
            "sam",
            ticket.reference,
            "IC2",
            DAY,
            now=IC1_DEPARTURE - timedelta(hours=hours_before),
        )

    def test_free_well_ahead_and_remembers_origin_service(self) -> None:
        moved = self.exchange(self.sell(), hours_before=72)
        self.assertEqual(moved.service_code, "IC2")
        self.assertEqual(moved.exchange_fee_cents, 0)
        self.assertEqual(moved.exchanged_from, f"IC1@{DAY}")
        self.assertEqual(moved.price_cents, 1100)

    def test_fee_inside_window_counts_in_revenue(self) -> None:
        moved = self.exchange(self.sell(), hours_before=10)
        self.assertEqual(moved.exchange_fee_cents, exchanges.EXCHANGE_FEE_CENTS)
        self.assertEqual(moved.to_dict()["exchange_fee"], "5.00")
        self.assert_ticket_revenue(1600)

    def test_non_refundable_always_pays_fee(self) -> None:
        tickets.add_fare(
            self.store,
            "sam",
            "SAVER",
            "Saver",
            base_cents=400,
            per_zone_cents=200,
            first_class_percent=150,
            refundable=False,
        )
        ticket = tickets.sell_ticket(
            self.store, "sam", "IC1", DAY, "SAVER", "ALP", "CRD"
        )
        moved = self.exchange(ticket, hours_before=200)
        self.assertEqual(moved.exchange_fee_cents, exchanges.EXCHANGE_FEE_CENTS)

    def test_same_service_and_departed_guards(self) -> None:
        guarded_ticket = self.sell()
        with self.assert_error("same_service"):
            exchanges.exchange_ticket(
                self.store,
                "sam",
                guarded_ticket.reference,
                "IC1",
                DAY,
                now=IC1_DEPARTURE - timedelta(hours=72),
            )
        with self.assert_error("exchange_closed"):
            self.exchange(guarded_ticket, hours_before=0)
        refunded = ticket_changes.refund_ticket(
            self.store,
            "sam",
            guarded_ticket.reference,
            now=IC1_DEPARTURE - timedelta(hours=72),
        )
        with self.assert_error("ticket_not_exchangeable"):
            self.exchange(refunded, hours_before=72)


if __name__ == "__main__":
    unittest.main()
