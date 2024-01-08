"""Depot fuel stock: deliveries in, issues to diesel units out.

Stock is never stored: a depot's level is deliveries minus issues
over its movement ledger, so the level and the audit trail cannot
disagree. Quantities are integer milli-litres and money integer USD
cents. A delivery is priced per litre; an issue is valued at the
depot's weighted-average cost of the stock on hand, frozen on the
movement. An issue may not exceed the stock on hand and may only go
to a diesel unit; a delivery may not overflow the depot capacity.
"""

from __future__ import annotations

from dataclasses import dataclass

from railora import network, records, stock, values
from railora.errors import ConflictError, StateError
from railora.records import get_one
from railora.store import Store

DEPOT_STATUSES = ("active", "closed")
MOVEMENT_KINDS = ("delivery", "issue")


@dataclass(frozen=True)
class FuelDepot(records.Record):
    code: str
    station_code: str
    name: str
    capacity_milli_litres: int
    reorder_milli_litres: int
    status: str

    def presentation_extra(self) -> values.Report:
        return {
            "capacity_litres": values.format_milli(self.capacity_milli_litres),
            "reorder_litres": values.format_milli(self.reorder_milli_litres),
        }


@dataclass(frozen=True)
class FuelMovement(records.Record):
    id: int
    depot_code: str
    kind: str
    unit_code: str | None
    quantity_milli_litres: int
    unit_price_cents_per_litre: int | None
    cost_cents: int
    moved_on: str
    created_by: str

    def presentation_extra(self) -> values.Report:
        return {
            "quantity_litres": values.format_milli(self.quantity_milli_litres),
            "cost": values.format_money(self.cost_cents),
        }


_depot_from_row = records.row_factory(FuelDepot)
_movement_from_row = records.row_factory(FuelMovement)

_MOVEMENT_SELECT = (
    "SELECT m.*, u.code AS unit_code FROM fuel_movements m "
    "LEFT JOIN stock_units u ON u.id = m.unit_id "
)


def add_depot(
    store: Store,
    actor: str | None,
    code: str,
    *,
    station_code: str,
    name: str,
    capacity_milli_litres: int,
    reorder_milli_litres: int = 0,
) -> FuelDepot:
    depot_code = values.require_code(code, field="depot code")
    depot_name = values.require_text(name, field="name", max_length=120)
    capacity = values.require_int_range(
        capacity_milli_litres, field="capacity_milli_litres", minimum=1, maximum=10**11
    )
    reorder = values.require_int_range(
        reorder_milli_litres, field="reorder_milli_litres", minimum=0, maximum=capacity
    )
    with store.mutation(actor) as who:
        add_station = network.get_station(store, station_code)
        if store.fetchone("SELECT code FROM fuel_depots WHERE code = ?", (depot_code,)):
            raise ConflictError(f"fuel depot {depot_code} already exists", code="depot_exists")
        store.insert_audited(
            who,
            "INSERT INTO fuel_depots(code, station_code, name, capacity_milli_litres, "
            "reorder_milli_litres, status, created_by, created_at) "
            "VALUES (?, ?, ?, ?, ?, 'active', ?, ?)",
            (
                depot_code,
                add_station.code,
                depot_name,
                capacity,
                reorder,
            ),
            ("fuel.depot_add", "fuel_depot", depot_code, add_station.code),
        )
    return get_depot(store, depot_code)


get_depot = records.key_getter(
    "SELECT * FROM fuel_depots WHERE code = ?",
    _depot_from_row,
    "fuel depot",
    "depot_not_found",
    prepare=lambda code: values.require_code(str(code), field="depot code"),
)


def list_depots(store: Store, *, status: str | None = None) -> list[FuelDepot]:
    wanted = values.choice_or_none(status, DEPOT_STATUSES, field="status")
    return store.query(
        "SELECT * FROM fuel_depots WHERE (? IS NULL OR status = ?) ORDER BY code",
        (wanted, wanted),
        _depot_from_row,
    )


def close_depot(store: Store, actor: str | None, code: str) -> FuelDepot:
    with store.mutation(actor) as who:
        depot = get_depot(store, code)
        if depot.status != "active":
            raise StateError(f"fuel depot {depot.code} is already closed", code="depot_closed")
        level = stock_milli_litres(store, depot.code)
        if level:
            raise ConflictError(
                f"fuel depot {depot.code} still holds {values.format_milli(level)} litres",
                code="depot_not_empty",
            )
        store.execute("UPDATE fuel_depots SET status = 'closed' WHERE code = ?", (depot.code,))
        store.audit(who, "fuel.depot_close", "fuel_depot", depot.code, depot.station_code)
    return get_depot(store, code)


_LEDGER_QUERIES = {
    "quantity_milli_litres": (
        "SELECT COALESCE(SUM(CASE kind WHEN 'delivery' THEN quantity_milli_litres "
        "ELSE -quantity_milli_litres END), 0) AS total FROM fuel_movements "
        "WHERE depot_code = ?"
    ),
    "cost_cents": (
        "SELECT COALESCE(SUM(CASE kind WHEN 'delivery' THEN cost_cents "
        "ELSE -cost_cents END), 0) AS total FROM fuel_movements WHERE depot_code = ?"
    ),
}


def _ledger_total(store: Store, depot_code: str, column: str) -> int:
    """Deliveries minus issues for one ledger column, derived not stored."""
    return store.scalar_int(_LEDGER_QUERIES[column], (depot_code,), "total")


def stock_milli_litres(store: Store, depot_code: str) -> int:
    """Derived level: deliveries minus issues over the whole ledger."""
    return _ledger_total(store, depot_code, "quantity_milli_litres")


def _stock_value_cents(store: Store, depot_code: str) -> int:
    """Book value on hand: delivery costs minus issue costs, derived."""
    return _ledger_total(store, depot_code, "cost_cents")


def _open_depot(store: Store, code: str) -> FuelDepot:
    depot = get_depot(store, code)
    if depot.status != "active":
        raise StateError(f"fuel depot {depot.code} is closed", code="depot_closed")
    return depot


def _record(
    store: Store,
    who: str,
    depot: FuelDepot,
    kind: str,
    *,
    quantity: int,
    cost_cents: int,
    moved_on: str,
    unit_id: int | None = None,
    unit_price: int | None = None,
) -> FuelMovement:
    movement_id = store.insert_audited(
        who,
        "INSERT INTO fuel_movements(depot_code, kind, unit_id, quantity_milli_litres, "
        "unit_price_cents_per_litre, cost_cents, moved_on, created_by, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            depot.code,
            kind,
            unit_id,
            quantity,
            unit_price,
            cost_cents,
            moved_on,
        ),
        (f"fuel.{kind}", "fuel_depot", depot.code, values.format_milli(quantity)),
    )
    return get_one(
        store, _MOVEMENT_SELECT + "WHERE m.id = ?", movement_id, _movement_from_row, "fuel movement"
    )


def _movement_inputs(quantity_milli_litres: int, moved_on: str) -> tuple[int, str]:
    """Validated quantity/date pair delivery and issue share."""
    quantity = values.require_int_range(
        quantity_milli_litres, field="quantity_milli_litres", minimum=1, maximum=10**11
    )
    return quantity, values.parse_date(moved_on, field="moved_on").isoformat()


def deliver_fuel(
    store: Store,
    actor: str | None,
    depot_code: str,
    *,
    quantity_milli_litres: int,
    unit_price_cents_per_litre: int,
    moved_on: str,
) -> FuelMovement:
    quantity, day = _movement_inputs(quantity_milli_litres, moved_on)
    price = values.require_int_range(
        unit_price_cents_per_litre,
        field="unit_price_cents_per_litre",
        minimum=0,
        maximum=100000,
    )
    with store.mutation(actor) as who:
        depot = _open_depot(store, depot_code)
        level = stock_milli_litres(store, depot.code)
        if level + quantity > depot.capacity_milli_litres:
            raise ConflictError(
                f"delivery of {values.format_milli(quantity)} litres overflows depot "
                f"{depot.code} (holds {values.format_milli(level)} of "
                f"{values.format_milli(depot.capacity_milli_litres)})",
                code="depot_overflow",
            )
        return _record(
            store,
            who,
            depot,
            "delivery",
            quantity=quantity,
            cost_cents=(quantity * price + 500) // 1000,
            moved_on=day,
            unit_price=price,
        )


def issue_fuel(
    store: Store,
    actor: str | None,
    depot_code: str,
    unit_code: str,
    *,
    quantity_milli_litres: int,
    moved_on: str,
) -> FuelMovement:
    """Issue fuel to a diesel unit, valued at weighted-average cost."""
    quantity, day = _movement_inputs(quantity_milli_litres, moved_on)
    with store.mutation(actor) as who:
        depot = _open_depot(store, depot_code)
        issue_unit = stock.get_unit(store, unit_code)
        if issue_unit.power != "diesel":
            raise ConflictError(
                f"unit {issue_unit.code} is {issue_unit.power}; only a diesel unit takes fuel",
                code="unit_not_diesel",
            )
        level = stock_milli_litres(store, depot.code)
        if quantity > level:
            raise ConflictError(
                f"issue of {values.format_milli(quantity)} litres exceeds depot {depot.code} "
                f"stock of {values.format_milli(level)} litres",
                code="fuel_stock_insufficient",
            )
        value = _stock_value_cents(store, depot.code)
        cost = (quantity * value + level // 2) // level if level else 0
        return _record(
            store,
            who,
            depot,
            "issue",
            quantity=quantity,
            cost_cents=cost,
            moved_on=day,
            unit_id=issue_unit.id,
        )


def list_movements(
    store: Store, *, depot_code: str | None = None, kind: str | None = None
) -> list[FuelMovement]:
    depot = get_depot(store, depot_code).code if depot_code else None
    wanted = values.choice_or_none(kind, MOVEMENT_KINDS, field="kind")
    return store.query(
        _MOVEMENT_SELECT + "WHERE (? IS NULL OR m.depot_code = ?) AND (? IS NULL OR m.kind = ?) "
        "ORDER BY m.moved_on, m.id",
        records.nullable_params(depot, wanted),
        _movement_from_row,
    )


def stock_report(store: Store) -> values.Report:
    """Every depot's derived level, value and reorder alert in one answer."""
    depots = []
    for depot in list_depots(store):
        level = stock_milli_litres(store, depot.code)
        depots.append(
            {
                **depot.to_dict(),
                "stock_milli_litres": level,
                "stock_litres": values.format_milli(level),
                "value_cents": _stock_value_cents(store, depot.code),
                "percent_full": round(level * 100 / depot.capacity_milli_litres, 1),
                "reorder_alert": depot.status == "active" and level <= depot.reorder_milli_litres,
            }
        )
    alerts = [entry["code"] for entry in depots if entry["reorder_alert"]]
    return {"depots": depots, "reorder_alerts": alerts}
