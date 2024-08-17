"""Seat inventory: nested buckets, overbooking, denied boarding, yield."""

from __future__ import annotations

import unittest

from railora import inventory, inventory_reports, ticket_changes, tickets, timetable
from railora_fixtures import DAY, TicketingTestCase


class InventoryTests(TicketingTestCase):
    seats = 10

    def set_inventory(self, **kwargs: object) -> dict[str, object]:
        return inventory.set_inventory(self.store, "sam", "IC1", DAY, **kwargs)  # type: ignore[arg-type]

    def bucket(self, code: str, rank: int, limit: int) -> dict[str, object]:
        return inventory.set_bucket(
            self.store, "sam", "IC1", DAY, code, rank=rank, booking_limit=limit
        )

    def overbooked(self) -> dict[str, object]:
        return self.set_inventory(capacity=10, overbook_allowance=2)

    def full_bucket(self) -> dict[str, object]:
        return self.bucket("FULL", 1, 10)

    def denied(
        self, reference: str, cents: int, actor: str = "lee"
    ) -> dict[str, object]:
        return inventory.record_denied_boarding(
            self.store, actor, reference, compensation_cents=cents
        )

    def sell_full(self) -> tickets.Ticket:
        return self.sell_bucket("FULL")

    def sell_bucket(self, code: str, travel_class: str = "standard") -> tickets.Ticket:
        return tickets.sell_ticket(
            self.store,
            "sam",
            "IC1",
            DAY,
            "STD",
            "ALP",
            "CRD",
            bucket_code=code or None,
            travel_class=travel_class,
        )

    def test_capacity_defaults_to_formation_and_view_is_partial_before(self) -> None:
        before = inventory.inventory_view(self.store, "IC1", DAY)
        self.assertEqual(before["partial"], True)
        self.assertIsNone(before["capacity"])
        view = self.set_inventory()
        self.assertEqual(
            (view["capacity"], view["available"], view["sold"]), (10, 10, 0)
        )
        self.assertFalse(view["partial"])

    def test_capacity_below_sold_and_oversized_overbook_refused(self) -> None:
        self.sell()
        self.sell()
        with self.assert_error("capacity_below_sold"):
            self.set_inventory(capacity=1)
        with self.assert_error("overbook_too_large"):
            self.set_inventory(capacity=10, overbook_allowance=3)
        view = self.overbooked()
        self.assertEqual(view["available"], 10)

    def test_freight_service_has_no_seat_inventory(self) -> None:
        timetable.create_service(self.store, "sam", "FR9", DAY, kind="freight")
        with self.assert_error("inventory_not_passenger"):
            inventory.set_inventory(self.store, "sam", "FR9", DAY, capacity=5)

    def test_bucket_rules(self) -> None:
        with self.assert_error("inventory_unset"):
            self.full_bucket()
        self.overbooked()
        with self.assert_error("bucket_limit_above_capacity"):
            self.bucket("FULL", 1, 13)
        self.full_bucket()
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
        self.overbooked()
        self.full_bucket()
        self.bucket("CHEAP", 2, 2)
        with self.assert_error("bucket_required"):
            self.sell()
        with self.assert_error("bucket_unknown"):
            self.sell_bucket("NOPE")
        cheap = [self.sell_bucket("CHEAP") for _ in range(2)]
        self.assertEqual(cheap[0].bucket_code, "CHEAP")
        with self.assert_error("bucket_full"):
            self.sell_bucket("CHEAP")
        full = self.sell_full()
        self.assertEqual(full.status, "sold")
        view = inventory.inventory_view(self.store, "IC1", DAY)
        buckets = {b["bucket"]: b for b in view["buckets"]}  # type: ignore[union-attr]
        self.assertEqual(buckets["CHEAP"]["remaining"], 0)
        self.assertEqual(buckets["FULL"]["nested_sold"], 3)
        ticket_changes.refund_ticket(self.store, "sam", cheap[0].reference)
        self.assertEqual(self.sell_bucket("CHEAP").status, "sold")

    def test_closed_inventory_and_bucket_refuse_sales(self) -> None:
        self.set_inventory(capacity=10)
        self.full_bucket()
        inventory.set_status(
            self.store, "sam", "IC1", DAY, status="closed", bucket_code="FULL"
        )
        with self.assert_error("bucket_closed"):
            self.sell_full()
        with self.assert_error("bucket_unknown"):
            inventory.set_status(
                self.store, "sam", "IC1", DAY, status="open", bucket_code="NOPE"
            )
        inventory.set_status(
            self.store, "sam", "IC1", DAY, status="open", bucket_code="FULL"
        )
        inventory.set_status(self.store, "sam", "IC1", DAY, status="closed")
        with self.assert_error("inventory_closed"):
            self.sell_full()
        listed = inventory_reports.list_inventory(self.store, status="closed")
        self.assertEqual(len(listed), 1)
        self.assertEqual(
            inventory_reports.list_inventory(self.store, service_code="IC1"), listed
        )

    def test_overbook_beyond_formation_then_inventory_full(self) -> None:
        self.overbooked()
        sold = [self.sell() for _ in range(12)]
        self.assertEqual(len(sold), 12)
        with self.assert_error("inventory_full"):
            self.sell()
        oversold_view = inventory.inventory_view(self.store, "IC1", DAY)
        self.assertEqual(
            (oversold_view["oversold_by"], oversold_view["load_factor_percent"]),
            (2, 120),
        )

    def test_bucket_sale_without_inventory_or_buckets_refused(self) -> None:
        with self.assert_error("inventory_unset"):
            self.sell_full()
        self.set_inventory(capacity=10)
        with self.assert_error("bucket_unknown"):
            self.sell_full()

    def test_denied_boarding_compensation(self) -> None:
        self.overbooked()
        sold = [self.sell() for _ in range(11)]
        inventory.set_inventory(
            self.store, "sam", "IC1", DAY, travel_class="first", capacity=4
        )
        with self.assert_error("not_oversold"):
            self.denied(self.sell_first_class(), 100)
        with self.assert_error("segregation_of_duties"):
            self.denied(sold[0].reference, 6000, actor="sam")
        record = self.denied(sold[0].reference, 6000)
        self.assertEqual(record["compensation"], "60.00")
        with self.assert_error("denied_boarding_recorded"):
            self.denied(sold[0].reference, 100)
        with self.assert_error("ticket_not_found"):
            inventory.record_denied_boarding(
                self.store, "lee", "T00000000", compensation_cents=100
            )

    def sell_first_class(self) -> str:
        return self.sell_bucket("", travel_class="first").reference

    def test_yield_report(self) -> None:
        self.overbooked()
        self.full_bucket()
        self.bucket("CHEAP", 2, 4)
        for _ in range(3):
            self.assertEqual(self.sell_bucket("CHEAP").bucket_code, "CHEAP")
        self.sell_full()
        report = inventory_reports.yield_report(self.store, DAY, DAY)
        self.assertEqual(report["capacity"], 10)
        self.assertEqual(report["sold"], 4)
        self.assertEqual(report["load_factor_percent"], 40)
        self.assertEqual(report["revenue_cents"], 4 * 1100)
        self.assertEqual(report["revenue_per_available_seat_cents"], 440)
        self.assertEqual(report["bucket_mix"], {"FULL": 1, "CHEAP": 3})
        empty = inventory_reports.yield_report(self.store, "2027-01-01", "2027-01-31")
        self.assertIsNone(empty["load_factor_percent"])


if __name__ == "__main__":
    unittest.main()
