"""Lease lifecycle endings: renewal, break termination and expiry.

Split from :mod:`railora.leases` at the lifecycle seam: creation and
the lettability rules stay there, while the ways a live lease ends --
renewed into a successor term, terminated early at a reached break
date with notice served, or expired once its term has run out --
live here and reuse those same rules, so a renewal can never smuggle
in terms a fresh lease would have been refused.
"""

from __future__ import annotations

from datetime import date, timedelta

from railora import leases, retail, values
from railora.errors import ConflictError, StateError, ValidationError
from railora.store import Store


def _active_lease(store: Store, reference: str, action: str) -> leases.RetailLease:
    lease = leases.get_lease(store, reference)
    if lease.status != "active":
        raise StateError(
            f"only an active lease can be {action}; this one is {lease.status}",
            code="lease_not_active",
        )
    return lease


def renew_lease(
    store: Store,
    actor: str | None,
    reference: str,
    *,
    ends_on: str,
    starts_on: str | None = None,
    rent_cents_monthly: int | None = None,
    escalation_percent: int | None = None,
    deposit_cents: int = 0,
    break_on: str | None = None,
    notice_days: int | None = None,
) -> leases.RetailLease:
    """Renew an active lease into a successor term on the same unit.

    The successor starts the day after the current term ends unless a
    later start is stated. Unstated rent carries the escalated rent at
    the new start as its base; the old deposit stays on the old lease
    for return or application, so a renewal deposit is stated afresh.
    """
    with store.mutation(actor) as who:
        old = _active_lease(store, reference, "renewed")
        default_start = date.fromisoformat(old.ends_on) + timedelta(days=1)
        starts_text = starts_on or default_start.isoformat()
        starts, ends, break_day = leases.validated_term(starts_text, ends_on, break_on)
        if starts <= date.fromisoformat(old.ends_on):
            raise ConflictError(
                f"a renewal must start after the current term ends on {old.ends_on}",
                code="lease_renewal_overlaps",
            )
        unit = retail.get_unit(store, old.station_code, old.unit_code)
        tenant = retail.get_tenant(store, old.tenant_code)
        leases.require_lettable(store, unit, tenant, starts)
        leases.require_no_overlap(store, unit.id, starts, ends)
        rent = (
            values.int_range(rent_cents_monthly, "rent_cents_monthly", 1, 10**12)
            if rent_cents_monthly is not None
            else leases.escalated_rent_cents(old, starts)
        )
        terms = {
            "starts": starts,
            "ends": ends,
            "rent_cents_monthly": rent,
            "escalation_percent": (
                values.int_range(escalation_percent, "escalation_percent", 0, 50)
                if escalation_percent is not None
                else old.escalation_percent
            ),
            "deposit_cents": values.int_range(
                deposit_cents, "deposit_cents", 0, 10**12
            ),
            "break_on": break_day,
            "notice_days": (
                values.int_range(notice_days, "notice_days", 0, 730)
                if notice_days is not None
                else old.notice_days
            ),
            "renewed_from_id": old.id,
        }
        new_reference = leases.insert_lease(store, who, unit, tenant.code, **terms)  # type: ignore[arg-type]
        store.audit(
            who,
            "retail.lease_renew",
            "retail_lease",
            new_reference,
            f"renews {old.reference}",
        )
    return leases.get_lease(store, new_reference)


def terminate_lease(
    store: Store,
    actor: str | None,
    reference: str,
    *,
    on_date: str,
    notice_on: str,
    reason: str,
) -> leases.RetailLease:
    """End a lease early at its break date, notice duly served."""
    ends = values.on_day(on_date)
    notice = values.parse_date(notice_on, field="notice_on")
    why = values.require_text(reason, field="reason", max_length=500)
    with store.mutation(actor) as who:
        lease = _active_lease(store, reference, "terminated")
        if not lease.starts_on < ends.isoformat() <= lease.ends_on:
            raise ValidationError(
                f"termination date must fall inside the term {lease.starts_on} to {lease.ends_on}"
            )
        if ends.isoformat() < lease.ends_on and (
            lease.break_on is None or ends.isoformat() < lease.break_on
        ):
            raise ConflictError(
                "the lease has no break clause reached by "
                f"{ends.isoformat()}"
                + (f"; its break date is {lease.break_on}" if lease.break_on else ""),
                code="lease_break_not_reached",
            )
        served = (ends - notice).days
        if served < lease.notice_days:
            raise ConflictError(
                f"notice served on {notice.isoformat()} gives {served} days; "
                f"the lease requires {lease.notice_days}",
                code="lease_notice_short",
            )
        store.execute(
            "UPDATE retail_leases SET status = 'terminated', ended_on = ?, "
            "end_reason = ? WHERE id = ?",
            (ends.isoformat(), why, lease.id),
        )
        store.audit(who, "retail.lease_terminate", "retail_lease", lease.reference, why)
    return leases.get_lease(store, lease.reference)


def expire_lease(
    store: Store, actor: str | None, reference: str, *, on_date: str
) -> leases.RetailLease:
    """Mark a lease ended once its term has run out."""
    expiry_day = values.on_day(on_date)
    with store.mutation(actor) as who:
        lease = _active_lease(store, reference, "expired")
        if expiry_day.isoformat() <= lease.ends_on:
            raise ConflictError(
                f"lease {lease.reference} runs to {lease.ends_on}; it has not expired",
                code="lease_not_expired",
            )
        store.execute(
            "UPDATE retail_leases SET status = 'ended', ended_on = ? WHERE id = ?",
            (lease.ends_on, lease.id),
        )
        store.audit(
            who,
            "retail.lease_expire",
            "retail_lease",
            lease.reference,
            f"term ended {lease.ends_on}",
        )
    return leases.get_lease(store, lease.reference)
