"""Operational reporting: aggregation in SQL, formatting at the edge.

Every figure here is computed by a grouped SQL query over the operational
tables, never by loading rows into Python to add them up. Money stays in
integer cents until the final formatting step.
"""

from __future__ import annotations

from railora import network, records, stock, timetable
from railora.errors import ValidationError
from railora.store import Store
from railora.values import format_clock, format_money, parse_date


def daily_summary(store: Store, service_date: str) -> dict[str, object]:
    """One day in two queries: service mix, then every aggregate at once."""
    day = parse_date(service_date, field="date").isoformat()
    mix_rows = store.fetchall(
        "SELECT 'status' AS dimension, status AS key, COUNT(*) AS n FROM services "
        "WHERE service_date = ? GROUP BY status "
        "UNION ALL "
        "SELECT 'kind', kind, COUNT(*) FROM services WHERE service_date = ? GROUP BY kind",
        (day, day),
    )
    mix: dict[str, dict[str, int]] = {"status": {}, "kind": {}}
    for row in mix_rows:
        mix[str(row["dimension"])][str(row["key"])] = int(row["n"])
    aggregate = records.require_row(
        store.fetchone(
            "SELECT "
            "(SELECT COUNT(*) FROM tickets t JOIN services s ON s.id = t.service_id "
            " WHERE s.service_date = ? AND t.status IN ('sold', 'used', 'refunded')) AS tickets, "
            "(SELECT COALESCE(SUM(t.price_cents - COALESCE(t.refund_cents, 0)), 0) FROM tickets t "
            " JOIN services s ON s.id = t.service_id "
            " WHERE s.service_date = ? "
            "AND t.status IN ('sold', 'used', 'refunded')) AS ticket_net, "
            "(SELECT COALESCE(SUM(t.refund_cents), 0) FROM tickets t "
            " JOIN services s ON s.id = t.service_id "
            " WHERE s.service_date = ? AND t.status IN ('sold', 'used', 'refunded')) AS refunds, "
            "(SELECT COUNT(*) FROM consignments c JOIN services s ON s.id = c.service_id "
            " WHERE s.service_date = ? AND c.status <> 'cancelled') AS consignments, "
            "(SELECT COALESCE(SUM(c.weight_kg), 0) FROM consignments c "
            " JOIN services s ON s.id = c.service_id "
            " WHERE s.service_date = ? AND c.status <> 'cancelled') AS freight_weight, "
            "(SELECT COALESCE(SUM(c.price_cents), 0) FROM consignments c "
            " JOIN services s ON s.id = c.service_id "
            " WHERE s.service_date = ? AND c.status <> 'cancelled') AS freight_revenue, "
            "(SELECT COUNT(*) FROM incidents i JOIN services s ON s.id = i.service_id "
            " WHERE s.service_date = ?) AS incidents, "
            "(SELECT COALESCE(SUM(i.delay_min), 0) FROM incidents i "
            " JOIN services s ON s.id = i.service_id WHERE s.service_date = ?) AS delay, "
            "(SELECT COUNT(*) FROM possessions WHERE possession_date = ? "
            " AND status IN ('approved', 'active')) AS possessions",
            (day,) * 9,
        ),
        "daily aggregate",
    )
    ticket_net = int(aggregate["ticket_net"])
    return {
        "date": day,
        "services_by_status": mix["status"],
        "services_by_kind": mix["kind"],
        "tickets": int(aggregate["tickets"]),
        "ticket_revenue": format_money(ticket_net),
        "ticket_revenue_cents": ticket_net,
        "refunds": format_money(int(aggregate["refunds"])),
        "consignments": int(aggregate["consignments"]),
        "freight_weight_kg": int(aggregate["freight_weight"]),
        "freight_revenue": format_money(int(aggregate["freight_revenue"])),
        "freight_revenue_cents": int(aggregate["freight_revenue"]),
        "incidents": int(aggregate["incidents"]),
        "incident_delay_min": int(aggregate["delay"]),
        "active_possessions": int(aggregate["possessions"]),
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


def _date_range(from_date: str, to_date: str) -> tuple[str, str]:
    start = parse_date(from_date, field="from date")
    end = parse_date(to_date, field="to date")
    if end < start:
        raise ValidationError("to date must not be before from date")
    if (end - start).days > 366:
        raise ValidationError("report range must be at most 366 days")
    return start.isoformat(), end.isoformat()


def punctuality(store: Store, from_date: str, to_date: str) -> dict[str, object]:
    """Incident delay by service over a range, worst first.

    Delay minutes are the recorded incident delay, not a claim about
    arrival punctuality; the report says so in its field names so the
    figure is never read as more than it is.
    """
    start, end = _date_range(from_date, to_date)
    rows = store.fetchall(
        "SELECT s.code AS service, s.service_date AS date, COUNT(*) AS incidents, "
        "SUM(i.delay_min) AS total_delay, MAX(i.delay_min) AS worst_delay, "
        "SUM(i.status <> 'resolved') AS unresolved "
        "FROM incidents i JOIN services s ON s.id = i.service_id "
        "WHERE s.service_date BETWEEN ? AND ? "
        "GROUP BY s.code, s.service_date ORDER BY total_delay DESC, s.code",
        (start, end),
    )
    services = [
        {
            "service": row["service"],
            "date": row["date"],
            "incidents": int(row["incidents"]),
            "total_delay_min": int(row["total_delay"]),
            "worst_delay_min": int(row["worst_delay"]),
            "mean_delay_min": round(int(row["total_delay"]) / int(row["incidents"]), 1),
            "unresolved": int(row["unresolved"]),
        }
        for row in rows
    ]
    return {
        "from": start,
        "to": end,
        "services_affected": len(services),
        "incidents": sum(int(item["incidents"]) for item in services),
        "total_delay_min": sum(int(item["total_delay_min"]) for item in services),
        "services": services,
    }


def possession_calendar(store: Store, from_date: str, to_date: str) -> dict[str, object]:
    """Engineering possessions in a range, grouped by day with durations."""
    start, end = _date_range(from_date, to_date)
    rows = store.fetchall(
        "SELECT p.id AS id, p.possession_date AS date, p.start_min AS start_min, "
        "p.end_min AS end_min, p.status AS status, p.reason AS reason, "
        "s.from_code AS from_code, s.to_code AS to_code "
        "FROM possessions p JOIN sections s ON s.id = p.section_id "
        "WHERE p.possession_date BETWEEN ? AND ? "
        "ORDER BY p.possession_date, p.start_min, p.id",
        (start, end),
    )
    days: dict[str, list[dict[str, object]]] = {}
    minutes_by_status: dict[str, int] = {}
    for row in rows:
        duration = int(row["end_min"]) - int(row["start_min"])
        minutes_by_status[row["status"]] = minutes_by_status.get(row["status"], 0) + duration
        days.setdefault(row["date"], []).append(
            {
                "id": row["id"],
                "section": f"{row['from_code']}-{row['to_code']}",
                "start": format_clock(int(row["start_min"])),
                "end": format_clock(int(row["end_min"])),
                "duration_min": duration,
                "status": row["status"],
                "reason": row["reason"],
            }
        )
    return {
        "from": start,
        "to": end,
        "possessions": len(rows),
        "minutes_by_status": minutes_by_status,
        "days": [{"date": day, "possessions": entries} for day, entries in sorted(days.items())],
    }


def revenue_range(store: Store, from_date: str, to_date: str) -> dict[str, object]:
    """Daily net revenue across tickets, freight and season passes.

    Ticket revenue is attributed to the service date, freight to its
    service date, and passes to the first day of validity; refunds are
    deducted on the same attribution so a day's net is reproducible.
    """
    start, end = _date_range(from_date, to_date)
    queries = {
        "tickets": (
            "SELECT s.service_date AS day, "
            "COALESCE(SUM(t.price_cents), 0) - COALESCE(SUM(t.refund_cents), 0) AS net "
            "FROM tickets t JOIN services s ON s.id = t.service_id "
            "WHERE s.service_date BETWEEN ? AND ? GROUP BY s.service_date"
        ),
        "freight": (
            "SELECT s.service_date AS day, COALESCE(SUM(c.price_cents), 0) AS net "
            "FROM consignments c JOIN services s ON s.id = c.service_id "
            "WHERE s.service_date BETWEEN ? AND ? AND c.status <> 'cancelled' "
            "GROUP BY s.service_date"
        ),
        "passes": (
            "SELECT valid_from AS day, "
            "COALESCE(SUM(price_cents), 0) - COALESCE(SUM(refund_cents), 0) AS net "
            "FROM season_passes WHERE valid_from BETWEEN ? AND ? GROUP BY valid_from"
        ),
    }
    by_day: dict[str, dict[str, int]] = {}
    for stream, query in queries.items():
        for row in store.fetchall(query, (start, end)):
            by_day.setdefault(row["day"], {})[stream] = int(row["net"])
    days = []
    totals = {"tickets": 0, "freight": 0, "passes": 0}
    for day in sorted(by_day):
        streams = {name: by_day[day].get(name, 0) for name in totals}
        for name, value in streams.items():
            totals[name] += value
        net = sum(streams.values())
        days.append(
            {
                "date": day,
                **{f"{name}_cents": value for name, value in streams.items()},
                "net_cents": net,
                "net": format_money(net),
            }
        )
    grand = sum(totals.values())
    return {
        "from": start,
        "to": end,
        "days": days,
        "totals_cents": totals,
        "net_cents": grand,
        "net": format_money(grand),
    }
