"""Freight invoicing reports: overdue, statements and range totals.

Split from :mod:`railora.invoicing` at the reporting seam: customers,
invoices, payments and credit notes live there, while the derived
views over them live here. Balances come from the invoice records
themselves, so a report can never disagree with the invoice it sums.
"""

from __future__ import annotations

from datetime import date

from railora import invoicing, invoicing_customers, records, values
from railora.store import Store


def _issued_between(
    store: Store, from_date: str, to_date: str, customer_code: str | None = None
) -> tuple[dict[str, object], list[invoicing.FreightInvoice]]:
    start, end = values.parse_date_range(from_date, to_date, max_days=366)
    invoices = [
        invoice
        for invoice in invoicing.list_invoices(store, customer_code=customer_code)
        if invoice.issued_on and start.isoformat() <= invoice.issued_on <= end.isoformat()
    ]
    return values.range_fields(start, end), invoices


def overdue_invoices(store: Store, on_date: str) -> list[dict[str, object]]:
    """Open invoices past due, oldest due date first, with days overdue."""
    overdue_day = values.parse_date(on_date, field="date")
    entries = []
    for invoice in invoicing.list_invoices(store):
        if invoice.status not in invoicing.OPEN_INVOICES or not invoice.due_on:
            continue
        due = date.fromisoformat(invoice.due_on)
        if due < overdue_day:
            entries.append(
                {
                    **invoice.to_dict(),
                    "days_overdue": (overdue_day - due).days,
                }
            )
    entries.sort(key=lambda entry: str(entry["due_on"]))
    return entries


def customer_statement(
    store: Store, customer_code: str, from_date: str, to_date: str
) -> dict[str, object]:
    """A customer's invoices in a range with outstanding and headroom."""
    customer = invoicing_customers.get_customer(store, customer_code)
    envelope, invoices = _issued_between(store, from_date, to_date, customer.code)
    outstanding = invoicing.outstanding_cents(store, customer.code)
    return {
        **envelope,
        "customer": customer.to_dict(),
        "invoices": [invoice.to_dict() for invoice in invoices],
        "invoice_count": len(invoices),
        "invoiced_cents": sum(invoice.total_cents for invoice in invoices),
        "paid_cents": sum(invoice.paid_cents for invoice in invoices),
        "credited_cents": sum(invoice.credited_cents for invoice in invoices),
        "outstanding_cents": outstanding,
        "credit_headroom_cents": customer.credit_limit_cents - outstanding,
        "partial": outstanding > 0,
    }


def invoicing_report(store: Store, from_date: str, to_date: str) -> dict[str, object]:
    """Invoices issued in a range by customer and status."""
    envelope, invoices = _issued_between(store, from_date, to_date)
    groups: dict[tuple[str, str], dict[str, object]] = {}
    for invoice in invoices:
        key = (invoice.customer_code, invoice.status)
        group = groups.setdefault(
            key,
            {
                "customer": invoice.customer_code,
                "status": invoice.status,
                "invoices": 0,
                "total_cents": 0,
                "balance_cents": 0,
            },
        )
        group["invoices"] = records.as_int(group["invoices"]) + 1
        group["total_cents"] = records.as_int(group["total_cents"]) + invoice.total_cents
        group["balance_cents"] = records.as_int(group["balance_cents"]) + invoice.balance_cents
    ordered = [groups[key] for key in sorted(groups)]
    return {
        **envelope,
        "groups": ordered,
        "invoices": len(invoices),
        "total_cents": sum(invoice.total_cents for invoice in invoices),
        "balance_cents": sum(invoice.balance_cents for invoice in invoices),
        "partial": any(invoice.status in invoicing.OPEN_INVOICES for invoice in invoices),
    }


def invoice_aging(store: Store, on_date: str) -> dict[str, object]:
    """Open balances bucketed by how far past due they are on a date.

    Buckets are current (not yet due), 1-30, 31-60, 61-90 and over 90
    days overdue, so credit control can see whether arrears are fresh
    or stale at a glance. Draft and void invoices carry no receivable
    and are excluded.
    """
    invoice_day = values.parse_date(on_date, field="date")
    buckets = {"current": 0, "1_30": 0, "31_60": 0, "61_90": 0, "over_90": 0}
    counts = dict.fromkeys(buckets, 0)
    for invoice in invoicing.list_invoices(store):
        if invoice.status not in invoicing.OPEN_INVOICES or not invoice.due_on:
            continue
        overdue_days = (invoice_day - date.fromisoformat(invoice.due_on)).days
        if overdue_days <= 0:
            bucket = "current"
        elif overdue_days <= 30:
            bucket = "1_30"
        elif overdue_days <= 60:
            bucket = "31_60"
        elif overdue_days <= 90:
            bucket = "61_90"
        else:
            bucket = "over_90"
        buckets[bucket] += invoice.balance_cents
        counts[bucket] += 1
    return {
        "on": invoice_day.isoformat(),
        "buckets_cents": buckets,
        "bucket_counts": counts,
        "total_open_cents": sum(buckets.values()),
        "overdue_cents": sum(buckets.values()) - buckets["current"],
        "partial": buckets["over_90"] > 0,
    }
