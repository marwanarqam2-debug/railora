"""Catalogue entry detail: one entry whole beside its fare."""

from __future__ import annotations

from railora import revenue, tickets, values
from railora.store import Store


def entry_detail(store: Store, code: str) -> values.Report:
    """One catalogue entry whole: fare, policy ladder, rules, quotas."""
    entry = revenue.get_entry(store, code)
    fare = tickets.get_fare(store, entry.fare_code)
    tiers = (
        revenue.list_tiers(store, policy_code=entry.refund_policy_code)
        if entry.refund_policy_code
        else []
    )
    return {
        **entry.to_dict(),
        "fare_name": fare.name,
        "fare_refundable": fare.refundable,
        "refund_tiers": [tier.to_dict() for tier in tiers],
        "partial": entry.status != "active",
    }
