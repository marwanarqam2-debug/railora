"""Operational reporting: aggregation in SQL, formatting at the edge.

Every figure here is computed by a grouped SQL query over the operational
tables, never by loading rows into Python to add them up. Money stays in
integer cents until the final formatting step.
"""

from __future__ import annotations

from railora import network, records, stock, timetable, values
from railora.store import Store
from railora.values import (
    format_clock,
    format_money,
    parse_date,
    parse_date_range,
    range_entry,
)


def daily_summary(store: Store, service_date: str) -> values.Report:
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
            "(SELECT COALESCE(SUM(p.paid_cents "
            "- COALESCE(t.refund_cents, 0)), 0) FROM tickets t "
            "JOIN ticket_paid p ON p.id = t.id "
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
    store: Store,
    station_code: str,
    service_date: str,
    *,
    after_min: int = 0,
    limit: int = 50,
) -> list[values.Report]:
    """Published departures from a station, in time order, capped loudly.

    One indexed query joins the day's published services to this
    station's stops and reads each service's final stop as its
    destination, so the board costs the rows it shows (plus one,
    to judge truncation) instead of loading every published
    service and its stops into Python to filter -- the scan the
    architecture notes claimed this layer never did. The limit is
    explicit in the result contract: callers asking for more than
    the board shows get ``truncated: true`` on a wrapper, never a
    silently shortened list presented as complete.
    """
    departure_station = network.get_station(store, station_code)
    day = parse_date(service_date, field="date").isoformat()
    after = values.require_int_range(after_min, field="after", minimum=0, maximum=2879)
    shown = values.require_int_range(limit, field="limit", minimum=1, maximum=1000)
    rows = store.fetchall(
        "SELECT s.code AS service, s.kind AS kind, "
        "st.departure_min AS departure_min, st.platform AS platform, "
        "(SELECT last.station_code FROM stops last WHERE last.service_id = s.id "
        "ORDER BY last.seq DESC LIMIT 1) AS destination "
        "FROM services s JOIN stops st ON st.service_id = s.id "
        "WHERE s.service_date = ? AND s.status = 'published' "
        "AND st.station_code = ? AND st.departure_min IS NOT NULL "
        "AND st.departure_min >= ? "
        "ORDER BY st.departure_min, s.code LIMIT ?",
        (day, departure_station.code, after, shown + 1),
    )
    board: list[values.Report] = [
        {
            "service": row["service"],
            "kind": row["kind"],
            "departure": format_clock(int(row["departure_min"])),
            "platform": int(row["platform"]),
            "destination": row["destination"],
        }
        for row in rows[:shown]
    ]
    if len(rows) > shown:
        board.append({"truncated": True, "shown": shown})
    return board


def revenue_by_fare(
    store: Store, *, service_date: str | None = None
) -> list[values.Report]:
    day = parse_date(service_date, field="date").isoformat() if service_date else None
    return store.query(
        "SELECT f.code AS fare, COUNT(*) AS tickets, "
        "COALESCE(SUM(p.paid_cents), 0) AS gross, "
        "COALESCE(SUM(t.refund_cents), 0) AS refunds "
        "FROM tickets t JOIN ticket_paid p ON p.id = t.id "
        "JOIN fare_products f ON f.id = t.fare_id "
        "JOIN services s ON s.id = t.service_id "
        "WHERE (? IS NULL OR s.service_date = ?) "
        "GROUP BY f.code ORDER BY f.code",
        (day, day),
        lambda row: {
            "fare": row["fare"],
            "tickets": int(row["tickets"]),
            "gross": format_money(int(row["gross"])),
            "refunds": format_money(int(row["refunds"])),
            "net": format_money(int(row["gross"]) - int(row["refunds"])),
            "net_cents": int(row["gross"]) - int(row["refunds"]),
        },
    )


def network_overview(store: Store) -> values.Report:
    overview_row = store.fetchone(
        "SELECT (SELECT COUNT(*) FROM stations) AS stations, "
        "(SELECT COUNT(*) FROM sections) AS sections, "
        "(SELECT COALESCE(SUM(length_m), 0) FROM sections) AS length_m, "
        "(SELECT COUNT(*) FROM stock_units WHERE status = 'available') AS units_available, "
        "(SELECT COUNT(*) FROM stock_units) AS units_total, "
        "(SELECT COUNT(*) FROM crew_members) AS crew, "
        "(SELECT COUNT(*) FROM services) AS services"
    )
    overview_row = records.require_row(overview_row, "network overview aggregate")
    return {
        "stations": int(overview_row["stations"]),
        "sections": int(overview_row["sections"]),
        "route_length_km": round(int(overview_row["length_m"]) / 1000, 1),
        "units_available": int(overview_row["units_available"]),
        "units_total": int(overview_row["units_total"]),
        "crew": int(overview_row["crew"]),
        "services": int(overview_row["services"]),
        "schema_version": store.schema_version,
    }


def service_load(store: Store, service: timetable.Service) -> values.Report:
    """Seats sold against formation capacity for one service."""
    seats = stock.formation_seats(store, service)
    load_row = store.fetchone(
        "SELECT COUNT(*) AS sold, "
        "COALESCE(SUM(status = 'used'), 0) AS checked_in FROM tickets "
        "WHERE service_id = ? AND status IN ('sold', 'used')",
        (service.id,),
    )
    sold = int(load_row["sold"]) if load_row else 0
    checked_in = int(load_row["checked_in"]) if load_row else 0
    return service.entry(
        seats=seats,
        sold=sold,
        checked_in=checked_in,
        remaining=max(0, seats - sold),
        load_percent=round(sold / seats * 100, 1) if seats else None,
    )


def _date_range(from_date: str, to_date: str) -> tuple[str, str]:
    start, end = parse_date_range(from_date, to_date, max_days=366)
    return start.isoformat(), end.isoformat()


def punctuality(store: Store, from_date: str, to_date: str) -> values.Report:
    """Incident delay by service over a range, worst first.

    Delay minutes are the recorded incident delay, not a claim about
    arrival punctuality; the report says so in its field names so the
    figure is never read as more than it is.
    """
    start, end = _date_range(from_date, to_date)
    services = store.query(
        "SELECT s.code AS service, s.service_date AS date, COUNT(*) AS incidents, "
        "SUM(i.delay_min) AS total_delay, MAX(i.delay_min) AS worst_delay, "
        "SUM(i.status <> 'resolved') AS unresolved "
        "FROM incidents i JOIN services s ON s.id = i.service_id "
        "WHERE s.service_date BETWEEN ? AND ? "
        "GROUP BY s.code, s.service_date ORDER BY total_delay DESC, s.code",
        (start, end),
        lambda row: {
            "service": row["service"],
            "date": row["date"],
            "incidents": int(row["incidents"]),
            "total_delay_min": int(row["total_delay"]),
            "worst_delay_min": int(row["worst_delay"]),
            "mean_delay_min": round(int(row["total_delay"]) / int(row["incidents"]), 1),
            "unresolved": int(row["unresolved"]),
        },
    )
    return range_entry(
        start,
        end,
        services_affected=len(services),
        incidents=sum(records.as_int(item["incidents"]) for item in services),
        total_delay_min=sum(
            records.as_int(item["total_delay_min"]) for item in services
        ),
        services=services,
    )


def possession_calendar(store: Store, from_date: str, to_date: str) -> values.Report:
    """Engineering possessions in a range, grouped by day with durations."""
    start, end = _date_range(from_date, to_date)
    possession_rows = store.fetchall(
        "SELECT p.id AS id, p.possession_date AS date, p.start_min AS start_min, "
        "p.end_min AS end_min, p.status AS status, p.reason AS reason, "
        "s.from_code AS from_code, s.to_code AS to_code "
        "FROM possessions p JOIN sections s ON s.id = p.section_id "
        "WHERE p.possession_date BETWEEN ? AND ? "
        "ORDER BY p.possession_date, p.start_min, p.id",
        (start, end),
    )
    days: dict[str, list[values.Report]] = {}
    minutes_by_status: dict[str, int] = {}
    for row in possession_rows:
        duration = int(row["end_min"]) - int(row["start_min"])
        minutes_by_status[row["status"]] = (
            minutes_by_status.get(row["status"], 0) + duration
        )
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
    return range_entry(
        start,
        end,
        possessions=len(possession_rows),
        minutes_by_status=minutes_by_status,
        days=[
            {"date": day, "possessions": entries}
            for day, entries in sorted(days.items())
        ],
    )


def revenue_range(store: Store, from_date: str, to_date: str) -> values.Report:
    """Daily net revenue across tickets, freight, passes and penalties.

    Ticket revenue is attributed to the service date, freight to its
    service date, passes to the first day of validity, and paid penalty
    notices (penalty plus late fee) to their service date; refunds are
    deducted on the same attribution so a day's net is reproducible.
    """
    start, end = _date_range(from_date, to_date)
    queries = {
        "tickets": (
            "SELECT s.service_date AS day, "
            "COALESCE(SUM(p.paid_cents), 0) "
            "- COALESCE(SUM(t.refund_cents), 0) AS net "
            "FROM tickets t JOIN ticket_paid p ON p.id = t.id "
            "JOIN services s ON s.id = t.service_id "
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
        "penalties": (
            "SELECT s.service_date AS day, "
            "COALESCE(SUM(p.amount_cents + p.late_fee_cents), 0) AS net "
            "FROM penalty_notices p JOIN services s ON s.id = p.service_id "
            "WHERE s.service_date BETWEEN ? AND ? AND p.status = 'paid' "
            "GROUP BY s.service_date"
        ),
    }
    by_day: dict[str, dict[str, int]] = {}
    for stream, query in queries.items():
        for row in store.fetchall(query, (start, end)):
            by_day.setdefault(row["day"], {})[stream] = int(row["net"])
    days = []
    totals = dict.fromkeys(queries, 0)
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
    return range_entry(
        start,
        end,
        days=days,
        totals_cents=totals,
        net_cents=grand,
        net=format_money(grand),
    )
