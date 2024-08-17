"""Onboard catering menu, orders, manifest and reporting."""

from __future__ import annotations

import unittest

from railora import catering, ticket_changes
from railora.errors import RailoraError
from railora_fixtures import DAY, TicketingTestCase


class CateringTests(TicketingTestCase):
    seats = 10

    def setUp(self) -> None:
        super().setUp()
        catering.add_item(
            self.store, "sam", "TEA", "Tea", category="drink", price_cents=250
        )
        catering.add_item(
            self.store,
            "sam",
            "SAND",
            "Cheese sandwich",
            category="food",
            price_cents=550,
        )

    def order(self) -> catering.CateringOrder:
        return catering.place_order(
            self.store, "sam", self.sell().reference, placed_on=DAY
        )

    def move(
        self, order: catering.CateringOrder, status: str
    ) -> catering.CateringOrder:
        return catering.transition_order(
            self.store, "sam", order.reference, status=status
        )

    def stocked_order(self) -> catering.CateringOrder:
        placed = self.order()
        catering.add_line(self.store, "sam", placed.reference, "TEA", qty=2)
        catering.add_line(self.store, "sam", placed.reference, "SAND")
        return placed

    def test_menu_duplicate_and_inactive_item_refused(self) -> None:
        with self.assertRaises(RailoraError) as caught:
            catering.add_item(
                self.store, "sam", "TEA", "Tea again", category="drink", price_cents=300
            )
        self.assertEqual(caught.exception.code, "catering_item_exists")
        catering.set_item_active(self.store, "sam", "TEA", active=False)
        placed = self.order()
        with self.assertRaises(RailoraError) as caught:
            catering.add_line(self.store, "sam", placed.reference, "TEA")
        self.assertEqual(caught.exception.code, "catering_item_inactive")
        drinks = catering.list_items(self.store, category="drink", active_only=True)
        self.assertEqual(drinks, [])

    def test_order_lines_merge_and_total_derived(self) -> None:
        merged_order = self.stocked_order()
        detail = catering.add_line(self.store, "sam", merged_order.reference, "TEA")
        self.assertEqual(detail["total_cents"], 3 * 250 + 550)
        self.assertEqual(detail["item_count"], 4)
        trimmed = catering.remove_line(
            self.store, "sam", merged_order.reference, "SAND"
        )
        self.assertEqual(trimmed["total_cents"], 750)

    def test_line_price_frozen_against_reprice(self) -> None:
        frozen_order = self.stocked_order()
        catering.reprice_item(self.store, "pat", "TEA", price_cents=400)
        detail = catering.order_detail(self.store, frozen_order.reference)
        self.assertEqual(detail["total_cents"], 1050)
        fresh_order = self.order()
        repriced = catering.add_line(self.store, "sam", fresh_order.reference, "TEA")
        self.assertEqual(repriced["total_cents"], 400)

    def test_order_lifecycle_and_empty_prepare_refused(self) -> None:
        empty = self.order()
        with self.assertRaises(RailoraError) as caught:
            self.move(empty, "prepared")
        self.assertEqual(caught.exception.code, "catering_order_empty")
        lifecycle_order = self.stocked_order()
        with self.assertRaises(RailoraError):
            self.move(lifecycle_order, "delivered")
        self.move(lifecycle_order, "prepared")
        with self.assertRaises(RailoraError) as caught:
            catering.add_line(self.store, "sam", lifecycle_order.reference, "TEA")
        self.assertEqual(caught.exception.code, "catering_order_locked")
        delivered = self.move(lifecycle_order, "delivered")
        self.assertEqual(delivered.status, "delivered")

    def test_refunded_ticket_and_late_order_refused(self) -> None:
        refunded = self.sell()
        ticket_changes.refund_ticket(self.store, "sam", refunded.reference)
        with self.assertRaises(RailoraError) as caught:
            catering.place_order(self.store, "sam", refunded.reference, placed_on=DAY)
        self.assertEqual(caught.exception.code, "catering_ticket_refunded")
        with self.assertRaises(RailoraError):
            catering.place_order(
                self.store, "sam", self.sell().reference, placed_on="2026-12-25"
            )

    def test_manifest_report_and_popular(self) -> None:
        served_order = self.stocked_order()
        self.move(served_order, "prepared")
        self.move(served_order, "delivered")
        cancelled = self.stocked_order()
        self.move(cancelled, "cancelled")
        manifest = catering.service_manifest(self.store, "IC1", DAY)
        self.assertEqual(manifest["orders"], 1)
        self.assertEqual(manifest["load"], {"SAND": 1, "TEA": 2})
        summary = catering.catering_report(self.store, DAY, DAY)
        self.assertEqual(summary["delivered_cents"], 1050)
        popular = catering.popular_items(self.store, on_date=DAY)
        self.assertEqual(popular["items"][0]["item"], "TEA")  # type: ignore[index]
        listed = catering.list_orders(self.store, status="delivered")
        self.assertEqual(len(listed), 1)


if __name__ == "__main__":
    unittest.main()
