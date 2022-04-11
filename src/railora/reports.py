"""Operational reporting: aggregation in SQL, formatting at the edge.

Every figure here is computed by a grouped SQL query over the operational
tables, never by loading rows into Python to add them up. Money stays in
integer cents until the final formatting step.
"""

from __future__ import annotations

from railora import network, records, stock, timetable
from railora.store import Store
from railora.values import format_clock, format_money, parse_date


def _counts(store: Store, sql: str, params: tuple[object, ...]) -> dict[str, int]:
    return {str(row["key"]): int(row["n"]) for row in store.fetchall(sql, params)}


def daily_summary(store: Store, service_date: str) -> dict[str, object]:
    day = parse_date(service_date, field="date").isoformat()
    services_by_status = _counts(
        store,
        "SELECT status AS key, COUNT(*) AS n FROM services WHERE service_date = ? GROUP BY status",
        (day,),
    )
    services_by_kind = _counts(
        store,
        "SELECT kind AS key, COUNT(*) AS n FROM services WHERE service_date = ? GROUP BY kind",
        (day,),
    )
    ticket_row = store.fetchone(
        "SELECT COUNT(*) AS sold, COALESCE(SUM(t.price_cents), 0) AS revenue, "
        "COALESCE(SUM(t.refund_cents), 0) AS refunds FROM tickets t "
        "JOIN services s ON s.id = t.service_id "
        "WHERE s.service_date = ? AND t.status IN ('sold', 'used', 'refunded')",
        (day,),
    )
    freight_row = store.fetchone(
        "SELECT COUNT(*) AS consignments, COALESCE(SUM(c.weight_kg), 0) AS weight, "
        "COALESCE(SUM(c.price_cents), 0) AS revenue FROM consignments c "
        "JOIN services s ON s.id = c.service_id "
        "WHERE s.service_date = ? AND c.status <> 'cancelled'",
        (day,),
    )
    incident_row = store.fetchone(
        "SELECT COUNT(*) AS incidents, COALESCE(SUM(i.delay_min), 0) AS delay "
        "FROM incidents i JOIN services s ON s.id = i.service_id "
        "WHERE s.service_date = ?",
        (day,),
    )
    possession_row = store.fetchone(
        "SELECT COUNT(*) AS n FROM possessions WHERE possession_date = ? "
        "AND status IN ('approved', 'active')",
        (day,),
    )
    ticket_row = records.require_row(ticket_row, "ticket aggregate")
    freight_row = records.require_row(freight_row, "freight aggregate")
    incident_row = records.require_row(incident_row, "incident aggregate")
    possession_row = records.require_row(possession_row, "possession aggregate")
    revenue = int(ticket_row["revenue"]) - int(ticket_row["refunds"])
    return {
        "date": day,
        "services_by_status": services_by_status,
        "services_by_kind": services_by_kind,
        "tickets": int(ticket_row["sold"]),
        "ticket_revenue": format_money(revenue),
        "ticket_revenue_cents": revenue,
        "refunds": format_money(int(ticket_row["refunds"])),
        "consignments": int(freight_row["consignments"]),
        "freight_weight_kg": int(freight_row["weight"]),
        "freight_revenue": format_money(int(freight_row["revenue"])),
        "freight_revenue_cents": int(freight_row["revenue"]),
        "incidents": int(incident_row["incidents"]),
        "incident_delay_min": int(incident_row["delay"]),
        "active_possessions": int(possession_row["n"]),
    }


def departure_board(
    store: Store, station_code: str, service_date: str, *, after_min: int = 0, limit: int = 50
) -> list[dict[str, object]]:
    """Published departures from a station, in time order, capped loudly.

    The limit is explicit in the result contract: callers asking for more
    than the board shows get ``truncated: true`` on a wrapper, never a
    silently shortened list presented as complete.
    """
    station = network.get_station(store, station_code)
    day = parse_date(service_date, field="date").isoformat()
    rows = store.fetchall(
        "SELECT s.code AS code, s.kind AS kind, st.departure_min AS dep, "
        "st.platform AS platform, "
        "(SELECT st2.station_code FROM stops st2 WHERE st2.service_id = s.id "
        " ORDER BY st2.seq DESC LIMIT 1) AS destination "
        "FROM stops st JOIN services s ON s.id = st.service_id "
        "WHERE st.station_code = ? AND s.service_date = ? AND s.status = 'published' "
        "AND st.departure_min IS NOT NULL AND st.departure_min >= ? "
        "ORDER BY st.departure_min, s.code LIMIT ?",
        (station.code, day, after_min, limit + 1),
    )
    truncated = len(rows) > limit
    board = [
        {
            "service": row["code"],
            "kind": row["kind"],
            "departure": format_clock(int(row["dep"])),
            "platform": row["platform"],
            "destination": row["destination"],
        }
        for row in rows[:limit]
    ]
    if truncated:
        board.append({"truncated": True, "shown": limit})
    return board


def revenue_by_fare(store: Store, *, service_date: str | None = None) -> list[dict[str, object]]:
    day = parse_date(service_date, field="date").isoformat() if service_date else None
    rows = store.fetchall(
        "SELECT f.code AS fare, COUNT(*) AS tickets, "
        "COALESCE(SUM(t.price_cents), 0) AS gross, "
        "COALESCE(SUM(t.refund_cents), 0) AS refunds "
        "FROM tickets t JOIN fare_products f ON f.id = t.fare_id "
        "JOIN services s ON s.id = t.service_id "
        "WHERE (? IS NULL OR s.service_date = ?) "
        "GROUP BY f.code ORDER BY f.code",
        (day, day),
    )
    return [
        {
            "fare": row["fare"],
            "tickets": int(row["tickets"]),
            "gross": format_money(int(row["gross"])),
            "refunds": format_money(int(row["refunds"])),
            "net": format_money(int(row["gross"]) - int(row["refunds"])),
            "net_cents": int(row["gross"]) - int(row["refunds"]),
        }
        for row in rows
    ]


def network_overview(store: Store) -> dict[str, object]:
    row = store.fetchone(
        "SELECT (SELECT COUNT(*) FROM stations) AS stations, "
        "(SELECT COUNT(*) FROM sections) AS sections, "
        "(SELECT COALESCE(SUM(length_m), 0) FROM sections) AS length_m, "
        "(SELECT COUNT(*) FROM stock_units WHERE status = 'available') AS units_available, "
        "(SELECT COUNT(*) FROM stock_units) AS units_total, "
        "(SELECT COUNT(*) FROM crew_members) AS crew, "
        "(SELECT COUNT(*) FROM services) AS services"
    )
    row = records.require_row(row, "network overview aggregate")
    return {
        "stations": int(row["stations"]),
        "sections": int(row["sections"]),
        "route_length_km": round(int(row["length_m"]) / 1000, 1),
        "units_available": int(row["units_available"]),
        "units_total": int(row["units_total"]),
        "crew": int(row["crew"]),
        "services": int(row["services"]),
        "schema_version": store.schema_version,
    }


def service_load(store: Store, service_code: str, service_date: str) -> dict[str, object]:
    """Seats sold against formation capacity for one service."""

    service = timetable.get_service(store, service_code, service_date)
    seats = stock.formation_seats(store, service)
    row = store.fetchone(
        "SELECT COUNT(*) AS sold, "
        "COALESCE(SUM(status = 'used'), 0) AS checked_in FROM tickets "
        "WHERE service_id = ? AND status IN ('sold', 'used')",
        (service.id,),
    )
    sold = int(row["sold"]) if row else 0
    checked_in = int(row["checked_in"]) if row else 0
    return {
        "service": service.code,
        "date": service.service_date,
        "seats": seats,
        "sold": sold,
        "checked_in": checked_in,
        "remaining": max(0, seats - sold),
        "load_percent": round(sold / seats * 100, 1) if seats else None,
    }
