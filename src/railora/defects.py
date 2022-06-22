"""Unit defect reports: severity gates whether stock may work.

A defect is reported against a unit with a severity. Minor defects
are advisory -- they surface in readiness warnings but the unit may
still work. Major and critical defects block assignment to any
service until resolved with a recorded resolution, so a known-bad
unit cannot be formed by forgetting the report exists. Resolving
never deletes the report; the history of what was wrong, who
reported it and how it was closed stays auditable.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from railora import records, stock, timetable, values
from railora.errors import StateError, require_transition
from railora.store import Store, utc_now_iso

SEVERITIES = ("minor", "major", "critical")
DEFECT_STATUSES = ("open", "resolved")
BLOCKING_SEVERITIES = ("major", "critical")
_TRANSITIONS = {"open": ("resolved",), "resolved": ()}


@dataclass(frozen=True)
class UnitDefect(records.Record):
    id: int
    unit: str
    severity: str
    description: str
    status: str
    reported_by: str
    reported_at: str
    resolved_by: str | None
    resolved_at: str | None
    resolution: str | None


_defect_from_row = records.row_factory(UnitDefect)
_DEFECT_SELECT = (
    "SELECT d.id, u.code AS unit, d.severity, d.description, d.status, "
    "d.reported_by, d.reported_at, d.resolved_by, d.resolved_at, d.resolution "
    "FROM unit_defects d JOIN stock_units u ON u.id = d.unit_id "
)


def get_defect(store: Store, defect_id: int) -> UnitDefect:
    row = store.fetchone(_DEFECT_SELECT + "WHERE d.id = ?", (defect_id,))
    row = records.require_found(row, f"defect {defect_id} does not exist", "defect_not_found")
    return _defect_from_row(row)


def report_defect(
    store: Store,
    actor: str | None,
    unit_code: str,
    *,
    severity: str,
    description: str,
) -> UnitDefect:
    level = values.require_choice(severity, SEVERITIES, field="severity")
    text = values.require_text(description, field="description")
    with store.mutation(actor) as who:
        unit = stock.get_unit(store, unit_code)
        if unit.status == "withdrawn":
            raise StateError(
                f"unit {unit.code} is withdrawn; defects are not tracked for it",
                code="unit_withdrawn",
            )
        cursor = store.execute(
            "INSERT INTO unit_defects(unit_id, severity, description, status, "
            "reported_by, reported_at) VALUES (?, ?, ?, 'open', ?, ?)",
            (unit.id, level, text, who, utc_now_iso()),
        )
        defect_id = int(cursor.lastrowid or 0)
        store.audit(who, "stock.defect_report", "stock_unit", unit.code, level)
    return get_defect(store, defect_id)


def resolve_defect(
    store: Store, actor: str | None, defect_id: int, *, resolution: str
) -> UnitDefect:
    text = values.require_text(resolution, field="resolution")
    with store.mutation(actor) as who:
        defect = get_defect(store, defect_id)
        require_transition(f"defect {defect.id}", defect.status, "resolved", _TRANSITIONS)
        store.execute(
            "UPDATE unit_defects SET status = 'resolved', resolved_by = ?, "
            "resolved_at = ?, resolution = ? WHERE id = ?",
            (who, utc_now_iso(), text, defect.id),
        )
        store.audit(who, "stock.defect_resolve", "stock_unit", defect.unit, defect.severity)
    return get_defect(store, defect_id)


def list_defects(
    store: Store,
    *,
    unit_code: str | None = None,
    status: str | None = None,
    severity: str | None = None,
) -> list[UnitDefect]:
    wanted_status = (
        values.require_choice(status, DEFECT_STATUSES, field="status") if status else None
    )
    wanted_severity = (
        values.require_choice(severity, SEVERITIES, field="severity") if severity else None
    )
    unit = stock.get_unit(store, unit_code) if unit_code else None
    return store.query(
        _DEFECT_SELECT + "WHERE (? IS NULL OR u.code = ?) AND (? IS NULL OR d.status = ?) "
        "AND (? IS NULL OR d.severity = ?) ORDER BY d.id DESC",
        (
            unit.code if unit else None,
            unit.code if unit else None,
            wanted_status,
            wanted_status,
            wanted_severity,
            wanted_severity,
        ),
        _defect_from_row,
    )


def open_defects_for_service(store: Store, service: timetable.Service) -> list[dict[str, object]]:
    """Open defects on formed units, worst first, for readiness."""
    return store.query(
        "SELECT u.code AS unit, d.id AS defect_id, d.severity AS severity, "
        "d.description AS description FROM formations f "
        "JOIN stock_units u ON u.id = f.unit_id "
        "JOIN unit_defects d ON d.unit_id = u.id AND d.status = 'open' "
        "WHERE f.service_id = ? "
        "ORDER BY CASE d.severity WHEN 'critical' THEN 0 WHEN 'major' THEN 1 "
        "ELSE 2 END, d.id",
        (service.id,),
        records.dict_factory(
            "unit", "defect_id", "severity", "description", int_fields=("defect_id",)
        ),
    )


def defect_report(store: Store, from_date: str, to_date: str) -> dict[str, object]:
    """Defects reported in a range, grouped by severity and status."""
    start, end = values.parse_date_range(from_date, to_date)
    groups = store.query(
        "SELECT severity, status, COUNT(*) AS defects, "
        "COUNT(DISTINCT unit_id) AS units FROM unit_defects "
        "WHERE substr(reported_at, 1, 10) BETWEEN ? AND ? "
        "GROUP BY severity, status ORDER BY severity, status",
        (start.isoformat(), end.isoformat()),
        records.dict_factory(
            "severity", "status", "defects", "units", int_fields=("defects", "units")
        ),
    )
    report = records.grouped_range_report(start, end, groups, ("defects",))
    report["open_blocking"] = store.scalar_int(
        "SELECT COUNT(*) AS total FROM unit_defects "
        "WHERE status = 'open' AND severity IN ('major', 'critical')",
        (),
        "total",
    )
    return report


def stale_defects(store: Store, on_date: str, *, min_age_days: int = 7) -> dict[str, object]:
    """Open defects at least ``min_age_days`` old on ``on_date``.

    Age is whole days from the report date; blocking defects sort
    ahead of minor ones so the oldest safety-relevant item is first
    regardless of how many advisory reports surround it.
    """
    on_day = values.parse_date(on_date, field="on date")
    floor = values.require_int_range(min_age_days, field="min_age_days", minimum=0, maximum=3650)
    entries: list[dict[str, object]] = []
    for defect in list_defects(store, status="open"):
        reported_day = date.fromisoformat(defect.reported_at[:10])
        age_days = (on_day - reported_day).days
        if age_days < floor:
            continue
        entries.append(
            {
                **defect.to_dict(),
                "age_days": age_days,
                "blocking": defect.severity in BLOCKING_SEVERITIES,
            }
        )
    entries.sort(key=lambda item: (not item["blocking"], -int(str(item["age_days"]))))
    return {
        "on_date": on_day.isoformat(),
        "min_age_days": floor,
        "stale": entries,
        "stale_count": len(entries),
        "blocking_count": sum(1 for item in entries if item["blocking"]),
    }
