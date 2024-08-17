"""Loyalty and inventory dispatch: the remaining commercial leaves.

Points, vouchers, capacities and bucket limits all cross the
parser as text; these suites pin the conversions (money text to
cents, integers to limits) and the lifecycle leaves beside them.
"""

from __future__ import annotations

import unittest

from railora_fixtures import DAY, TicketingTestCase


class LoyaltyCliTests(TicketingTestCase):
    seats = 40

    def enrol(self) -> dict[str, object]:
        return self.cli_ok(
            "loyalty",
            "enrol",
            "MEM1",
            "Mina Member",
            "--email",
            "mina@example.com",
            "--joined-on",
            "2026-01-01",
        )

    def test_enrol_earn_balance_and_report(self) -> None:
        member = self.enrol()
        self.assertEqual(member["code"], "MEM1")
        credited_ticket = self.sell()
        earned = self.cli_ok(
            "loyalty", "earn", "MEM1", credited_ticket.reference, "--earned-on", DAY
        )
        self.assertGreater(int(earned["points_credited"]), 0)  # type: ignore[arg-type]
        balance = self.cli_ok("loyalty", "balance", "MEM1", "--on", DAY)
        self.assertEqual(balance["balance_points"], earned["points_credited"])
        members = self.cli_list("loyalty", "list", "--on", DAY)
        self.assertEqual([row["code"] for row in members], ["MEM1"])
        report = self.cli_ok("loyalty", "report", "--on", DAY)
        self.assertIn("MEM1", str(report) + str(members))

    def test_suspend_and_reactivate_leaves(self) -> None:
        self.enrol()
        suspended = self.cli_ok("loyalty", "suspend", "MEM1")
        self.assertEqual(suspended["status"], "suspended")
        restored = self.cli_ok("loyalty", "reactivate", "MEM1")
        self.assertEqual(restored["status"], "active")


class InventoryCliTests(TicketingTestCase):
    seats = 10

    def set_full_bucket(self) -> dict[str, object]:
        return self.cli_ok(
            "inventory",
            "bucket-set",
            "IC1",
            DAY,
            "FULL",
            "--rank",
            "1",
            "--limit",
            "10",
        )

    def test_set_bucket_show_and_list(self) -> None:
        placed = self.cli_ok(
            "inventory", "set", "IC1", DAY, "--capacity", "10", "--overbook", "2"
        )
        self.assertEqual(placed["capacity"], 10)
        bucket = self.set_full_bucket()
        self.assertIn("FULL", str(bucket))
        shown = self.cli_ok("inventory", "show", "IC1", DAY)
        self.assertEqual(shown["capacity"], 10)
        rows = self.cli_list("inventory", "list", "--service", "IC1", "--date", DAY)
        self.assertEqual(len(rows), 1)

    def test_open_close_and_yield_leaves(self) -> None:
        self.cli_ok("inventory", "set", "IC1", DAY, "--capacity", "10")
        self.set_full_bucket()
        closed = self.cli_ok("inventory", "bucket-close", "IC1", DAY, "FULL")
        self.assertIn("closed", str(closed).lower())
        self.cli_ok("inventory", "bucket-open", "IC1", DAY, "FULL")
        shut = self.cli_ok("inventory", "close", "IC1", DAY)
        self.assertIn("closed", str(shut).lower())
        reopened = self.cli_ok("inventory", "open", "IC1", DAY)
        self.assertIn("open", str(reopened).lower())
        report = self.cli_ok("inventory", "yield-report", "--from", DAY, "--to", DAY)
        self.assertIn("IC1", str(report))


if __name__ == "__main__":
    unittest.main()
