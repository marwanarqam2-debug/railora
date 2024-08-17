"""Weather outlook: the coming week judged before it arrives.

Control plans treatment, staffing and passenger information from
forecasts, not from yesterday's diary. The outlook gathers forecast
readings over the next seven days, the seasonal plans whose validity
covers them, sand cover at current issue rates, planned treatment,
and the sections where forecast severity and untreated adhesion risk
combine into the week's watch list. A risk register ranks every
section by its worst forecast assessment in the window, so the
morning meeting starts with the section most likely to fail.
"""

from __future__ import annotations

from datetime import timedelta

from railora import network, records, values, weather
from railora import weather_reports as reports
from railora import weather_restrictions as restrictions
from railora import weather_sand as sand
from railora import weather_seasons as seasons
from railora import weather_treatment as treatment
from railora.store import Store

_OUTLOOK_DAYS = 7


def _forecast_window(
    store: Store, on_date: str
) -> tuple[str, str, list[weather.WeatherReading]]:
    start = values.parse_date(on_date, field="on")
    end = start + timedelta(days=_OUTLOOK_DAYS - 1)
    outlook_forecasts = [
        outlook_reading
        for outlook_reading in weather.list_readings(
            store, kind="forecast", status="active"
        )
        if start.isoformat() <= outlook_reading.valid_on <= end.isoformat()
    ]
    outlook_forecasts.sort(key=lambda reading: (reading.valid_on, reading.start_min))
    return start.isoformat(), end.isoformat(), outlook_forecasts


def weekly_outlook(store: Store, on_date: str) -> values.Report:
    """Seven days of forecasts, seasons, sand and planned treatment."""
    start, end, outlook_forecasts = _forecast_window(store, on_date)
    by_day: list[values.Report] = []
    for offset in range(_OUTLOOK_DAYS):
        day = (values.parse_date(start) + timedelta(days=offset)).isoformat()
        day_forecasts = [
            outlook_reading
            for outlook_reading in outlook_forecasts
            if outlook_reading.valid_on == day
        ]
        by_day.append(
            {
                "on_date": day,
                "forecasts": len(day_forecasts),
                "critical": sum(
                    1
                    for outlook_reading in day_forecasts
                    if outlook_reading.severity == "critical"
                ),
                "phenomena": sorted(
                    {outlook_reading.phenomenon for outlook_reading in day_forecasts}
                ),
                "closure_recommended": sum(
                    1
                    for outlook_reading in day_forecasts
                    if outlook_reading.assessment.closure
                ),
                "lowest_limit_kmh": min(
                    (
                        outlook_reading.assessment.limit_kmh
                        for outlook_reading in day_forecasts
                        if outlook_reading.assessment.limit_kmh is not None
                    ),
                    default=None,
                ),
            }
        )
    covering = [
        outlook_plan
        for outlook_plan in seasons.list_plans(store, status="active")
        if outlook_plan.valid_from <= end and outlook_plan.valid_to >= start
    ]
    planned = [
        outlook_run
        for outlook_run in treatment.list_runs(store, status="planned")
        if start <= outlook_run.run_on <= end
    ]
    authorised = [
        outlook_run
        for outlook_run in treatment.list_runs(store, status="authorised")
        if start <= outlook_run.run_on <= end
    ]
    stock = sand.stock_report(store, start)
    readiness = reports.seasonal_readiness(store, start)
    critical_total = sum(
        1
        for outlook_reading in outlook_forecasts
        if outlook_reading.severity == "critical"
    )
    return {
        "from": start,
        "to": end,
        "days": by_day,
        "forecasts_total": len(outlook_forecasts),
        "critical_forecasts": critical_total,
        "closure_forecasts": sum(
            1
            for outlook_reading in outlook_forecasts
            if outlook_reading.assessment.closure
        ),
        "seasonal_plans_covering": [outlook_plan.code for outlook_plan in covering],
        "treatment_planned": len(planned),
        "treatment_authorised": len(authorised),
        "sand_stores_below_reorder": stock["stores_below_reorder"],
        "sand_total_balance_kg": stock["total_balance_kg"],
        "seasonal_readiness_partial": readiness["partial"],
        "partial": bool(critical_total or stock["partial"] or readiness["partial"]),
    }


def section_risk_register(store: Store, on_date: str) -> values.Report:
    """Every section ranked by its worst forecast in the coming week."""
    start, end, outlook_forecasts = _forecast_window(store, on_date)
    adhesion = reports.adhesion_report(store, start, at_min=12 * 60)
    adhesion_sections = adhesion["sections"]
    section_entries = adhesion_sections if isinstance(adhesion_sections, list) else []
    residual_by_section = {
        str(outlook_entry["section"]): (
            outlook_entry["residual_risk"]
            if isinstance(outlook_entry["residual_risk"], int)
            else 0
        )
        for outlook_entry in section_entries
        if isinstance(outlook_entry, dict)
    }
    register: list[values.Report] = []
    for outlook_section in network.list_sections(store):
        label = outlook_section.label
        touching = [
            outlook_reading
            for outlook_reading in outlook_forecasts
            if outlook_reading.place == label
            or outlook_reading.place
            in (outlook_section.from_code, outlook_section.to_code)
        ]
        worst_limit = min(
            (
                outlook_reading.assessment.limit_kmh
                for outlook_reading in touching
                if outlook_reading.assessment.limit_kmh is not None
            ),
            default=None,
        )
        closure = any(
            outlook_reading.assessment.closure for outlook_reading in touching
        )
        residual = residual_by_section.get(label, 0)
        outlook_score = (
            (100 - worst_limit if worst_limit is not None else 0)
            + (50 if closure else 0)
            + residual // 2
            + 10
            * sum(
                1
                for outlook_reading in touching
                if outlook_reading.severity == "critical"
            )
        )
        register.append(
            {
                "section": label,
                "line_speed_kmh": outlook_section.max_speed_kmh,
                "forecasts": len(touching),
                "critical_forecasts": sum(
                    1
                    for outlook_reading in touching
                    if outlook_reading.severity == "critical"
                ),
                "worst_limit_kmh": worst_limit,
                "closure_forecast": closure,
                "adhesion_residual_risk": residual,
                "risk_score": outlook_score,
            }
        )
    register.sort(
        key=lambda entry: (-records.as_int(entry["risk_score"]), str(entry["section"]))
    )
    watched = [
        outlook_entry
        for outlook_entry in register
        if records.as_int(outlook_entry["risk_score"]) >= 60
    ]
    return {
        "from": start,
        "to": end,
        "sections": register,
        "watch_list": [outlook_entry["section"] for outlook_entry in watched],
        "partial": bool(watched),
    }


def sand_cover_outlook(store: Store, on_date: str) -> values.Report:
    """Sand cover judged against forecast treatment demand."""
    start, end, outlook_forecasts = _forecast_window(store, on_date)
    stock = sand.stock_report(store, start)
    adhesion_forecasts = [
        outlook_reading
        for outlook_reading in outlook_forecasts
        if outlook_reading.phenomenon in ("leaf_fall", "ice", "snow")
        and outlook_reading.severity in ("major", "critical")
    ]
    # One treatment run per major adhesion forecast, at the recent
    # average sand load, is the planning demand for the week.
    completed = treatment.list_runs(store, status="completed")
    sanded = [outlook_run for outlook_run in completed if outlook_run.sand_kg > 0]
    average_load = (
        round(sum(outlook_run.sand_kg for outlook_run in sanded) / len(sanded))
        if sanded
        else 500
    )
    demand = average_load * len(adhesion_forecasts)
    balance = records.as_int(stock["total_balance_kg"])
    return {
        "from": start,
        "to": end,
        "major_adhesion_forecasts": len(adhesion_forecasts),
        "average_sand_load_kg": average_load,
        "forecast_demand_kg": demand,
        "total_balance_kg": balance,
        "cover_after_demand_kg": balance - demand,
        "stores_below_reorder": stock["stores_below_reorder"],
        "partial": balance < demand or bool(stock["partial"]),
    }


def alert_digest(store: Store, on_date: str) -> values.Report:
    """Passenger-facing weather alerts for the day, worst first.

    Critical readings, closures and restrictions in force become
    alert lines a passenger information system can publish verbatim:
    phenomenon, place, window and what it means for trains. Minor
    weather with no restriction stays out of the digest.
    """
    digest_day = values.judged_day(on_date)
    scenarios_alerts: list[values.Report] = []
    for scenarios_reading in weather.list_readings(
        store, status="active", on_date=digest_day
    ):
        judged = scenarios_reading.assessment
        if (
            scenarios_reading.severity != "critical"
            and judged.limit_kmh is None
            and not judged.closure
        ):
            continue
        scenarios_alerts.append(
            {
                "level": "closure" if judged.closure else scenarios_reading.severity,
                "phenomenon": scenarios_reading.phenomenon,
                "place": scenarios_reading.place,
                "window": values.clock_window(
                    scenarios_reading.start_min, scenarios_reading.end_min
                ),
                "message": (
                    f"{scenarios_reading.phenomenon} at {scenarios_reading.place}: "
                    + (
                        "line closed"
                        if judged.closure
                        else f"trains limited to {judged.limit_kmh} km/h"
                        if judged.limit_kmh is not None
                        else "delays possible"
                    )
                ),
                "reading": scenarios_reading.reference,
            }
        )
    for scenarios_row in restrictions.list_restrictions(store, status="active"):
        if not scenarios_row.in_force(digest_day, 12 * 60):
            continue
        scenarios_alerts.append(
            {
                "level": "closure"
                if scenarios_row.kind == "closure"
                else "restriction",
                "phenomenon": scenarios_row.phenomenon,
                "place": scenarios_row.section,
                "window": values.clock_window(
                    scenarios_row.imposed_min, scenarios_row.expires_min
                ),
                "message": (
                    f"{scenarios_row.section} closed for "
                    f"{scenarios_row.phenomenon}: {scenarios_row.reason}"
                    if scenarios_row.kind == "closure"
                    else f"{scenarios_row.section} limited to "
                    f"{scenarios_row.limit_kmh} km/h: {scenarios_row.reason}"
                ),
                "reading": scenarios_row.reading_reference,
            }
        )
    level_rank = {"closure": 0, "critical": 1, "restriction": 2, "major": 3, "minor": 4}
    scenarios_alerts.sort(
        key=lambda entry: (level_rank.get(str(entry["level"]), 9), str(entry["place"]))
    )
    return {
        "on_date": digest_day,
        "alerts": scenarios_alerts,
        "alerts_total": len(scenarios_alerts),
        "closures": sum(
            1
            for scenarios_entry in scenarios_alerts
            if scenarios_entry["level"] == "closure"
        ),
        "partial": any(
            scenarios_entry["level"] == "closure"
            for scenarios_entry in scenarios_alerts
        ),
    }


def station_digest(store: Store, on_date: str) -> values.Report:
    """Weather by station: readings, touching restrictions, alerts.

    Station staff ask a narrower question than control: what is
    happening at my station today? Each station collects the active
    readings pinned to it, the restrictions on sections touching it,
    and the alert lines naming it, worst station first.
    """
    digest_day = values.judged_day(on_date)
    active = weather.list_readings(store, status="active", on_date=digest_day)
    scenarios_in_force = [
        scenarios_row
        for scenarios_row in restrictions.list_restrictions(store, status="active")
        if scenarios_row.in_force(digest_day, 12 * 60)
    ]
    scenarios_digest = alert_digest(store, digest_day)
    alert_rows = scenarios_digest["alerts"]
    scenarios_alerts = alert_rows if isinstance(alert_rows, list) else []
    station_entries: list[values.Report] = []
    for station in network.list_stations(store):
        station_readings = [
            scenarios_row
            for scenarios_row in active
            if scenarios_row.station_code == station.code
        ]
        touching = [
            scenarios_row
            for scenarios_row in scenarios_in_force
            if station.code in scenarios_row.section.split("-")
        ]
        station_alerts = [
            scenarios_entry
            for scenarios_entry in scenarios_alerts
            if isinstance(scenarios_entry, dict)
            and scenarios_entry.get("place") == station.code
        ]
        critical = [
            scenarios_row
            for scenarios_row in station_readings
            if scenarios_row.severity == "critical"
        ]
        station_entries.append(
            {
                "station": station.code,
                "name": station.name,
                "active_readings": len(station_readings),
                "critical_readings": [
                    scenarios_row.reference for scenarios_row in critical
                ],
                "phenomena": sorted(
                    {scenarios_row.phenomenon for scenarios_row in station_readings}
                ),
                "restrictions_touching": [
                    scenarios_row.reference for scenarios_row in touching
                ],
                "closures_touching": [
                    scenarios_row.reference
                    for scenarios_row in touching
                    if scenarios_row.kind == "closure"
                ],
                "alerts": len(station_alerts),
                "partial": bool(
                    critical
                    or any(
                        scenarios_row.kind == "closure" for scenarios_row in touching
                    )
                ),
            }
        )
    station_entries.sort(
        key=lambda entry: (
            -len(entry["closures_touching"]),  # type: ignore[arg-type]
            -len(entry["critical_readings"]),  # type: ignore[arg-type]
            str(entry["station"]),
        )
    )
    return {
        "on_date": digest_day,
        "stations": station_entries,
        "stations_total": len(station_entries),
        "stations_partial": sum(
            1 for scenarios_entry in station_entries if scenarios_entry["partial"]
        ),
        "partial": any(
            scenarios_entry["partial"] for scenarios_entry in station_entries
        ),
    }
