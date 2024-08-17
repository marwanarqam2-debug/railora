"""Stabling report: occupancy, maintenance due and capacity forecast.

Occupancy is derived from live allocations and unit lengths, never
stored, so the report cannot disagree with the roads. The forecast
projects each depot's used metres over the next seven days from
planned departures alone -- arrivals not yet stabled are unknown, so
the projection is a floor on free space, stated as such. Units
stabled with open maintenance due inside the week are named, because
the depot is where that work happens and a due unit buried behind
others is a planning problem, not a surprise.
"""

from __future__ import annotations

from datetime import date, timedelta

from railora import depots, records, stabling, values
from railora.store import Store

FORECAST_DAYS = 7


def _due_maintenance(store: Store, depot_code: str, day: date) -> list[values.Report]:
    horizon = (day + timedelta(days=FORECAST_DAYS)).isoformat()
    due_rows = records.dict_rows(
        store,
        "SELECT unit.code AS unit, r.code AS road, m.kind AS kind, "
        "m.description AS description, m.due_date AS due_date, m.status AS status "
        "FROM stabling_allocations a JOIN depot_roads r ON r.id = a.road_id "
        "JOIN stock_units unit ON unit.id = a.unit_id "
        "JOIN maintenance_records m ON m.unit_id = unit.id "
        "WHERE r.depot_code = ? AND a.status = 'stabled' "
        "AND m.status IN ('scheduled', 'in_progress') AND m.due_date <= ? "
        "ORDER BY m.due_date, unit.code",
        (depot_code, horizon),
    )
    for row in due_rows:
        row["overdue"] = str(row["due_date"]) < day.isoformat()
    return due_rows


def _forecast(
    store: Store, depot_code: str, day: date, used_m: int, capacity_m: int
) -> list[values.Report]:
    leaving_rows = records.dict_rows(
        store,
        "SELECT a.planned_out_on AS planned_out_on, SUM(unit.length_m) AS metres "
        "FROM stabling_allocations a JOIN depot_roads r ON r.id = a.road_id "
        "JOIN stock_units unit ON unit.id = a.unit_id "
        "WHERE r.depot_code = ? AND a.status = 'stabled' "
        "AND a.planned_out_on IS NOT NULL GROUP BY a.planned_out_on",
        (depot_code,),
    )
    by_day = {
        str(row["planned_out_on"]): records.as_int(row["metres"])
        for row in leaving_rows
    }
    forecast: list[values.Report] = []
    departed_m = 0
    for offset in range(FORECAST_DAYS):
        current = day + timedelta(days=offset)
        # Planned departures up to and including today free their
        # metres for tonight's stabling; overdue plans count at once.
        departed_m += sum(
            metres
            for planned, metres in by_day.items()
            if planned <= current.isoformat()
        )
        by_day = {
            planned: metres
            for planned, metres in by_day.items()
            if planned > current.isoformat()
        }
        projected = used_m - departed_m
        forecast.append(
            {
                "date": current.isoformat(),
                "projected_used_m": projected,
                "projected_free_m": capacity_m - projected,
            }
        )
    return forecast


def stabling_report(
    store: Store, *, depot: str | None = None, on: str | None = None
) -> values.Report:
    """Occupancy per road/depot, due maintenance and a 7-day forecast."""
    report_day = values.date_or_today(on, field="date")
    wanted = [depots.get_depot(store, depot)] if depot else depots.list_depots(store)
    depot_rows: list[values.Report] = []
    partial = False
    for report_depot in wanted:
        live = [
            row
            for row in stabling.list_stabling(store, depot=report_depot.code)
            if row.status == "stabled"
        ]
        units_by_road: dict[str, list[str]] = {}
        for row in live:
            units_by_road.setdefault(row.road_code, []).append(row.unit_code)
        road_rows: list[values.Report] = []
        capacity_m = used_m = 0
        for road in depots.list_roads(store, report_depot.code):
            used = depots.road_used_m(store, road.id)
            capacity_m += road.length_m
            used_m += used
            road_rows.append(
                {
                    "road": road.code,
                    "kind": road.kind,
                    "status": road.status,
                    "electrified": road.electrified,
                    "length_m": road.length_m,
                    "used_m": used,
                    "free_m": road.length_m - used,
                    "occupancy_percent": values.ratio_percent(used, road.length_m),
                    "units": units_by_road.get(road.code, []),
                }
            )
        due = _due_maintenance(store, report_depot.code, report_day)
        partial = (
            partial
            or any(bool(row["overdue"]) for row in due)
            or used_m >= capacity_m > 0
        )
        depot_rows.append(
            {
                "depot": report_depot.code,
                "station": report_depot.station_code,
                "status": report_depot.status,
                "roads": road_rows,
                "stabled_units": len(live),
                "capacity_m": capacity_m,
                "used_m": used_m,
                "free_m": capacity_m - used_m,
                "occupancy_percent": values.ratio_percent(used_m, capacity_m),
                "maintenance_due": due,
                "forecast": _forecast(
                    store, report_depot.code, report_day, used_m, capacity_m
                ),
            }
        )
    return {
        "date": report_day.isoformat(),
        "depots": depot_rows,
        "stabled_units": sum(
            records.as_int(row["stabled_units"]) for row in depot_rows
        ),
        "partial": partial,
    }
