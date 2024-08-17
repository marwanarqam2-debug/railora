"""Rolling stock units, maintenance records and service formations.

A unit can only work a service it can physically operate: it must be
available (not in maintenance, failed or withdrawn), electric units need
every section on the route electrified, and a unit cannot be in two places
at once -- overlapping assignments on the same day are refused. Formation
seat capacity is derived from the assigned units, never stored, so it can
never disagree with the formation.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from railora import (
    network,
    records,
    scheduling,
    signalling_protection,
    structure_restrictions,
    timetable,
    values,
)
from railora.errors import (
    ConflictError,
    IntegrityConflictError,
    NotFoundError,
    StateError,
    Transitions,
    require_transition,
)
from railora.records import insert_register, store_filter
from railora.store import Store
from railora.values import require_choice, require_code, require_int_range

UNIT_KINDS = ("locomotive", "dmu", "emu", "coach", "wagon")
POWER_TYPES = ("diesel", "electric", "none")
COLLECTOR_KINDS = ("none", "pantograph", "third_rail_shoe", "dual")
UNIT_STATUSES = ("available", "maintenance", "failed", "withdrawn")
_UNIT_TRANSITIONS: Transitions = {
    "available": ("maintenance", "failed", "withdrawn"),
    "maintenance": ("available", "withdrawn"),
    "failed": ("maintenance", "withdrawn"),
    "withdrawn": (),
}
_POWERED = ("locomotive", "dmu", "emu")


@dataclass(frozen=True)
class StockUnit(records.Record):
    id: int
    code: str
    kind: str
    power: str
    seats: int
    capacity_kg: int
    max_speed_kmh: int
    home_station: str
    status: str
    regenerative: bool = False
    length_m: int = 20
    axle_load_tenths_t: int = 0
    gauge_mm: int = 1435
    height_mm: int = 0
    collector_kind: str = "none"
    supply_voltage_v: int = 0
    max_current_a: int = 0
    rated_power_kw: int = 0

    presentation_drop = ("axle_load_tenths_t",)

    def presentation_extra(self) -> values.Report:
        # Axle load in tonnes; zero is unstated, presented as null
        # rather than a fictional nought-tonne axle.
        return {
            "axle_load_t": round(self.axle_load_tenths_t / 10, 1)
            if self.axle_load_tenths_t
            else None
        }


_unit_from_row = records.row_factory(StockUnit)


def add_unit(
    store: Store,
    actor: str | None,
    code: str,
    *,
    kind: str,
    power: str,
    home_station: str,
    seats: int = 0,
    capacity_kg: int = 0,
    max_speed_kmh: int = 100,
    regenerative: bool = False,
    length_m: int = 20,
    axle_load_tenths_t: int = 0,
    gauge_mm: int = 1435,
    height_mm: int = 0,
    collector_kind: str = "none",
    supply_voltage_v: int = 0,
    max_current_a: int = 0,
    rated_power_kw: int = 0,
) -> StockUnit:
    unit_code = require_code(code, field="unit code")
    unit_kind = require_choice(kind, UNIT_KINDS, field="kind")
    unit_power = require_choice(power, POWER_TYPES, field="power")
    if unit_kind in _POWERED and unit_power == "none":
        raise ConflictError(
            f"a {unit_kind} needs a power type", code="unit_needs_power"
        )
    if unit_kind in ("coach", "wagon") and unit_power != "none":
        raise ConflictError(
            f"a {unit_kind} is unpowered; power must be none", code="unit_powered"
        )
    if unit_kind == "emu" and unit_power != "electric":
        raise ConflictError(
            "an emu is electric by definition", code="unit_power_mismatch"
        )
    seat_count = require_int_range(seats, field="seats", minimum=0, maximum=1000)
    capacity = require_int_range(
        capacity_kg, field="capacity_kg", minimum=0, maximum=200000
    )
    if unit_kind != "wagon" and capacity:
        raise ConflictError(
            "only wagons carry freight capacity", code="capacity_not_wagon"
        )
    speed = require_int_range(
        max_speed_kmh, field="max_speed_kmh", minimum=10, maximum=350
    )
    length = require_int_range(length_m, field="length_m", minimum=5, maximum=400)
    axle = require_int_range(
        axle_load_tenths_t, field="axle_load_tenths_t", minimum=0, maximum=400
    )
    gauge = require_int_range(gauge_mm, field="gauge_mm", minimum=600, maximum=3000)
    height = require_int_range(height_mm, field="height_mm", minimum=0, maximum=6000)
    collector = require_choice(collector_kind, COLLECTOR_KINDS, field="collector_kind")
    voltage = require_int_range(
        supply_voltage_v, field="supply_voltage_v", minimum=0, maximum=50000
    )
    current = require_int_range(
        max_current_a, field="max_current_a", minimum=0, maximum=10000
    )
    rated = require_int_range(
        rated_power_kw, field="rated_power_kw", minimum=0, maximum=20000
    )
    if collector != "none" and unit_power != "electric":
        raise ConflictError(
            "only an electric unit collects traction current",
            code="collector_not_electric",
        )
    if (
        unit_power == "electric"
        and collector == "none"
        and (voltage or current or rated)
    ):
        raise ConflictError(
            "traction figures need a collector kind to judge them against",
            code="traction_without_collector",
        )
    if regenerative and unit_power != "electric":
        raise ConflictError(
            "only an electric unit can brake regeneratively", code="regen_not_electric"
        )
    with store.mutation(actor) as who:
        home = network.get_station(store, home_station)
        if store.fetchone("SELECT id FROM stock_units WHERE code = ?", (unit_code,)):
            raise ConflictError(f"unit {unit_code} already exists", code="unit_exists")
        insert_register(
            store,
            who,
            "stock_units",
            ("stock.add", "stock_unit", unit_code, unit_kind),
            code=unit_code,
            kind=unit_kind,
            power=unit_power,
            seats=seat_count,
            capacity_kg=capacity,
            max_speed_kmh=speed,
            home_station=home.code,
            status="available",
            regenerative=int(regenerative),
            length_m=length,
            axle_load_tenths_t=axle,
            gauge_mm=gauge,
            height_mm=height,
            collector_kind=collector,
            supply_voltage_v=voltage,
            max_current_a=current,
            rated_power_kw=rated,
        )
    return get_unit(store, unit_code)


get_unit = records.key_getter(
    "SELECT * FROM stock_units WHERE code = ?",
    _unit_from_row,
    "unit",
    prepare=lambda code: require_code(str(code), field="unit code"),
)


def unit_filter(column: str, keyword: str = "unit_code") -> records.StoreFilterSpec:
    """A list filter naming a stock unit, validated against the register."""
    return store_filter(
        keyword,
        column,
        lambda store, code: get_unit(store, code).code if code else None,
    )


list_units = records.list_factory(
    "SELECT * FROM stock_units ",
    _unit_from_row,
    "code",
    (records.choice_filter("status", "status", UNIT_STATUSES, field="status"),),
)


def apply_status_change(store: Store, who: str, unit: StockUnit, wanted: str) -> None:
    require_transition(f"unit {unit.code}", unit.status, wanted, _UNIT_TRANSITIONS)
    store.execute("UPDATE stock_units SET status = ? WHERE id = ?", (wanted, unit.id))
    store.audit(
        who, f"stock.{wanted}", "stock_unit", unit.code, f"{unit.status}->{wanted}"
    )


def set_unit_status(
    store: Store, actor: str | None, code: str, status: str
) -> StockUnit:
    wanted = require_choice(status, UNIT_STATUSES, field="status")
    with store.mutation(actor) as who:
        apply_status_change(store, who, get_unit(store, code), wanted)
    return get_unit(store, code)


def service_window(service: timetable.Service) -> tuple[int, int] | None:
    """Absolute (start, end) minutes for a service, or None without stops."""
    if not service.stops:
        return None
    day = date.fromisoformat(service.service_date).toordinal() * 24 * 60
    return day + service.stops[0].start_min, day + service.stops[-1].end_min


def formation(store: Store, service: timetable.Service) -> list[StockUnit]:
    return store.query(
        "SELECT u.* FROM formations f JOIN stock_units u ON u.id = f.unit_id "
        "WHERE f.service_id = ? ORDER BY u.code",
        (service.id,),
        _unit_from_row,
    )


_FORMATION_TOTALS = {
    "seats": "SELECT COALESCE(SUM(u.seats), 0) AS total FROM formations f "
    "JOIN stock_units u ON u.id = f.unit_id WHERE f.service_id = ?",
    "capacity_kg": "SELECT COALESCE(SUM(u.capacity_kg), 0) AS total FROM formations f "
    "JOIN stock_units u ON u.id = f.unit_id WHERE f.service_id = ?",
}


def _formation_total(store: Store, service: timetable.Service, measure: str) -> int:
    # The measure selects a literal query from the closed table above;
    # identifiers cannot be bound parameters, so no caller text reaches SQL.
    return store.scalar_int(_FORMATION_TOTALS[measure], (service.id,), "total")


def formation_seats(store: Store, service: timetable.Service) -> int:
    return _formation_total(store, service, "seats")


def _formation_after(
    store: Store, service_code: str, service_date: str
) -> list[StockUnit]:
    return formation(store, timetable.get_service(store, service_code, service_date))


def _check_assignable(
    store: Store, service: timetable.Service, unit: StockUnit
) -> None:
    """Availability, protection, structure fit, electrification, overlap."""
    if unit.status != "available":
        raise StateError(
            f"unit {unit.code} is {unit.status}, not available", code="unit_unavailable"
        )
    blocking = store.fetchone(
        "SELECT severity, description FROM unit_defects WHERE unit_id = ? "
        "AND status = 'open' AND severity IN ('major', 'critical') "
        "ORDER BY CASE severity WHEN 'critical' THEN 0 ELSE 1 END, id LIMIT 1",
        (unit.id,),
    )
    if blocking is not None:
        raise ConflictError(
            f"unit {unit.code} has an open {blocking['severity']} defect "
            f"({blocking['description']}); resolve it before assigning",
            code="unit_defect_open",
        )
    overdue = _open_maintenance_due(store, unit, service.service_date)
    if overdue is not None:
        raise ConflictError(
            f"unit {unit.code} has {overdue['kind']} maintenance due "
            f"{overdue['due_date']} ({overdue['description']}); complete or "
            "cancel it before assigning on or after the due date",
            code="maintenance_overdue",
        )
    if unit.kind in _POWERED:
        signalling_protection.require_unit_protection(store, service, unit.code)
    structure_restrictions.require_unit_fit(
        store,
        service,
        {
            "code": unit.code,
            "axle_load_tenths_t": unit.axle_load_tenths_t,
            "gauge_mm": unit.gauge_mm,
            "height_mm": unit.height_mm,
        },
    )
    if unit.power == "electric":
        for traversal in scheduling.traversals(store, service):
            if not traversal.electrified:
                raise ConflictError(
                    f"electric unit {unit.code} cannot run {traversal.from_code}-"
                    f"{traversal.to_code}: section is not electrified",
                    code="section_not_electrified",
                )
    window = service_window(service)
    if window is None:
        return
    other_service_rows = store.fetchall(
        "SELECT s.id AS id FROM formations f "
        "JOIN services s ON s.id = f.service_id "
        "WHERE f.unit_id = ? AND f.service_id <> ? AND s.status <> 'cancelled'",
        (unit.id, service.id),
    )
    others = timetable.services_by_ids(store, [row["id"] for row in other_service_rows])
    for other in others:
        other_window = service_window(other)
        if other_window and window[0] < other_window[1] and other_window[0] < window[1]:
            raise ConflictError(
                f"unit {unit.code} already works {other.code} on "
                f"{other.service_date} at an overlapping time",
                code="unit_double_booked",
            )


def _open_maintenance_due(
    store: Store, unit: StockUnit, service_date: str
) -> values.Report | None:
    return store.optional(
        "SELECT kind, description, due_date FROM maintenance_records "
        "WHERE unit_id = ? AND status IN ('scheduled', 'in_progress') "
        "AND due_date <= ? ORDER BY due_date, id LIMIT 1",
        (unit.id, service_date),
        dict,
    )


def maintenance_warnings(
    store: Store, service: timetable.Service
) -> list[values.Report]:
    """Open maintenance due on/before the service date for formed units."""
    return store.query(
        "SELECT u.code AS unit, m.kind AS kind, m.description AS description, "
        "m.due_date AS due_date, m.status AS status "
        "FROM formations f JOIN stock_units u ON u.id = f.unit_id "
        "JOIN maintenance_records m ON m.unit_id = u.id "
        "WHERE f.service_id = ? AND m.status IN ('scheduled', 'in_progress') "
        "AND m.due_date <= ? ORDER BY m.due_date, u.code",
        (service.id, service.service_date),
        records.dict_factory("unit", "kind", "description", "due_date", "status"),
    )


def assign_unit(
    store: Store,
    actor: str | None,
    service_code: str,
    service_date: str,
    unit_code: str,
) -> list[StockUnit]:
    with store.mutation(actor) as who:
        assign_service = timetable.get_service(store, service_code, service_date)
        if assign_service.status in ("completed", "cancelled"):
            raise StateError(
                f"cannot assign stock to a {assign_service.status} service",
                code="service_closed",
            )
        unit = get_unit(store, unit_code)
        _check_assignable(store, assign_service, unit)
        try:
            store.execute(
                "INSERT INTO formations(service_id, unit_id) VALUES (?, ?)",
                (assign_service.id, unit.id),
            )
        except IntegrityConflictError as exc:
            raise ConflictError(
                f"unit {unit.code} is already in the formation of {assign_service.code}",
                code="unit_already_assigned",
            ) from exc
        store.audit(who, "formation.assign", "service", assign_service.ref, unit.code)
    return _formation_after(store, service_code, service_date)


def unassign_unit(
    store: Store,
    actor: str | None,
    service_code: str,
    service_date: str,
    unit_code: str,
) -> list[StockUnit]:
    with store.mutation(actor) as who:
        unassign_service = timetable.get_service(store, service_code, service_date)
        unit = get_unit(store, unit_code)
        deleted = store.delete_count(
            "DELETE FROM formations WHERE service_id = ? AND unit_id = ?",
            (unassign_service.id, unit.id),
        )
        if deleted == 0:
            raise NotFoundError(
                f"unit {unit.code} is not in the formation of {unassign_service.code}",
                code="unit_not_assigned",
            )
        store.audit(
            who, "formation.unassign", "service", unassign_service.ref, unit.code
        )
    return _formation_after(store, service_code, service_date)


def formation_capacity_kg(store: Store, service: timetable.Service) -> int:
    return _formation_total(store, service, "capacity_kg")


def unit_history(store: Store, unit_code: str, *, limit: int = 100) -> values.Report:
    """Audit trail touching one unit: status, formation and maintenance.

    Formation and maintenance audit rows name the service/record as the
    entity and carry the unit code as the detail, so the history unions
    both shapes instead of pretending one entity column tells the story.
    """
    unit = get_unit(store, unit_code)
    capped = require_int_range(limit, field="limit", minimum=1, maximum=10000)
    entries = store.query(
        "SELECT id, actor, action, entity, entity_id, detail, at FROM audit_log "
        "WHERE (entity = 'stock_unit' AND entity_id = ?) "
        "OR (entity IN ('service', 'maintenance') AND detail = ?) "
        "ORDER BY id DESC LIMIT ?",
        (unit.code, unit.code, capped),
        records.dict_factory(
            "id",
            "actor",
            "action",
            "entity",
            "entity_id",
            "detail",
            "at",
            int_fields=("id",),
        ),
    )
    return {"unit": unit.code, "status": unit.status, "entries": entries}
