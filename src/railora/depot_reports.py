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


def _due_maintenance(store: Store, depot_code: str, day: date) -> list[dict[str, object]]:
    horizon = (day + timedelta(days=FORECAST_DAYS)).isoformat()
    rows = records.dict_rows(
        store,
        "SELECT u.code AS unit, r.code AS road, m.kind AS kind, "
        "m.description AS description, m.due_date AS due_date, m.status AS status "
        "FROM stabling_allocations a JOIN depot_roads r ON r.id = a.road_id "
        "JOIN stock_units u ON u.id = a.unit_id "
        "JOIN maintenance_records m ON m.unit_id = u.id "
        "WHERE r.depot_code = ? AND a.status = 'stabled' "
        "AND m.status IN ('scheduled', 'in_progress') AND m.due_date <= ? "
        "ORDER BY m.due_date, u.code",
        (depot_code, horizon),
    )
    for row in rows:
        row["overdue"] = str(row["due_date"]) < day.isoformat()
    return rows


def _forecast(
    store: Store, depot_code: str, day: date, used_m: int, capacity_m: int
) -> list[dict[str, object]]:
    leaving = records.dict_rows(
        store,
        "SELECT a.planned_out_on AS planned_out_on, SUM(u.length_m) AS metres "
        "FROM stabling_allocations a JOIN depot_roads r ON r.id = a.road_id "
        "JOIN stock_units u ON u.id = a.unit_id "
        "WHERE r.depot_code = ? AND a.status = 'stabled' "
        "AND a.planned_out_on IS NOT NULL GROUP BY a.planned_out_on",
        (depot_code,),
    )
    by_day = {str(row["planned_out_on"]): records.as_int(row["metres"]) for row in leaving}
    forecast: list[dict[str, object]] = []
    departed_m = 0
    for offset in range(FORECAST_DAYS):
        current = day + timedelta(days=offset)
        # Planned departures up to and including today free their
        # metres for tonight's stabling; overdue plans count at once.
        departed_m += sum(
            metres for planned, metres in by_day.items() if planned <= current.isoformat()
        )
        by_day = {
            planned: metres for planned, metres in by_day.items() if planned > current.isoformat()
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
    store: Store, *, depot_code: str | None = None, on_date: str | None = None
) -> dict[str, object]:
    """Occupancy per road/depot, due maintenance and a 7-day forecast."""
    day = values.date_or_today(on_date, field="date")
    wanted = [depots.get_depot(store, depot_code)] if depot_code else depots.list_depots(store)
    depot_rows: list[dict[str, object]] = []
    partial = False
    for depot in wanted:
        live = [
            row
            for row in stabling.list_stabling(store, depot_code=depot.code)
            if row.status == "stabled"
        ]
        units_by_road: dict[str, list[str]] = {}
        for row in live:
            units_by_road.setdefault(row.road_code, []).append(row.unit_code)
        road_rows: list[dict[str, object]] = []
        capacity_m = used_m = 0
        for road in depots.list_roads(store, depot.code):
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
        due = _due_maintenance(store, depot.code, day)
        partial = partial or any(bool(row["overdue"]) for row in due) or used_m >= capacity_m > 0
        depot_rows.append(
            {
                "depot": depot.code,
                "station": depot.station_code,
                "status": depot.status,
                "roads": road_rows,
                "stabled_units": len(live),
                "capacity_m": capacity_m,
                "used_m": used_m,
                "free_m": capacity_m - used_m,
                "occupancy_percent": values.ratio_percent(used_m, capacity_m),
                "maintenance_due": due,
                "forecast": _forecast(store, depot.code, day, used_m, capacity_m),
            }
        )
    return {
        "date": day.isoformat(),
        "depots": depot_rows,
        "stabled_units": sum(records.as_int(row["stabled_units"]) for row in depot_rows),
        "partial": partial,
    }
