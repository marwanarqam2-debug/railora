"""Waitlist: joining a full service, queue order, expiry, promotion."""

from __future__ import annotations

import unittest

from railora import ticket_changes, tickets, waitlist
from railora_fixtures import DAY, TicketingTestCase


class WaitlistTests(TicketingTestCase):
    def fill(self) -> list[tickets.Ticket]:
        return [self.sell(), self.sell()]

    def refund_and_promote(self, ticket: tickets.Ticket) -> dict[str, object]:
        ticket_changes.refund_ticket(self.store, "sam", ticket.reference)
        return waitlist.promote_available(self.store, "sam", "IC1", DAY, on_date=DAY)

    def join(
        self, passenger: str = "Jo Bloggs", **kwargs: object
    ) -> waitlist.WaitlistEntry:
        return waitlist.join_waitlist(
            self.store,
            "sam",
            "IC1",
            DAY,
            passenger,
            "STD",
            "ALP",
            "CRD",
            joined_on=DAY,
            **kwargs,  # type: ignore[arg-type]
        )

    def test_join_refused_while_seats_remain(self) -> None:
        with self.assert_error("service_not_full"):
            self.join()
        self.sell()
        with self.assert_error("service_not_full"):
            self.join()

    def test_join_freezes_quote_and_position(self) -> None:
        self.fill()
        first = self.join()
        second = self.join("Kim Park", travel_class="first")
        self.assertEqual((first.price_cents, first.position), (1100, 1))
        self.assertEqual((second.price_cents, second.position), (1650, 2))
        self.assertTrue(first.reference.startswith("W"))
        self.assertEqual(first.expires_on, DAY)
        listed = waitlist.list_entries(self.store, service_code="IC1", status="waiting")
        self.assertEqual([entry.position for entry in listed], [1, 2])

    def test_duplicate_live_entry_refused_case_insensitively(self) -> None:
        self.fill()
        self.join()
        with self.assert_error("waitlist_duplicate"):
            self.join("jo bloggs")
        # A different class is a different queue promise.
        self.assertEqual(self.join(travel_class="first").position, 2)

    def test_expiry_bounds_and_sweep(self) -> None:
        self.fill()
        with self.assert_error("validation_error"):
            self.join(expires_on="2026-12-25")
        entry = self.join(expires_on=DAY)
        result = waitlist.expire_entries(self.store, "sam", on_date=DAY)
        self.assertEqual(result["expired_count"], 0)
        result = waitlist.expire_entries(self.store, "sam", on_date="2026-12-25")
        self.assertEqual(result["expired"], [entry.reference])
        self.assertEqual(
            waitlist.get_entry(self.store, entry.reference).status, "expired"
        )
        with self.assert_error("waitlist_not_waiting"):
            waitlist.cancel_entry(self.store, "sam", entry.reference)

    def test_cancel_moves_queue_up(self) -> None:
        self.fill()
        first = self.join()
        second = self.join("Kim Park")
        cancelled = waitlist.cancel_entry(self.store, "sam", first.reference)
        self.assertEqual(cancelled.status, "cancelled")
        self.assertIsNone(cancelled.position)
        self.assertEqual(waitlist.get_entry(self.store, second.reference).position, 1)

    def test_promotion_fifo_after_refund(self) -> None:
        sold = self.fill()
        first = self.join()
        second = self.join("Kim Park")
        result = self.refund_and_promote(sold[0])
        self.assertEqual(result["promoted_count"], 1)
        self.assertEqual(result["still_waiting"], 1)
        promoted = result["promoted"][0]  # type: ignore[index]
        self.assertEqual(promoted["reference"], first.reference)
        self.assertEqual(promoted["quoted_cents"], promoted["charged_cents"])
        entry = waitlist.get_entry(self.store, first.reference)
        self.assertEqual(entry.status, "promoted")
        self.assertEqual(entry.promoted_ticket, promoted["ticket"])
        self.assertEqual(waitlist.get_entry(self.store, second.reference).position, 1)
        # No free seat remains, so a second sweep promotes nobody.
        again = waitlist.promote_available(self.store, "sam", "IC1", DAY, on_date=DAY)
        self.assertEqual(again["promoted_count"], 0)

    def test_promotion_expires_stale_entries_first(self) -> None:
        sold = self.fill()
        stale = self.join(expires_on=DAY)
        live = self.join("Kim Park")
        ticket_changes.refund_ticket(self.store, "sam", sold[0].reference)
        result = waitlist.promote_available(
            self.store, "sam", "IC1", DAY, on_date="2026-12-25"
        )
        # Both entries expired on the service date, so nobody promotes.
        self.assertEqual(result["promoted_count"], 0)
        self.assertEqual(
            waitlist.get_entry(self.store, stale.reference).status, "expired"
        )
        self.assertEqual(
            waitlist.get_entry(self.store, live.reference).status, "expired"
        )

    def test_report_conversion_and_partial(self) -> None:
        sold = self.fill()
        self.join()
        self.join("Kim Park")
        self.refund_and_promote(sold[0])
        conversion_report = waitlist.waitlist_report(self.store, DAY, DAY)
        self.assertEqual(conversion_report["entries"], 2)
        self.assertEqual(conversion_report["promoted"], 1)
        self.assertEqual(conversion_report["still_waiting"], 1)
        self.assertEqual(conversion_report["conversion_percent"], 50.0)
        self.assertTrue(conversion_report["partial"])


if __name__ == "__main__":
    unittest.main()
