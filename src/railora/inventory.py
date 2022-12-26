"""Seat inventory and yield: capacity, fare buckets and overbooking.

Inventory is controlled per service date and travel class. Capacity is
set explicitly or taken from the formation's seats; a stated overbook
allowance (at most a fifth of capacity) may be sold beyond it, with
denied boarding recorded -- and compensated -- when more passengers
hold tickets than there are seats. Fare buckets nest: rank 1 is the
highest fare and may sell up to its booking limit, while each lower
rank's limit caps sales in that bucket and every bucket below it, so
cheap seats can never eat the seats protected for late full-fare
demand. Sales draw from the bucket named at sale time and refunds
release the seat again, because every count here is derived from live
tickets rather than a stored counter that could drift.
"""

from __future__ import annotations

import sqlite3
from typing import cast

from railora import records, stock, ticket_changes, timetable, values
from railora.errors import ConflictError, StateError, ValidationError
from railora.store import Store, utc_now_iso

CLASSES = ("standard", "first")
OPEN_CLOSED = ("open", "closed")
Sales = dict[str, tuple[int, int]]


def _class(travel_class: str) -> str:
    return values.require_choice(travel_class, CLASSES, field="class")


def _row(store: Store, service: timetable.Service, travel_class: str) -> sqlite3.Row | None:
    return store.fetchone(
        "SELECT * FROM seat_inventory WHERE service_code = ? "
        "AND service_date = ? AND travel_class = ?",
        (service.code, service.service_date, travel_class),
    )


def _buckets(store: Store, dated: timetable.Service, bucket_class: str) -> list[sqlite3.Row]:
    return store.fetchall(
        "SELECT * FROM fare_buckets WHERE service_code = ? AND service_date = ? "
        "AND travel_class = ? ORDER BY rank",
        (dated.code, dated.service_date, bucket_class),
    )


def _sales(store: Store, dated: timetable.Service, sold_class: str) -> Sales:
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


def _sold(sales: Sales) -> int:
    return sum(count for count, _revenue in sales.values())


def _nested_sold(sales: Sales, buckets: list[sqlite3.Row], rank: int) -> int:
    """Sales in buckets at or below ``rank``: what a nested limit caps."""
    return sum(
        sales.get(str(b["bucket_code"]), (0, 0))[0] for b in buckets if int(b["rank"]) >= rank
    )


def _yield_fields(capacity: int | None, sold: int, revenue: int) -> dict[str, object]:
    """Capacity/sell-through/revenue fields a view and the report share."""
    return {
        "capacity": capacity,
        "sold": sold,
        "load_factor_percent": sold * 100 // capacity if capacity else None,
        "revenue_cents": revenue,
        "revenue": values.format_money(revenue),
    }


def _require_row(store: Store, service: timetable.Service, travel_class: str) -> sqlite3.Row:
    row = _row(store, service, travel_class)
    if row is None:
        raise StateError(
            f"no {travel_class} inventory for {service.ref}; set capacity first",
            code="inventory_unset",
        )
    return row


def set_inventory(
    store: Store,
    actor: str | None,
    service_code: str,
    service_date: str,
    *,
    travel_class: str = "standard",
    capacity: int | None = None,
    overbook_allowance: int = 0,
) -> dict[str, object]:
    chosen = _class(travel_class)
    allowance = values.require_int_range(
        overbook_allowance, field="overbook_allowance", minimum=0, maximum=1000
    )
    with store.mutation(actor) as who:
        target_service = timetable.get_service(store, service_code, service_date)
        if target_service.kind != "passenger":
            raise StateError(
                f"target_service {target_service.code} is {target_service.kind}; no seat inventory",
                code="inventory_not_passenger",
            )
        seats = (
            stock.formation_seats(store, target_service)
            if capacity is None
            else values.require_int_range(capacity, field="capacity", minimum=0, maximum=10000)
        )
        if allowance * 5 > seats:
            raise ValidationError(
                f"overbook allowance {allowance} exceeds a fifth of capacity {seats}",
                code="overbook_too_large",
            )
        sold = _sold(_sales(store, target_service, chosen))
        if seats < sold:
            raise ConflictError(
                f"capacity {seats} is below the {sold} seats already sold",
                code="capacity_below_sold",
            )
        for bucket in _buckets(store, target_service, chosen):
            if int(bucket["booking_limit"]) > seats + allowance:
                raise ConflictError(
                    f"bucket {bucket['bucket_code']} limit {bucket['booking_limit']} "
                    f"exceeds capacity plus allowance {seats + allowance}",
                    code="bucket_limit_above_capacity",
                )
        store.execute(
            "INSERT INTO seat_inventory(service_code, service_date, travel_class, "
            "capacity, overbook_allowance, updated_by, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(service_code, service_date, travel_class) DO UPDATE SET "
            "capacity = excluded.capacity, overbook_allowance = excluded.overbook_allowance, "
            "updated_by = excluded.updated_by, updated_at = excluded.updated_at",
            (
                target_service.code,
                target_service.service_date,
                chosen,
                seats,
                allowance,
                who,
                utc_now_iso(),
            ),
        )
        detail = f"{chosen} capacity {seats} overbook {allowance}"
        store.audit(who, "inventory.set", "target_service", target_service.ref, detail)
    return inventory_view(store, service_code, service_date, travel_class=chosen)


def inventory_view(
    store: Store, service_code: str, service_date: str, *, travel_class: str = "standard"
) -> dict[str, object]:
    view_class = _class(travel_class)
    viewed = timetable.get_service(store, service_code, service_date)
    row = _row(store, viewed, view_class)
    sales = _sales(store, viewed, view_class)
    sold, revenue = _sold(sales), sum(amount for _n, amount in sales.values())
    buckets = _buckets(store, viewed, view_class)
    bucket_views = [
        {
            "bucket": str(b["bucket_code"]),
            "rank": int(b["rank"]),
            "booking_limit": int(b["booking_limit"]),
            "status": str(b["status"]),
            "sold": sales.get(str(b["bucket_code"]), (0, 0))[0],
            "nested_sold": _nested_sold(sales, buckets, int(b["rank"])),
            "remaining": max(
                int(b["booking_limit"]) - _nested_sold(sales, buckets, int(b["rank"])), 0
            ),
        }
        for b in buckets
    ]
    capacity = int(row["capacity"]) if row is not None else None
    allowance = int(row["overbook_allowance"]) if row is not None else 0
    return {
        **viewed.identity_fields(),
        "class": view_class,
        "status": str(row["status"]) if row is not None else None,
        **_yield_fields(capacity, sold, revenue),
        "overbook_allowance": allowance if row is not None else None,
        "available": max(capacity + allowance - sold, 0) if capacity is not None else None,
        "oversold_by": max(sold - capacity, 0) if capacity is not None else 0,
        "buckets": bucket_views,
        "partial": row is None,
    }


def set_bucket(
    store: Store,
    actor: str | None,
    service_code: str,
    service_date: str,
    bucket_code: str,
    *,
    rank: int,
    booking_limit: int,
    travel_class: str = "standard",
) -> dict[str, object]:
    bucket_class = _class(travel_class)
    bucket_name = values.require_code(bucket_code, field="bucket code")
    bucket_rank = values.require_int_range(rank, field="rank", minimum=1, maximum=20)
    limit = values.require_int_range(booking_limit, field="booking_limit", minimum=0, maximum=10000)
    with store.mutation(actor) as who:
        bucket_service = timetable.get_service(store, service_code, service_date)
        row = _require_row(store, bucket_service, bucket_class)
        ceiling = int(row["capacity"]) + int(row["overbook_allowance"])
        if limit > ceiling:
            raise ConflictError(
                f"limit {limit} exceeds ceiling {ceiling}", code="bucket_limit_above_capacity"
            )
        for other in _buckets(store, bucket_service, bucket_class):
            if str(other["bucket_code"]) == bucket_name:
                continue
            if int(other["rank"]) == bucket_rank:
                raise ConflictError(
                    f"rank {bucket_rank} is already bucket {other['bucket_code']}",
                    code="bucket_rank_taken",
                )
            higher = int(other["rank"]) < bucket_rank
            if (higher and int(other["booking_limit"]) < limit) or (
                not higher and int(other["booking_limit"]) > limit
            ):
                raise ConflictError(
                    "nested limits must not rise as rank falls: bucket "
                    f"{other['bucket_code']} (rank {other['rank']}) limits at "
                    f"{other['booking_limit']}",
                    code="bucket_not_nested",
                )
        store.execute(
            "INSERT INTO fare_buckets(service_code, service_date, travel_class, "
            "bucket_code, rank, booking_limit) VALUES (?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(service_code, service_date, travel_class, bucket_code) "
            "DO UPDATE SET rank = excluded.rank, booking_limit = excluded.booking_limit",
            (
                bucket_service.code,
                bucket_service.service_date,
                bucket_class,
                bucket_name,
                bucket_rank,
                limit,
            ),
        )
        detail = f"{bucket_name} rank {bucket_rank} <={limit}"
        store.audit(who, "inventory.bucket", "service", bucket_service.ref, detail)
    return inventory_view(store, service_code, service_date, travel_class=bucket_class)


def set_status(
    store: Store,
    actor: str | None,
    service_code: str,
    service_date: str,
    *,
    status: str,
    travel_class: str = "standard",
    bucket_code: str | None = None,
) -> dict[str, object]:
    """Open or close a whole class inventory, or one bucket within it."""
    status_class = _class(travel_class)
    wanted = values.require_choice(status, OPEN_CLOSED, field="status")
    with store.mutation(actor) as who:
        status_service = timetable.get_service(store, service_code, service_date)
        _require_row(store, status_service, status_class)
        if bucket_code is None:
            store.execute(
                "UPDATE seat_inventory SET status = ?, updated_by = ?, updated_at = ? "
                "WHERE service_code = ? AND service_date = ? AND travel_class = ?",
                (
                    wanted,
                    who,
                    utc_now_iso(),
                    status_service.code,
                    status_service.service_date,
                    status_class,
                ),
            )
            detail = f"{status_class} {wanted}"
        else:
            code = values.require_code(bucket_code, field="bucket code")
            bucket_cursor = store.execute(
                "UPDATE fare_buckets SET status = ? WHERE service_code = ? "
                "AND service_date = ? AND travel_class = ? AND bucket_code = ?",
                (wanted, status_service.code, status_service.service_date, status_class, code),
            )
            if bucket_cursor.rowcount == 0:
                raise StateError(f"no bucket {code} on {status_service.ref}", code="bucket_unknown")
            detail = f"bucket {code} {wanted}"
        store.audit(who, "inventory.status", "service", status_service.ref, detail)
    return inventory_view(store, service_code, service_date, travel_class=status_class)


def check_sale(
    store: Store, service: timetable.Service, travel_class: str, bucket_code: str | None
) -> bool:
    """Gate one ticket sale; True when inventory (not formation) controls it.

    Called inside the sale's transaction. With no inventory row the
    formation seat count remains the only control, exactly as before.
    """
    existing = _row(store, service, travel_class)
    if existing is None:
        if bucket_code:
            raise StateError(
                f"no {travel_class} inventory on {service.ref}", code="inventory_unset"
            )
        return False
    if str(existing["status"]) != "open":
        raise StateError(
            f"{travel_class} inventory for {service.ref} is closed", code="inventory_closed"
        )
    sales = _sales(store, service, travel_class)
    sale_ceiling = int(existing["capacity"]) + int(existing["overbook_allowance"])
    buckets = _buckets(store, service, travel_class)
    if buckets:
        if not bucket_code:
            raise ValidationError(
                f"{service.ref} sells by fare bucket; name one", code="bucket_required"
            )
        named_code = values.require_code(bucket_code, field="bucket code")
        named = [b for b in buckets if str(b["bucket_code"]) == named_code]
        if not named:
            raise StateError(f"no bucket {named_code} on {service.ref}", code="bucket_unknown")
        bucket = named[0]
        if str(bucket["status"]) != "open":
            raise StateError(
                f"bucket {named_code} on {service.ref} is closed", code="bucket_closed"
            )
        if _nested_sold(sales, buckets, int(bucket["rank"])) >= int(bucket["booking_limit"]):
            raise ConflictError(
                f"bucket {named_code} booking limit {bucket['booking_limit']} is reached",
                code="bucket_full",
            )
    elif bucket_code:
        raise StateError(f"no fare buckets on {service.ref}", code="bucket_unknown")
    if _sold(sales) >= sale_ceiling:
        raise ConflictError(
            f"{travel_class} inventory for {service.ref} is full at {sale_ceiling}",
            code="inventory_full",
        )
    return True


def record_denied_boarding(
    store: Store, actor: str | None, ticket_reference: str, *, compensation_cents: int
) -> dict[str, object]:
    """Compensate a sold ticket holder when the service is oversold."""
    amount = values.require_int_range(
        compensation_cents, field="compensation_cents", minimum=0, maximum=10**6
    )
    reference = values.normalise_reference(ticket_reference)
    with store.mutation(actor) as who:
        ticket = store.fetchone(
            "SELECT t.status, t.travel_class, t.sold_by, s.code AS service_code, "
            "s.service_date FROM tickets t JOIN services s ON s.id = t.service_id "
            "WHERE t.reference = ?",
            (reference,),
        )
        if ticket is None:
            raise StateError(f"ticket {reference} not found", code="ticket_not_found")
        if str(ticket["status"]) != "sold":
            raise StateError(f"ticket {reference} is {ticket['status']}", code="ticket_not_sold")
        service = timetable.get_service(
            store, str(ticket["service_code"]), str(ticket["service_date"])
        )
        row = _row(store, service, str(ticket["travel_class"]))
        sold = _sold(_sales(store, service, str(ticket["travel_class"])))
        if row is None or sold <= int(row["capacity"]):
            raise ConflictError(
                f"{service.code} is not oversold; no denied boarding", code="not_oversold"
            )
        if store.fetchone(
            "SELECT id FROM denied_boardings WHERE ticket_reference = ?", (reference,)
        ):
            raise ConflictError(
                f"ticket {reference} already has a denied-boarding record",
                code="denied_boarding_recorded",
            )
        ticket_changes.require_second_person(amount, who, str(ticket["sold_by"]))
        denied_ref = records.new_reference(store, "denied_boardings", "D")
        store.insert_id(
            "INSERT INTO denied_boardings(reference, ticket_reference, service_code, "
            "service_date, travel_class, compensation_cents, recorded_by, recorded_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                denied_ref,
                reference,
                service.code,
                service.service_date,
                str(ticket["travel_class"]),
                amount,
                who,
                utc_now_iso(),
            ),
        )
        detail = values.format_money(amount)
        store.audit(who, "inventory.denied_boarding", "ticket", reference, detail)
    return {
        "reference": denied_ref,
        "ticket": reference,
        **service.identity_fields(),
        "class": str(ticket["travel_class"]),
        "compensation_cents": amount,
        "compensation": values.format_money(amount),
    }


def list_inventory(
    store: Store,
    *,
    service_code: str | None = None,
    service_date: str | None = None,
    status: str | None = None,
) -> list[dict[str, object]]:
    wanted_service = values.code_or_none(service_code, field="service filter")
    wanted_day = values.date_or_none(service_date, field="service date")
    wanted_status = values.choice_or_none(status, OPEN_CLOSED, field="status")
    inventory_rows = store.fetchall(
        "SELECT service_code, service_date, travel_class FROM seat_inventory "
        "WHERE (? IS NULL OR service_code = ?) AND (? IS NULL OR service_date = ?) "
        "AND (? IS NULL OR status = ?) ORDER BY service_date, service_code, travel_class",
        (wanted_service, wanted_service, wanted_day, wanted_day, wanted_status, wanted_status),
    )
    return [
        inventory_view(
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
    totals = _yield_fields(capacity, sold, revenue)
    return {
        **values.range_entry(start, end),
        "entries": entries,
        **totals,
        "revenue_per_available_seat_cents": revenue // capacity if capacity else None,
        "bucket_mix": mix,
        "oversold": sum(records.as_int(e["oversold_by"]) for e in entries),
        "partial": any(str(e["status"]) == "closed" for e in entries),
    }
