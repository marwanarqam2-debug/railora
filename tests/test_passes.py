"""Ticket check-in windows and season pass pricing, validity, refunds."""

from __future__ import annotations

import unittest
from datetime import date, datetime, timedelta, timezone

from railora import passes, stock, tickets
from railora_fixtures import DAY, RailoraTestCase, build_network, build_service

DEPARTURE = datetime(2026, 12, 24, 9, 0, tzinfo=timezone.utc)


class CheckInPassTests(RailoraTestCase):
    def setUp(self) -> None:
        super().setUp()
        build_network(self.store)
        build_service(self.store, "IC1", dep="09:00", publish=True)
        stock.add_unit(
            self.store,
            "sam",
            "DMU1",
            kind="dmu",
            power="diesel",
            home_station="ALP",
            seats=1,
        )
        stock.assign_unit(self.store, "sam", "IC1", DAY, "DMU1")
        tickets.add_fare(
            self.store,
            "sam",
            "STD",
            "Standard",
            base_cents=500,
            per_zone_cents=300,
            first_class_percent=150,
        )

    def test_check_in_window_and_seat_stays_sold(self) -> None:
        ticket = tickets.sell_ticket(self.store, "sam", "IC1", DAY, "STD", "ALP", "CRD")
        self.assert_error_code(
            "checkin_not_open",
            tickets.check_in_ticket,
            self.store,
            "sam",
            ticket.reference,
            now=DEPARTURE - timedelta(minutes=181),
        )
        checked = tickets.check_in_ticket(
            self.store, "pat", ticket.reference, now=DEPARTURE - timedelta(minutes=30)
        )
        self.assertEqual(checked.status, "used")
        self.assertEqual(checked.checked_in_by, "pat")
        # The single seat stays occupied after check-in.
        self.assert_error_code(
            "service_full",
            tickets.sell_ticket,
            self.store,
            "sam",
            "IC1",
            DAY,
            "STD",
            "ALP",
            "BRK",
        )
        self.assert_error_code(
            "ticket_not_checkable",
            tickets.check_in_ticket,
            self.store,
            "sam",
            ticket.reference,
            now=DEPARTURE,
        )

    def test_check_in_closes_after_arrival_grace(self) -> None:
        ticket = tickets.sell_ticket(self.store, "sam", "IC1", DAY, "STD", "ALP", "BRK")
        # BRK arrival 09:15, grace to 09:45.
        self.assert_error_code(
            "checkin_closed",
            tickets.check_in_ticket,
            self.store,
            "sam",
            ticket.reference,
            now=DEPARTURE + timedelta(minutes=46),
        )
        checked = tickets.check_in_ticket(
            self.store, "sam", ticket.reference, now=DEPARTURE + timedelta(minutes=45)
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
        self.assert_error_code(
            "segregation_of_duties",
            passes.refund_pass,
            self.store,
            "sam",
            season.reference,
            today=date(2026, 12, 23),
        )
        refunded = passes.refund_pass(self.store, "pat", season.reference, today=date(2026, 12, 23))
        self.assertEqual(refunded.refund_cents, 6400)
        self.assert_error_code(
            "pass_not_refundable",
            passes.refund_pass,
            self.store,
            "pat",
            season.reference,
            today=date(2026, 12, 23),
        )

    def test_season_pass_started_refund_is_pro_rata_minus_fee(self) -> None:
        season = passes.sell_pass(
            self.store, "sam", "STD", "ALP", "BRK", valid_from=DAY, duration_days=30
        )
        # Price 800*24=19200. On day 16 (2027-01-08) 15 days remain:
        # pro-rata 9600, minus 10% fee = 8640.
        refunded = passes.refund_pass(self.store, "pat", season.reference, today=date(2027, 1, 8))
        self.assertEqual(refunded.refund_cents, 8640)

    def test_season_pass_rejects_bad_duration_and_leg(self) -> None:
        self.assert_error_code(
            "bad_duration",
            passes.sell_pass,
            self.store,
            "sam",
            "STD",
            "ALP",
            "BRK",
            valid_from=DAY,
            duration_days=14,
        )
        with self.assertRaises(Exception) as caught:
            passes.sell_pass(
                self.store, "sam", "STD", "ALP", "ALP", valid_from=DAY, duration_days=7
            )
        self.assertEqual(getattr(caught.exception, "code", ""), "validation_error")


if __name__ == "__main__":
    unittest.main()
