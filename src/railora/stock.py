"""Rolling stock units, maintenance records and service formations.

A unit can only work a service it can physically operate: it must be
available (not in maintenance, failed or withdrawn), electric units need
every section on the route electrified, and a unit cannot be in two places
at once -- overlapping assignments on the same day are refused. Formation
seat capacity is derived from the assigned units, never stored, so it can
never disagree with the formation.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from railora import network, records, scheduling, timetable
from railora.errors import ConflictError, NotFoundError, StateError, Transitions, require_transition
from railora.store import Store, utc_now_iso
from railora.values import (
    parse_date,
    parse_date_range,
    require_choice,
    require_code,
    require_int_range,
    require_text,
)

UNIT_KINDS = ("locomotive", "dmu", "emu", "coach", "wagon")
POWER_TYPES = ("diesel", "electric", "none")
UNIT_STATUSES = ("available", "maintenance", "failed", "withdrawn")
_TRANSITIONS: Transitions = {
    "available": ("maintenance", "failed", "withdrawn"),
    "maintenance": ("available", "withdrawn"),
    "failed": ("maintenance", "withdrawn"),
    "withdrawn": (),
}
_POWERED = ("locomotive", "dmu", "emu")
MAINTENANCE_KINDS = ("scheduled", "unscheduled")
MAINTENANCE_STATUSES = ("scheduled", "in_progress", "completed", "cancelled")
_MAINTENANCE_TRANSITIONS: Transitions = {
    "scheduled": ("in_progress", "cancelled"),
    "in_progress": ("completed", "cancelled"),
    "completed": (),
    "cancelled": (),
}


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


@dataclass(frozen=True)
class MaintenanceRecord(records.Record):
    id: int
    unit_code: str
    kind: str
    description: str
    due_date: str
    status: str
    created_by: str
    created_at: str
    started_on: str | None
    completed_on: str | None
    closed_by: str | None
    closed_at: str | None


def _unit_from_row(row: sqlite3.Row) -> StockUnit:
    return records.from_row(StockUnit, row)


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
) -> StockUnit:
    unit_code = require_code(code, field="unit code")
    unit_kind = require_choice(kind, UNIT_KINDS, field="kind")
    unit_power = require_choice(power, POWER_TYPES, field="power")
    if unit_kind in _POWERED and unit_power == "none":
        raise ConflictError(f"a {unit_kind} needs a power type", code="unit_needs_power")
    if unit_kind in ("coach", "wagon") and unit_power != "none":
        raise ConflictError(f"a {unit_kind} is unpowered; power must be none", code="unit_powered")
    if unit_kind == "emu" and unit_power != "electric":
        raise ConflictError("an emu is electric by definition", code="unit_power_mismatch")
    seat_count = require_int_range(seats, field="seats", minimum=0, maximum=1000)
    capacity = require_int_range(capacity_kg, field="capacity_kg", minimum=0, maximum=200000)
    if unit_kind != "wagon" and capacity:
        raise ConflictError("only wagons carry freight capacity", code="capacity_not_wagon")
    speed = require_int_range(max_speed_kmh, field="max_speed_kmh", minimum=10, maximum=350)
    with store.mutation(actor) as who:
        home = network.get_station(store, home_station)
        if store.fetchone("SELECT id FROM stock_units WHERE code = ?", (unit_code,)):
            raise ConflictError(f"unit {unit_code} already exists", code="unit_exists")
        store.execute(
            "INSERT INTO stock_units(code, kind, power, seats, capacity_kg, max_speed_kmh, "
            "home_station, "
            "status, created_by, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, 'available', ?, ?)",
            (
                unit_code,
                unit_kind,
                unit_power,
                seat_count,
                capacity,
                speed,
                home.code,
                who,
                utc_now_iso(),
            ),
        )
        store.audit(who, "stock.add", "stock_unit", unit_code, unit_kind)
    return get_unit(store, unit_code)


def get_unit(store: Store, code: str) -> StockUnit:
    wanted = require_code(code, field="unit code")
    row = store.fetchone("SELECT * FROM stock_units WHERE code = ?", (wanted,))
    row = records.require_found(row, f"unit {wanted} does not exist", "unit_not_found")
    return _unit_from_row(row)


def list_units(store: Store, *, status: str | None = None) -> list[StockUnit]:
    wanted = require_choice(status, UNIT_STATUSES, field="status") if status else None
    return store.query(
        "SELECT * FROM stock_units WHERE (? IS NULL OR status = ?) ORDER BY code",
        (wanted, wanted),
        _unit_from_row,
    )


def _set_status(store: Store, who: str, unit: StockUnit, wanted: str) -> None:
    require_transition(f"unit {unit.code}", unit.status, wanted, _TRANSITIONS)
    store.execute("UPDATE stock_units SET status = ? WHERE id = ?", (wanted, unit.id))
    store.audit(who, f"stock.{wanted}", "stock_unit", unit.code, f"{unit.status}->{wanted}")


def set_unit_status(store: Store, actor: str | None, code: str, status: str) -> StockUnit:
    wanted = require_choice(status, UNIT_STATUSES, field="status")
    with store.mutation(actor) as who:
        _set_status(store, who, get_unit(store, code), wanted)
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


def _formation_after(store: Store, service_code: str, service_date: str) -> list[StockUnit]:
    return formation(store, timetable.get_service(store, service_code, service_date))


def _check_assignable(store: Store, service: timetable.Service, unit: StockUnit) -> None:
    """Availability, electrification, overlap and maintenance-due rules."""
    if unit.status != "available":
        raise StateError(
            f"unit {unit.code} is {unit.status}, not available", code="unit_unavailable"
        )
    overdue = _open_maintenance_due(store, unit, service.service_date)
    if overdue is not None:
        raise ConflictError(
            f"unit {unit.code} has {overdue['kind']} maintenance due "
            f"{overdue['due_date']} ({overdue['description']}); complete or "
            "cancel it before assigning on or after the due date",
            code="maintenance_overdue",
        )
    if unit.power == "electric":
        for traversal in scheduling.traversals(store, service):
            section = network.get_section(store, traversal.section_id)
            if not section.electrified:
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
) -> dict[str, object] | None:
    row = store.fetchone(
        "SELECT kind, description, due_date FROM maintenance_records "
        "WHERE unit_id = ? AND status IN ('scheduled', 'in_progress') "
        "AND due_date <= ? ORDER BY due_date, id LIMIT 1",
        (unit.id, service_date),
    )
    return dict(row) if row is not None else None


def maintenance_warnings(store: Store, service: timetable.Service) -> list[dict[str, object]]:
    """Open maintenance due on/before the service date for formed units."""
    return store.query(
        "SELECT u.code AS unit, m.kind AS kind, m.description AS description, "
        "m.due_date AS due_date, m.status AS status "
        "FROM formations f JOIN stock_units u ON u.id = f.unit_id "
        "JOIN maintenance_records m ON m.unit_id = u.id "
        "WHERE f.service_id = ? AND m.status IN ('scheduled', 'in_progress') "
        "AND m.due_date <= ? ORDER BY m.due_date, u.code",
        (service.id, service.service_date),
        lambda row: {
            "unit": row["unit"],
            "kind": row["kind"],
            "description": row["description"],
            "due_date": row["due_date"],
            "status": row["status"],
        },
    )


def assign_unit(
    store: Store, actor: str | None, service_code: str, service_date: str, unit_code: str
) -> list[StockUnit]:
    with store.mutation(actor) as who:
        service = timetable.get_service(store, service_code, service_date)
        if service.status in ("completed", "cancelled"):
            raise StateError(
                f"cannot assign stock to a {service.status} service", code="service_closed"
            )
        unit = get_unit(store, unit_code)
        _check_assignable(store, service, unit)
        try:
            store.execute(
                "INSERT INTO formations(service_id, unit_id) VALUES (?, ?)",
                (service.id, unit.id),
            )
        except sqlite3.IntegrityError as exc:
            raise ConflictError(
                f"unit {unit.code} is already in the formation of {service.code}",
                code="unit_already_assigned",
            ) from exc
        store.audit(who, "formation.assign", "service", service.ref, unit.code)
    return _formation_after(store, service_code, service_date)


def unassign_unit(
    store: Store, actor: str | None, service_code: str, service_date: str, unit_code: str
) -> list[StockUnit]:
    with store.mutation(actor) as who:
        service = timetable.get_service(store, service_code, service_date)
        unit = get_unit(store, unit_code)
        deleted = store.delete_count(
            "DELETE FROM formations WHERE service_id = ? AND unit_id = ?",
            (service.id, unit.id),
        )
        if deleted == 0:
            raise NotFoundError(
                f"unit {unit.code} is not in the formation of {service.code}",
                code="unit_not_assigned",
            )
        store.audit(
            who,
            "formation.unassign",
            "service",
            service.ref,
            unit.code,
        )
    return _formation_after(store, service_code, service_date)


def formation_capacity_kg(store: Store, service: timetable.Service) -> int:
    return _formation_total(store, service, "capacity_kg")


_MAINTENANCE_SELECT = (
    "SELECT m.*, u.code AS unit_code FROM maintenance_records m "
    "JOIN stock_units u ON u.id = m.unit_id "
)


def _maintenance_from_row(row: sqlite3.Row) -> MaintenanceRecord:
    return records.from_row(MaintenanceRecord, row)


def get_maintenance(store: Store, record_id: int) -> MaintenanceRecord:
    row = store.fetchone(_MAINTENANCE_SELECT + "WHERE m.id = ?", (record_id,))
    row = records.require_found(
        row,
        f"maintenance record {record_id} does not exist",
        "maintenance_not_found",
    )
    return _maintenance_from_row(row)


def schedule_maintenance(
    store: Store,
    actor: str | None,
    unit_code: str,
    *,
    kind: str,
    description: str,
    due_date: str,
) -> MaintenanceRecord:
    chosen_kind = require_choice(kind, MAINTENANCE_KINDS, field="kind")
    text = require_text(description, field="description", max_length=500)
    due = parse_date(due_date, field="due date").isoformat()
    with store.mutation(actor) as who:
        unit = get_unit(store, unit_code)
        if unit.status == "withdrawn":
            raise StateError(
                f"unit {unit.code} is withdrawn; maintenance is pointless",
                code="unit_withdrawn",
            )
        record_id = store.insert_id(
            "INSERT INTO maintenance_records"
            "(unit_id, kind, description, due_date, status, created_by, created_at) "
            "VALUES (?, ?, ?, ?, 'scheduled', ?, ?)",
            (unit.id, chosen_kind, text, due, who, utc_now_iso()),
        )
        store.audit(who, "maintenance.schedule", "maintenance", str(record_id), unit.code)
    return get_maintenance(store, record_id)


def _transition_maintenance(
    store: Store,
    actor: str | None,
    record_id: int,
    target: str,
    *,
    on_date: str | None = None,
) -> MaintenanceRecord:
    day = parse_date(on_date, field="date") if on_date else date.today()
    with store.mutation(actor) as who:
        record = get_maintenance(store, record_id)
        require_transition(
            f"maintenance record {record.id}",
            record.status,
            target,
            _MAINTENANCE_TRANSITIONS,
        )
        unit = get_unit(store, record.unit_code)
        if target == "in_progress":
            active = store.scalar_int(
                "SELECT COUNT(*) AS n FROM maintenance_records "
                "WHERE unit_id = ? AND status = 'in_progress'",
                (unit.id,),
                "n",
            )
            if active:
                raise ConflictError(
                    f"unit {unit.code} already has maintenance in progress",
                    code="maintenance_in_progress",
                )
            if unit.status in ("available", "failed"):
                _set_status(store, who, unit, "maintenance")
            store.execute(
                "UPDATE maintenance_records SET status = 'in_progress', "
                "started_on = ? WHERE id = ?",
                (day.isoformat(), record.id),
            )
        elif target == "completed":
            if record.started_on and day.isoformat() < record.started_on:
                raise ConflictError(
                    f"completion date {day} is before start date {record.started_on}",
                    code="maintenance_date_order",
                )
            store.execute(
                "UPDATE maintenance_records SET status = 'completed', "
                "completed_on = ?, closed_by = ?, closed_at = ? WHERE id = ?",
                (day.isoformat(), who, utc_now_iso(), record.id),
            )
            if unit.status == "maintenance":
                _set_status(store, who, unit, "available")
        else:  # cancelled
            store.execute(
                "UPDATE maintenance_records SET status = 'cancelled', "
                "closed_by = ?, closed_at = ? WHERE id = ?",
                (who, utc_now_iso(), record.id),
            )
            if record.status == "in_progress" and unit.status == "maintenance":
                _set_status(store, who, unit, "available")
        store.audit(who, f"maintenance.{target}", "maintenance", str(record.id), unit.code)
    return get_maintenance(store, record_id)


def start_maintenance(
    store: Store, actor: str | None, record_id: int, *, on_date: str | None = None
) -> MaintenanceRecord:
    return _transition_maintenance(store, actor, record_id, "in_progress", on_date=on_date)


def complete_maintenance(
    store: Store, actor: str | None, record_id: int, *, on_date: str | None = None
) -> MaintenanceRecord:
    return _transition_maintenance(store, actor, record_id, "completed", on_date=on_date)


def cancel_maintenance(store: Store, actor: str | None, record_id: int) -> MaintenanceRecord:
    return _transition_maintenance(store, actor, record_id, "cancelled")


def list_maintenance(
    store: Store, *, unit_code: str | None = None, status: str | None = None
) -> list[MaintenanceRecord]:
    wanted = require_choice(status, MAINTENANCE_STATUSES, field="status") if status else None
    unit = get_unit(store, unit_code).code if unit_code else None
    return store.query(
        _MAINTENANCE_SELECT + "WHERE (? IS NULL OR u.code = ?) AND (? IS NULL OR m.status = ?) "
        "ORDER BY m.due_date, m.id",
        (unit, unit, wanted, wanted),
        _maintenance_from_row,
    )


def overdue_maintenance(store: Store, on_date: str) -> list[dict[str, object]]:
    """Open maintenance due before ``on_date``, most overdue first."""
    day = parse_date(on_date, field="date").isoformat()
    return store.query(
        "SELECT m.id AS id, u.code AS unit, m.kind AS kind, "
        "m.description AS description, m.due_date AS due_date, m.status AS status, "
        "CAST(julianday(?) - julianday(m.due_date) AS INTEGER) AS days_overdue "
        "FROM maintenance_records m JOIN stock_units u ON u.id = m.unit_id "
        "WHERE m.status IN ('scheduled', 'in_progress') AND m.due_date < ? "
        "ORDER BY m.due_date, m.id",
        (day, day),
        lambda row: {
            "id": int(row["id"]),
            "unit": row["unit"],
            "kind": row["kind"],
            "description": row["description"],
            "due_date": row["due_date"],
            "status": row["status"],
            "days_overdue": int(row["days_overdue"]),
        },
    )


def maintenance_report(store: Store, from_date: str, to_date: str) -> dict[str, object]:
    """Maintenance due in a range by kind/status, with completion duration.

    Attribution is the due date. Mean duration covers completed records
    that have both start and completion dates; open records due before
    the range end are counted separately as overdue at range end.
    """
    start, end = parse_date_range(from_date, to_date, max_days=366)
    groups = store.query(
        "SELECT kind, status, COUNT(*) AS records, "
        "COALESCE(AVG(CASE WHEN status = 'completed' AND started_on IS NOT NULL "
        "AND completed_on IS NOT NULL "
        "THEN julianday(completed_on) - julianday(started_on) END), 0) "
        "AS mean_duration_days, "
        "SUM(status IN ('scheduled', 'in_progress') AND due_date < ?) AS overdue "
        "FROM maintenance_records WHERE due_date BETWEEN ? AND ? "
        "GROUP BY kind, status ORDER BY kind, status",
        (end.isoformat(), start.isoformat(), end.isoformat()),
        lambda row: {
            "kind": row["kind"],
            "status": row["status"],
            "records": int(row["records"]),
            "mean_duration_days": round(float(row["mean_duration_days"]), 1),
            "overdue_at_range_end": int(row["overdue"] or 0),
        },
    )
    return {
        "from": start.isoformat(),
        "to": end.isoformat(),
        "groups": groups,
        "records": sum(int(group["records"]) for group in groups),
        "overdue_at_range_end": sum(int(group["overdue_at_range_end"]) for group in groups),
    }
