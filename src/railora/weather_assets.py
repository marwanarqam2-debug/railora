"""Weather asset watch: infrastructure each phenomenon threatens.

Heat watch scores rail for buckling. The other phenomena have their
own victims: frost heaves track and freezes points, flood undermines
ballast, bridges and tunnels, wind brings trees onto overhead
equipment, snow buries points and signalling, ice loads overhead
equipment. This module generalises the watch: active readings of a
phenomenon touch sections and stations, assets of the kinds that
phenomenon threatens are scored by severity, condition and overdue
inspection, and the inspect-first list is the order a patrol should
walk. One answer per phenomenon, and one combined watch for the day.
"""

from __future__ import annotations

from datetime import date

from railora import assets, network, values, weather
from railora.store import Store

THREATENED_KINDS: dict[str, tuple[str, ...]] = {
    "heat": ("rail", "sleeper", "ballast", "points"),
    "ice": ("points", "overhead_line", "signalling", "rail"),
    "snow": ("points", "signalling", "overhead_line", "level_crossing"),
    "flood": ("ballast", "bridge", "tunnel", "sleeper"),
    "wind": ("overhead_line", "signalling", "level_crossing"),
    "rain": ("ballast", "bridge", "sleeper"),
    "fog": ("signalling", "level_crossing"),
    "leaf_fall": ("rail", "points"),
}
_CONDITION_SCORE = {"critical": 4, "poor": 3, "fair": 1, "good": 0, "excellent": 0}
INSPECT_FIRST_SCORE = 7


def _touched_places(
    store: Store, readings: list[weather.WeatherReading]
) -> tuple[set[int], set[str]]:
    sections = network.list_sections(store)
    touched_sections: set[int] = set()
    touched_stations: set[str] = set()
    for reading in readings:
        if reading.section_id is not None:
            touched_sections.add(reading.section_id)
        if reading.station_code is not None:
            touched_stations.add(reading.station_code)
            touched_sections.update(
                section.id
                for section in sections
                if reading.station_code in (section.from_code, section.to_code)
            )
    return touched_sections, touched_stations


def _inspection_overdue(asset: assets.Asset, judged_day: date) -> bool:
    base = asset.last_inspected_on or asset.installed_on
    return (judged_day - date.fromisoformat(base)).days > asset.inspection_interval_days


def phenomenon_watch(store: Store, phenomenon: str, on_date: str) -> values.Report:
    """Assets one phenomenon threatens today, inspect-first ranked."""
    watched = values.require_choice(phenomenon, weather.PHENOMENA, field="phenomenon")
    judged_day = values.parse_date(on_date, field="on")
    readings = weather.list_readings(
        store, phenomenon=watched, status="active", on_date=judged_day.isoformat()
    )
    touched_sections, touched_stations = _touched_places(store, readings)
    worst_severity = max((weather.severity_rank(row.severity) for row in readings), default=None)
    severity_score = (worst_severity + 1) * 2 if worst_severity is not None else 0
    entries: list[values.Report] = []
    for asset in assets.list_assets(store, status="active"):
        if asset.kind not in THREATENED_KINDS[watched]:
            continue
        if asset.section_id not in touched_sections and asset.station_code not in (
            touched_stations
        ):
            continue
        overdue = _inspection_overdue(asset, judged_day)
        score = (
            severity_score
            + _CONDITION_SCORE.get(asset.condition_grade, 0)
            + (2 if overdue else 0)
            + min(asset.open_work_orders, 2)
        )
        entries.append(
            {
                "asset": asset.code,
                "kind": asset.kind,
                "name": asset.name,
                "section": asset.section,
                "station": asset.station_code,
                "condition": asset.condition_grade,
                "inspection_overdue": overdue,
                "open_work_orders": asset.open_work_orders,
                "risk_score": score,
                "inspect_first": score >= INSPECT_FIRST_SCORE,
            }
        )
    entries.sort(key=lambda entry: (-int(entry["risk_score"]), str(entry["asset"])))  # type: ignore[arg-type]
    inspect_first = [entry["asset"] for entry in entries if entry["inspect_first"]]
    return {
        "phenomenon": watched,
        "on": judged_day.isoformat(),
        "readings": len(readings),
        "threatened_kinds": list(THREATENED_KINDS[watched]),
        "assets": entries,
        "inspect_first": inspect_first,
        "partial": bool(inspect_first),
    }


def asset_weather_watch(store: Store, on_date: str) -> values.Report:
    """Every phenomenon's asset watch for the day, combined."""
    judged_day = values.parse_date(on_date, field="on").isoformat()
    watches = [phenomenon_watch(store, phenomenon, judged_day) for phenomenon in weather.PHENOMENA]
    live = [watch for watch in watches if watch["readings"]]
    inspect_first = sorted(
        {str(code) for watch in live for code in watch["inspect_first"]}  # type: ignore[attr-defined]
    )
    return {
        "on": judged_day,
        "phenomena_live": [watch["phenomenon"] for watch in live],
        "watches": live,
        "inspect_first": inspect_first,
        "assets_at_risk": sum(len(watch["assets"]) for watch in live),  # type: ignore[arg-type]
        "partial": bool(inspect_first),
    }


def frost_watch(store: Store, on_date: str) -> values.Report:
    """Points, overhead equipment and rail a frost day threatens."""
    return phenomenon_watch(store, "ice", on_date)


def flood_watch(store: Store, on_date: str) -> values.Report:
    """Ballast, bridges and tunnels a flood day threatens."""
    return phenomenon_watch(store, "flood", on_date)


def wind_watch(store: Store, on_date: str) -> values.Report:
    """Overhead equipment and structures a wind day threatens."""
    return phenomenon_watch(store, "wind", on_date)
