"""Lease billing: monthly rent invoices and the deposit ledger.

Split from :mod:`railora.leases` at the money seam: the lease term
itself lives there, while billing a month of rent through the invoice
lifecycle and applying or returning the deposit held against a lease
live here. Deposit application moves money as an invoicing credit
note, so segregation of duties applies exactly as it does to freight.
"""

from __future__ import annotations

from datetime import date, timedelta

from railora import invoicing, invoicing_payments, leases, records, values
from railora.errors import ConflictError, StateError, ValidationError
from railora.store import Store, utc_now_iso


def _period_start(period: str) -> date:
    text = period.strip()
    try:
        parsed = date.fromisoformat(f"{text}-01")
    except ValueError:
        raise ValidationError(f"rent period must be YYYY-MM, got {period!r}") from None
    if len(text) != 7 or parsed.strftime("%Y-%m") != text:
        raise ValidationError(f"rent period must be YYYY-MM, got {period!r}")
    return parsed


def invoice_rent(
    store: Store,
    actor: str | None,
    reference: str,
    *,
    period: str,
    issued_on: str | None = None,
) -> invoicing.FreightInvoice:
    """Bill one month of rent, issued through the invoice lifecycle.

    The period month must overlap the lease's effective term, so the
    final month of a terminated lease still bills and a month after
    the tenant left does not. One live invoice per lease and period:
    voiding a rent invoice releases the period for re-billing.
    """
    period_day = _period_start(period)
    next_month = (period_day + timedelta(days=32)).replace(day=1)
    with store.mutation(actor) as who:
        lease = leases.get_lease(store, reference)
        if (
            period_day.isoformat() > lease.effective_end
            or (next_month - timedelta(days=1)).isoformat() < lease.starts_on
        ):
            raise ConflictError(
                f"period {period} does not overlap lease {lease.reference} "
                f"({lease.starts_on} to {lease.effective_end})",
                code="rent_period_outside_term",
            )
        billed = store.fetchone(
            "SELECT i.reference AS reference FROM freight_invoice_lines l "
            "JOIN freight_invoices i ON i.id = l.invoice_id "
            "WHERE l.lease_id = ? AND l.rent_period = ? AND i.status <> 'void'",
            (lease.id, period_day.strftime("%Y-%m")),
        )
        if billed is not None:
            raise ConflictError(
                f"rent for {period} is already on invoice {billed['reference']}",
                code="rent_period_invoiced",
            )
        amount = leases.escalated_rent_cents(lease, period_day)
        invoice_id, invoice_reference = invoicing.draft_invoice(
            store, who, lease.tenant_code
        )
        store.execute(
            "INSERT INTO freight_invoice_lines(invoice_id, lease_id, rent_period, "
            "amount_cents, description) VALUES (?, ?, ?, ?, ?)",
            (
                invoice_id,
                lease.id,
                period_day.strftime("%Y-%m"),
                amount,
                f"rent {lease.station_code}/{lease.unit_code} "
                f"{period_day.strftime('%Y-%m')} lease {lease.reference}",
            ),
        )
        store.audit(
            who,
            "retail.rent_invoice",
            "retail_lease",
            lease.reference,
            f"{period_day.strftime('%Y-%m')} {values.format_money(amount)} on {invoice_reference}",
        )
        return invoicing.issue_invoice(
            store, who, invoice_reference, issued_on=issued_on
        )


def _deposit_event(
    store: Store,
    who: str,
    lease: leases.RetailLease,
    kind: str,
    amount: int,
    event_on: date,
    invoice_reference: str | None,
    note: str,
) -> None:
    store.execute(
        "INSERT INTO retail_deposit_events(lease_id, kind, amount_cents, event_on, "
        "invoice_reference, actor, note, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (
            lease.id,
            kind,
            amount,
            event_on.isoformat(),
            invoice_reference,
            who,
            note,
            utc_now_iso(),
        ),
    )
    store.audit(
        who,
        f"retail.deposit_{kind}",
        "retail_lease",
        lease.reference,
        f"{values.format_money(amount)}"
        + (f" against {invoice_reference}" if invoice_reference else ""),
    )


def _held_or_refuse(lease: leases.RetailLease, amount: int) -> None:
    if amount > lease.deposit_held_cents:
        raise ConflictError(
            f"{values.format_money(amount)} exceeds the "
            f"{values.format_money(lease.deposit_held_cents)} deposit held "
            f"on lease {lease.reference}",
            code="deposit_insufficient",
        )


def _deposit_request(
    store: Store, reference: str, amount_cents: int, on_date: str
) -> tuple[leases.RetailLease, int, date]:
    lease = leases.get_lease(store, reference)
    amount = values.int_range(amount_cents, "amount_cents", 1, 10**12)
    _held_or_refuse(lease, amount)
    return lease, amount, values.on_day(on_date)


def apply_deposit(
    store: Store,
    actor: str | None,
    reference: str,
    invoice_reference: str,
    *,
    amount_cents: int,
    on_date: str,
    reason: str = "deposit applied to rent arrears",
) -> leases.RetailLease:
    """Apply held deposit against a rent invoice for the same lease.

    The money moves as a credit note through invoicing, so the
    segregation rule stands: whoever created the rent invoice cannot
    be the person who applies the deposit against it.
    """
    with store.mutation(actor) as who:
        lease, amount, day = _deposit_request(store, reference, amount_cents, on_date)
        invoice = invoicing.get_invoice(store, invoice_reference)
        line = store.fetchone(
            "SELECT id FROM freight_invoice_lines WHERE invoice_id = ? AND lease_id = ?",
            (invoice.id, lease.id),
        )
        if line is None:
            raise ConflictError(
                f"invoice {invoice.reference} does not bill lease {lease.reference}",
                code="deposit_invoice_mismatch",
            )
        invoicing_payments.credit_note(
            store,
            who,
            invoice.reference,
            amount_cents=amount,
            reason=reason,
            issued_on=day.isoformat(),
        )
        _deposit_event(
            store, who, lease, "applied", amount, day, invoice.reference, reason
        )
    return leases.get_lease(store, reference)


def return_deposit(
    store: Store,
    actor: str | None,
    reference: str,
    *,
    amount_cents: int,
    on_date: str,
) -> leases.RetailLease:
    """Return held deposit once the lease is over and rent is settled."""
    with store.mutation(actor) as who:
        lease, amount, day = _deposit_request(store, reference, amount_cents, on_date)
        if lease.status == "active":
            raise StateError(
                f"lease {lease.reference} is still active; its deposit stays held",
                code="lease_still_active",
            )
        open_balance = invoicing.open_balance_cents(store, lease_id=lease.id)
        if open_balance > 0:
            raise ConflictError(
                f"lease {lease.reference} still owes "
                f"{values.format_money(open_balance)} in rent; apply the deposit "
                "or settle the invoices before returning it",
                code="deposit_arrears_outstanding",
            )
        _deposit_event(
            store, who, lease, "returned", amount, day, None, "deposit returned"
        )
    return leases.get_lease(store, reference)


def lease_detail(store: Store, reference: str) -> values.Report:
    """One lease with its deposit ledger and rent invoices."""
    lease = leases.get_lease(store, reference)
    events = records.dict_rows(
        store,
        "SELECT kind, amount_cents, event_on, invoice_reference, actor, note "
        "FROM retail_deposit_events WHERE lease_id = ? ORDER BY id",
        (lease.id,),
    )
    rent_invoices = records.dict_rows(
        store,
        "SELECT i.reference AS reference, l.rent_period AS period, "
        "i.status AS status, i.issued_on AS issued_on, i.due_on AS due_on, "
        "l.amount_cents AS amount_cents, "
        "l.amount_cents "
        "- (SELECT COALESCE(SUM(amount_cents), 0) FROM freight_payments "
        "   WHERE invoice_id = i.id) "
        "- (SELECT COALESCE(SUM(amount_cents), 0) FROM freight_credit_notes "
        "   WHERE invoice_id = i.id) AS balance_cents "
        "FROM freight_invoice_lines l JOIN freight_invoices i ON i.id = l.invoice_id "
        "WHERE l.lease_id = ? ORDER BY l.rent_period, i.id",
        (lease.id,),
    )
    return {**lease.to_dict(), "deposit_events": events, "rent_invoices": rent_invoices}
