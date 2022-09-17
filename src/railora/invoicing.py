"""Freight customers and invoicing: credit, bills, payments, credit notes.

Delivered consignments become invoice lines at their frozen total
(price plus demurrage). An invoice is drafted, then issued against
the customer's credit limit: outstanding issued balances plus the new
invoice may not exceed the limit, and a suspended customer cannot be
issued new bills. Payments and credit notes reduce the balance;
neither may exceed it, so an invoice can never go negative. Voiding
is a second-person act on an unpaid invoice and releases its
consignments for re-invoicing. Balances are always derived from
lines, payments and credit notes, never stored.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from railora import freight, records, values
from railora.errors import ConflictError, StateError, ValidationError
from railora.records import get_one
from railora.store import Store, utc_now_iso

CUSTOMER_STATUSES = ("active", "suspended")
INVOICE_STATUSES = ("draft", "issued", "part_paid", "paid", "void")
PAYMENT_METHODS = ("cash", "card", "bank_transfer")
OPEN_INVOICES = ("issued", "part_paid")


@dataclass(frozen=True)
class FreightCustomer(records.Record):
    code: str
    name: str
    credit_limit_cents: int
    terms_days: int
    status: str

    presentation_drop = ("credit_limit_cents",)

    def presentation_extra(self) -> dict[str, object]:
        return records.money_presentation(credit_limit=self.credit_limit_cents)


@dataclass(frozen=True)
class FreightInvoice(records.Record):
    id: int
    reference: str
    customer_code: str
    status: str
    issued_on: str | None
    due_on: str | None
    created_by: str
    total_cents: int = 0
    paid_cents: int = 0
    credited_cents: int = 0

    @property
    def balance_cents(self) -> int:
        return self.total_cents - self.paid_cents - self.credited_cents

    presentation_drop = ("id", "total_cents", "paid_cents", "credited_cents")

    def presentation_extra(self) -> dict[str, object]:
        return {
            **records.money_presentation(
                total=self.total_cents, paid=self.paid_cents, balance=self.balance_cents
            ),
            "credited_cents": self.credited_cents,
        }


_customer_from_row = records.row_factory(FreightCustomer)

_INVOICE_SELECT = (
    "SELECT i.*, "
    "(SELECT COALESCE(SUM(amount_cents), 0) FROM freight_invoice_lines "
    " WHERE invoice_id = i.id) AS total_cents, "
    "(SELECT COALESCE(SUM(amount_cents), 0) FROM freight_payments "
    " WHERE invoice_id = i.id) AS paid_cents, "
    "(SELECT COALESCE(SUM(amount_cents), 0) FROM freight_credit_notes "
    " WHERE invoice_id = i.id) AS credited_cents "
    "FROM freight_invoices i "
)
_invoice_from_row = records.row_factory(FreightInvoice)


def get_customer(store: Store, code: str) -> FreightCustomer:
    wanted = values.require_code(code, field="customer code")
    return get_one(
        store,
        "SELECT * FROM freight_customers WHERE code = ?",
        wanted,
        _customer_from_row,
        "freight customer",
        "customer_not_found",
    )


def add_customer(
    store: Store,
    actor: str | None,
    code: str,
    name: str,
    *,
    credit_limit_cents: int,
    terms_days: int = 30,
) -> FreightCustomer:
    customer_code = values.require_code(code, field="customer code")
    customer_name = values.require_text(name, field="customer name", max_length=120)
    limit = values.require_int_range(
        credit_limit_cents, field="credit_limit_cents", minimum=0, maximum=10**12
    )
    terms = values.require_int_range(terms_days, field="terms_days", minimum=0, maximum=90)
    with store.mutation(actor) as who:
        if store.fetchone("SELECT code FROM freight_customers WHERE code = ?", (customer_code,)):
            raise ConflictError(
                f"freight customer {customer_code} already exists", code="customer_exists"
            )
        store.execute(
            "INSERT INTO freight_customers(code, name, credit_limit_cents, terms_days, "
            "status, created_by, created_at) VALUES (?, ?, ?, ?, 'active', ?, ?)",
            (customer_code, customer_name, limit, terms, who, utc_now_iso()),
        )
        store.audit(who, "freight.customer_add", "freight_customer", customer_code, customer_name)
    return get_customer(store, customer_code)


def set_customer_status(store: Store, actor: str | None, code: str, status: str) -> FreightCustomer:
    wanted = values.require_choice(status, CUSTOMER_STATUSES, field="status")
    with store.mutation(actor) as who:
        customer = get_customer(store, code)
        if customer.status == wanted:
            raise StateError(
                f"customer {customer.code} is already {wanted}", code="customer_status_unchanged"
            )
        store.execute(
            "UPDATE freight_customers SET status = ? WHERE code = ?", (wanted, customer.code)
        )
        store.audit(who, f"freight.customer_{wanted}", "freight_customer", customer.code, wanted)
    return get_customer(store, code)


def list_customers(store: Store, *, status: str | None = None) -> list[FreightCustomer]:
    wanted = values.require_choice(status, CUSTOMER_STATUSES, field="status") if status else None
    return store.query(
        "SELECT * FROM freight_customers WHERE (? IS NULL OR status = ?) ORDER BY code",
        (wanted, wanted),
        _customer_from_row,
    )


def get_invoice(store: Store, reference: str) -> FreightInvoice:
    return get_one(
        store,
        _INVOICE_SELECT + "WHERE i.reference = ?",
        values.normalise_reference(reference),
        _invoice_from_row,
        "freight invoice",
        "invoice_not_found",
    )


def outstanding_cents(store: Store, customer_code: str, *, excluding_id: int = 0) -> int:
    return store.scalar_int(
        "SELECT COALESCE(SUM(balance), 0) AS n FROM ("
        "SELECT (SELECT COALESCE(SUM(amount_cents), 0) FROM freight_invoice_lines "
        "        WHERE invoice_id = i.id) "
        "- (SELECT COALESCE(SUM(amount_cents), 0) FROM freight_payments "
        "   WHERE invoice_id = i.id) "
        "- (SELECT COALESCE(SUM(amount_cents), 0) FROM freight_credit_notes "
        "   WHERE invoice_id = i.id) AS balance "
        "FROM freight_invoices i WHERE i.customer_code = ? "
        "AND i.status IN ('issued', 'part_paid') AND i.id <> ?)",
        (customer_code, excluding_id),
        "n",
    )


def create_invoice(
    store: Store, actor: str | None, customer_code: str, consignment_references: list[str]
) -> FreightInvoice:
    """Draft an invoice over delivered, not-yet-invoiced consignments."""
    if not consignment_references:
        raise ValidationError("an invoice needs at least one consignment")
    if len(set(consignment_references)) != len(consignment_references):
        raise ValidationError("a consignment may appear only once on an invoice")
    with store.mutation(actor) as who:
        customer = get_customer(store, customer_code)
        consignments = [freight.get_consignment(store, ref) for ref in consignment_references]
        for consignment in consignments:
            if consignment.status != "delivered":
                raise StateError(
                    f"consignment {consignment.reference} is {consignment.status}; "
                    "only delivered freight can be invoiced",
                    code="consignment_not_delivered",
                )
            invoiced = store.fetchone(
                "SELECT i.reference FROM freight_invoice_lines l "
                "JOIN freight_invoices i ON i.id = l.invoice_id "
                "WHERE l.consignment_id = ? AND i.status <> 'void'",
                (consignment.id,),
            )
            if invoiced is not None:
                raise ConflictError(
                    f"consignment {consignment.reference} is already on "
                    f"invoice {invoiced['reference']}",
                    code="consignment_already_invoiced",
                )
        reference = records.new_reference(store, "freight_invoices", "I")
        invoice_id = store.insert_id(
            "INSERT INTO freight_invoices(reference, customer_code, status, created_by, "
            "created_at) VALUES (?, ?, 'draft', ?, ?)",
            (reference, customer.code, who, utc_now_iso()),
        )
        for consignment in consignments:
            store.execute(
                "INSERT INTO freight_invoice_lines(invoice_id, consignment_id, amount_cents, "
                "description) VALUES (?, ?, ?, ?)",
                (
                    invoice_id,
                    consignment.id,
                    consignment.total_cents,
                    f"{consignment.commodity} {consignment.origin_code}->"
                    f"{consignment.destination_code} {consignment.weight_kg}kg",
                ),
            )
        store.audit(
            who,
            "freight.invoice_create",
            "freight_invoice",
            reference,
            f"{customer.code} {len(consignments)} lines",
        )
    return get_invoice(store, reference)


def issue_invoice(
    store: Store, actor: str | None, reference: str, *, issued_on: str | None = None
) -> FreightInvoice:
    """Issue a draft within the customer's credit limit and terms."""
    issued = _day_or_today(issued_on, "issued date")
    with store.mutation(actor) as who:
        draft = get_invoice(store, reference)
        if draft.status != "draft":
            raise StateError(
                f"only a draft invoice can be issued; this one is {draft.status}",
                code="invoice_not_draft",
            )
        customer = get_customer(store, draft.customer_code)
        if customer.status != "active":
            raise StateError(
                f"customer {customer.code} is suspended; no new invoices",
                code="customer_suspended",
            )
        outstanding = outstanding_cents(store, customer.code, excluding_id=draft.id)
        if outstanding + draft.total_cents > customer.credit_limit_cents:
            raise ConflictError(
                f"issuing {values.format_money(draft.total_cents)} would take "
                f"{customer.code} to {values.format_money(outstanding + draft.total_cents)} "
                f"outstanding over a {values.format_money(customer.credit_limit_cents)} limit",
                code="credit_limit_exceeded",
            )
        due = issued + timedelta(days=customer.terms_days)
        store.execute(
            "UPDATE freight_invoices SET status = 'issued', issued_on = ?, due_on = ? WHERE id = ?",
            (issued.isoformat(), due.isoformat(), draft.id),
        )
        store.audit(
            who,
            "freight.invoice_issue",
            "freight_invoice",
            draft.reference,
            values.format_money(draft.total_cents),
        )
    return get_invoice(store, draft.reference)


def _open_invoice(store: Store, reference: str, action: str) -> FreightInvoice:
    invoice = get_invoice(store, reference)
    if invoice.status not in OPEN_INVOICES:
        raise StateError(f"cannot {action} a {invoice.status} invoice", code="invoice_not_open")
    return invoice


def _positive_amount(amount_cents: int) -> int:
    return values.require_int_range(amount_cents, field="amount_cents", minimum=1, maximum=10**12)


def _day_or_today(value: str | None, field: str) -> date:
    return values.parse_date(value, field=field) if value else date.today()


def _require_within_balance(invoice: FreightInvoice, amount: int, noun: str, code: str) -> None:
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
) -> FreightInvoice:
    """Record a payment against an open invoice, never overpaying it."""
    amount = _positive_amount(amount_cents)
    chosen_method = values.require_choice(method, PAYMENT_METHODS, field="method")
    paid = _day_or_today(paid_on, "paid date")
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
    return get_invoice(store, invoice.reference)


def credit_note(
    store: Store,
    actor: str | None,
    reference: str,
    *,
    amount_cents: int,
    reason: str,
    issued_on: str | None = None,
) -> FreightInvoice:
    """Credit an open invoice; the invoice creator cannot credit it."""
    amount = _positive_amount(amount_cents)
    note_reason = values.require_text(reason, field="reason", max_length=500)
    issued = _day_or_today(issued_on, "issued date")
    with store.mutation(actor) as who:
        invoice = _open_invoice(store, reference, "credit")
        if who == invoice.created_by:
            raise ConflictError(
                "the invoice creator cannot issue its credit note",
                code="segregation_of_duties",
            )
        _require_within_balance(invoice, amount, "credit", "invoice_overcredit")
        store.execute(
            "INSERT INTO freight_credit_notes(invoice_id, amount_cents, reason, issued_on, "
            "created_by, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (invoice.id, amount, note_reason, issued.isoformat(), who, utc_now_iso()),
        )
        if amount == invoice.balance_cents:
            store.execute("UPDATE freight_invoices SET status = 'paid' WHERE id = ?", (invoice.id,))
        store.audit(
            who,
            "freight.invoice_credit",
            "freight_invoice",
            invoice.reference,
            f"{values.format_money(amount)} {note_reason}",
        )
    return get_invoice(store, invoice.reference)


def void_invoice(store: Store, actor: str | None, reference: str, *, reason: str) -> FreightInvoice:
    """Void an unpaid invoice, releasing its consignments to re-invoice."""
    void_reason = values.require_text(reason, field="reason", max_length=500)
    with store.mutation(actor) as who:
        invoice = get_invoice(store, reference)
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
        store.audit(who, "freight.invoice_void", "freight_invoice", invoice.reference, void_reason)
    return get_invoice(store, invoice.reference)


def _invoice_rows(
    store: Store, select: str, invoice_id: int, *, order_by: str = "id"
) -> list[dict[str, object]]:
    rows = store.fetchall(select + f" WHERE invoice_id = ? ORDER BY {order_by}", (invoice_id,))
    return [dict(row) for row in rows]


def invoice_detail(store: Store, reference: str) -> dict[str, object]:
    """One invoice with its lines, payments and credit notes."""
    invoice = get_invoice(store, reference)
    lines = _invoice_rows(
        store,
        "SELECT c.reference AS consignment, l.amount_cents AS amount_cents, "
        "l.description AS description FROM freight_invoice_lines l "
        "JOIN consignments c ON c.id = l.consignment_id",
        invoice.id,
        order_by="l.id",
    )
    payments = _invoice_rows(
        store, "SELECT amount_cents, paid_on, method, recorded_by FROM freight_payments", invoice.id
    )
    credits = _invoice_rows(
        store,
        "SELECT amount_cents, reason, issued_on, created_by FROM freight_credit_notes",
        invoice.id,
    )
    return {
        **invoice.to_dict(),
        "lines": lines,
        "payments": payments,
        "credit_notes": credits,
    }


def list_invoices(
    store: Store, *, customer_code: str | None = None, status: str | None = None
) -> list[FreightInvoice]:
    wanted = values.require_choice(status, INVOICE_STATUSES, field="status") if status else None
    return store.query(
        _INVOICE_SELECT
        + "WHERE (? IS NULL OR i.customer_code = ?) AND (? IS NULL OR i.status = ?) "
        "ORDER BY i.id",
        (customer_code, customer_code, wanted, wanted),
        _invoice_from_row,
    )
