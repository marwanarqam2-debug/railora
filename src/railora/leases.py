"""Retail leases: creation terms and the lettability rules.

A lease lets one retail unit to one tenant for a term at a monthly
rent that escalates by a fixed percent on each anniversary. The
cross-entity rules are the point: a unit may carry only one lease
covering any given day, the station must have opened by the start
date, a tenant in rent arrears may not take another unit, and early
termination needs both a reached break date and the notice period
served. Rent for a month bills through the existing invoice
lifecycle -- a draft invoice with one lease line, issued against the
tenant's billing-customer credit limit -- so payment, credit notes,
voiding and overdue balances behave exactly as freight bills do.
Deposits are a small ledger of received/applied/returned events; the
held balance is always derived, never stored. Renewal, termination
and expiry live in :mod:`railora.lease_lifecycle`; rent invoicing
and deposit events in :mod:`railora.lease_billing`.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from railora import invoicing, network, records, retail, values
from railora.errors import ConflictError, StateError, ValidationError
from railora.store import Store, utc_now_iso

LEASE_STATUSES = ("active", "ended", "terminated")


@dataclass(frozen=True)
class RetailLease(records.Record):
    id: int
    reference: str
    unit_id: int
    station_code: str
    unit_code: str
    tenant_code: str
    starts_on: str
    ends_on: str
    rent_cents_monthly: int
    escalation_percent: int
    deposit_cents: int
    break_on: str | None
    notice_days: int
    status: str
    ended_on: str | None
    end_reason: str | None
    renewed_from_id: int | None
    created_by: str
    deposit_held_cents: int = 0

    presentation_drop = (
        "id",
        "unit_id",
        "rent_cents_monthly",
        "deposit_cents",
        "deposit_held_cents",
        "renewed_from_id",
    )

    @property
    def effective_end(self) -> str:
        """Last day the tenant holds the unit, termination included."""
        return self.ended_on or self.ends_on

    def presentation_extra(self) -> dict[str, object]:
        return records.money_presentation(
            rent_monthly=self.rent_cents_monthly,
            deposit=self.deposit_cents,
            deposit_held=self.deposit_held_cents,
        )


_LEASE_SELECT = (
    "SELECT l.*, u.station_code AS station_code, u.code AS unit_code, "
    "(SELECT COALESCE(SUM(CASE kind WHEN 'received' THEN amount_cents "
    "ELSE -amount_cents END), 0) FROM retail_deposit_events "
    "WHERE lease_id = l.id) AS deposit_held_cents "
    "FROM retail_leases l JOIN retail_units u ON u.id = l.unit_id "
)
_lease_from_row = records.row_factory(RetailLease)


def get_lease(store: Store, reference: str) -> RetailLease:
    return records.get_by_reference(
        store,
        _LEASE_SELECT + "WHERE l.reference = ?",
        reference,
        _lease_from_row,
        "retail lease",
        "retail_lease_not_found",
    )


def list_leases(
    store: Store,
    *,
    station_code: str | None = None,
    tenant_code: str | None = None,
    status: str | None = None,
) -> list[RetailLease]:
    station = network.require_station_code(store, station_code) if station_code else None
    tenant = values.code_or_none(tenant_code, field="tenant code")
    wanted = values.choice_or_none(status, LEASE_STATUSES, field="status")
    return store.query(
        _LEASE_SELECT
        + "WHERE (? IS NULL OR u.station_code = ?) AND (? IS NULL OR l.tenant_code = ?) "
        "AND (? IS NULL OR l.status = ?) ORDER BY l.starts_on, l.id",
        (station, station, tenant, tenant, wanted, wanted),
        _lease_from_row,
    )


def escalated_rent_cents(lease: RetailLease, on_day: date) -> int:
    """Monthly rent on a day, escalated on each lease anniversary."""
    start = date.fromisoformat(lease.starts_on)
    years = on_day.year - start.year
    if (on_day.month, on_day.day) < (start.month, start.day):
        years -= 1
    if years <= 0 or lease.escalation_percent == 0:
        return lease.rent_cents_monthly
    numerator = lease.rent_cents_monthly * (100 + lease.escalation_percent) ** years
    denominator = 100**years
    return int((numerator + denominator // 2) // denominator)


def _overdue_rent_cents(store: Store, tenant_code: str, on_day: date) -> int:
    """Unpaid rent balance past its due date for one tenant."""
    return invoicing.open_balance_cents(
        store, customer_code=tenant_code, due_before=on_day.isoformat(), rent_only=True
    )


def require_lettable(
    store: Store, unit: retail.RetailUnit, tenant: retail.RetailTenant, starts: date
) -> None:
    """Unit, station and tenant must all allow a lease starting that day."""
    if unit.status != "available":
        raise StateError(
            f"retail unit {unit.ref} is {unit.status}; only an available unit can be let",
            code="retail_unit_not_available",
        )
    station = network.get_station(store, unit.station_code)
    if station.opened_on and station.opened_on > starts.isoformat():
        raise ConflictError(
            f"station {station.code} opens on {station.opened_on}, "
            f"after the lease start {starts.isoformat()}",
            code="station_not_open",
        )
    if tenant.status != "active":
        raise StateError(
            f"tenant {tenant.code} is suspended; no new leases",
            code="retail_tenant_suspended",
        )
    arrears = _overdue_rent_cents(store, tenant.code, starts)
    if arrears > 0:
        raise ConflictError(
            f"tenant {tenant.code} owes {values.format_money(arrears)} in overdue rent; "
            "clear the arrears before taking another unit",
            code="tenant_in_arrears",
        )


def require_no_overlap(
    store: Store, unit_id: int, starts: date, ends: date, *, excluding_id: int = 0
) -> None:
    overlapping = store.fetchone(
        "SELECT reference FROM retail_leases WHERE unit_id = ? AND id <> ? "
        "AND starts_on <= ? AND COALESCE(ended_on, ends_on) >= ? "
        "ORDER BY starts_on LIMIT 1",
        (unit_id, excluding_id, ends.isoformat(), starts.isoformat()),
    )
    if overlapping is not None:
        raise ConflictError(
            f"lease {overlapping['reference']} already covers part of "
            f"{starts.isoformat()} to {ends.isoformat()} for this unit; "
            "one lease may cover a unit on any given day",
            code="lease_overlap",
        )


def insert_lease(
    store: Store,
    who: str,
    unit: retail.RetailUnit,
    tenant_code: str,
    *,
    starts: date,
    ends: date,
    rent_cents_monthly: int,
    escalation_percent: int,
    deposit_cents: int,
    break_on: date | None,
    notice_days: int,
    renewed_from_id: int | None,
) -> str:
    reference = records.new_reference(store, "retail_leases", "LS")
    lease_id = store.insert_id(
        "INSERT INTO retail_leases(reference, unit_id, tenant_code, starts_on, ends_on, "
        "rent_cents_monthly, escalation_percent, deposit_cents, break_on, notice_days, "
        "status, renewed_from_id, created_by, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?, ?)",
        (
            reference,
            unit.id,
            tenant_code,
            starts.isoformat(),
            ends.isoformat(),
            rent_cents_monthly,
            escalation_percent,
            deposit_cents,
            break_on.isoformat() if break_on else None,
            notice_days,
            renewed_from_id,
            who,
            utc_now_iso(),
        ),
    )
    if deposit_cents > 0:
        store.execute(
            "INSERT INTO retail_deposit_events(lease_id, kind, amount_cents, event_on, "
            "actor, note, created_at) VALUES (?, 'received', ?, ?, ?, 'lease deposit', ?)",
            (lease_id, deposit_cents, starts.isoformat(), who, utc_now_iso()),
        )
    store.audit(
        who,
        "retail.lease_create",
        "retail_lease",
        reference,
        f"{unit.ref} to {tenant_code} {starts.isoformat()}..{ends.isoformat()} "
        f"rent {values.format_money(rent_cents_monthly)}/month",
    )
    return reference


def validated_term(
    starts_on: str, ends_on: str, break_on: str | None
) -> tuple[date, date, date | None]:
    starts = values.parse_date(starts_on, field="starts_on")
    ends = values.parse_date(ends_on, field="ends_on")
    if ends <= starts:
        raise ValidationError("a lease must end after it starts")
    break_day = values.parse_date(break_on, field="break_on") if break_on else None
    if break_day is not None and not starts < break_day < ends:
        raise ValidationError("a break date must fall inside the lease term")
    return starts, ends, break_day


def create_lease(
    store: Store,
    actor: str | None,
    station_code: str,
    unit_code: str,
    tenant_code: str,
    *,
    starts_on: str,
    ends_on: str,
    rent_cents_monthly: int,
    escalation_percent: int = 0,
    deposit_cents: int = 0,
    break_on: str | None = None,
    notice_days: int = 90,
) -> RetailLease:
    starts, ends, break_day = validated_term(starts_on, ends_on, break_on)
    rent = values.int_range(rent_cents_monthly, "rent_cents_monthly", 1, 10**12)
    escalation = values.int_range(escalation_percent, "escalation_percent", 0, 50)
    deposit = values.int_range(deposit_cents, "deposit_cents", 0, 10**12)
    notice = values.int_range(notice_days, "notice_days", 0, 730)
    with store.mutation(actor) as who:
        unit = retail.get_unit(store, station_code, unit_code)
        tenant = retail.get_tenant(store, tenant_code)
        require_lettable(store, unit, tenant, starts)
        require_no_overlap(store, unit.id, starts, ends)
        reference = insert_lease(
            store,
            who,
            unit,
            tenant.code,
            starts=starts,
            ends=ends,
            rent_cents_monthly=rent,
            escalation_percent=escalation,
            deposit_cents=deposit,
            break_on=break_day,
            notice_days=notice,
            renewed_from_id=None,
        )
    return get_lease(store, reference)
