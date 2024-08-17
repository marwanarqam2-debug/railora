"""Weather energy: what the weather does to the energy bill.

Cold mornings mean preheating saloons and points heaters running;
heatwaves mean cooling at full load; leaf-fall and ice mean slipping
wheels burning energy for no distance. This module joins the weather
registers to traction consumption: variance against expectation on
weather days set against quiet days, degree-day exposure priced at
the electric rate, and a preheat plan for the coldest forecast
morning. The season review can then argue readiness spending against
the energy the weather actually took.
"""

from __future__ import annotations

from railora import energy, stock, values, weather, weather_climate
from railora.store import Store

HEATING_MILLI_KWH_PER_DEGREE_DAY = 42000
COOLING_MILLI_KWH_PER_DEGREE_DAY = 35000
PREHEAT_MINUTES_PER_DEGREE_BELOW_ZERO = 6
SLIP_PHENOMENA = ("leaf_fall", "ice", "snow")


def _weather_days(store: Store, from_date: str, to_date: str) -> dict[str, list[str]]:
    energy_days: dict[str, list[str]] = {}
    for energy_reading in weather.list_readings(
        store, kind="observed", status="active"
    ):
        if (
            from_date <= energy_reading.valid_on <= to_date
            and energy_reading.severity != "minor"
        ):
            energy_days.setdefault(energy_reading.valid_on, []).append(
                energy_reading.phenomenon
            )
    return energy_days


def consumption_variance(store: Store, from_date: str, to_date: str) -> values.Report:
    """Traction consumption variance on weather days against quiet days."""
    energy_from, energy_to = values.year_range_text(from_date, to_date)
    weather_days = _weather_days(store, energy_from, energy_to)
    records_in_range = [
        energy_entry
        for energy_entry in energy.list_consumption(store)
        if energy_from <= energy_entry.service_date <= energy_to
    ]
    weather_records = [e for e in records_in_range if e.service_date in weather_days]
    quiet_records = [e for e in records_in_range if e.service_date not in weather_days]

    def summarise(entries: list[energy.Consumption]) -> values.Report:
        net = sum(energy_entry.net_milli for energy_entry in entries)
        expected = sum(energy_entry.expected_milli for energy_entry in entries)
        return {
            "records": len(entries),
            "net_milli": net,
            "expected_milli": expected,
            "variance_percent": (
                round((net - expected) * 100 / expected, 1) if expected else None
            ),
            "cost_cents": sum(energy_entry.cost_cents for energy_entry in entries),
            "carbon_grams": sum(energy_entry.carbon_grams for energy_entry in entries),
        }

    weather_summary = summarise(weather_records)
    quiet_summary = summarise(quiet_records)
    weather_variance = weather_summary["variance_percent"]
    quiet_variance = quiet_summary["variance_percent"]
    return {
        **values.range_fields(energy_from, energy_to),
        "weather_days": sorted(weather_days),
        "weather": weather_summary,
        "quiet": quiet_summary,
        "variance_gap_points": (
            round(weather_variance - quiet_variance, 1)
            if isinstance(weather_variance, float) and isinstance(quiet_variance, float)
            else None
        ),
        "partial": isinstance(weather_variance, float) and weather_variance >= 10.0,
    }


def degree_day_energy(store: Store, from_date: str, to_date: str) -> values.Report:
    """Heating and cooling degree-days priced at the electric rate."""
    energy_from, energy_to = values.year_range_text(from_date, to_date)
    degrees = weather_climate.degree_days(store, energy_from, energy_to)
    rate = energy.get_rate(store, "electric")
    heating_milli = int(
        values.as_float(degrees["heating_degree_days"])
        * HEATING_MILLI_KWH_PER_DEGREE_DAY
    )
    cooling_milli = int(
        values.as_float(degrees["cooling_degree_days"])
        * COOLING_MILLI_KWH_PER_DEGREE_DAY
    )
    total_milli = heating_milli + cooling_milli
    return {
        **values.range_fields(energy_from, energy_to),
        "heating_degree_days": degrees["heating_degree_days"],
        "cooling_degree_days": degrees["cooling_degree_days"],
        "heating_milli_kwh": heating_milli,
        "cooling_milli_kwh": cooling_milli,
        "total_milli_kwh": total_milli,
        "estimated_cost_cents": total_milli * rate.price_cents_per_unit // 1000,
        "estimated_carbon_grams": total_milli * rate.carbon_grams_per_unit // 1000,
        "partial": bool(degrees["partial"]),
    }


def slip_energy(store: Store, from_date: str, to_date: str) -> values.Report:
    """Consumption on adhesion days, where slipping burns energy."""
    energy_from, energy_to = values.year_range_text(from_date, to_date)
    slip_days = {
        day
        for day, energy_phenomena in _weather_days(
            store, energy_from, energy_to
        ).items()
        if any(phenomenon in SLIP_PHENOMENA for phenomenon in energy_phenomena)
    }
    energy_entries = [
        energy_entry
        for energy_entry in energy.list_consumption(store)
        if energy_entry.service_date in slip_days
    ]
    excess_milli = sum(
        max(0, energy_entry.net_milli - energy_entry.expected_milli)
        for energy_entry in energy_entries
    )
    rate = energy.get_rate(store, "electric")
    return {
        **values.range_fields(energy_from, energy_to),
        "slip_days": sorted(slip_days),
        "records": len(energy_entries),
        "excess_milli": excess_milli,
        "excess_cost_cents": excess_milli * rate.price_cents_per_unit // 1000,
        "services": sorted(
            {energy_entry.service_code for energy_entry in energy_entries}
        ),
        "partial": excess_milli > 0,
    }


def preheat_plan(store: Store, on_date: str) -> values.Report:
    """Depot preheating for the coldest forecast of a morning."""
    judged_day = values.judged_day(on_date)
    energy_forecasts = weather.list_readings(
        store, kind="forecast", status="active", on_date=judged_day
    )
    temperatures = [
        energy_row.temp_tenths_c
        for energy_row in energy_forecasts
        if energy_row.temp_tenths_c is not None
    ]
    coldest = min(temperatures) if temperatures else None
    powered = [
        energy_unit
        for energy_unit in stock.list_units(store)
        if energy_unit.kind in ("locomotive", "dmu", "emu")
        and energy_unit.status == "available"
    ]
    degrees_below = max(0, -coldest // 10) if coldest is not None else 0
    preheat_minutes = degrees_below * PREHEAT_MINUTES_PER_DEGREE_BELOW_ZERO
    return {
        "on": judged_day,
        "coldest_forecast_tenths_c": coldest,
        "degrees_below_zero": degrees_below,
        "preheat_minutes_per_unit": preheat_minutes,
        "powered_units_available": len(powered),
        "units": [energy_unit.code for energy_unit in powered],
        "total_preheat_minutes": preheat_minutes * len(powered),
        "partial": preheat_minutes >= 30,
    }
