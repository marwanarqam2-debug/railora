"""Rolling-stock maintenance records and due-date planning.

A record is scheduled for a unit with a due date; starting it moves the
unit to maintenance and completing or cancelling returns it to available
(unless withdrawn meanwhile). Assignment guards live in
:mod:`railora.stock`, which reads open records directly so the guard and
the formation write stay in one transaction.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from railora import records, stock
from railora.errors import ConflictError, StateError, Transitions, require_transition
from railora.store import Store, utc_now_iso
from railora.values import (
    parse_date,
    parse_date_range,
    range_fields,
    require_choice,
    require_int_range,
    require_text,
)

MAINTENANCE_KINDS = ("scheduled", "unscheduled")
MAINTENANCE_STATUSES = ("scheduled", "in_progress", "completed", "cancelled")
_MAINTENANCE_TRANSITIONS: Transitions = {
    "scheduled": ("in_progress", "cancelled"),
    "in_progress": ("completed", "cancelled"),
    "completed": (),
    "cancelled": (),
}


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


_MAINTENANCE_SELECT = (
    "SELECT m.*, u.code AS unit_code FROM maintenance_records m "
    "JOIN stock_units u ON u.id = m.unit_id "
)


_maintenance_from_row = records.row_factory(MaintenanceRecord)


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
        unit = stock.get_unit(store, unit_code)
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
        unit = stock.get_unit(store, record.unit_code)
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
                stock.apply_status_change(store, who, unit, "maintenance")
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
                stock.apply_status_change(store, who, unit, "available")
        else:  # cancelled
            store.execute(
                "UPDATE maintenance_records SET status = 'cancelled', "
                "closed_by = ?, closed_at = ? WHERE id = ?",
                (who, utc_now_iso(), record.id),
            )
            if record.status == "in_progress" and unit.status == "maintenance":
                stock.apply_status_change(store, who, unit, "available")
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
    unit = stock.get_unit(store, unit_code).code if unit_code else None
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
        **range_fields(start, end),
        "groups": groups,
        "records": sum(int(group["records"]) for group in groups),
        "overdue_at_range_end": sum(int(group["overdue_at_range_end"]) for group in groups),
    }


def maintenance_due(store: Store, from_date: str, *, within_days: int = 30) -> dict[str, object]:
    """Open maintenance due in the next ``within_days``, grouped by depot.

    The window is inclusive at both ends and overdue records (due before
    the window) are listed separately, so a planner sees what is already
    late alongside what is coming due rather than one blended list.
    """
    start = parse_date(from_date, field="from date")
    horizon = require_int_range(within_days, field="within_days", minimum=0, maximum=366)
    end = date.fromordinal(start.toordinal() + horizon)
    entries = store.query(
        "SELECT m.id AS id, u.code AS unit, u.home_station AS home_station, "
        "u.status AS unit_status, m.kind AS kind, m.description AS description, "
        "m.due_date AS due_date, m.status AS status, "
        "CAST(julianday(m.due_date) - julianday(?) AS INTEGER) AS days_until_due "
        "FROM maintenance_records m JOIN stock_units u ON u.id = m.unit_id "
        "WHERE m.status IN ('scheduled', 'in_progress') AND m.due_date <= ? "
        "ORDER BY m.due_date, u.home_station, u.code, m.id",
        (start.isoformat(), end.isoformat()),
        lambda row: {
            "id": int(row["id"]),
            "unit": row["unit"],
            "home_station": row["home_station"],
            "unit_status": row["unit_status"],
            "kind": row["kind"],
            "description": row["description"],
            "due_date": row["due_date"],
            "status": row["status"],
            "days_until_due": int(row["days_until_due"]),
        },
    )
    overdue = [entry for entry in entries if int(entry["days_until_due"]) < 0]
    upcoming = [entry for entry in entries if int(entry["days_until_due"]) >= 0]
    by_depot: dict[str, int] = {}
    for entry in upcoming:
        depot = str(entry["home_station"])
        by_depot[depot] = by_depot.get(depot, 0) + 1
    return {
        "from": start.isoformat(),
        "to": end.isoformat(),
        "within_days": horizon,
        "overdue": overdue,
        "upcoming": upcoming,
        "upcoming_by_home_station": by_depot,
    }
