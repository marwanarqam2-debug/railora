"""Invoice settlement: payments, credit notes and voiding.

Split from :mod:`railora.invoicing` at the settlement seam -- drafting
and issuing stay there, while the acts that reduce or cancel an
issued balance live here. Neither a payment nor a credit note may
exceed the balance, so an invoice can never go negative; voiding is
a second-person act on an unpaid invoice.
"""

from __future__ import annotations

from railora import invoicing, values
from railora.errors import ConflictError, StateError, ValidationError, second_person
from railora.store import Store, utc_now_iso

PAYMENT_METHODS = ("cash", "card", "bank_transfer")


def _open_invoice(
    store: Store, reference: str, action: str
) -> invoicing.FreightInvoice:
    invoice = invoicing.get_invoice(store, reference)
    if invoice.status not in invoicing.OPEN_INVOICES:
        raise StateError(
            f"cannot {action} a {invoice.status} invoice", code="invoice_not_open"
        )
    return invoice


def _positive_amount(amount_cents: int) -> int:
    return values.require_int_range(
        amount_cents, field="amount_cents", minimum=1, maximum=10**12
    )


def _require_within_balance(
    invoice: invoicing.FreightInvoice, amount: int, noun: str, code: str
) -> None:
    if amount > invoice.balance_cents:
        raise ConflictError(
            f"{noun} {values.format_money(amount)} exceeds the "
            f"{values.format_money(invoice.balance_cents)} balance",
            code=code,
        )


def record_payment(
    store: Store,
    actor: str | None,
    reference: str,
    *,
    amount_cents: int,
    paid_on: str | None = None,
    method: str = "bank_transfer",
) -> invoicing.FreightInvoice:
    """Record a payment against an open invoice, never overpaying it."""
    amount = _positive_amount(amount_cents)
    chosen_method = values.require_choice(method, PAYMENT_METHODS, field="method")
    paid = invoicing.day_or_today(paid_on, "paid date")
    with store.mutation(actor) as who:
        invoice = _open_invoice(store, reference, "pay")
        if invoice.issued_on and paid.isoformat() < invoice.issued_on:
            raise ValidationError("payment date must not be before the issue date")
        _require_within_balance(invoice, amount, "payment", "invoice_overpayment")
        store.execute(
            "INSERT INTO freight_payments(invoice_id, amount_cents, paid_on, method, "
            "recorded_by, recorded_at) VALUES (?, ?, ?, ?, ?, ?)",
            (invoice.id, amount, paid.isoformat(), chosen_method, who, utc_now_iso()),
        )
        settled = amount == invoice.balance_cents
        store.execute(
            "UPDATE freight_invoices SET status = ? WHERE id = ?",
            ("paid" if settled else "part_paid", invoice.id),
        )
        store.audit(
            who,
            "freight.invoice_pay",
            "freight_invoice",
            invoice.reference,
            f"{chosen_method} {values.format_money(amount)}",
        )
    return invoicing.get_invoice(store, invoice.reference)


def credit_note(
    store: Store,
    actor: str | None,
    reference: str,
    *,
    amount_cents: int,
    reason: str,
    issued_on: str | None = None,
) -> invoicing.FreightInvoice:
    """Credit an open invoice; the invoice creator cannot credit it."""
    amount = _positive_amount(amount_cents)
    note_reason = values.require_text(reason, field="reason", max_length=500)
    issued = invoicing.day_or_today(issued_on, "issued date")
    with store.mutation(actor) as who:
        invoice = _open_invoice(store, reference, "credit")
        second_person(
            who, invoice.created_by, "the invoice creator cannot issue its credit note"
        )
        _require_within_balance(invoice, amount, "credit", "invoice_overcredit")
        store.execute(
            "INSERT INTO freight_credit_notes(invoice_id, amount_cents, reason, issued_on, "
            "created_by, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (invoice.id, amount, note_reason, issued.isoformat(), who, utc_now_iso()),
        )
        if amount == invoice.balance_cents:
            store.execute(
                "UPDATE freight_invoices SET status = 'paid' WHERE id = ?",
                (invoice.id,),
            )
        store.audit(
            who,
            "freight.invoice_credit",
            "freight_invoice",
            invoice.reference,
            f"{values.format_money(amount)} {note_reason}",
        )
    return invoicing.get_invoice(store, invoice.reference)


def void_invoice(
    store: Store, actor: str | None, reference: str, *, reason: str
) -> invoicing.FreightInvoice:
    """Void an unpaid invoice, releasing its consignments to re-invoice."""
    void_reason = values.require_text(reason, field="reason", max_length=500)
    with store.mutation(actor) as who:
        invoice = invoicing.get_invoice(store, reference)
        if invoice.status not in ("draft", "issued"):
            raise StateError(
                f"only a draft or issued invoice can be voided; this one is {invoice.status}",
                code="invoice_not_voidable",
            )
        if invoice.paid_cents or invoice.credited_cents:
            raise ConflictError(
                f"invoice {invoice.reference} has payments or credits; credit it instead",
                code="invoice_has_payments",
            )
        if who == invoice.created_by and invoice.status == "issued":
            raise ConflictError(
                "the invoice creator cannot void an issued invoice",
                code="segregation_of_duties",
            )
        store.execute(
            "UPDATE freight_invoices SET status = 'void', voided_by = ?, voided_at = ?, "
            "void_reason = ? WHERE id = ?",
            (who, utc_now_iso(), void_reason, invoice.id),
        )
        store.audit(
            who,
            "freight.invoice_void",
            "freight_invoice",
            invoice.reference,
            void_reason,
        )
    return invoicing.get_invoice(store, invoice.reference)
