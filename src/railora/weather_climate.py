"""Weather climate: the season as accumulated exposure, not incidents.

Readings judge days; climate accumulates them. Heating and cooling
degree-days price what a cold snap or heatwave cost the railway in
energy and comfort, frost and heat day counts say how hard the
infrastructure was worked, rainfall and snowfall totals set the
season against the drainage and the snow plan, and extremes name the
single worst gust, coldest night and hottest rail day the network
recorded. The annual review counts phenomena; climate weighs them,
which is the evidence next year's thresholds, sand order and
equipment validity are argued from.
"""

from __future__ import annotations

from collections import defaultdict

from railora import records, values, weather
from railora.errors import ValidationError
from railora.store import Store

HEATING_BASE_TENTHS = 155
COOLING_BASE_TENTHS = 220
FROST_TENTHS = 0
HEAT_DAY_TENTHS = 300


def _observed(
    store: Store, from_date: str, to_date: str
) -> tuple[str, str, list[weather.WeatherReading]]:
    climate_from, climate_to = values.year_range_text(from_date, to_date)
    climate_readings = [
        climate_row
        for climate_row in weather.list_readings(
            store, kind="observed", status="active"
        )
        if climate_from <= climate_row.valid_on <= climate_to
    ]
    return climate_from, climate_to, climate_readings


def _daily_temperatures(
    readings: list[weather.WeatherReading],
) -> dict[str, tuple[int, int]]:
    """Coldest and hottest observed temperature per day, in tenths."""
    climate_daily: dict[str, tuple[int, int]] = {}
    for climate_reading in readings:
        if climate_reading.temp_tenths_c is None:
            continue
        standing = climate_daily.get(climate_reading.valid_on)
        if standing is None:
            climate_daily[climate_reading.valid_on] = (
                climate_reading.temp_tenths_c,
                climate_reading.temp_tenths_c,
            )
        else:
            climate_daily[climate_reading.valid_on] = (
                min(standing[0], climate_reading.temp_tenths_c),
                max(standing[1], climate_reading.temp_tenths_c),
            )
    return climate_daily


def degree_days(store: Store, from_date: str, to_date: str) -> values.Report:
    """Heating and cooling degree-days against railway base temperatures."""
    climate_from, climate_to, climate_readings = _observed(store, from_date, to_date)
    climate_daily = _daily_temperatures(climate_readings)
    heating_tenths = 0
    cooling_tenths = 0
    frost_days = 0
    heat_days = 0
    for coldest, hottest in climate_daily.values():
        mean_tenths = (coldest + hottest) // 2
        heating_tenths += max(0, HEATING_BASE_TENTHS - mean_tenths)
        cooling_tenths += max(0, mean_tenths - COOLING_BASE_TENTHS)
        frost_days += 1 if coldest <= FROST_TENTHS else 0
        heat_days += 1 if hottest >= HEAT_DAY_TENTHS else 0
    return {
        **values.range_fields(climate_from, climate_to),
        "days_with_temperature": len(climate_daily),
        "heating_degree_days": round(heating_tenths / 10, 1),
        "cooling_degree_days": round(cooling_tenths / 10, 1),
        "frost_days": frost_days,
        "heat_days": heat_days,
        "coldest_tenths_c": min(
            (cold for cold, _hot in climate_daily.values()), default=None
        ),
        "hottest_tenths_c": max(
            (hot for _cold, hot in climate_daily.values()), default=None
        ),
        "partial": frost_days >= 7 or heat_days >= 7,
    }


def precipitation_totals(store: Store, from_date: str, to_date: str) -> values.Report:
    """Rainfall, snowfall and wet-day counts the drainage actually met."""
    climate_from, climate_to, climate_readings = _observed(store, from_date, to_date)
    rain_tenths = sum(
        climate_row.precip_tenths_mm or 0
        for climate_row in climate_readings
        if climate_row.phenomenon == "rain"
    )
    flood_tenths = sum(
        climate_row.precip_tenths_mm or 0
        for climate_row in climate_readings
        if climate_row.phenomenon == "flood"
    )
    snow_cm = sum(
        climate_row.snow_cm or 0
        for climate_row in climate_readings
        if climate_row.phenomenon == "snow"
    )
    wet_days = {
        climate_row.valid_on
        for climate_row in climate_readings
        if climate_row.phenomenon in ("rain", "flood")
        and (climate_row.precip_tenths_mm or 0) >= 10
    }
    snow_days = {
        climate_row.valid_on
        for climate_row in climate_readings
        if climate_row.phenomenon == "snow"
    }
    heaviest = max(
        (
            climate_row
            for climate_row in climate_readings
            if climate_row.precip_tenths_mm is not None
        ),
        key=lambda row: row.precip_tenths_mm or 0,
        default=None,
    )
    return {
        **values.range_fields(climate_from, climate_to),
        "rainfall_tenths_mm": rain_tenths,
        "flood_rainfall_tenths_mm": flood_tenths,
        "snowfall_cm": snow_cm,
        "wet_days": len(wet_days),
        "snow_days": len(snow_days),
        "heaviest_precipitation": (
            {
                "reference": heaviest.reference,
                "valid_on": heaviest.valid_on,
                "place": heaviest.place,
                "precip_tenths_mm": heaviest.precip_tenths_mm,
            }
            if heaviest is not None
            else None
        ),
        "partial": flood_tenths >= 1000 or snow_cm >= 50,
    }


def monthly_climate(store: Store, year: int) -> values.Report:
    """One climate row per month: degree-days, frost, heat, rainfall."""
    if not 2000 <= year <= 2100:
        raise ValidationError("the climate year runs 2000 to 2100", code="climate_year")
    climate_months: list[values.Report] = []
    for month in range(1, 13):
        month_from = f"{year:04d}-{month:02d}-01"
        month_to = f"{year:04d}-{month:02d}-28"
        degrees = degree_days(store, month_from, month_to)
        precipitation = precipitation_totals(store, month_from, month_to)
        climate_months.append(
            {
                "month": f"{year:04d}-{month:02d}",
                "heating_degree_days": degrees["heating_degree_days"],
                "cooling_degree_days": degrees["cooling_degree_days"],
                "frost_days": degrees["frost_days"],
                "heat_days": degrees["heat_days"],
                "rainfall_tenths_mm": precipitation["rainfall_tenths_mm"],
                "snowfall_cm": precipitation["snowfall_cm"],
            }
        )
    coldest_month = max(
        climate_months, key=lambda entry: values.as_float(entry["heating_degree_days"])
    )
    wettest_month = max(
        climate_months, key=lambda entry: records.as_int(entry["rainfall_tenths_mm"])
    )
    return {
        "year": year,
        "months": climate_months,
        "coldest_month": coldest_month["month"],
        "wettest_month": wettest_month["month"],
        "heating_degree_days": round(
            sum(
                values.as_float(climate_entry["heating_degree_days"])
                for climate_entry in climate_months
            ),
            1,
        ),
        "cooling_degree_days": round(
            sum(
                values.as_float(climate_entry["cooling_degree_days"])
                for climate_entry in climate_months
            ),
            1,
        ),
        "partial": any(
            records.as_int(climate_entry["frost_days"]) >= 7
            or records.as_int(climate_entry["heat_days"]) >= 7
            for climate_entry in climate_months
        ),
    }


def climate_extremes(store: Store, from_date: str, to_date: str) -> values.Report:
    """The single worst readings of the range, named with references."""
    climate_from, climate_to, climate_readings = _observed(store, from_date, to_date)

    def extreme(measure: str, *, highest: bool) -> values.Report | None:
        climate_candidates = [
            climate_row
            for climate_row in climate_readings
            if getattr(climate_row, measure) is not None
        ]
        if not climate_candidates:
            return None
        chosen = (max if highest else min)(
            climate_candidates, key=lambda row: getattr(row, measure)
        )
        return {
            "reference": chosen.reference,
            "phenomenon": chosen.phenomenon,
            "place": chosen.place,
            "valid_on": chosen.valid_on,
            measure: getattr(chosen, measure),
        }

    return {
        **values.range_fields(climate_from, climate_to),
        "observations": len(climate_readings),
        "strongest_gust": extreme("gust_kmh", highest=True),
        "coldest": extreme("temp_tenths_c", highest=False),
        "hottest": extreme("temp_tenths_c", highest=True),
        "deepest_snow": extreme("snow_cm", highest=True),
        "lowest_visibility": extreme("visibility_m", highest=False),
        "highest_adhesion_risk": extreme("adhesion_risk", highest=True),
        "partial": any(
            climate_row.severity == "critical" for climate_row in climate_readings
        ),
    }


def place_climate(store: Store, from_date: str, to_date: str) -> values.Report:
    """Exposure by place: which section or station the weather worked hardest."""
    climate_from, climate_to, climate_readings = _observed(store, from_date, to_date)
    climate_grouped: dict[str, list[weather.WeatherReading]] = defaultdict(list)
    for climate_reading in climate_readings:
        climate_grouped[climate_reading.place].append(climate_reading)
    climate_places: list[values.Report] = []
    for place in sorted(climate_grouped):
        climate_entries = climate_grouped[place]
        climate_daily = _daily_temperatures(climate_entries)
        climate_places.append(
            {
                "place": place,
                "observations": len(climate_entries),
                "critical": sum(
                    1
                    for climate_row in climate_entries
                    if climate_row.severity == "critical"
                ),
                "frost_days": sum(
                    1 for cold, _hot in climate_daily.values() if cold <= FROST_TENTHS
                ),
                "heat_days": sum(
                    1 for _cold, hot in climate_daily.values() if hot >= HEAT_DAY_TENTHS
                ),
                "rainfall_tenths_mm": sum(
                    climate_row.precip_tenths_mm or 0 for climate_row in climate_entries
                ),
                "snowfall_cm": sum(
                    climate_row.snow_cm or 0 for climate_row in climate_entries
                ),
            }
        )
    climate_places.sort(
        key=lambda entry: (-records.as_int(entry["critical"]), str(entry["place"]))
    )
    return {
        **values.range_fields(climate_from, climate_to),
        "places": climate_places,
        "hardest_worked_place": climate_places[0]["place"] if climate_places else None,
        "partial": any(
            records.as_int(climate_entry["critical"]) > 0
            for climate_entry in climate_places
        ),
    }
