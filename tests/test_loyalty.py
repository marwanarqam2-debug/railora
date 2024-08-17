"""Loyalty enrolment, earning, redemption and vouchers."""

from __future__ import annotations

import unittest
from typing import Any

from railora import loyalty, loyalty_vouchers, ticket_changes, tickets
from railora.errors import RailoraError
from railora_fixtures import DAY, TicketingTestCase


class LoyaltyTests(TicketingTestCase):
    seats = 40

    def setUp(self) -> None:
        super().setUp()
        loyalty.enrol_member(
            self.store,
            "sam",
            "MEM1",
            "Mina Member",
            email="mina@example.com",
            joined_on="2026-01-01",
        )

    def earn(self, reference: str, on: str = DAY) -> dict[str, Any]:
        return loyalty.earn_points(self.store, "sam", "MEM1", reference, earned_on=on)

    def earn_many(self, count: int) -> None:
        for _ in range(count):
            self.earn(self.sell().reference)

    def test_enrol_duplicate_code_and_email_refused(self) -> None:
        with self.assertRaises(RailoraError) as caught:
            loyalty.enrol_member(
                self.store,
                "sam",
                "MEM2",
                "Other Person",
                email="MINA@example.com",
                joined_on=DAY,
            )
        self.assertEqual(caught.exception.code, "loyalty_member_exists")
        with self.assertRaises(RailoraError):
            loyalty.enrol_member(
                self.store, "sam", "MEM3", "Bad Email", email="nope", joined_on=DAY
            )

    def test_earn_standard_and_first_class_points(self) -> None:
        standard = self.earn(self.sell().reference)
        self.assertEqual(standard["points_credited"], 11)
        first = tickets.sell_ticket(
            self.store, "sam", "IC1", DAY, "STD", "ALP", "CRD", travel_class="first"
        )
        credited = self.earn(first.reference)
        self.assertEqual(credited["points_credited"], 32)
        standing = loyalty.points_balance(self.store, "MEM1", on_date=DAY)
        self.assertEqual(standing["balance_points"], 43)
        self.assertEqual(standing["tier"], "bronze")

    def test_ticket_earns_only_once_and_refunded_never(self) -> None:
        presented = self.sell()
        self.earn(presented.reference)
        with self.assertRaises(RailoraError) as caught:
            self.earn(presented.reference)
        self.assertEqual(caught.exception.code, "loyalty_ticket_credited")
        refunded = self.sell()
        ticket_changes.refund_ticket(self.store, "sam", refunded.reference)
        with self.assertRaises(RailoraError) as caught:
            self.earn(refunded.reference)
        self.assertEqual(caught.exception.code, "loyalty_ticket_refunded")

    def test_redeem_mints_voucher_and_spends_oldest_first(self) -> None:
        self.earn_many(10)
        voucher = loyalty.redeem_points(
            self.store, "sam", "MEM1", points=100, redeemed_on=DAY
        )
        self.assertEqual(voucher.value_cents, 100)
        self.assertTrue(voucher.reference.startswith("L"))
        balance = loyalty.points_balance(self.store, "MEM1", on_date=DAY)
        self.assertEqual(balance["balance_points"], 10)
        with self.assertRaises(RailoraError) as caught:
            loyalty.redeem_points(
                self.store, "sam", "MEM1", points=100, redeemed_on=DAY
            )
        self.assertEqual(caught.exception.code, "loyalty_insufficient_points")

    def test_voucher_applies_once_capped_at_ticket_price(self) -> None:
        self.earn_many(10)
        voucher = loyalty.redeem_points(
            self.store, "sam", "MEM1", points=110, redeemed_on=DAY
        )
        short_hop = self.sell("ALP", "BRK")
        applied = loyalty_vouchers.apply_voucher(
            self.store, "sam", voucher.reference, short_hop.reference, applied_on=DAY
        )
        self.assertEqual(applied["discount_cents"], 110)
        self.assertEqual(applied["payable_cents"], 690)
        with self.assertRaises(RailoraError) as caught:
            loyalty_vouchers.apply_voucher(
                self.store,
                "sam",
                voucher.reference,
                self.sell().reference,
                applied_on=DAY,
            )
        self.assertEqual(caught.exception.code, "loyalty_voucher_spent")

    def test_points_expire_and_suspension_blocks_earning(self) -> None:
        self.earn(self.sell().reference, on="2026-01-02")
        later = loyalty.points_balance(self.store, "MEM1", on_date="2027-06-01")
        self.assertEqual(later["balance_points"], 0)
        self.assertEqual(later["expired_unspent_points"], 11)
        loyalty.set_member_status(self.store, "pat", "MEM1", status="suspended")
        with self.assertRaises(RailoraError) as caught:
            self.earn(self.sell().reference)
        self.assertEqual(caught.exception.code, "loyalty_member_suspended")

    def test_list_and_report_liability(self) -> None:
        self.earn_many(3)
        listed = loyalty.list_members(self.store, on_date=DAY)
        self.assertEqual(listed[0]["balance_points"], 33)
        summary = loyalty.loyalty_report(self.store, on_date=DAY)
        self.assertEqual(summary["members"], 1)
        self.assertEqual(summary["outstanding_liability_cents"], 33)
        self.assertEqual(summary["tiers"]["bronze"], 1)  # type: ignore[index]


if __name__ == "__main__":
    unittest.main()
