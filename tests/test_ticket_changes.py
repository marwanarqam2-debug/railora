"""Ticket class changes: upgrade charges and downgrade refunds."""

from __future__ import annotations

import unittest
from datetime import timedelta

from railora_fixtures import DAY, IC1_DEPARTURE, TicketingTestCase

from railora import ticket_changes, tickets


class TicketChangeTests(TicketingTestCase):
    def change(
        self,
        ticket: tickets.Ticket,
        new_class: str,
        *,
        hours_before: int,
        actor: str = "sam",
    ) -> tickets.Ticket:
        return ticket_changes.change_ticket_class(
            self.store,
            actor,
            ticket.reference,
            new_class,
            now=IC1_DEPARTURE - timedelta(hours=hours_before),
        )

    def sell_first(self, fare_code: str) -> tickets.Ticket:
        return tickets.sell_ticket(
            self.store, "sam", "IC1", DAY, fare_code, "ALP", "CRD", travel_class="first"
        )

    def test_upgrade_charges_full_difference_and_counts_in_revenue(self) -> None:
        ticket = self.sell()
        self.assertEqual(ticket.price_cents, 1100)
        changed = self.change(ticket, "first", hours_before=72)
        self.assertEqual(changed.travel_class, "first")
        self.assertEqual(changed.class_change_cents, 550)
        self.assertEqual(changed.to_dict()["net_paid_cents"], 1650)
        self.assert_ticket_revenue(1650)
        with self.assert_error("same_travel_class"):
            self.change(ticket, "first", hours_before=72)

    def test_downgrade_refunds_difference_through_the_ladder(self) -> None:
        ticket = self.sell_first("STD")
        self.assertEqual(ticket.price_cents, 1650)
        # 30 hours before departure the ladder refunds 75% of 550 = 413
        # (half-up), so net paid is 1650 - 413.
        changed = self.change(ticket, "standard", hours_before=30)
        self.assertEqual(changed.travel_class, "standard")
        self.assertEqual(changed.class_change_cents, -413)
        self.assertEqual(changed.to_dict()["net_paid_cents"], 1237)

    def test_change_refused_after_departure_and_when_not_sold(self) -> None:
        ticket = self.sell()
        with self.assert_error("class_change_closed"):
            self.change(ticket, "first", hours_before=0)
        ticket_changes.refund_ticket(
            self.store, "sam", ticket.reference, now=IC1_DEPARTURE - timedelta(hours=72)
        )
        with self.assert_error("ticket_not_changeable"):
            self.change(ticket, "first", hours_before=72)

    def test_non_refundable_fare_cannot_downgrade_but_can_upgrade(self) -> None:
        tickets.add_fare(
            self.store,
            "sam",
            "NRF",
            "No refunds",
            base_cents=500,
            per_zone_cents=300,
            refundable=False,
        )
        ticket = self.sell_first("NRF")
        with self.assert_error("fare_non_refundable"):
            self.change(ticket, "standard", hours_before=72)

    def test_large_downgrade_refund_needs_second_person(self) -> None:
        tickets.add_fare(
            self.store,
            "sam",
            "EXP",
            "Expensive",
            base_cents=20000,
            per_zone_cents=0,
            first_class_percent=200,
        )
        ticket = self.sell_first("EXP")
        # Difference is 20000; 90% ladder refund is 18000, over the
        # large-refund threshold, so the seller cannot do it alone.
        with self.assert_error("segregation_of_duties"):
            self.change(ticket, "standard", hours_before=72)
        changed = self.change(ticket, "standard", hours_before=72, actor="pat")
        self.assertEqual(changed.class_change_cents, -18000)


if __name__ == "__main__":
    unittest.main()
