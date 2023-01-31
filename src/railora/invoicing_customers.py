"""Freight customers: credit limits, terms and suspension.

Split from :mod:`railora.invoicing` at the customer seam: who may be
billed, on what credit limit and terms, and whether they are suspended
live here, while the invoices raised against that credit live there.
Issuing consults this module through ``get_customer`` so a suspension
or a tightened limit takes effect on the next invoice, never
retroactively on bills already issued.
"""

from __future__ import annotations

from dataclasses import dataclass

from railora import records, values
from railora.errors import ConflictError, StateError
from railora.records import get_one
from railora.store import Store, utc_now_iso

CUSTOMER_STATUSES = ("active", "suspended")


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


_customer_from_row = records.row_factory(FreightCustomer)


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
