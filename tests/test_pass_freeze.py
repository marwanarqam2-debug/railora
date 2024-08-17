"""Season pass freeze and extension: validity shifts, pricing, refunds."""

from __future__ import annotations

import unittest
from datetime import date

from railora import pass_changes, passes
from railora_fixtures import DAY, TicketingTestCase


class PassFreezeExtendTests(TicketingTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.season = self.sell30()

    def sell30(self) -> passes.SeasonPass:
        # ALP-BRK single 800; 30 days = 24 singles = 19200, to 2027-01-22.
        return passes.sell_pass(
            self.store, "sam", "STD", "ALP", "BRK", valid_from=DAY, duration_days=30
        )

    def freeze(self, reference: str, from_date: str, days: int) -> passes.SeasonPass:
        return pass_changes.freeze_pass(
            self.store,
            "sam",
            reference,
            from_date=from_date,
            days=days,
            reason="holiday",
        )

    def validate(self, reference: str, on_date: str) -> dict[str, object]:
        return passes.validate_pass(
            self.store, reference, on_date=on_date, origin="ALP", destination="BRK"
        )

    def test_freeze_shifts_end_and_blocks_travel(self) -> None:
        frozen = self.freeze(self.season.reference, "2027-01-01", 10)
        self.assertEqual(frozen.valid_to, "2027-02-01")
        self.assertEqual((frozen.frozen_days, frozen.travel_days), (10, 30))
        during = self.validate(self.season.reference, "2027-01-05")
        self.assertFalse(during["valid"])
        self.assertIn("frozen 2027-01-01 to 2027-01-10", during["reasons"])
        self.assertTrue(self.validate(self.season.reference, "2027-01-30")["valid"])
        self.assertEqual(passes.list_passes(self.store, valid_on="2027-01-05"), [])
        freezes = pass_changes.list_freezes(self.store, self.season.reference)
        self.assertEqual([(f.days, f.reason) for f in freezes], [(10, "holiday")])

    def test_freeze_overlap_outside_and_too_long_refused(self) -> None:
        self.freeze(self.season.reference, "2027-01-01", 10)
        cases = (
            ("freeze_overlap", "2027-01-05", 3),
            ("freeze_outside_validity", "2026-12-20", 3),
            ("freeze_too_long", "2027-01-11", 21),
        )
        for code, from_date, days in cases:
            with self.subTest(code=code), self.assert_error(code):
                self.freeze(self.season.reference, from_date, days)

    def test_extend_prices_like_a_new_pass(self) -> None:
        extended = pass_changes.extend_pass(
            self.store,
            "sam",
            self.season.reference,
            duration_days=7,
            today=date(2027, 1, 1),
        )
        # A week is 8 singles at 800 = 6400 on top of the 19200 paid.
        self.assertEqual(extended.extension_cents, 6400)
        self.assertEqual(extended.paid_cents, 25600)
        self.assertEqual((extended.valid_to, extended.extended_days), ("2027-01-29", 7))
        with self.assert_error("bad_duration"):
            pass_changes.extend_pass(
                self.store, "sam", self.season.reference, duration_days=14
            )
        with self.assert_error("pass_expired"):
            pass_changes.extend_pass(
                self.store,
                "sam",
                self.season.reference,
                duration_days=7,
                today=date(2027, 2, 1),
            )

    def test_pass_report_separates_extension_and_freeze_money(self) -> None:
        self.freeze(self.season.reference, "2027-01-01", 10)
        pass_changes.extend_pass(
            self.store,
            "sam",
            self.season.reference,
            duration_days=7,
            today=date(2027, 1, 1),
        )
        report = passes.pass_report(self.store, DAY, DAY)
        self.assertEqual(report["passes"], 1)
        self.assertEqual(report["price_cents"], 19200)
        self.assertEqual(report["extension_cents"], 6400)
        self.assertEqual(report["frozen_days"], 10)
        self.assertEqual(report["net_cents"], 25600)

    def test_refund_after_freeze_counts_travel_days_only(self) -> None:
        self.freeze(self.season.reference, "2027-01-11", 10)
        # On 2027-01-08: calendar span to 2027-02-01 is 25 days, minus
        # 10 future frozen days = 15 unused travel days of 30 bought.
        # Pro-rata 9600 minus 10% fee = 8640, as without the freeze.
        refunded = passes.refund_pass(
            self.store, "pat", self.season.reference, today=date(2027, 1, 8)
        )
        self.assertEqual(refunded.refund_cents, 8640)


if __name__ == "__main__":
    unittest.main()
