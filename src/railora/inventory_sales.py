"""Seat-inventory sales arithmetic: rows, buckets and derived counts.

Split from :mod:`railora.inventory` at the derivation seam: every
count the inventory controls enforce -- tickets sold per bucket,
nested bucket totals, load factor and revenue -- is computed here
from live tickets, while setting capacity, buckets and status stays
in ``inventory``.
"""

from __future__ import annotations

import sqlite3

from railora import timetable, values
from railora.errors import StateError
from railora.store import Store

CLASSES = ("standard", "first")
Sales = dict[str, tuple[int, int]]


def travel_class_of(travel_class: str) -> str:
    return values.require_choice(travel_class, CLASSES, field="class")


def inventory_row(
    store: Store, service: timetable.Service, travel_class: str
) -> sqlite3.Row | None:
    return store.fetchone(
        "SELECT * FROM seat_inventory WHERE service_code = ? "
        "AND service_date = ? AND travel_class = ?",
        (service.code, service.service_date, travel_class),
    )


def bucket_rows(
    store: Store, dated: timetable.Service, bucket_class: str
) -> list[sqlite3.Row]:
    return store.fetchall(
        "SELECT * FROM fare_buckets WHERE service_code = ? AND service_date = ? "
        "AND travel_class = ? ORDER BY rank",
        (dated.code, dated.service_date, bucket_class),
    )


def sales_by_bucket(store: Store, dated: timetable.Service, sold_class: str) -> Sales:
    """Live tickets by bucket code: {bucket: (tickets, net revenue cents)}."""
    found: Sales = {}
    for sale in store.fetchall(
        "SELECT t.bucket_code AS bucket, COUNT(*) AS n, "
        "SUM(t.price_cents + t.class_change_cents) AS revenue "
        "FROM tickets t JOIN services s ON s.id = t.service_id "
        "WHERE s.code = ? AND s.service_date = ? AND t.travel_class = ? "
        "AND t.status IN ('sold', 'used') GROUP BY t.bucket_code",
        (dated.code, dated.service_date, sold_class),
    ):
        found[str(sale["bucket"] or "")] = (int(sale["n"]), int(sale["revenue"]))
    return found


def sold_count(sales: Sales) -> int:
    return sum(count for count, _revenue in sales.values())


def nested_sold(sales: Sales, buckets: list[sqlite3.Row], rank: int) -> int:
    """Sales in buckets at or below ``rank``: what a nested limit caps."""
    return sum(
        sales.get(str(b["bucket_code"]), (0, 0))[0]
        for b in buckets
        if int(b["rank"]) >= rank
    )


def yield_fields(capacity: int | None, sold: int, revenue: int) -> values.Report:
    """Capacity/sell-through/revenue fields a view and the report share."""
    return {
        "capacity": capacity,
        "sold": sold,
        "load_factor_percent": sold * 100 // capacity if capacity else None,
        "revenue_cents": revenue,
        "revenue": values.format_money(revenue),
    }


def require_inventory_row(
    store: Store, service: timetable.Service, travel_class: str
) -> sqlite3.Row:
    row = inventory_row(store, service, travel_class)
    if row is None:
        raise StateError(
            f"no {travel_class} inventory for {service.ref}; set capacity first",
            code="inventory_unset",
        )
    return row
