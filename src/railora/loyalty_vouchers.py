"""Loyalty vouchers: minting, lookup and spending against tickets.

Split from :mod:`railora.loyalty` at the voucher seam: members,
points lots, earning and redemption stay there, while the voucher a
redemption (or a service-recovery award) mints -- its expiry, its one
spend against a later ticket, never above that ticket's net price --
lives here. Minting is one shared function so every route that
creates a voucher creates the same shape of row.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from railora import records, tickets, values
from railora.errors import StateError
from railora.records import get_by_reference
from railora.store import Store, utc_now_iso

VOUCHER_EXPIRY_DAYS = 180


@dataclass(frozen=True)
class Voucher(records.Record):
    id: int
    reference: str
    member_code: str
    value_cents: int
    issued_on: str
    expires_on: str
    status: str
    applied_ticket: str | None = None


_voucher_from_row = records.row_factory(Voucher)
_VOUCHER_SELECT = (
    "SELECT v.id, v.reference, m.code AS member_code, v.value_cents, "
    "v.issued_on, v.expires_on, v.status, v.applied_ticket "
    "FROM loyalty_vouchers v JOIN loyalty_members m ON m.id = v.member_id "
)


def get_voucher(store: Store, reference: str) -> Voucher:
    return get_by_reference(
        store,
        _VOUCHER_SELECT + "WHERE v.reference = ?",
        reference,
        _voucher_from_row,
        "loyalty voucher",
    )


def apply_voucher(
    store: Store,
    actor: str | None,
    reference: str,
    ticket_reference: str,
    *,
    applied_on: str,
) -> dict[str, object]:
    """Spend a voucher against a later ticket; value never exceeds its price."""
    applied = values.parse_date(applied_on, field="applied date")
    with store.mutation(actor) as who:
        voucher = get_voucher(store, reference)
        if voucher.status != "live":
            raise StateError(
                f"voucher {voucher.reference} is {voucher.status}",
                code="loyalty_voucher_spent",
            )
        if applied.isoformat() > voucher.expires_on:
            raise StateError(
                f"voucher {voucher.reference} expired on {voucher.expires_on}",
                code="loyalty_voucher_expired",
            )
        presented = tickets.get_ticket(store, ticket_reference)
        if presented.status == "refunded":
            raise StateError(
                f"ticket {presented.reference} was refunded",
                code="loyalty_ticket_refunded",
            )
        discount = min(voucher.value_cents, presented.net_paid_cents)
        store.execute(
            "UPDATE loyalty_vouchers SET status = 'applied', applied_ticket = ?, "
            "applied_on = ? WHERE id = ?",
            (presented.reference, applied.isoformat(), voucher.id),
        )
        store.audit(
            who,
            "loyalty.voucher_apply",
            "loyalty_member",
            voucher.member_code,
            f"{voucher.reference} against {presented.reference}",
        )
    return {
        "voucher": voucher.reference,
        "member": voucher.member_code,
        "ticket": presented.reference,
        "discount_cents": discount,
        "ticket_net_cents": presented.net_paid_cents,
        "payable_cents": presented.net_paid_cents - discount,
    }


def issue_voucher(store: Store, member_id: int, *, value_cents: int, issued_on: date) -> Voucher:
    """Mint one live voucher; the caller owns the transaction and audit."""
    reference = records.new_reference(store, "loyalty_vouchers", "L")
    expires = issued_on + timedelta(days=VOUCHER_EXPIRY_DAYS)
    store.insert_id(
        "INSERT INTO loyalty_vouchers(reference, member_id, value_cents, "
        "issued_on, expires_on, created_at) VALUES (?, ?, ?, ?, ?, ?)",
        (
            reference,
            member_id,
            value_cents,
            issued_on.isoformat(),
            expires.isoformat(),
            utc_now_iso(),
        ),
    )
    return get_voucher(store, reference)
