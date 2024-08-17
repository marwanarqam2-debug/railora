"""Advance quotas and corporate accounts."""

from __future__ import annotations

from railora import invoicing, invoicing_customers, ticket_changes
from railora import revenue_corporate as corporate
from railora import revenue_quotas as quotas
from railora_fixtures import DAY, RevenueTestCase


class QuotaTest(RevenueTestCase):
    def quota(self, seats: int = 2) -> quotas.AdvanceQuota:
        return quotas.create_quota(
            self.store,
            "sam",
            quotas.QuotaDraft(
                catalogue_code="ADV21",
                service_code="IC1",
                service_date=DAY,
                quota_seats=seats,
            ),
        )

    def test_sold_derived_from_live_tickets(self) -> None:
        quota = self.quota()
        self.sell()
        judged = quotas.get_quota(self.store, quota.reference)
        self.assert_fields(
            judged.to_dict(), sold=1, remaining=1, exhausted=False, utilisation_bp=5000
        )

    def test_refund_hands_quota_seat_back(self) -> None:
        quota = self.quota(seats=1)
        ticket = self.sell()
        self.assertTrue(quotas.get_quota(self.store, quota.reference).exhausted)
        from datetime import datetime, timedelta, timezone

        ticket_changes.refund_ticket(
            self.store,
            "pat",
            ticket.reference,
            now=datetime(2026, 12, 20, 9, 0, tzinfo=timezone.utc) - timedelta(days=1),
        )
        self.assertEqual(quotas.get_quota(self.store, quota.reference).sold, 0)

    def test_check_quota_answers(self) -> None:
        uncapped = quotas.check_quota(self.store, quotas.QuotaSale("ADV21", "IC1", DAY))
        self.assert_fields(uncapped, capped=False, allowed=True)
        self.quota(seats=1)
        self.sell()
        verdict = quotas.check_quota(self.store, quotas.QuotaSale("ADV21", "IC1", DAY))
        self.assert_fields(verdict, capped=True, allowed=False, remaining=0)
        with self.assert_error("quota_exhausted"):
            quotas.require_quota(self.store, quotas.QuotaSale("ADV21", "IC1", DAY))

    def test_duplicate_quota_refused(self) -> None:
        self.quota()
        with self.assert_error("quota_exists"):
            self.quota()

    def test_closed_quota_refuses_and_reopens(self) -> None:
        quota = self.quota()
        quotas.set_quota_status(self.store, "sam", quota.reference, "closed")
        verdict = quotas.check_quota(self.store, quotas.QuotaSale("ADV21", "IC1", DAY))
        self.assertFalse(verdict["allowed"])
        reopened = quotas.set_quota_status(self.store, "sam", quota.reference, "open")
        self.assertEqual(reopened.status, "open")

    def test_class_mismatch_refused(self) -> None:
        from railora import revenue

        revenue.create_entry(
            self.store,
            "sam",
            revenue.CatalogueDraft(
                code="FIRST1",
                fare_code="STD",
                title="First only",
                valid_from="2026-01-01",
                valid_to="2027-12-31",
                travel_class="first",
            ),
        )
        with self.assert_error("quota_class_mismatch"):
            quotas.create_quota(
                self.store,
                "sam",
                quotas.QuotaDraft(
                    catalogue_code="FIRST1",
                    service_code="IC1",
                    service_date=DAY,
                    quota_seats=2,
                    travel_class="standard",
                ),
            )


class CorporateTest(RevenueTestCase):
    def test_ticket_charge_priced_through_discount(self) -> None:
        ticket = self.sell()
        charge = corporate.raise_charge(
            self.store, "sam", "ACME", ticket_reference=ticket.reference, charged_on=DAY
        )
        # 1100 fare at 10% corporate discount.
        self.assertEqual(charge.amount_cents, 990)
        account = corporate.get_account(self.store, "ACME")
        self.assertEqual(account.exposure_cents, 990)
        self.assertEqual(account.headroom_cents, 1000_00 - 990)

    def test_duplicate_ticket_charge_refused(self) -> None:
        ticket = self.sell()
        corporate.raise_charge(
            self.store, "sam", "ACME", ticket_reference=ticket.reference
        )
        with self.assert_error("ticket_already_charged"):
            corporate.raise_charge(
                self.store, "sam", "ACME", ticket_reference=ticket.reference
            )

    def test_over_limit_refused(self) -> None:
        with self.assert_error("account_over_limit"):
            corporate.raise_charge(
                self.store, "sam", "ACME", amount_cents=1000_01, charged_on=DAY
            )

    def test_unpriced_and_ambiguous_charges_refused(self) -> None:
        with self.assert_error("charge_unpriced"):
            corporate.raise_charge(self.store, "sam", "ACME")
        ticket = self.sell()
        with self.assert_error("charge_ambiguous"):
            corporate.raise_charge(
                self.store,
                "sam",
                "ACME",
                amount_cents=100,
                ticket_reference=ticket.reference,
            )

    def test_suspended_account_takes_no_charges(self) -> None:
        corporate.set_account_status(self.store, "sam", "ACME", "suspended")
        with self.assert_error("account_not_active"):
            corporate.raise_charge(self.store, "sam", "ACME", amount_cents=100)

    def test_close_refuses_with_exposure(self) -> None:
        corporate.raise_charge(
            self.store, "sam", "ACME", amount_cents=100, charged_on=DAY
        )
        with self.assert_error("account_exposure"):
            corporate.set_account_status(self.store, "sam", "ACME", "closed")

    def test_statement_ages_pending_charges(self) -> None:
        corporate.raise_charge(
            self.store, "sam", "ACME", amount_cents=500, charged_on="2026-11-01"
        )
        statement = corporate.account_statement(self.store, "ACME", on_date=DAY)
        self.assertEqual(statement["overdue_pending"], 1)
        self.assertTrue(statement["partial"])

    def test_invoice_link_and_payment_follow_invoice(self) -> None:
        invoicing_customers.add_customer(
            self.store, "sam", "ACME", "Acme Ltd", credit_limit_cents=10000_00
        )
        corporate.create_account(
            self.store,
            "sam",
            corporate.AccountDraft(
                code="ACME2",
                name="Acme Two",
                credit_limit_cents=1000_00,
                freight_customer_code="ACME",
            ),
        )
        charge = corporate.raise_charge(
            self.store, "sam", "ACME2", amount_cents=700, charged_on=DAY
        )
        with self.assert_error("charge_invoice_required"):
            corporate.set_charge_status(self.store, "sam", charge.reference, "invoiced")
        _invoice_id, invoice_ref = invoicing.draft_invoice(self.store, "sam", "ACME")
        invoiced = corporate.set_charge_status(
            self.store,
            "sam",
            charge.reference,
            "invoiced",
            invoice_reference=invoice_ref,
        )
        self.assertEqual(invoiced.invoice_reference, invoice_ref)
        with self.assert_error("charge_invoice_unpaid"):
            corporate.set_charge_status(self.store, "sam", charge.reference, "paid")

    def test_void_releases_exposure(self) -> None:
        charge = corporate.raise_charge(
            self.store, "sam", "ACME", amount_cents=900, charged_on=DAY
        )
        corporate.set_charge_status(self.store, "sam", charge.reference, "void")
        self.assertEqual(corporate.get_account(self.store, "ACME").exposure_cents, 0)

    def test_duplicate_account_refused(self) -> None:
        with self.assert_error("account_exists"):
            corporate.create_account(
                self.store,
                "sam",
                corporate.AccountDraft(code="ACME", name="Again", credit_limit_cents=1),
            )
