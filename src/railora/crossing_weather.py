"""Crossings in bad weather: when fog takes the sighting away.

A passive crossing is a sighting calculation wearing signs. Fog,
falling snow and driving rain shorten what a road user can actually
see to the visibility of the day, whatever the register says the
sighting triangle measures in clear air, so the effective sight
distance is the lesser of the two and the shortfall against nine
seconds of train approach grows accordingly. Active crossings warn
regardless of visibility, which is exactly the difference the risk
assessment prices. This module reads the weather register beside
the crossing register: which live crossings an active reading
touches, how badly their sighting degrades under it, which passive
crossings should be treated as blind for the day, and where an
attendant or a temporary speed restriction earns its keep until
the reading expires. Nothing is stored; the answer is derived from
the two registers at read time, so a withdrawn reading stops
blinding crossings the moment it is withdrawn.
"""

from __future__ import annotations

from railora import crossings, values, weather
from railora.store import Store

# Phenomena that shorten sighting, with the visibility each severity
# implies where the reading states none of its own. Fog is the
# obvious one; snow and rain do the same work more slowly, and
# leaf-fall does not blind anyone -- it lengthens braking instead,
# which the adhesion workflow already owns.
_SIGHTING_PHENOMENA = ("fog", "snow", "rain")
_IMPLIED_VISIBILITY_M = {
    ("fog", "minor"): 400,
    ("fog", "major"): 150,
    ("fog", "critical"): 50,
    ("snow", "minor"): 600,
    ("snow", "major"): 250,
    ("snow", "critical"): 100,
    ("rain", "minor"): 800,
    ("rain", "major"): 400,
    ("rain", "critical"): 200,
}


def effective_sight_distance_m(
    crossing: crossings.LevelCrossing, visibility_m: int | None
) -> int:
    """Sighting a road user really gets: register or visibility, lesser."""
    if visibility_m is None:
        return crossing.sight_distance_m
    return min(crossing.sight_distance_m, visibility_m)


def _reading_visibility(reading: weather.WeatherReading) -> int | None:
    """Stated visibility, or the severity's implied figure for sighting weather."""
    if reading.visibility_m is not None:
        return reading.visibility_m
    return _IMPLIED_VISIBILITY_M.get((reading.phenomenon, reading.severity))


def _crossing_weather_entry(
    weather_crossing: crossings.LevelCrossing, reading: weather.WeatherReading
) -> values.Report:
    """One weather_crossing judged under one reading, shortfall made explicit."""
    visibility = _reading_visibility(reading)
    effective = effective_sight_distance_m(weather_crossing, visibility)
    required = crossings.required_sight_distance_m(
        weather_crossing.section_max_speed_kmh
    )
    shortfall = max(0, required - effective)
    blind = weather_crossing.kind == "passive" and shortfall * 2 > required
    return {
        "crossing": weather_crossing.code,
        "section": weather_crossing.section,
        "name": weather_crossing.name,
        "status": weather_crossing.status,
        "kind": weather_crossing.kind,
        "protection": weather_crossing.protection,
        "reading": reading.reference,
        "phenomenon": reading.phenomenon,
        "severity": reading.severity,
        "visibility_m": visibility,
        "register_sight_distance_m": weather_crossing.sight_distance_m,
        "effective_sight_distance_m": effective,
        "required_sight_distance_m": required,
        "effective_shortfall_m": shortfall,
        "treat_as_blind": blind,
        "attendant_advised": blind
        or (weather_crossing.status == "degraded" and shortfall > 0),
    }


def weather_crossing_watch(store: Store, on_date: str) -> values.Report:
    """Live crossings touched by sighting weather active on a day.

    A reading touches a crossing when it names the crossing's
    section, or either station at its ends -- weather does not
    respect the boundary between a station reading and the section
    beside it. Entries are worst shortfall first, and passive
    crossings whose effective sighting falls below half of what
    line speed requires are named as blind for the day, because
    that is the list an attendant roster is built from.
    """
    weather_day = values.judged_day(on_date)
    readings = [
        reading
        for reading in weather.list_readings(
            store, status="active", on_date=weather_day
        )
        if reading.phenomenon in _SIGHTING_PHENOMENA
    ]
    section_ids, station_codes = weather.touched_places(store, readings)
    watch_entries: list[values.Report] = []
    for crossing in crossings.list_crossings(store):
        if crossing.status == "closed":
            continue
        for reading in readings:
            touches = (
                reading.section_id == crossing.section_id
                or reading.station_code in crossing.section.split("-")
            )
            if touches:
                watch_entries.append(_crossing_weather_entry(crossing, reading))
    watch_entries.sort(
        key=lambda entry: (
            -int(str(entry["effective_shortfall_m"])),
            str(entry["crossing"]),
        )
    )
    blind = sorted(
        {str(entry["crossing"]) for entry in watch_entries if entry["treat_as_blind"]}
    )
    return {
        "on": weather_day,
        "readings": len(readings),
        "sections_touched": len(section_ids),
        "stations_touched": len(station_codes),
        "entries": watch_entries,
        "blind_crossings": blind,
        "attendant_advised": sorted(
            {
                str(entry["crossing"])
                for entry in watch_entries
                if entry["attendant_advised"]
            }
        ),
    }


def crossing_weather_history(
    store: Store, crossing_code: str, from_date: str, to_date: str
) -> values.Report:
    """Sighting weather that touched one crossing over a range.

    The closure-case question: how many days a year is this passive
    crossing effectively blind, and does the answer justify barriers
    more honestly than the traffic moment alone? Days are counted
    once however many readings touched them, and the worst
    visibility of the range is named beside the count.
    """
    weather_subject = crossings.get_crossing(store, crossing_code)
    history_start, history_end = values.year_range_text(from_date, to_date)
    touched_days: set[str] = set()
    blind_days: set[str] = set()
    worst_visibility: int | None = None
    phenomena: dict[str, int] = {}
    for reading in weather.list_readings(store, status="active"):
        if reading.phenomenon not in _SIGHTING_PHENOMENA:
            continue
        if not (history_start <= reading.valid_on <= history_end):
            continue
        touches = (
            reading.section_id == weather_subject.section_id
            or reading.station_code in weather_subject.section.split("-")
        )
        if not touches:
            continue
        touched_days.add(reading.valid_on)
        phenomena[reading.phenomenon] = phenomena.get(reading.phenomenon, 0) + 1
        visibility = _reading_visibility(reading)
        if visibility is not None and (
            worst_visibility is None or visibility < worst_visibility
        ):
            worst_visibility = visibility
        entry = _crossing_weather_entry(weather_subject, reading)
        if entry["treat_as_blind"]:
            blind_days.add(reading.valid_on)
    return {
        **values.range_fields(history_start, history_end),
        "crossing": weather_subject.code,
        "kind": weather_subject.kind,
        "protection": weather_subject.protection,
        "touched_days": len(touched_days),
        "blind_days": len(blind_days),
        "worst_visibility_m": worst_visibility,
        "phenomena": phenomena,
    }
