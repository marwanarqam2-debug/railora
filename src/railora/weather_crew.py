"""Weather crew exposure: the people working through the weather.

Restrictions price trains; crews work them. Heat in the cab, cold on
the platform, leaf-fall driving technique, fog working at caution --
exposure accumulates by duty, and a roster that sends the same
driver through every critical day is a fatigue risk nobody named.
This module joins rostered duties to active readings and
restrictions: who is exposed today, who has carried the season's
weather, and which duties need relief, water, or a second pair of
eyes before they start.
"""

from __future__ import annotations

from collections import Counter, defaultdict

from railora import crew, timetable, values, weather
from railora import weather_restrictions as restrictions
from railora.store import Store

EXPOSURE_WEIGHTS = {"minor": 1, "major": 3, "critical": 6}
HEAT_RELIEF_TENTHS = 350
COLD_RELIEF_TENTHS = -50


def _services_on(store: Store, judged_day: str) -> list[timetable.Service]:
    return timetable.list_services(store, service_date=judged_day, status="published")


def _readings_on(store: Store, judged_day: str) -> list[weather.WeatherReading]:
    return weather.list_readings(store, status="active", on_date=judged_day)


def _rostered_duties(
    store: Store, judged_day: str
) -> list[tuple[timetable.Service, crew.CrewMember]]:
    """Every rostered duty of the day as service/member pairs."""
    return [
        (service, member)
        for service in _services_on(store, judged_day)
        for member in crew.roster_for(store, service)
    ]


def crew_exposure(store: Store, on_date: str) -> values.Report:
    """Rostered crew exposed to today's weather, worst duty first."""
    judged_day = values.judged_day(on_date)
    crew_readings = _readings_on(store, judged_day)
    weight = sum(EXPOSURE_WEIGHTS[row.severity] for row in crew_readings)
    crew_phenomena = sorted({row.phenomenon for row in crew_readings})
    in_force = [
        row
        for row in restrictions.list_restrictions(store, status="active")
        if row.imposed_on <= judged_day <= row.expires_on
    ]
    crew_duties: list[values.Report] = []
    for service, member in _rostered_duties(store, judged_day):
        crew_duties.append(
            {
                "crew": member.code,
                "role": member.role,
                "service": service.code,
                "exposure_weight": weight,
                "phenomena": crew_phenomena,
                "restrictions_in_force": len(in_force),
                "relief_advised": weight >= 9,
            }
        )
    crew_duties.sort(key=lambda entry: (-int(entry["exposure_weight"]), str(entry["crew"])))  # type: ignore[arg-type]
    return {
        "on": judged_day,
        "readings": len(crew_readings),
        "phenomena": crew_phenomena,
        "exposure_weight": weight,
        "duties": crew_duties,
        "crew_exposed": len({entry["crew"] for entry in crew_duties}),
        "relief_advised": [entry["crew"] for entry in crew_duties if entry["relief_advised"]],
        "partial": bool(crew_readings and crew_duties and weight >= 9),
    }


def season_exposure(store: Store, from_date: str, to_date: str) -> values.Report:
    """Who carried the season's weather, duty by duty."""
    exposure_from, exposure_to = values.year_range_text(from_date, to_date)
    weights: Counter[str] = Counter()
    duty_counts: Counter[str] = Counter()
    roles: dict[str, str] = {}
    day = exposure_from
    while day <= exposure_to:
        daily = crew_exposure(store, day)
        for entry in daily["duties"]:  # type: ignore[attr-defined]
            code = str(entry["crew"])
            weights[code] += int(entry["exposure_weight"])  # type: ignore[arg-type]
            duty_counts[code] += 1
            roles[code] = str(entry["role"])
        day = values.next_day(day)
    crew_rows = [
        {
            "crew": code,
            "role": roles[code],
            "duties": duty_counts[code],
            "exposure_weight": weights[code],
        }
        for code in sorted(weights, key=lambda code: (-weights[code], code))
    ]
    return {
        **values.range_fields(exposure_from, exposure_to),
        "crew": crew_rows,
        "most_exposed": crew_rows[0]["crew"] if crew_rows else None,
        "partial": any(int(entry["exposure_weight"]) >= 30 for entry in crew_rows),  # type: ignore[arg-type]
    }


def relief_watch(store: Store, on_date: str) -> values.Report:
    """Duties needing heat or cold relief before they start."""
    judged_day = values.judged_day(on_date)
    crew_readings = _readings_on(store, judged_day)
    hottest = max(
        (row.temp_tenths_c for row in crew_readings if row.temp_tenths_c is not None),
        default=None,
    )
    coldest = min(
        (row.temp_tenths_c for row in crew_readings if row.temp_tenths_c is not None),
        default=None,
    )
    heat_relief = hottest is not None and hottest >= HEAT_RELIEF_TENTHS
    cold_relief = coldest is not None and coldest <= COLD_RELIEF_TENTHS
    crew_duties: list[values.Report] = []
    if heat_relief or cold_relief:
        for service, member in _rostered_duties(store, judged_day):
            crew_duties.append(
                {
                    "crew": member.code,
                    "role": member.role,
                    "service": service.code,
                    "relief": "heat" if heat_relief else "cold",
                    "advice": (
                        "water, shade breaks and cab cooling checked"
                        if heat_relief
                        else "warm clothing, hot drinks and points heaters checked"
                    ),
                }
            )
    return {
        "on": judged_day,
        "hottest_tenths_c": hottest,
        "coldest_tenths_c": coldest,
        "heat_relief": heat_relief,
        "cold_relief": cold_relief,
        "duties": crew_duties,
        "partial": bool(crew_duties),
    }


def phenomenon_crew(store: Store, from_date: str, to_date: str) -> values.Report:
    """Exposure by phenomenon: which weather the crews actually worked."""
    exposure_from, exposure_to = values.year_range_text(from_date, to_date)
    by_phenomenon: dict[str, Counter[str]] = defaultdict(Counter)
    day = exposure_from
    while day <= exposure_to:
        crew_readings = _readings_on(store, day)
        crew_services = _services_on(store, day)
        rostered = {
            member.code for service in crew_services for member in crew.roster_for(store, service)
        }
        for reading in crew_readings:
            by_phenomenon[reading.phenomenon]["readings"] += 1
            by_phenomenon[reading.phenomenon]["crew_duties"] += len(rostered)
            by_phenomenon[reading.phenomenon]["weight"] += EXPOSURE_WEIGHTS[reading.severity] * len(
                rostered
            )
        day = values.next_day(day)
    crew_rows = [
        {
            "phenomenon": phenomenon,
            "readings": counts["readings"],
            "crew_duties": counts["crew_duties"],
            "exposure_weight": counts["weight"],
        }
        for phenomenon, counts in sorted(
            by_phenomenon.items(), key=lambda item: (-item[1]["weight"], item[0])
        )
    ]
    return {
        **values.range_fields(exposure_from, exposure_to),
        "phenomena": crew_rows,
        "hardest_phenomenon": crew_rows[0]["phenomenon"] if crew_rows else None,
        "partial": any(int(entry["exposure_weight"]) >= 30 for entry in crew_rows),  # type: ignore[arg-type]
    }
