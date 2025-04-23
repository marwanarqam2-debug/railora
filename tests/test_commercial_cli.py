"""Commercial dispatch through the CLI: fares, tickets, penalties, waitlist.

The commercial command group had domain coverage but no suite
driving its own dispatch table, so a renamed leaf or a swapped
argument would only surface for an operator. These tests walk
the group end to end on the ticketing stage.
"""

from __future__ import annotations

import unittest

from railora_fixtures import DAY, TicketingTestCase


class CommercialCliTests(TicketingTestCase):
    seats = 10

    def test_fare_add_list_and_quote(self) -> None:
        added = self.cli_ok("fare", "add", "ADV", "Advance", "--base", "4.00", "--per-zone", "2.50")
        self.assertEqual(added["code"], "ADV")
        self.assertEqual(added["base"], "4.00")
        self.assertEqual(added["per_zone"], "2.50")
        status, listed = self.run_cli("fare", "list")
        self.assertEqual(status, 0)
        assert isinstance(listed, list)
        self.assertEqual({row["code"] for row in listed}, {"STD", "ADV"})
        quote = self.cli_ok("fare", "quote", "STD", "ALP", "CRD")
        self.assertGreater(int(quote["price_cents"]), 0)  # type: ignore[arg-type]
        first = self.cli_ok("fare", "quote", "STD", "ALP", "CRD", "--class", "first")
        self.assertGreater(int(first["price_cents"]), int(quote["price_cents"]))  # type: ignore[arg-type]

    def test_fare_add_rejects_fractional_cents(self) -> None:
        status, payload = self.run_cli(
            "fare", "add", "BAD", "Bad", "--base", "4.005", "--per-zone", "2.50"
        )
        self.assertEqual(status, 2)
        self.assertEqual(payload, {})

    def test_ticket_sell_show_list_and_check_in(self) -> None:
        sold = self.cli_ok("ticket", "sell", "IC1", DAY, "STD", "ALP", "CRD")
        reference = str(sold["reference"])
        self.assertEqual(sold["status"], "sold")
        shown = self.cli_ok("ticket", "show", reference)
        self.assertEqual(shown["reference"], reference)
        status, listed = self.run_cli("ticket", "list", "IC1", DAY)
        self.assertEqual(status, 0)
        assert isinstance(listed, list)
        self.assertIn(reference, {row["reference"] for row in listed})
        # Check-in is windowed to the travel day; the CLI answers
        # with a typed refusal (exit 1) outside it, never a silent
        # acceptance of a ticket for another day.
        status, _payload = self.run_cli("ticket", "check-in", reference)
        self.assertEqual(status, 1)

    def test_ticket_sell_unknown_fare_is_a_negative_answer(self) -> None:
        status, _payload = self.run_cli("ticket", "sell", "IC1", DAY, "NOPE", "ALP", "CRD")
        self.assertEqual(status, 1)

    def test_penalty_issue_list_and_show(self) -> None:
        issued = self.cli_ok(
            "ticket",
            "penalty-issue",
            "IC1",
            DAY,
            "STD",
            "ALP",
            "CRD",
            "--station",
            "BRK",
            "--reason",
            "no_ticket",
            "--passenger",
            "pat",
        )
        reference = str(issued["reference"])
        shown = self.cli_ok("ticket", "penalty-show", reference)
        self.assertEqual(shown["reference"], reference)
        status, listed = self.run_cli("ticket", "penalty-list")
        self.assertEqual(status, 0)
        assert isinstance(listed, list)
        self.assertIn(reference, {row["reference"] for row in listed})
        report = self.cli_ok("ticket", "penalty-report", "--from", DAY, "--to", DAY)
        self.assertIsInstance(report, dict)


class CommercialWaitlistCliTests(TicketingTestCase):
    """Waitlist dispatch on a one-seat formation, sold out first."""

    seats = 1

    def test_waitlist_join_list_and_report(self) -> None:
        self.cli_ok("ticket", "sell", "IC1", DAY, "STD", "ALP", "CRD")
        joined = self.cli_ok(
            "ticket",
            "waitlist-join",
            "IC1",
            DAY,
            "STD",
            "ALP",
            "CRD",
            "--passenger",
            "pat",
            "--on",
            DAY,
        )
        reference = str(joined["reference"])
        shown = self.cli_ok("ticket", "waitlist-show", reference)
        self.assertEqual(shown["reference"], reference)
        status, listed = self.run_cli("ticket", "waitlist-list", "--service", "IC1")
        self.assertEqual(status, 0)
        assert isinstance(listed, list)
        self.assertIn(reference, {row["reference"] for row in listed})
        cancelled = self.cli_ok("ticket", "waitlist-cancel", reference)
        self.assertEqual(cancelled["status"], "cancelled")


if __name__ == "__main__":
    unittest.main()
