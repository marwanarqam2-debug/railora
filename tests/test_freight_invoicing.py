"""Freight invoicing: customers, credit limits, payments, credit notes."""

from __future__ import annotations

import unittest

from railora import (
    freight,
    freight_changes,
    invoicing,
    invoicing_payments,
    invoicing_reports,
)
from railora_fixtures import DAY, FreightTestCase


class FreightInvoicingTests(FreightTestCase):
    seats = 10

    def booked(self, weight_kg: int = 1000) -> freight.Consignment:
        return self.book_freight(weight_kg=weight_kg, commodity="grain", rate=10)

    def delivered(self) -> freight.Consignment:
        consignment = self.booked()
        freight.transition_consignment(
            self.store, "sam", consignment.reference, "loaded"
        )
        freight.transition_consignment(
            self.store, "sam", consignment.reference, "in_transit"
        )
        return freight_changes.deliver_consignment(
            self.store,
            "sam",
            consignment.reference,
            received_by="Jo Bloggs",
            proof="POD-1",
            on_date=DAY,
        )

    def customer(
        self, limit: int = 100000, terms: int = 30
    ) -> invoicing.FreightCustomer:
        return invoicing.add_customer(
            self.store,
            "sam",
            "ACME",
            "Acme Haulage",
            credit_limit_cents=limit,
            terms_days=terms,
        )

    def draft_invoice(
        self, consignment: freight.Consignment | None = None
    ) -> invoicing.FreightInvoice:
        chosen = consignment or self.delivered()
        return invoicing.create_invoice(self.store, "sam", "ACME", [chosen.reference])

    def issued_invoice(self, limit: int = 100000) -> invoicing.FreightInvoice:
        self.customer(limit=limit)
        draft = self.draft_invoice()
        return invoicing.issue_invoice(
            self.store, "sam", draft.reference, issued_on=DAY
        )

    def pay(
        self,
        invoice: invoicing.FreightInvoice,
        amount: int,
        actor: str = "sam",
        on: str = DAY,
    ) -> invoicing.FreightInvoice:
        return invoicing_payments.record_payment(
            self.store, actor, invoice.reference, amount_cents=amount, paid_on=on
        )

    def suspend(self) -> invoicing.FreightCustomer:
        return invoicing.set_customer_status(self.store, "sam", "ACME", "suspended")

    def credit(
        self, invoice: invoicing.FreightInvoice, amount: int, actor: str
    ) -> invoicing.FreightInvoice:
        return invoicing_payments.credit_note(
            self.store,
            actor,
            invoice.reference,
            amount_cents=amount,
            reason="damaged sacks",
        )

    def issue(self, draft: invoicing.FreightInvoice) -> invoicing.FreightInvoice:
        return invoicing.issue_invoice(
            self.store, "sam", draft.reference, issued_on=DAY
        )

    def test_customer_lifecycle(self) -> None:
        customer = self.customer()
        self.assertEqual(customer.status, "active")
        with self.assert_error("customer_exists"):
            self.customer()
        suspended = self.suspend()
        self.assertEqual(suspended.status, "suspended")
        with self.assert_error("customer_status_unchanged"):
            self.suspend()
        self.assertEqual(
            len(invoicing.list_customers(self.store, status="suspended")), 1
        )

    def test_invoice_only_delivered_and_once(self) -> None:
        self.customer()
        booked = self.booked(weight_kg=500)
        with self.assert_error("consignment_not_delivered"):
            invoicing.create_invoice(self.store, "sam", "ACME", [booked.reference])
        delivered = self.delivered()
        draft = self.draft_invoice(delivered)
        self.assertEqual((draft.status, draft.total_cents), ("draft", 10000))
        with self.assert_error("consignment_already_invoiced"):
            invoicing.create_invoice(self.store, "sam", "ACME", [delivered.reference])

    def test_issue_terms_and_credit_limit(self) -> None:
        invoice = self.issued_invoice(limit=10000)
        self.assertEqual(invoice.status, "issued")
        self.assertEqual(invoice.due_on, "2027-01-23")
        self.assertEqual(invoice.balance_cents, 10000)
        second = self.draft_invoice()
        with self.assert_error("credit_limit_exceeded"):
            self.issue(second)

    def test_suspended_customer_cannot_be_issued(self) -> None:
        self.customer()
        blocked = self.draft_invoice()
        self.suspend()
        with self.assert_error("customer_suspended"):
            self.issue(blocked)

    def test_part_payment_then_settlement(self) -> None:
        paid_invoice = self.issued_invoice()
        with self.assert_error("invoice_overpayment"):
            self.pay(paid_invoice, 10001)
        part = self.pay(paid_invoice, 4000)
        self.assertEqual((part.status, part.balance_cents), ("part_paid", 6000))
        settled = self.pay(paid_invoice, 6000, actor="pat", on="2027-01-10")
        self.assertEqual((settled.status, settled.balance_cents), ("paid", 0))
        detail = invoicing.invoice_detail(self.store, paid_invoice.reference)
        self.assertEqual(len(detail["lines"]), 1)  # type: ignore[arg-type]
        self.assertEqual(len(detail["payments"]), 2)  # type: ignore[arg-type]

    def test_credit_note_segregation_and_balance(self) -> None:
        credited_invoice = self.issued_invoice()
        with self.assert_error("segregation_of_duties"):
            self.credit(credited_invoice, 1000, "sam")
        with self.assert_error("invoice_overcredit"):
            self.credit(credited_invoice, 10001, "pat")
        credited = self.credit(credited_invoice, 2500, "pat")
        self.assertEqual(
            (credited.credited_cents, credited.balance_cents), (2500, 7500)
        )

    def test_void_releases_consignment(self) -> None:
        self.customer()
        voided_consignment = self.delivered()
        voidable = self.draft_invoice(voided_consignment)
        issued = self.issue(voidable)
        with self.assert_error("segregation_of_duties"):
            invoicing_payments.void_invoice(
                self.store, "sam", issued.reference, reason="wrong customer"
            )
        voided = invoicing_payments.void_invoice(
            self.store, "pat", issued.reference, reason="wrong customer"
        )
        self.assertEqual(voided.status, "void")
        again = invoicing.create_invoice(
            self.store, "sam", "ACME", [voided_consignment.reference]
        )
        self.assertEqual(again.status, "draft")

    def test_overdue_statement_and_report(self) -> None:
        overdue_invoice = self.issued_invoice()
        self.pay(overdue_invoice, 3000)
        overdue = invoicing_reports.overdue_invoices(self.store, "2027-01-30")
        self.assertEqual(len(overdue), 1)
        self.assertEqual(overdue[0]["days_overdue"], 7)
        statement = invoicing_reports.customer_statement(self.store, "ACME", DAY, DAY)
        self.assertEqual(statement["invoiced_cents"], 10000)
        self.assertEqual(statement["outstanding_cents"], 7000)
        self.assertEqual(statement["credit_headroom_cents"], 93000)
        report = invoicing_reports.invoicing_report(self.store, DAY, DAY)
        self.assertEqual(report["invoices"], 1)
        self.assertEqual(report["balance_cents"], 7000)
        self.assertTrue(report["partial"])
        aging = invoicing_reports.invoice_aging(self.store, "2027-01-30")
        self.assertEqual(aging["buckets_cents"]["1_30"], 7000)  # type: ignore[index]
        self.assertEqual(aging["overdue_cents"], 7000)
        self.assertFalse(aging["partial"])


if __name__ == "__main__":
    unittest.main()
