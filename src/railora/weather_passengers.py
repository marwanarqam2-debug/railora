"""Weather passenger impact: who is on the trains the weather catches.

Restrictions price services in minutes; passengers experience them
in missed connections and compensation owed. This module joins the
weather registers to the ticket register: services a restriction or
closure catches on a day, tickets sold on those services, revenue
standing behind the delay, and the compensation exposure if the
priced extra minutes arrive -- a quarter of the fare past half an
hour, half past an hour, the whole fare past two. Control can then
weigh a closure against the passengers it strands, and the notice
desk can see which stations carry the crowd.
"""

from __future__ import annotations

from railora import records, values
from railora import weather_impact as impact
from railora import weather_restrictions as restrictions
from railora.store import Store


def _compensation_cents(price_cents: int, extra_minutes: int) -> int:
    """Delay compensation tiers: quarter, half, whole fare."""
    if extra_minutes >= 120:
        return price_cents
    if extra_minutes >= 60:
        return price_cents // 2
    if extra_minutes >= 30:
        return price_cents // 4
    return 0


def _tickets_by_service(store: Store, service_date: str) -> dict[str, values.Report]:
    passengers_rows = records.dict_rows(
        store,
        "SELECT s.code AS service, COUNT(*) AS tickets, "
        "COALESCE(SUM(t.price_cents), 0) AS revenue_cents, "
        "SUM(CASE WHEN t.travel_class = 'first' THEN 1 ELSE 0 END) AS first_class "
        "FROM tickets t JOIN services s ON s.id = t.service_id "
        "WHERE s.service_date = ? AND t.status = 'sold' "
        "GROUP BY s.code",
        (service_date,),
    )
    return {
        str(passengers_row["service"]): passengers_row
        for passengers_row in passengers_rows
    }


def passenger_impact(store: Store, on_date: str) -> values.Report:
    """Services weather catches today, passengers and revenue behind them."""
    judged_day = values.judged_day(on_date)
    passengers_in_force = [
        passengers_row
        for passengers_row in restrictions.list_restrictions(store, status="active")
        if passengers_row.imposed_on <= judged_day <= passengers_row.expires_on
    ]
    tickets = _tickets_by_service(store, judged_day)
    passengers_caught: dict[str, values.Report] = {}
    for restriction in passengers_in_force:
        priced = impact.service_impact(
            store,
            restriction.section.split("-")[0],
            restriction.section.split("-")[1],
            on_date=judged_day,
            start_min=restriction.imposed_min
            if restriction.imposed_on == judged_day
            else 0,
            end_min=restriction.expires_min
            if restriction.expires_on == judged_day
            else 1439,
            limit_kmh=restriction.limit_kmh,
            closure=restriction.kind == "closure",
        )
        for passengers_entry in values.report_rows(priced["services"]):
            service_code = str(passengers_entry["service"])
            extra = records.as_int(passengers_entry["extra_minutes"])
            standing = passengers_caught.get(service_code)
            if standing is None or extra > records.as_int(standing["extra_minutes"]):
                sold = tickets.get(service_code, {})
                passengers_caught[service_code] = {
                    "service": service_code,
                    "section": restriction.section,
                    "restriction": restriction.reference,
                    "kind": restriction.kind,
                    "extra_minutes": extra,
                    "verdict": passengers_entry["verdict"],
                    "tickets": records.as_int(sold.get("tickets", 0)),
                    "first_class_tickets": records.as_int(sold.get("first_class", 0)),
                    "revenue_cents": records.as_int(sold.get("revenue_cents", 0)),
                    "compensation_cents": _compensation_cents(
                        records.as_int(sold.get("revenue_cents", 0)), extra
                    ),
                }
    passengers_services = sorted(
        passengers_caught.values(),
        key=lambda entry: (
            -records.as_int(entry["extra_minutes"]),
            str(entry["service"]),
        ),
    )
    return {
        "on": judged_day,
        "restrictions_in_force": len(passengers_in_force),
        "services_caught": len(passengers_services),
        "services": passengers_services,
        "passengers_affected": sum(
            records.as_int(passengers_entry["tickets"])
            for passengers_entry in passengers_services
        ),
        "revenue_at_risk_cents": sum(
            records.as_int(passengers_entry["revenue_cents"])
            for passengers_entry in passengers_services
        ),
        "compensation_exposure_cents": sum(
            records.as_int(passengers_entry["compensation_cents"])
            for passengers_entry in passengers_services
        ),
        "partial": any(
            passengers_entry["kind"] == "closure"
            for passengers_entry in passengers_services
        ),
    }


def station_passenger_exposure(store: Store, on_date: str) -> values.Report:
    """Passengers booked from each station on a weather day."""
    judged_day = values.judged_day(on_date)
    passengers_rows = records.dict_rows(
        store,
        "SELECT t.origin_code AS station, COUNT(*) AS tickets, "
        "COALESCE(SUM(t.price_cents), 0) AS revenue_cents, "
        "COUNT(DISTINCT t.service_id) AS services "
        "FROM tickets t JOIN services s ON s.id = t.service_id "
        "WHERE s.service_date = ? AND t.status = 'sold' "
        "GROUP BY t.origin_code ORDER BY tickets DESC, t.origin_code",
        (judged_day,),
    )
    passengers_notices = records.dict_rows(
        store,
        "SELECT station_code AS station, COUNT(*) AS notices FROM weather_notices "
        "WHERE status = 'published' AND valid_from <= ? AND valid_to >= ? "
        "AND station_code IS NOT NULL GROUP BY station_code",
        (judged_day, judged_day),
    )
    notice_counts = {
        str(passengers_row["station"]): records.as_int(passengers_row["notices"])
        for passengers_row in passengers_notices
    }
    passengers_stations = [
        {
            **passengers_row,
            "published_notices": notice_counts.get(str(passengers_row["station"]), 0),
        }
        for passengers_row in passengers_rows
    ]
    unadvised = [
        passengers_entry["station"]
        for passengers_entry in passengers_stations
        if records.as_int(passengers_entry["tickets"]) >= 20
        and passengers_entry["published_notices"] == 0
    ]
    return {
        "on": judged_day,
        "stations": passengers_stations,
        "passengers_booked": sum(
            records.as_int(passengers_entry["tickets"])
            for passengers_entry in passengers_stations
        ),
        "busy_stations_without_notice": unadvised,
        "partial": bool(unadvised),
    }


def compensation_exposure(store: Store, from_date: str, to_date: str) -> values.Report:
    """Weather delay compensation exposure across a range, by day."""
    exposure_from, exposure_to = values.year_range_text(from_date, to_date)
    passengers_rows = records.dict_rows(
        store,
        "SELECT s.service_date AS date, COUNT(*) AS weather_incidents, "
        "COALESCE(SUM(i.delay_min), 0) AS delay_minutes "
        "FROM incidents i JOIN services s ON s.id = i.service_id "
        "WHERE i.category = 'weather' AND s.service_date BETWEEN ? AND ? "
        "GROUP BY s.service_date ORDER BY s.service_date",
        (exposure_from, exposure_to),
    )
    passengers_days: list[values.Report] = []
    for passengers_row in passengers_rows:
        day_tickets = _tickets_by_service(store, str(passengers_row["date"]))
        revenue = sum(
            records.as_int(passengers_entry["revenue_cents"])
            for passengers_entry in day_tickets.values()
        )
        delay = records.as_int(passengers_row["delay_minutes"])
        passengers_days.append(
            {
                "date": passengers_row["date"],
                "weather_incidents": passengers_row["weather_incidents"],
                "delay_minutes": delay,
                "revenue_cents": revenue,
                "compensation_cents": _compensation_cents(revenue, delay),
            }
        )
    return {
        **values.range_fields(exposure_from, exposure_to),
        "days": passengers_days,
        "delay_minutes": sum(
            records.as_int(passengers_entry["delay_minutes"])
            for passengers_entry in passengers_days
        ),
        "compensation_exposure_cents": sum(
            records.as_int(passengers_entry["compensation_cents"])
            for passengers_entry in passengers_days
        ),
        "worst_day": (
            max(
                passengers_days,
                key=lambda entry: records.as_int(entry["delay_minutes"]),
            )["date"]
            if passengers_days
            else None
        ),
        "partial": any(
            records.as_int(passengers_entry["delay_minutes"]) >= 60
            for passengers_entry in passengers_days
        ),
    }
