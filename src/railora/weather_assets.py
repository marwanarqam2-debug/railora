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

from railora import assets, records, values, weather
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


def _inspection_overdue(asset: assets.Asset, judged_day: date) -> bool:
    base = asset.last_inspected_on or asset.installed_on
    return (judged_day - date.fromisoformat(base)).days > asset.inspection_interval_days


def phenomenon_watch(store: Store, phenomenon: str, on_date: str) -> values.Report:
    """Assets one phenomenon threatens today, inspect-first ranked."""
    watched = values.require_choice(phenomenon, weather.PHENOMENA, field="phenomenon")
    judged_day = values.parse_date(on_date, field="on")
    assets_readings = weather.list_readings(
        store, phenomenon=watched, status="active", on_date=judged_day.isoformat()
    )
    touched_sections, touched_stations = weather.touched_places(store, assets_readings)
    worst_severity = max(
        (weather.severity_rank(assets_row.severity) for assets_row in assets_readings),
        default=None,
    )
    severity_score = (worst_severity + 1) * 2 if worst_severity is not None else 0
    assets_entries: list[values.Report] = []
    for assets_asset in assets.list_assets(store, status="active"):
        if assets_asset.kind not in THREATENED_KINDS[watched]:
            continue
        if (
            assets_asset.section_id not in touched_sections
            and assets_asset.station_code not in (touched_stations)
        ):
            continue
        assets_overdue = _inspection_overdue(assets_asset, judged_day)
        assets_score = (
            severity_score
            + _CONDITION_SCORE.get(assets_asset.condition_grade, 0)
            + (2 if assets_overdue else 0)
            + min(assets_asset.open_work_orders, 2)
        )
        assets_entries.append(
            {
                "asset": assets_asset.code,
                "kind": assets_asset.kind,
                "name": assets_asset.name,
                "section": assets_asset.section,
                "station": assets_asset.station_code,
                "condition": assets_asset.condition_grade,
                "inspection_overdue": assets_overdue,
                "open_work_orders": assets_asset.open_work_orders,
                "risk_score": assets_score,
                "inspect_first": assets_score >= INSPECT_FIRST_SCORE,
            }
        )
    assets_entries.sort(
        key=lambda entry: (-records.as_int(entry["risk_score"]), str(entry["asset"]))
    )
    inspect_first = [
        assets_entry["asset"]
        for assets_entry in assets_entries
        if assets_entry["inspect_first"]
    ]
    return {
        "phenomenon": watched,
        "on": judged_day.isoformat(),
        "readings": len(assets_readings),
        "threatened_kinds": list(THREATENED_KINDS[watched]),
        "assets": assets_entries,
        "inspect_first": inspect_first,
        "partial": bool(inspect_first),
    }


def asset_weather_watch(store: Store, on_date: str) -> values.Report:
    """Every phenomenon's asset watch for the day, combined."""
    judged_day = values.judged_day(on_date)
    assets_watches = [
        phenomenon_watch(store, phenomenon, judged_day)
        for phenomenon in weather.PHENOMENA
    ]
    assets_live = [watch for watch in assets_watches if watch["readings"]]
    inspect_first = sorted(
        {
            str(code)
            for watch in assets_live
            for code in values.text_rows(watch["inspect_first"])
        }
    )
    return {
        "on": judged_day,
        "phenomena_live": [watch["phenomenon"] for watch in assets_live],
        "watches": assets_live,
        "inspect_first": inspect_first,
        "assets_at_risk": sum(
            len(values.report_rows(watch["assets"])) for watch in assets_live
        ),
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


def patrol_plan(store: Store, on_date: str) -> values.Report:
    """Inspect-first assets grouped into a walkable patrol order.

    The asset watch ranks individual assets; a patrol walks sections.
    Grouping the inspect-first list by section, worst section first,
    with a stated time allowance (forty minutes to reach and walk a
    section, twenty-five to examine each asset on it), turns the
    watch into a shift plan a supervisor can staff and sequence
    before the first train meets the weather.
    """
    judged_day = values.judged_day(on_date)
    combined_watch = asset_weather_watch(store, judged_day)
    places: dict[str, dict[str, object]] = {}
    for watch_row in values.report_rows(combined_watch["watches"]):
        for asset_row in values.report_rows(watch_row["assets"]):
            if asset_row["inspect_first"]:
                place_name = str(
                    asset_row["section"] or asset_row["station"] or "unplaced"
                )
                bucket = places.setdefault(
                    place_name, {"codes": [], "kinds": set(), "worst": 0}
                )
                codes = values.text_rows(bucket["codes"])
                codes.append(str(asset_row["asset"]))
                bucket["codes"] = codes
                kinds = values.text_rows(bucket["kinds"])
                if str(watch_row["phenomenon"]) not in kinds:
                    kinds.append(str(watch_row["phenomenon"]))
                bucket["kinds"] = kinds
                bucket["worst"] = max(
                    records.as_int(bucket["worst"]),
                    records.as_int(asset_row["risk_score"]),
                )
    patrol_rows = [
        {
            "place": place_name,
            "assets": sorted(values.text_rows(bucket["codes"])),
            "phenomena": sorted(values.text_rows(bucket["kinds"])),
            "worst_risk_score": bucket["worst"],
            "estimated_minutes": 40 + 25 * len(values.text_rows(bucket["codes"])),
        }
        for place_name, bucket in places.items()
    ]
    patrol_rows.sort(
        key=lambda row: (-records.as_int(row["worst_risk_score"]), str(row["place"]))
    )
    return {
        "on": judged_day,
        "patrols": patrol_rows,
        "places_to_patrol": len(patrol_rows),
        "assets_to_inspect": sum(
            len(values.text_rows(row["assets"])) for row in patrol_rows
        ),
        "estimated_minutes_total": sum(
            records.as_int(row["estimated_minutes"]) for row in patrol_rows
        ),
        "partial": bool(patrol_rows),
    }
