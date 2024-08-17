"""Energy cost allocation: by service, by corridor, by power kind.

Attribution is the service date. Costs and carbon are the figures
frozen on each consumption record at record time, so the report
allocates what was actually charged rather than repricing history
at today's rate. A corridor is the service's first-to-last stop
pair; variance is net consumption against the expected quantity
the rate implied for the distance run.
"""

from __future__ import annotations

import sqlite3

from railora import records, values
from railora.store import Store
from railora.values import format_milli, format_money, parse_date_range, range_entry

_TOTALS = (
    "records",
    "quantity_milli",
    "regenerated_milli",
    "net_milli",
    "expected_milli",
    "cost_cents",
    "carbon_grams",
    "distance_m",
)

_AGGREGATE = (
    "COUNT(*) AS records, SUM(c.quantity_milli) AS quantity_milli, "
    "SUM(c.regenerated_milli) AS regenerated_milli, "
    "SUM(c.quantity_milli - c.regenerated_milli) AS net_milli, "
    "SUM(c.expected_milli) AS expected_milli, SUM(c.cost_cents) AS cost_cents, "
    "SUM(c.carbon_grams) AS carbon_grams, SUM(c.distance_m) AS distance_m "
)
_FROM = "FROM energy_consumption c JOIN services s ON s.id = c.service_id "
_WHERE = "WHERE s.service_date BETWEEN ? AND ? "

# Closed literal fragments only; bounds stay bound parameters.
_CORRIDOR_JOINS = (
    "JOIN stops first_stop ON first_stop.service_id = s.id AND first_stop.seq = 1 "
    "JOIN stops last_stop ON last_stop.service_id = s.id AND NOT EXISTS "
    "(SELECT 1 FROM stops later WHERE later.service_id = s.id "
    "AND later.seq > last_stop.seq) "
)
_CORRIDOR_QUERY = (
    "SELECT first_stop.station_code AS origin, last_stop.station_code AS destination, "
    + _AGGREGATE
    + _FROM
    + _CORRIDOR_JOINS
    + _WHERE
    + "GROUP BY origin, destination ORDER BY cost_cents DESC, origin, destination"
)


def _group(row: sqlite3.Row, *keys: str) -> values.Report:
    entry = records.dict_factory(*keys, *_TOTALS, int_fields=_TOTALS)(row)
    expected = records.as_int(entry["expected_milli"])
    net = records.as_int(entry["net_milli"])
    entry["net"] = format_milli(net)
    entry["cost"] = format_money(records.as_int(entry["cost_cents"]))
    entry["carbon_kg"] = round(records.as_int(entry["carbon_grams"]) / 1000, 3)
    entry["variance_percent"] = (
        round((net - expected) * 100 / expected, 1) if expected else 0.0
    )
    entry["cost_cents_per_service_km"] = (
        round(
            records.as_int(entry["cost_cents"])
            * 1000
            / records.as_int(entry["distance_m"]),
            2,
        )
        if records.as_int(entry["distance_m"])
        else 0.0
    )
    return entry


def _corridor_group(row: sqlite3.Row) -> values.Report:
    entry = _group(row, "origin", "destination")
    entry["corridor"] = f"{entry.pop('origin')}-{entry.pop('destination')}"
    return entry


def energy_report(store: Store, from_date: str, to_date: str) -> values.Report:
    """Consumption, cost and carbon over a range, allocated three ways."""
    start, end = parse_date_range(from_date, to_date, max_days=366)
    bounds = (start.isoformat(), end.isoformat())
    by_kind = store.query(
        "SELECT c.kind AS kind, "
        + _AGGREGATE
        + _FROM
        + _WHERE
        + "GROUP BY c.kind ORDER BY c.kind",
        bounds,
        lambda row: _group(row, "kind"),
    )
    by_service = store.query(
        "SELECT s.code AS service, s.service_date AS date, "
        + _AGGREGATE
        + _FROM
        + _WHERE
        + "GROUP BY s.id ORDER BY cost_cents DESC, s.code",
        bounds,
        lambda row: _group(row, "service", "date"),
    )
    by_corridor = store.query(
        _CORRIDOR_QUERY,
        bounds,
        lambda row: _corridor_group(row),
    )
    totals = {
        field: sum(records.as_int(g[field]) for g in by_kind) for field in _TOTALS
    }
    expected = totals["expected_milli"]
    return range_entry(
        start,
        end,
        **totals,
        net=format_milli(totals["net_milli"]),
        cost=format_money(totals["cost_cents"]),
        carbon_kg=round(totals["carbon_grams"] / 1000, 3),
        variance_percent=(
            round((totals["net_milli"] - expected) * 100 / expected, 1)
            if expected
            else 0.0
        ),
        by_kind=by_kind,
        by_service=by_service,
        by_corridor=by_corridor,
    )
