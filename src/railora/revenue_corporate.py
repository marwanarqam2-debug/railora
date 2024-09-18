"""Corporate accounts: travellers charge the house, the house bills.

A corporate account is a company whose people travel on account at
a stated discount, inside a credit limit, on stated terms. Charges
are raised per ticket (or as a stated amount for a group movement),
count against the limit while pending or invoiced, and leave the
exposure when paid or voided. Billing borrows the freight
invoicing register through the account's optional freight customer
link: that register already knows credit, terms, issue and payment,
so revenue management links charges to its invoices instead of
growing a second billing engine that would drift from the first.

Suspension stops new charges without touching money already owed;
closure refuses while exposure remains, because a closed account
with a live balance is how debts get forgotten. The discount is
applied when a charge is priced from a ticket, and stated on the
charge's audit row, so the traveller's fare and the company's bill
can both be reproduced.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from railora import invoicing, invoicing_customers, records, revenue, tickets, values
from railora.errors import ConflictError, StateError, Transitions, require_transition
from railora.store import Store

ACCOUNT_STATUSES = ("active", "suspended", "closed")
CHARGE_STATUSES = ("pending", "invoiced", "paid", "void")
MAX_CORPORATE_DISCOUNT_BP = 5000
EXPOSURE_STATUSES = ("pending", "invoiced")

_ACCOUNT_TRANSITIONS: Transitions = {
    "active": ("suspended", "closed"),
    "suspended": ("active", "closed"),
    "closed": (),
}
_CHARGE_TRANSITIONS: Transitions = {
    "pending": ("invoiced", "void"),
    "invoiced": ("paid", "void"),
    "paid": (),
    "void": (),
}

_EXPOSURE_SQL = (
    "(SELECT COALESCE(SUM(ch.amount_cents), 0) FROM corporate_charges ch "
    "WHERE ch.account_code = a.code AND ch.status IN ('pending', 'invoiced'))"
)
_PENDING_SQL = (
    "(SELECT COALESCE(SUM(ch.amount_cents), 0) FROM corporate_charges ch "
    "WHERE ch.account_code = a.code AND ch.status = 'pending')"
)


@dataclass(frozen=True)
class CorporateAccount(records.Record):
    code: str
    name: str
    discount_bp: int
    credit_limit_cents: int
    terms_days: int
    status: str
    freight_customer_code: str | None
    created_by: str
    exposure_cents: int = 0
    pending_cents: int = 0

    presentation_money = (
        ("credit_limit", "credit_limit_cents"),
        ("exposure", "exposure_cents"),
        ("pending", "pending_cents"),
    )

    @property
    def headroom_cents(self) -> int:
        return self.credit_limit_cents - self.exposure_cents

    @property
    def utilisation_bp(self) -> int | None:
        if not self.credit_limit_cents:
            return None
        return self.exposure_cents * 10000 // self.credit_limit_cents

    def presentation_extra(self) -> values.Report:
        return {
            **super().presentation_extra(),
            **records.money_presentation(headroom=self.headroom_cents),
            "utilisation_bp": self.utilisation_bp,
            "over_limit": self.headroom_cents < 0,
        }


# The exposure subqueries are literals above; nothing caller-supplied
# reaches the SQL text.
_ACCOUNT_SELECT = (
    "SELECT a.*, "  # noqa: S608
    + _EXPOSURE_SQL
    + " AS exposure_cents, "
    + _PENDING_SQL
    + " AS pending_cents FROM corporate_accounts a "
)
_account_from_row = records.row_factory(CorporateAccount)

get_account = records.key_getter(
    _ACCOUNT_SELECT + "WHERE a.code = ?",
    _account_from_row,
    "corporate account",
    prepare=lambda code: values.require_code(str(code), field="account code"),
)

list_accounts = records.list_factory(
    _ACCOUNT_SELECT,
    _account_from_row,
    "a.code",
    (records.choice_filter("status", "a.status", ACCOUNT_STATUSES, field="status"),),
)


def account_code_or_none(store: Store, code: str | None) -> str | None:
    """An optional account filter, validated when given."""
    return get_account(store, code).code if code else None


@dataclass(frozen=True)
class AccountDraft:
    """A corporate account as the revenue desk states it."""

    code: str
    name: str
    credit_limit_cents: int
    discount_bp: int = 0
    terms_days: int = 30
    freight_customer_code: str | None = None


def create_account(store: Store, actor: str | None, draft: AccountDraft) -> CorporateAccount:
    """Open a corporate account, optionally linked for invoicing."""
    account_code = values.require_code(draft.code, field="account code")
    name = values.require_text(draft.name, field="account name", max_length=200)
    discount = values.int_range(draft.discount_bp, "discount_bp", 0, MAX_CORPORATE_DISCOUNT_BP)
    limit = values.int_range(draft.credit_limit_cents, "credit_limit_cents", 0, 10**11)
    terms = values.int_range(draft.terms_days, "terms_days", 0, 180)
    with store.mutation(actor) as who:
        customer = (
            invoicing_customers.get_customer(store, draft.freight_customer_code)
            if draft.freight_customer_code
            else None
        )
        if store.fetchone("SELECT code FROM corporate_accounts WHERE code = ?", (account_code,)):
            raise ConflictError(
                f"corporate account {account_code} already exists",
                code="account_exists",
            )
        store.insert_audited(
            who,
            "INSERT INTO corporate_accounts(code, name, discount_bp, "
            "credit_limit_cents, terms_days, status, freight_customer_code, "
            "created_by, created_at) VALUES (?, ?, ?, ?, ?, 'active', ?, ?, ?)",
            (
                account_code,
                name,
                discount,
                limit,
                terms,
                customer.code if customer else None,
            ),
            (
                "revenue.account_create",
                "corporate_account",
                account_code,
                f"{name} limit {values.format_money(limit)} at -{discount}bp",
            ),
        )
    return get_account(store, account_code)


def set_account_status(store: Store, actor: str | None, code: str, target: str) -> CorporateAccount:
    """Suspend, reactivate or close an account with no exposure."""
    wanted = values.require_choice(target, ACCOUNT_STATUSES, field="status")
    with store.mutation(actor) as who:
        account = get_account(store, code)
        require_transition(
            f"corporate account {account.code}",
            account.status,
            wanted,
            _ACCOUNT_TRANSITIONS,
        )
        if wanted == "closed" and account.exposure_cents:
            raise StateError(
                f"corporate account {account.code} still carries "
                f"{values.format_money(account.exposure_cents)} of exposure; "
                "settle or void it before closure",
                code="account_exposure",
            )
        store.execute(
            "UPDATE corporate_accounts SET status = ? WHERE code = ?",
            (wanted, account.code),
        )
        store.audit(
            who,
            f"revenue.account_{wanted}",
            "corporate_account",
            account.code,
            account.name,
        )
    return get_account(store, code)


@dataclass(frozen=True)
class CorporateCharge(records.ReferencedRecord):
    id: int
    reference: str
    account_code: str
    ticket_reference: str | None
    amount_cents: int
    charged_on: str
    status: str
    invoice_reference: str | None
    note: str
    created_by: str

    presentation_money = (("amount", "amount_cents"),)


_charge_from_row = records.row_factory(CorporateCharge)

get_charge = records.reference_getter(
    "SELECT * FROM corporate_charges WHERE reference = ?",
    _charge_from_row,
    "corporate charge",
)

list_charges = records.list_factory(
    "SELECT * FROM corporate_charges ",
    _charge_from_row,
    "charged_on, reference",
    (
        records.store_filter("account_code", "account_code", account_code_or_none),
        records.choice_filter("status", "status", CHARGE_STATUSES, field="status"),
        records.date_filter("charged_on", "charged_on", field="charged_on"),
    ),
)


def price_for_account(account: CorporateAccount, fare_cents: int) -> int:
    """A fare as the account pays it: stated discount applied once."""
    amount = values.int_range(fare_cents, "fare_cents", 0, 10**9)
    return revenue.adjusted_cents(amount, -account.discount_bp)


def raise_charge(
    store: Store,
    actor: str | None,
    account_code: str,
    *,
    amount_cents: int | None = None,
    ticket_reference: str | None = None,
    charged_on: str | None = None,
    note: str = "",
) -> CorporateCharge:
    """Charge an account, priced from a ticket or stated outright.

    A ticket charge prices the ticket's net paid amount through the
    account discount; a stated amount is taken as already agreed.
    Either way the charge must fit the credit headroom -- an account
    at its limit stops travelling on account until it pays.
    """
    if amount_cents is None and not ticket_reference:
        raise ConflictError(
            "a charge needs a ticket to price or an amount to state",
            code="charge_unpriced",
        )
    if amount_cents is not None and ticket_reference:
        raise ConflictError("state an amount or name a ticket, not both", code="charge_ambiguous")
    charged = values.date_or_today(charged_on, field="charged_on")
    cleaned_note = values.note_text(note)
    with store.mutation(actor) as who:
        account = get_account(store, account_code)
        if account.status != "active":
            raise StateError(
                f"corporate account {account.code} is {account.status}; no new charges",
                code="account_not_active",
            )
        ticket_ref: str | None = None
        if ticket_reference:
            ticket = tickets.get_ticket(store, ticket_reference)
            if ticket.status == "refunded":
                raise StateError(
                    f"ticket {ticket.reference} is refunded; nothing to charge",
                    code="ticket_refunded",
                )
            if store.fetchone(
                "SELECT reference FROM corporate_charges WHERE ticket_reference = ? "
                "AND status <> 'void'",
                (ticket.reference,),
            ):
                raise ConflictError(
                    f"ticket {ticket.reference} already carries a corporate charge",
                    code="ticket_already_charged",
                )
            amount = price_for_account(account, ticket.net_paid_cents)
            ticket_ref = ticket.reference
        else:
            amount = values.int_range(amount_cents or 0, "amount_cents", 1, 100000000)
        if amount > account.headroom_cents:
            raise ConflictError(
                f"charge {values.format_money(amount)} exceeds account "
                f"{account.code} headroom {values.format_money(account.headroom_cents)} "
                f"(limit {values.format_money(account.credit_limit_cents)}, exposure "
                f"{values.format_money(account.exposure_cents)})",
                code="account_over_limit",
            )
        reference = records.new_reference(store, "corporate_charges", "CHG")
        records.insert_register(
            store,
            who,
            "corporate_charges",
            {
                "reference": reference,
                "account_code": account.code,
                "ticket_reference": ticket_ref,
                "amount_cents": amount,
                "charged_on": charged.isoformat(),
                "status": "pending",
                "invoice_reference": None,
                "note": cleaned_note,
            },
            (
                "revenue.charge_raise",
                "corporate_charge",
                reference,
                f"{account.code} {values.format_money(amount)}"
                + (f" for ticket {ticket_ref}" if ticket_ref else ""),
            ),
        )
    return get_charge(store, reference)


def set_charge_status(
    store: Store,
    actor: str | None,
    reference: str,
    target: str,
    *,
    invoice_reference: str | None = None,
    note: str = "",
) -> CorporateCharge:
    """Invoice, pay or void one charge.

    Invoicing names the freight invoice carrying the charge and
    checks it belongs to the account's linked customer, so a charge
    cannot ride on another company's bill. Payment follows the
    invoice: a charge is paid when its invoice is, and marking it
    early is refused while the invoice still stands open.
    """
    wanted = values.require_choice(target, CHARGE_STATUSES, field="status")
    cleaned_note = values.note_text(note)
    with store.mutation(actor) as who:
        charge = get_charge(store, reference)
        require_transition(
            f"corporate charge {charge.reference}",
            charge.status,
            wanted,
            _CHARGE_TRANSITIONS,
        )
        extra: dict[str, object] = {}
        if wanted == "invoiced":
            if not invoice_reference:
                raise ConflictError(
                    "invoicing a charge names the invoice carrying it",
                    code="charge_invoice_required",
                )
            invoice = invoicing.get_invoice(store, invoice_reference)
            account = get_account(store, charge.account_code)
            if invoice.status == "void":
                raise StateError(
                    f"invoice {invoice.reference} is void; charges cannot ride it",
                    code="invoice_void",
                )
            if (
                account.freight_customer_code
                and invoice.customer_code != account.freight_customer_code
            ):
                raise ConflictError(
                    f"invoice {invoice.reference} bills {invoice.customer_code}, "
                    f"not account {account.code}'s customer "
                    f"{account.freight_customer_code}",
                    code="charge_invoice_customer",
                )
            extra = {"invoice_reference": invoice.reference}
        if wanted == "paid" and charge.invoice_reference:
            invoice = invoicing.get_invoice(store, charge.invoice_reference)
            if invoice.status not in ("paid",):
                raise StateError(
                    f"invoice {invoice.reference} is {invoice.status}; "
                    "the charge is paid when its invoice is",
                    code="charge_invoice_unpaid",
                )
        if cleaned_note:
            extra = {**extra, "note": cleaned_note}
        columns = {"status": wanted, **extra}
        assignments = ", ".join(f"{column} = ?" for column in columns)
        store.execute(
            f"UPDATE corporate_charges SET {assignments} WHERE id = ?",  # noqa: S608
            (*columns.values(), charge.id),
        )
        store.audit(
            who,
            f"revenue.charge_{wanted}",
            "corporate_charge",
            charge.reference,
            f"{charge.account_code} {values.format_money(charge.amount_cents)}",
        )
    return get_charge(store, reference)


def account_statement(
    store: Store, account_code: str, *, on_date: str | None = None
) -> values.Report:
    """One account whole: exposure, ageing of pending charges, due dates.

    Pending charges age against the account's terms: a charge older
    than its terms without an invoice is the billing desk's overdue
    work, named here rather than discovered at month end.
    """
    account = get_account(store, account_code)
    judged = values.date_or_today(on_date, field="on")
    charges = list_charges(store, account_code=account.code)
    aged: list[values.Report] = []
    for charge in charges:
        if charge.status != "pending":
            continue
        charged_day = date.fromisoformat(charge.charged_on)
        due = charged_day + timedelta(days=account.terms_days)
        aged.append(
            {
                "reference": charge.reference,
                "charged_on": charge.charged_on,
                "due_on": due.isoformat(),
                "age_days": (judged - charged_day).days,
                "overdue": judged > due,
                **records.money_presentation(amount=charge.amount_cents),
            }
        )
    return {
        **account.to_dict(),
        "on_date": judged.isoformat(),
        "charges": [charge.to_dict() for charge in charges],
        "charge_count": len(charges),
        "pending_ageing": aged,
        "overdue_pending": sum(1 for row in aged if row["overdue"]),
        "partial": any(bool(row["overdue"]) for row in aged) or account.headroom_cents < 0,
    }
