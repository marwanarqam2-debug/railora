"""Seat inventory: nested buckets, overbooking, denied boarding, yield."""

from __future__ import annotations

import unittest

from railora import inventory, ticket_changes, tickets, timetable
from railora_fixtures import DAY, TicketingTestCase


class InventoryTests(TicketingTestCase):
    seats = 10

    def set_inventory(self, **kwargs: object) -> dict[str, object]:
        return inventory.set_inventory(self.store, "sam", "IC1", DAY, **kwargs)  # type: ignore[arg-type]

    def bucket(self, code: str, rank: int, limit: int) -> dict[str, object]:
        return inventory.set_bucket(
            self.store, "sam", "IC1", DAY, code, rank=rank, booking_limit=limit
        )

    def sell_bucket(self, code: str) -> tickets.Ticket:
        return tickets.sell_ticket(
            self.store, "sam", "IC1", DAY, "STD", "ALP", "CRD", bucket_code=code
        )

    def test_capacity_defaults_to_formation_and_view_is_partial_before(self) -> None:
        before = inventory.inventory_view(self.store, "IC1", DAY)
        self.assertTrue(before["partial"])
        self.assertIsNone(before["capacity"])
        view = self.set_inventory()
        self.assertEqual((view["capacity"], view["available"], view["sold"]), (10, 10, 0))
        self.assertFalse(view["partial"])

    def test_capacity_below_sold_and_oversized_overbook_refused(self) -> None:
        self.sell()
        self.sell()
        with self.assert_error("capacity_below_sold"):
            self.set_inventory(capacity=1)
        with self.assert_error("overbook_too_large"):
            self.set_inventory(capacity=10, overbook_allowance=3)
        view = self.set_inventory(capacity=10, overbook_allowance=2)
        self.assertEqual(view["available"], 10)

    def test_freight_service_has_no_seat_inventory(self) -> None:
        timetable.create_service(self.store, "sam", "FR9", DAY, kind="freight")
        with self.assert_error("inventory_not_passenger"):
            inventory.set_inventory(self.store, "sam", "FR9", DAY, capacity=5)

    def test_bucket_rules(self) -> None:
        with self.assert_error("inventory_unset"):
            self.bucket("FULL", 1, 10)
        self.set_inventory(capacity=10, overbook_allowance=2)
        with self.assert_error("bucket_limit_above_capacity"):
            self.bucket("FULL", 1, 13)
        self.bucket("FULL", 1, 10)
        with self.assert_error("bucket_rank_taken"):
            self.bucket("FLEX", 1, 10)
        with self.assert_error("bucket_not_nested"):
            self.bucket("CHEAP", 2, 12)
        self.bucket("CHEAP", 3, 4)
        with self.assert_error("bucket_not_nested"):
            self.bucket("MID", 2, 3)
        self.bucket("MID", 2, 8)
        with self.assert_error("bucket_limit_above_capacity"):
            self.set_inventory(capacity=9)

    def test_nested_bucket_sales_and_refund_release(self) -> None:
        self.set_inventory(capacity=10, overbook_allowance=2)
        self.bucket("FULL", 1, 10)
        self.bucket("CHEAP", 2, 2)
        with self.assert_error("bucket_required"):
            self.sell()
        with self.assert_error("bucket_unknown"):
            self.sell_bucket("NOPE")
        cheap = [self.sell_bucket("CHEAP") for _ in range(2)]
        self.assertEqual(cheap[0].bucket_code, "CHEAP")
        with self.assert_error("bucket_full"):
            self.sell_bucket("CHEAP")
        full = self.sell_bucket("FULL")
        self.assertEqual(full.status, "sold")
        view = inventory.inventory_view(self.store, "IC1", DAY)
        buckets = {b["bucket"]: b for b in view["buckets"]}  # type: ignore[union-attr]
        self.assertEqual(buckets["CHEAP"]["remaining"], 0)
        self.assertEqual(buckets["FULL"]["nested_sold"], 3)
        ticket_changes.refund_ticket(self.store, "sam", cheap[0].reference)
        self.assertEqual(self.sell_bucket("CHEAP").status, "sold")

    def test_closed_inventory_and_bucket_refuse_sales(self) -> None:
        self.set_inventory(capacity=10)
        self.bucket("FULL", 1, 10)
        inventory.set_status(self.store, "sam", "IC1", DAY, status="closed", bucket_code="FULL")
        with self.assert_error("bucket_closed"):
            self.sell_bucket("FULL")
        with self.assert_error("bucket_unknown"):
            inventory.set_status(self.store, "sam", "IC1", DAY, status="open", bucket_code="NOPE")
        inventory.set_status(self.store, "sam", "IC1", DAY, status="open", bucket_code="FULL")
        inventory.set_status(self.store, "sam", "IC1", DAY, status="closed")
        with self.assert_error("inventory_closed"):
            self.sell_bucket("FULL")
        listed = inventory.list_inventory(self.store, status="closed")
        self.assertEqual(len(listed), 1)
        self.assertEqual(inventory.list_inventory(self.store, service_code="IC1"), listed)

    def test_overbook_beyond_formation_then_inventory_full(self) -> None:
        self.set_inventory(capacity=10, overbook_allowance=2)
        sold = [self.sell() for _ in range(12)]
        self.assertEqual(len(sold), 12)
        with self.assert_error("inventory_full"):
            self.sell()
        view = inventory.inventory_view(self.store, "IC1", DAY)
        self.assertEqual((view["oversold_by"], view["load_factor_percent"]), (2, 120))

    def test_bucket_sale_without_inventory_or_buckets_refused(self) -> None:
        with self.assert_error("inventory_unset"):
            self.sell_bucket("FULL")
        self.set_inventory(capacity=10)
        with self.assert_error("bucket_unknown"):
            self.sell_bucket("FULL")

    def test_denied_boarding_compensation(self) -> None:
        self.set_inventory(capacity=10, overbook_allowance=2)
        sold = [self.sell() for _ in range(11)]
        inventory.set_inventory(self.store, "sam", "IC1", DAY, travel_class="first", capacity=4)
        with self.assert_error("not_oversold"):
            inventory.record_denied_boarding(
                self.store, "lee", self.sell_first_class(), compensation_cents=100
            )
        with self.assert_error("segregation_of_duties"):
            inventory.record_denied_boarding(
                self.store, "sam", sold[0].reference, compensation_cents=6000
            )
        record = inventory.record_denied_boarding(
            self.store, "lee", sold[0].reference, compensation_cents=6000
        )
        self.assertEqual(record["compensation"], "60.00")
        with self.assert_error("denied_boarding_recorded"):
            inventory.record_denied_boarding(
                self.store, "lee", sold[0].reference, compensation_cents=100
            )
        with self.assert_error("ticket_not_found"):
            inventory.record_denied_boarding(self.store, "lee", "T00000000", compensation_cents=100)

    def sell_first_class(self) -> str:
        return tickets.sell_ticket(
            self.store, "sam", "IC1", DAY, "STD", "ALP", "CRD", travel_class="first"
        ).reference

    def test_yield_report(self) -> None:
        self.set_inventory(capacity=10, overbook_allowance=2)
        self.bucket("FULL", 1, 10)
        self.bucket("CHEAP", 2, 4)
        for _ in range(3):
            self.sell_bucket("CHEAP")
        self.sell_bucket("FULL")
        report = inventory.yield_report(self.store, DAY, DAY)
        self.assertEqual(report["capacity"], 10)
        self.assertEqual(report["sold"], 4)
        self.assertEqual(report["load_factor_percent"], 40)
        self.assertEqual(report["revenue_cents"], 4 * 1100)
        self.assertEqual(report["revenue_per_available_seat_cents"], 440)
        self.assertEqual(report["bucket_mix"], {"FULL": 1, "CHEAP": 3})
        empty = inventory.yield_report(self.store, "2027-01-01", "2027-01-31")
        self.assertIsNone(empty["load_factor_percent"])


if __name__ == "__main__":
    unittest.main()
