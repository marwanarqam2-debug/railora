"""Ticket check-in windows and season pass pricing, validity, refunds."""

from __future__ import annotations

import unittest
from datetime import date, timedelta

from railora import passes, ticket_changes
from railora_fixtures import DAY, IC1_DEPARTURE, TicketingTestCase


class CheckInPassTests(TicketingTestCase):
    seats = 1

    def test_check_in_window_and_seat_stays_sold(self) -> None:
        checked_ticket = self.sell()
        with self.assert_error("checkin_not_open"):
            ticket_changes.check_in_ticket(
                self.store,
                "sam",
                checked_ticket.reference,
                at=IC1_DEPARTURE - timedelta(minutes=181),
            )
        checked = ticket_changes.check_in_ticket(
            self.store,
            "pat",
            checked_ticket.reference,
            at=IC1_DEPARTURE - timedelta(minutes=30),
        )
        self.assertEqual(checked.status, "used")
        self.assertEqual(checked.checked_in_by, "pat")
        # The single seat stays occupied after check-in.
        with self.assert_error("service_full"):
            self.sell(destination="BRK")
        with self.assert_error("ticket_not_checkable"):
            ticket_changes.check_in_ticket(
                self.store, "sam", checked_ticket.reference, at=IC1_DEPARTURE
            )

    def test_check_in_closes_after_arrival_grace(self) -> None:
        ticket = self.sell(destination="BRK")
        # BRK arrival 09:15, grace to 09:45.
        with self.assert_error("checkin_closed"):
            ticket_changes.check_in_ticket(
                self.store,
                "sam",
                ticket.reference,
                at=IC1_DEPARTURE + timedelta(minutes=46),
            )
        checked = ticket_changes.check_in_ticket(
            self.store,
            "sam",
            ticket.reference,
            at=IC1_DEPARTURE + timedelta(minutes=45),
        )
        self.assertEqual(checked.status, "used")

    def test_season_pass_pricing_and_validity(self) -> None:
        # ALP-CRD single is 1100 cents; 30 days costs 24 singles.
        season = passes.sell_pass(
            self.store, "sam", "STD", "ALP", "CRD", valid_from=DAY, duration_days=30
        )
        self.assertEqual(season.price_cents, 1100 * 24)
        self.assertEqual(season.valid_to, "2027-01-22")
        self.assertEqual(season.duration_days, 30)
        ok = passes.validate_pass(
            self.store, season.reference, on_date=DAY, origin="CRD", destination="ALP"
        )
        self.assertTrue(ok["valid"])
        wrong_leg = passes.validate_pass(
            self.store, season.reference, on_date=DAY, origin="ALP", destination="BRK"
        )
        self.assertFalse(wrong_leg["valid"])
        self.assertTrue(wrong_leg["partial"])
        early = passes.validate_pass(
            self.store,
            season.reference,
            on_date="2026-12-23",
            origin="ALP",
            destination="CRD",
        )
        self.assertIn("not valid until 2022-12-24", early["reasons"])
        self.assertEqual(
            [p.reference for p in passes.list_passes(self.store, valid_on=DAY)],
            [season.reference],
        )
        self.assertEqual(passes.list_passes(self.store, valid_on="2027-02-01"), [])

    def test_season_pass_refund_rules(self) -> None:
        season = passes.sell_pass(
            self.store, "sam", "STD", "ALP", "BRK", valid_from=DAY, duration_days=7
        )
        # Single ALP-BRK is 800; a week is 8 singles = 6400.
        self.assertEqual(season.price_cents, 6400)
        # Before start: full refund, but large refunds need a second person.
        with self.assert_error("segregation_of_duties"):
            passes.refund_pass(
                self.store, "sam", season.reference, today=date(2026, 12, 23)
            )
        refunded = passes.refund_pass(
            self.store, "pat", season.reference, today=date(2026, 12, 23)
        )
        self.assertEqual(refunded.refund_cents, 6400)
        with self.assert_error("pass_not_refundable"):
            passes.refund_pass(
                self.store, "pat", season.reference, today=date(2026, 12, 23)
            )

    def test_season_pass_started_refund_is_pro_rata_minus_fee(self) -> None:
        season = passes.sell_pass(
            self.store, "sam", "STD", "ALP", "BRK", valid_from=DAY, duration_days=30
        )
        # Price 800*24=19200. On day 16 (2027-01-08) 15 days remain:
        # pro-rata 9600, minus 10% fee = 8640.
        refunded = passes.refund_pass(
            self.store, "pat", season.reference, today=date(2027, 1, 8)
        )
        self.assertEqual(refunded.refund_cents, 8640)

    def test_season_pass_rejects_bad_duration_and_leg(self) -> None:
        with self.assert_error("bad_duration"):
            passes.sell_pass(
                self.store, "sam", "STD", "ALP", "BRK", valid_from=DAY, duration_days=14
            )
        with self.assertRaises(Exception) as caught:
            passes.sell_pass(
                self.store, "sam", "STD", "ALP", "ALP", valid_from=DAY, duration_days=7
            )
        self.assertEqual(getattr(caught.exception, "code", ""), "validation_error")


if __name__ == "__main__":
    unittest.main()
