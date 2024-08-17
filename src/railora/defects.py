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
from railora.errors import StateError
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


get_defect = records.key_getter(
    _DEFECT_SELECT + "WHERE d.id = ?", _defect_from_row, "defect"
)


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
        report_unit = stock.get_unit(store, unit_code)
        if report_unit.status == "withdrawn":
            raise StateError(
                f"unit {report_unit.code} is withdrawn; defects are not tracked for it",
                code="unit_withdrawn",
            )
        cursor = store.execute(
            "INSERT INTO unit_defects(unit_id, severity, description, status, "
            "reported_by, reported_at) VALUES (?, ?, ?, 'open', ?, ?)",
            (report_unit.id, level, text, who, utc_now_iso()),
        )
        defect_id = int(cursor.lastrowid or 0)
        store.audit(who, "stock.defect_report", "stock_unit", report_unit.code, level)
    return get_defect(store, defect_id)


def resolve_defect(
    store: Store, actor: str | None, defect_id: int, *, resolution: str
) -> UnitDefect:
    text = values.require_text(resolution, field="resolution")
    defect_spec = records.TransitionSpec(
        statuses=DEFECT_STATUSES,
        transitions=_TRANSITIONS,
        table="unit_defects",
        label="defect",
        action_prefix="stock.defect_resolve!",
        entity="stock_unit",
    )
    return defect_spec.move(
        store,
        actor,
        "resolved",
        lambda: get_defect(store, defect_id),
        lambda row, _move: row.severity,
        None,
        lambda who, _row, _move: {
            "resolved_by": who,
            "resolved_at": utc_now_iso(),
            "resolution": text,
        },
        entity_id=lambda row: row.unit,
    )


list_defects = records.list_factory(
    _DEFECT_SELECT,
    _defect_from_row,
    "d.id DESC",
    (
        stock.unit_filter("u.code"),
        records.choice_filter("status", "d.status", DEFECT_STATUSES, field="status"),
        records.choice_filter("severity", "d.severity", SEVERITIES, field="severity"),
    ),
)


def open_defects_for_service(
    store: Store, service: timetable.Service
) -> list[values.Report]:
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


def defect_report(store: Store, from_date: str, to_date: str) -> values.Report:
    """Defects reported in a range, grouped by severity and status."""
    defect_summary, _groups = records.range_report(
        store,
        "SELECT severity, status, COUNT(*) AS defects, "
        "COUNT(DISTINCT unit_id) AS units FROM unit_defects "
        "WHERE substr(reported_at, 1, 10) BETWEEN ? AND ? "
        "GROUP BY severity, status ORDER BY severity, status",
        from_date,
        to_date,
        "severity",
        "status",
        "defects",
        "units",
        int_fields=("defects", "units"),
        max_days=None,
        total_fields=("defects",),
    )
    defect_summary["open_blocking"] = store.scalar_int(
        "SELECT COUNT(*) AS total FROM unit_defects "
        "WHERE status = 'open' AND severity IN ('major', 'critical')",
        (),
        "total",
    )
    return defect_summary


def stale_defects(
    store: Store, on_date: str, *, min_age_days: int = 7
) -> values.Report:
    """Open defects at least ``min_age_days`` old on ``on_date``.

    Age is whole days from the report date; blocking defects sort
    ahead of minor ones so the oldest safety-relevant item is first
    regardless of how many advisory reports surround it.
    """
    on_day = values.parse_date(on_date, field="on date")
    floor = values.require_int_range(
        min_age_days, field="min_age_days", minimum=0, maximum=3650
    )
    stale_entries: list[values.Report] = []
    for defect in list_defects(store, status="open"):
        reported_day = date.fromisoformat(defect.reported_at[:10])
        age_days = (on_day - reported_day).days
        if age_days < floor:
            continue
        stale_entries.append(
            {
                **defect.to_dict(),
                "age_days": age_days,
                "blocking": defect.severity in BLOCKING_SEVERITIES,
            }
        )
    stale_entries.sort(
        key=lambda item: (not item["blocking"], -int(str(item["age_days"])))
    )
    return {
        "on_date": on_day.isoformat(),
        "min_age_days": floor,
        "stale": stale_entries,
        "stale_count": len(stale_entries),
        "blocking_count": sum(1 for item in stale_entries if item["blocking"]),
    }
