"""Catering dispatch: menu, order lifecycle, manifest and reports.

The domain suite judges the rules; this suite judges that every
leaf reaches them with the arguments the parser declared --
prices as money text, quantities as integers, dates as dates.
"""

from __future__ import annotations

import unittest

from railora_fixtures import DAY, TicketingTestCase


class CateringCliTests(TicketingTestCase):
    seats = 10

    def stock_menu(self) -> None:
        tea = self.cli_ok(
            "catering",
            "item-add",
            "TEA",
            "Tea",
            "--category",
            "drink",
            "--price",
            "2.50",
        )
        self.assertEqual(tea["price_cents"], 250)
        self.cli_ok(
            "catering",
            "item-add",
            "SAND",
            "Cheese sandwich",
            "--category",
            "food",
            "--price",
            "5.50",
        )

    def place_stocked_order(self) -> str:
        self.stock_menu()
        sold_ticket = self.sell()
        placed = self.cli_ok(
            "catering", "order-place", sold_ticket.reference, "--placed-on", DAY
        )
        reference = str(placed["reference"])
        self.cli_ok("catering", "line-add", reference, "TEA", "--qty", "2")
        detail = self.cli_ok("catering", "line-add", reference, "SAND")
        self.assertEqual(detail["total_cents"], 2 * 250 + 550)
        return reference

    def test_menu_leaves_and_reprice(self) -> None:
        self.stock_menu()
        drinks = self.cli_list("catering", "item-list", "--category", "drink")
        self.assertEqual([item["code"] for item in drinks], ["TEA"])
        repriced = self.cli_ok("catering", "item-reprice", "TEA", "--price", "3.00")
        self.assertEqual(repriced["price_cents"], 300)
        self.cli_ok("catering", "item-deactivate", "SAND")
        active = self.cli_list("catering", "item-list", "--active-only")
        self.assertEqual([item["code"] for item in active], ["TEA"])
        self.cli_ok("catering", "item-activate", "SAND")
        self.assertEqual(len(self.cli_list("catering", "item-list")), 2)

    def test_order_lifecycle_and_manifest(self) -> None:
        reference = self.place_stocked_order()
        trimmed = self.cli_ok("catering", "line-remove", reference, "SAND")
        self.assertEqual(trimmed["total_cents"], 500)
        self.cli_ok("catering", "line-add", reference, "SAND")
        shown = self.cli_ok("catering", "order-show", reference)
        self.assertEqual(shown["status"], "placed")
        manifest = self.cli_partial("catering", "manifest", "IC1", DAY)
        self.assertEqual(manifest["load"], {"SAND": 1, "TEA": 2})
        self.assertTrue(manifest["partial"])
        self.cli_ok("catering", "order-prepare", reference)
        delivered = self.cli_ok("catering", "order-deliver", reference)
        self.assertEqual(delivered["status"], "delivered")
        orders = self.cli_list(
            "catering",
            "order-list",
            "--service",
            "IC1",
            "--date",
            DAY,
            "--status",
            "delivered",
        )
        self.assertEqual([order["reference"] for order in orders], [reference])

    def test_cancel_and_reporting_leaves(self) -> None:
        order_ref = self.place_stocked_order()
        cancelled = self.cli_ok("catering", "order-cancel", order_ref)
        self.assertEqual(cancelled["status"], "cancelled")
        report = self.cli_ok("catering", "report", "--from", DAY, "--to", DAY)
        self.assertIn("cancelled", str(report))
        popular = self.cli_ok("catering", "popular", "--limit", "5", "--on", DAY)
        self.assertEqual(popular["items"], [])


if __name__ == "__main__":
    unittest.main()
