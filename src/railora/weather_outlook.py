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
from railora import weather_sand as sand
from railora import weather_seasons as seasons
from railora import weather_treatment as treatment
from railora.store import Store

_OUTLOOK_DAYS = 7


def _forecast_window(store: Store, on_date: str) -> tuple[str, str, list[weather.WeatherReading]]:
    start = values.parse_date(on_date, field="on")
    end = start + timedelta(days=_OUTLOOK_DAYS - 1)
    outlook_forecasts = [
        reading
        for reading in weather.list_readings(store, kind="forecast", status="active")
        if start.isoformat() <= reading.valid_on <= end.isoformat()
    ]
    outlook_forecasts.sort(key=lambda reading: (reading.valid_on, reading.start_min))
    return start.isoformat(), end.isoformat(), outlook_forecasts


def weekly_outlook(store: Store, on_date: str) -> values.Report:
    """Seven days of forecasts, seasons, sand and planned treatment."""
    start, end, outlook_forecasts = _forecast_window(store, on_date)
    by_day: list[values.Report] = []
    for offset in range(_OUTLOOK_DAYS):
        day = (values.parse_date(start) + timedelta(days=offset)).isoformat()
        day_forecasts = [reading for reading in outlook_forecasts if reading.valid_on == day]
        by_day.append(
            {
                "on_date": day,
                "forecasts": len(day_forecasts),
                "critical": sum(1 for reading in day_forecasts if reading.severity == "critical"),
                "phenomena": sorted({reading.phenomenon for reading in day_forecasts}),
                "closure_recommended": sum(
                    1 for reading in day_forecasts if reading.assessment.closure
                ),
                "lowest_limit_kmh": min(
                    (
                        reading.assessment.limit_kmh
                        for reading in day_forecasts
                        if reading.assessment.limit_kmh is not None
                    ),
                    default=None,
                ),
            }
        )
    covering = [
        plan
        for plan in seasons.list_plans(store, status="active")
        if plan.valid_from <= end and plan.valid_to >= start
    ]
    planned = [
        run for run in treatment.list_runs(store, status="planned") if start <= run.run_on <= end
    ]
    authorised = [
        run for run in treatment.list_runs(store, status="authorised") if start <= run.run_on <= end
    ]
    stock = sand.stock_report(store, start)
    readiness = reports.seasonal_readiness(store, start)
    critical_total = sum(1 for reading in outlook_forecasts if reading.severity == "critical")
    return {
        "from": start,
        "to": end,
        "days": by_day,
        "forecasts_total": len(outlook_forecasts),
        "critical_forecasts": critical_total,
        "closure_forecasts": sum(1 for reading in outlook_forecasts if reading.assessment.closure),
        "seasonal_plans_covering": [plan.code for plan in covering],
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
        str(entry["section"]): (
            entry["residual_risk"] if isinstance(entry["residual_risk"], int) else 0
        )
        for entry in section_entries
        if isinstance(entry, dict)
    }
    register: list[values.Report] = []
    for section in network.list_sections(store):
        label = section.label
        touching = [
            reading
            for reading in outlook_forecasts
            if reading.place == label or reading.place in (section.from_code, section.to_code)
        ]
        worst_limit = min(
            (
                reading.assessment.limit_kmh
                for reading in touching
                if reading.assessment.limit_kmh is not None
            ),
            default=None,
        )
        closure = any(reading.assessment.closure for reading in touching)
        residual = residual_by_section.get(label, 0)
        score = (
            (100 - worst_limit if worst_limit is not None else 0)
            + (50 if closure else 0)
            + residual // 2
            + 10 * sum(1 for reading in touching if reading.severity == "critical")
        )
        register.append(
            {
                "section": label,
                "line_speed_kmh": section.max_speed_kmh,
                "forecasts": len(touching),
                "critical_forecasts": sum(
                    1 for reading in touching if reading.severity == "critical"
                ),
                "worst_limit_kmh": worst_limit,
                "closure_forecast": closure,
                "adhesion_residual_risk": residual,
                "risk_score": score,
            }
        )
    register.sort(key=lambda entry: (-records.as_int(entry["risk_score"]), str(entry["section"])))
    watched = [entry for entry in register if records.as_int(entry["risk_score"]) >= 60]
    return {
        "from": start,
        "to": end,
        "sections": register,
        "watch_list": [entry["section"] for entry in watched],
        "partial": bool(watched),
    }


def sand_cover_outlook(store: Store, on_date: str) -> values.Report:
    """Sand cover judged against forecast treatment demand."""
    start, end, outlook_forecasts = _forecast_window(store, on_date)
    stock = sand.stock_report(store, start)
    adhesion_forecasts = [
        reading
        for reading in outlook_forecasts
        if reading.phenomenon in ("leaf_fall", "ice", "snow")
        and reading.severity in ("major", "critical")
    ]
    # One treatment run per major adhesion forecast, at the recent
    # average sand load, is the planning demand for the week.
    completed = treatment.list_runs(store, status="completed")
    sanded = [run for run in completed if run.sand_kg > 0]
    average_load = round(sum(run.sand_kg for run in sanded) / len(sanded)) if sanded else 500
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
