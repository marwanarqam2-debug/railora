"""Seat-inventory reporting: the inventory list and yield report.

Split from :mod:`railora.inventory` at the reporting seam: capacity,
bucket and status control stays there, while listing every controlled
inventory and summarising load factor, revenue per available seat and
bucket mix over a date range live here.
"""

from __future__ import annotations

from typing import cast

from railora import inventory, inventory_sales, records, values
from railora.store import Store


def list_inventory(
    store: Store,
    *,
    service_code: str | None = None,
    service_date: str | None = None,
    status: str | None = None,
) -> list[dict[str, object]]:
    wanted_service = values.code_or_none(service_code, field="service filter")
    wanted_day = values.date_or_none(service_date, field="service date")
    wanted_status = values.choice_or_none(status, inventory.OPEN_CLOSED, field="status")
    inventory_rows = store.fetchall(
        "SELECT service_code, service_date, travel_class FROM seat_inventory "
        "WHERE (? IS NULL OR service_code = ?) AND (? IS NULL OR service_date = ?) "
        "AND (? IS NULL OR status = ?) ORDER BY service_date, service_code, travel_class",
        (wanted_service, wanted_service, wanted_day, wanted_day, wanted_status, wanted_status),
    )
    return [
        inventory.inventory_view(
            store,
            str(r["service_code"]),
            str(r["service_date"]),
            travel_class=str(r["travel_class"]),
        )
        for r in inventory_rows
    ]


def yield_report(store: Store, from_date: str, to_date: str) -> dict[str, object]:
    """Load factor, revenue per available seat and bucket mix per inventory."""
    start, end = values.parse_date_range(from_date, to_date, max_days=None)
    entries = [
        view
        for view in list_inventory(store)
        if start.isoformat() <= str(view["date"]) <= end.isoformat()
    ]
    capacity = sum(records.as_int(e["capacity"]) for e in entries)
    sold = sum(records.as_int(e["sold"]) for e in entries)
    revenue = sum(records.as_int(e["revenue_cents"]) for e in entries)
    mix: dict[str, int] = {}
    for entry in entries:
        entry_buckets = cast("list[dict[str, object]]", entry["buckets"])
        for bucket in entry_buckets:
            name = str(bucket["bucket"])
            mix[name] = mix.get(name, 0) + records.as_int(bucket["sold"])
    totals = inventory_sales.yield_fields(capacity, sold, revenue)
    return {
        **values.range_entry(start, end),
        "entries": entries,
        **totals,
        "revenue_per_available_seat_cents": revenue // capacity if capacity else None,
        "bucket_mix": mix,
        "oversold": sum(records.as_int(e["oversold_by"]) for e in entries),
        "partial": any(str(e["status"]) == "closed" for e in entries),
    }
