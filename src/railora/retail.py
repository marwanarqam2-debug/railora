"""Station retail units and the tenants who trade from them.

A retail unit is a lettable space at a station -- a cafe, kiosk, shop
or vending pitch -- with a floor area and a letting status. Whether a
unit is *occupied* is never stored here: occupancy is derived from the
leases in :mod:`railora.leases` covering a given day, so a future
renewal and a present tenant can coexist in the records without either
claiming the unit today. The stored status only says whether the unit
may be let at all (available), is being worked on (maintenance) or is
withdrawn (closed).

A tenant is a trading business. Rent bills through the existing
invoice lifecycle, so registering a tenant also registers the same
code as a billing customer with a credit limit and payment terms; if
the business already bills freight under that code, the existing
customer record is reused and its limit and terms stand.
"""

from __future__ import annotations

from dataclasses import dataclass

from railora import invoicing_customers, network, records, values
from railora.errors import (
    ConflictError,
    StateError,
    Transitions,
    ValidationError,
)
from railora.records import insert_register
from railora.store import Store, utc_now_iso

UNIT_KINDS = ("cafe", "shop", "kiosk", "vending", "office", "storage", "advertising")
UNIT_STATUSES = ("available", "maintenance", "closed")
TENANT_STATUSES = ("active", "suspended")
_UNIT_TRANSITIONS: Transitions = {
    "available": ("maintenance", "closed"),
    "maintenance": ("available", "closed"),
    "closed": ("available", "maintenance"),
}
# A tenant with no stated limit may owe up to this much rent at once;
# roughly a year of a mid-sized station shop.
DEFAULT_CREDIT_LIMIT_CENTS = 10_000_000


@dataclass(frozen=True)
class RetailUnit(records.ReferencedRecord):
    id: int
    station_code: str
    code: str
    kind: str
    name: str
    area_sqm: int
    status: str

    @property
    def ref(self) -> str:
        """Station-qualified identity used in audit rows and messages."""
        return f"{self.station_code}/{self.code}"


@dataclass(frozen=True)
class RetailTenant(records.Record):
    code: str
    name: str
    contact: str
    status: str


_unit_from_row = records.row_factory(RetailUnit)
_tenant_from_row = records.row_factory(RetailTenant)


def add_unit(
    store: Store,
    actor: str | None,
    station_code: str,
    unit_code: str,
    kind: str,
    name: str,
    *,
    area_sqm: int,
) -> RetailUnit:
    chosen_kind = values.require_choice(kind, UNIT_KINDS, field="kind")
    unit_code = values.require_code(unit_code, field="unit code")
    unit_name = values.require_text(name, field="unit name", max_length=120)
    area = values.int_range(area_sqm, "area_sqm", 1, 100000)
    with store.mutation(actor) as who:
        unit_station = network.require_station_code(store, station_code)
        existing_unit = store.fetchone(
            "SELECT id FROM retail_units WHERE station_code = ? AND code = ?",
            (unit_station, unit_code),
        )
        if existing_unit is not None:
            raise ConflictError(
                f"retail unit {unit_code} already exists at {unit_station}",
                code="retail_unit_exists",
            )
        insert_register(
            store,
            who,
            "retail_units",
            (
                "retail.unit_add",
                "retail_unit",
                f"{unit_station}/{unit_code}",
                f"{chosen_kind} {area}sqm",
            ),
            station_code=unit_station,
            code=unit_code,
            kind=chosen_kind,
            name=unit_name,
            area_sqm=area,
            status="available",
        )
    return get_unit(store, unit_station, unit_code)


def get_unit(store: Store, station_code: str, code: str) -> RetailUnit:
    unit_station = network.require_station_code(store, station_code)
    wanted = values.require_code(code, field="unit code")
    unit_row = store.fetchone(
        "SELECT * FROM retail_units WHERE station_code = ? AND code = ?",
        (unit_station, wanted),
    )
    return _unit_from_row(
        records.require_found(
            unit_row,
            f"retail unit {wanted} at {unit_station} does not exist",
            "retail_unit_not_found",
        )
    )


list_units = records.list_factory(
    "SELECT * FROM retail_units ",
    _unit_from_row,
    "station_code, code",
    (
        records.station_filter("station_code"),
        records.choice_filter("status", "status", UNIT_STATUSES, field="status"),
        records.choice_filter("kind", "kind", UNIT_KINDS, field="kind"),
    ),
)


def _covering_lease(store: Store, unit_id: int, on_date: str | None) -> str | None:
    """Reference of an active lease blocking a unit status change."""
    blocking_row = store.fetchone(
        "SELECT reference FROM retail_leases WHERE unit_id = ? AND status = 'active' "
        "AND (? IS NULL OR (starts_on <= ? AND COALESCE(ended_on, ends_on) >= ?)) "
        "ORDER BY starts_on LIMIT 1",
        (unit_id, on_date, on_date, on_date),
    )
    return str(blocking_row["reference"]) if blocking_row is not None else None


def transition_unit(
    store: Store,
    actor: str | None,
    station_code: str,
    unit_code: str,
    status: str,
    *,
    reason: str = "",
    on_date: str | None = None,
) -> RetailUnit:
    """Withdraw a unit from letting, or return it to the market.

    A unit under a live lease may not be sent to maintenance or closed:
    without an effective date any active lease blocks the change, with
    one only a lease covering that day does, so works can be booked
    into the gap between two leases.
    """
    wanted = values.require_choice(status, UNIT_STATUSES, field="status")
    effective = values.date_or_none(on_date, field="on_date")

    def guard(_who: str, unit: RetailUnit, move: str) -> None:
        if move != "available":
            blocking = _covering_lease(store, unit.id, effective)
            if blocking is not None:
                raise ConflictError(
                    f"retail unit {unit.ref} is let under lease {blocking}; "
                    "end or terminate the lease before withdrawing the unit",
                    code="retail_unit_let",
                )

    unit_spec = records.TransitionSpec(
        statuses=UNIT_STATUSES,
        transitions=_UNIT_TRANSITIONS,
        table="retail_units",
        label="retail unit",
        action_prefix="retail.unit",
        entity="retail_unit",
    )
    return unit_spec.move(
        store,
        actor,
        wanted,
        lambda: get_unit(store, station_code, unit_code),
        lambda row, move: reason.strip() or f"{row.status}->{move}",
        guard,
        entity_id=lambda row: row.ref,
    )


def add_tenant(
    store: Store,
    actor: str | None,
    code: str,
    name: str,
    *,
    contact: str = "",
    credit_limit_cents: int = DEFAULT_CREDIT_LIMIT_CENTS,
    terms_days: int = 14,
) -> RetailTenant:
    """Register a tenant and, unless it already exists, its billing customer."""
    tenant_code = values.require_code(code, field="tenant code")
    tenant_name = values.require_text(name, field="tenant name", max_length=120)
    contact_text = contact.strip()
    if len(contact_text) > 200:
        raise ValidationError("contact must be at most 200 characters")
    limit = values.int_range(credit_limit_cents, "credit_limit_cents", 0, 10**12)
    terms = values.int_range(terms_days, "terms_days", 0, 90)
    with store.mutation(actor) as who:
        if store.fetchone(
            "SELECT code FROM retail_tenants WHERE code = ?", (tenant_code,)
        ):
            raise ConflictError(
                f"retail tenant {tenant_code} already exists",
                code="retail_tenant_exists",
            )
        store.execute(
            "INSERT INTO retail_tenants(code, name, contact, status, created_by, created_at) "
            "VALUES (?, ?, ?, 'active', ?, ?)",
            (tenant_code, tenant_name, contact_text, who, utc_now_iso()),
        )
        known_customer = store.fetchone(
            "SELECT code FROM freight_customers WHERE code = ?", (tenant_code,)
        )
        if known_customer is None:
            invoicing_customers.add_customer(
                store,
                who,
                tenant_code,
                tenant_name,
                credit_limit_cents=limit,
                terms_days=terms,
            )
        store.audit(who, "retail.tenant_add", "retail_tenant", tenant_code, tenant_name)
    return get_tenant(store, tenant_code)


get_tenant = records.key_getter(
    "SELECT * FROM retail_tenants WHERE code = ?",
    _tenant_from_row,
    "retail tenant",
    "retail_tenant_not_found",
    prepare=lambda code: values.require_code(str(code), field="tenant code"),
)


list_tenants = records.list_factory(
    "SELECT * FROM retail_tenants ",
    _tenant_from_row,
    "code",
    (records.choice_filter("status", "status", TENANT_STATUSES, field="status"),),
)


def set_tenant_status(
    store: Store, actor: str | None, code: str, status: str
) -> RetailTenant:
    """Suspend or reactivate a tenant; suspension blocks new leases.

    The billing customer is deliberately untouched: a tenant suspended
    from trading at stations may still owe, and be billed for, freight.
    """
    wanted = values.require_choice(status, TENANT_STATUSES, field="status")
    with store.mutation(actor) as who:
        tenant = get_tenant(store, code)
        if tenant.status == wanted:
            raise StateError(
                f"tenant {tenant.code} is already {wanted}",
                code="retail_tenant_status_unchanged",
            )
        store.execute(
            "UPDATE retail_tenants SET status = ? WHERE code = ?", (wanted, tenant.code)
        )
        store.audit(
            who, f"retail.tenant_{wanted}", "retail_tenant", tenant.code, wanted
        )
    return get_tenant(store, code)


def tenant_billing(store: Store, code: str) -> values.Report:
    """Tenant plus the billing customer rent invoices are raised against."""
    tenant = get_tenant(store, code)
    customer = invoicing_customers.get_customer(store, tenant.code)
    return {**tenant.to_dict(), "billing_customer": customer.to_dict()}
