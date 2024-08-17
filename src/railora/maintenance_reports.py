"""Maintenance planning reports: overdue, cost and due forecasts.

Split from :mod:`railora.maintenance` at the reporting seam -- the
record lifecycle (schedule, start, complete, cancel) stays there,
while the read-only planning answers that scan many records live
here, so each file stays readable whole.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from datetime import date

from railora import records, values
from railora.store import Store
from railora.values import parse_date, parse_date_range, require_int_range

_ENTRY_FIELDS = ("id", "unit", "kind", "description", "due_date", "status")


def _entry_factory(*extra: str) -> Callable[[sqlite3.Row], values.Report]:
    """Presentation factory for open-maintenance entries, shared by the
    overdue list and the due forecast so their shapes cannot drift."""
    return records.dict_factory(*_ENTRY_FIELDS, *extra, int_fields=("id", *extra))


def overdue_maintenance(store: Store, on_date: str) -> list[values.Report]:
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
        _entry_factory("days_overdue"),
    )


# Cost columns every maintenance money report presents, in one place so
# the kind/status report and the by-unit report cannot drift apart.
_COST_FIELDS = (
    "estimated_cents",
    "actual_cents",
    "parts_cents",
    "labour_cents",
    "variance_cents",
    "over_budget",
)


def _report_group(row: sqlite3.Row) -> values.Report:
    """One kind/status group: counts, duration and estimate-vs-actual."""
    money = tuple(field for field in _COST_FIELDS if field != "labour_cents")
    group = records.dict_factory(
        "kind", "status", "records", *money, int_fields=("records", *money)
    )(row)
    group["mean_duration_days"] = round(float(row["mean_duration_days"]), 1)
    group["overdue_at_range_end"] = int(row["overdue"] or 0)
    group["labour_cents"] = records.as_int(group["actual_cents"]) - records.as_int(
        group["parts_cents"]
    )
    return group


def maintenance_report(store: Store, from_date: str, to_date: str) -> values.Report:
    """Maintenance due in a range by kind/status, with cost variance.

    Attribution is the due date. Mean duration covers completed records
    that have both start and completion dates; open records due before
    the range end are counted separately as overdue at range end. Cost
    sums cover records with an actual cost; variance is actual minus
    estimate over those same records, so an unpriced completion never
    flatters the variance by counting its estimate alone.
    """
    start, end = parse_date_range(from_date, to_date, max_days=366)
    groups = store.query(
        "SELECT kind, status, COUNT(*) AS records, "
        "COALESCE(AVG(CASE WHEN status = 'completed' AND started_on IS NOT NULL "
        "AND completed_on IS NOT NULL "
        "THEN julianday(completed_on) - julianday(started_on) END), 0) "
        "AS mean_duration_days, "
        "SUM(status IN ('scheduled', 'in_progress') AND due_date < ?) AS overdue, "
        "COALESCE(SUM(CASE WHEN actual_cents IS NOT NULL THEN estimated_cents END), 0) "
        "AS estimated_cents, "
        "COALESCE(SUM(actual_cents), 0) AS actual_cents, "
        "COALESCE(SUM(CASE WHEN actual_cents IS NOT NULL THEN parts_cents END), 0) "
        "AS parts_cents, "
        "COALESCE(SUM(actual_cents - estimated_cents), 0) AS variance_cents, "
        "SUM(actual_cents IS NOT NULL AND actual_cents > estimated_cents) AS over_budget "
        "FROM maintenance_records WHERE due_date BETWEEN ? AND ? "
        "GROUP BY kind, status ORDER BY kind, status",
        (end.isoformat(), start.isoformat(), end.isoformat()),
        _report_group,
    )
    return records.grouped_range_report(
        start,
        end,
        groups,
        ("records", "overdue_at_range_end", *_COST_FIELDS),
    )


def maintenance_costs(store: Store, from_date: str, to_date: str) -> values.Report:
    """Completed maintenance cost by unit over a range, worst variance first.

    Attribution is the completion date. Only records with an actual cost
    count; a unit whose work was never priced does not appear, rather
    than appearing at zero and looking cheap.
    """
    cost_summary, _groups = records.range_report(
        store,
        "SELECT u.code AS unit, COUNT(*) AS records, "
        "SUM(m.estimated_cents) AS estimated_cents, "
        "SUM(m.actual_cents) AS actual_cents, "
        "SUM(m.parts_cents) AS parts_cents, "
        "SUM(m.actual_cents - m.parts_cents) AS labour_cents, "
        "SUM(m.actual_cents - m.estimated_cents) AS variance_cents, "
        "SUM(m.actual_cents > m.estimated_cents) AS over_budget "
        "FROM maintenance_records m JOIN stock_units u ON u.id = m.unit_id "
        "WHERE m.status = 'completed' AND m.actual_cents IS NOT NULL "
        "AND m.completed_on BETWEEN ? AND ? "
        "GROUP BY u.code ORDER BY variance_cents DESC, u.code",
        from_date,
        to_date,
        "unit",
        "records",
        *_COST_FIELDS,
        int_fields=("records", *_COST_FIELDS),
        total_fields=("records", *_COST_FIELDS),
    )
    return cost_summary


def maintenance_due(
    store: Store, from_date: str, *, within_days: int = 30
) -> values.Report:
    """Open maintenance due in the next ``within_days``, grouped by depot.

    The window is inclusive at both ends and overdue records (due before
    the window) are listed separately, so a planner sees what is already
    late alongside what is coming due rather than one blended list.
    """
    start = parse_date(from_date, field="from date")
    horizon = require_int_range(
        within_days, field="within_days", minimum=0, maximum=366
    )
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
        records.dict_factory(
            "id",
            "unit",
            "home_station",
            "unit_status",
            "kind",
            "description",
            "due_date",
            "status",
            "days_until_due",
            int_fields=("id", "days_until_due"),
        ),
    )
    overdue = [
        entry for entry in entries if records.as_int(entry["days_until_due"]) < 0
    ]
    upcoming = [
        entry for entry in entries if records.as_int(entry["days_until_due"]) >= 0
    ]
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
