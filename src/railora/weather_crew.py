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

from railora import crew, records, timetable, values, weather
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
        (crew_service, crew_member)
        for crew_service in _services_on(store, judged_day)
        for crew_member in crew.roster_for(store, crew_service)
    ]


def _duty_entry(
    service: timetable.Service, member: crew.CrewMember, **extra: object
) -> values.Report:
    """One rostered duty as a report entry, extras appended."""
    return {**member.identity_fields(), "service": service.code, **extra}


def crew_exposure(store: Store, on_date: str) -> values.Report:
    """Rostered crew exposed to today's weather, worst duty first."""
    judged_day = values.judged_day(on_date)
    crew_readings = _readings_on(store, judged_day)
    crew_weight = sum(EXPOSURE_WEIGHTS[crew_row.severity] for crew_row in crew_readings)
    crew_phenomena = sorted({crew_row.phenomenon for crew_row in crew_readings})
    crew_in_force = [
        crew_row
        for crew_row in restrictions.list_restrictions(store, status="active")
        if crew_row.imposed_on <= judged_day <= crew_row.expires_on
    ]
    crew_duties = [
        _duty_entry(
            crew_service,
            crew_member,
            exposure_weight=crew_weight,
            phenomena=crew_phenomena,
            restrictions_in_force=len(crew_in_force),
            relief_advised=crew_weight >= 9,
        )
        for crew_service, crew_member in _rostered_duties(store, judged_day)
    ]
    crew_duties.sort(
        key=lambda entry: (
            -records.as_int(entry["exposure_weight"]),
            str(entry["crew"]),
        )
    )
    return {
        "on": judged_day,
        "readings": len(crew_readings),
        "phenomena": crew_phenomena,
        "exposure_weight": crew_weight,
        "duties": crew_duties,
        "crew_exposed": len({crew_entry["crew"] for crew_entry in crew_duties}),
        "relief_advised": [
            crew_entry["crew"]
            for crew_entry in crew_duties
            if crew_entry["relief_advised"]
        ],
        "partial": bool(crew_readings and crew_duties and crew_weight >= 9),
    }


def season_exposure(store: Store, from_date: str, to_date: str) -> values.Report:
    """Who carried the season's weather, duty by duty."""
    exposure_from, exposure_to = values.year_range_text(from_date, to_date)
    crew_weights: Counter[str] = Counter()
    duty_counts: Counter[str] = Counter()
    crew_roles: dict[str, str] = {}
    day = exposure_from
    while day <= exposure_to:
        crew_daily = crew_exposure(store, day)
        for crew_entry in values.report_rows(crew_daily["duties"]):
            code = str(crew_entry["crew"])
            crew_weights[code] += records.as_int(crew_entry["exposure_weight"])
            duty_counts[code] += 1
            crew_roles[code] = str(crew_entry["role"])
        day = values.next_day(day)
    crew_rows = [
        {
            "crew": code,
            "role": crew_roles[code],
            "duties": duty_counts[code],
            "exposure_weight": crew_weights[code],
        }
        for code in sorted(crew_weights, key=lambda code: (-crew_weights[code], code))
    ]
    return {
        **values.range_fields(exposure_from, exposure_to),
        "crew": crew_rows,
        "most_exposed": crew_rows[0]["crew"] if crew_rows else None,
        "partial": any(
            records.as_int(crew_entry["exposure_weight"]) >= 30
            for crew_entry in crew_rows
        ),
    }


def relief_watch(store: Store, on_date: str) -> values.Report:
    """Duties needing heat or cold relief before they start."""
    judged_day = values.judged_day(on_date)
    crew_readings = _readings_on(store, judged_day)
    temperatures = [
        crew_row.temp_tenths_c
        for crew_row in crew_readings
        if crew_row.temp_tenths_c is not None
    ]
    hottest = max(temperatures, default=None)
    coldest = min(temperatures, default=None)
    heat_relief = hottest is not None and hottest >= HEAT_RELIEF_TENTHS
    cold_relief = coldest is not None and coldest <= COLD_RELIEF_TENTHS
    crew_duties: list[values.Report] = []
    if heat_relief or cold_relief:
        crew_duties = [
            _duty_entry(
                crew_service,
                crew_member,
                relief="heat" if heat_relief else "cold",
                advice=(
                    "water, shade breaks and cab cooling checked"
                    if heat_relief
                    else "warm clothing, hot drinks and points heaters checked"
                ),
            )
            for crew_service, crew_member in _rostered_duties(store, judged_day)
        ]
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
            crew_member.code
            for crew_service in crew_services
            for crew_member in crew.roster_for(store, crew_service)
        }
        for crew_reading in crew_readings:
            by_phenomenon[crew_reading.phenomenon]["readings"] += 1
            by_phenomenon[crew_reading.phenomenon]["crew_duties"] += len(rostered)
            by_phenomenon[crew_reading.phenomenon]["weight"] += EXPOSURE_WEIGHTS[
                crew_reading.severity
            ] * len(rostered)
        day = values.next_day(day)
    crew_rows = [
        {
            "phenomenon": phenomenon,
            "readings": crew_counts["readings"],
            "crew_duties": crew_counts["crew_duties"],
            "exposure_weight": crew_counts["weight"],
        }
        for phenomenon, crew_counts in sorted(
            by_phenomenon.items(), key=lambda item: (-item[1]["weight"], item[0])
        )
    ]
    return {
        **values.range_fields(exposure_from, exposure_to),
        "phenomena": crew_rows,
        "hardest_phenomenon": crew_rows[0]["phenomenon"] if crew_rows else None,
        "partial": any(
            records.as_int(crew_entry["exposure_weight"]) >= 30
            for crew_entry in crew_rows
        ),
    }
