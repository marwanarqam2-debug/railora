"""Effective speed and timetable impact: what a limit does to trains.

The effective speed on a section combines line speed, asset
restrictions in force that day, weather restrictions in force that
minute and any seasonal cap covering the day, so control asks one
question and gets one answer. Service impact prices a limit against
the published timetable: the extra minutes a leg needs at the
restricted speed, and whether the scheduled leg still contains
them. Split from :mod:`railora.weather_restrictions`, which owns
imposing and lifting; this module only judges.
"""

from __future__ import annotations

import math

from railora import (
    asset_restrictions,
    network,
    records,
    scheduling,
    timetable,
    values,
    weather,
    weather_activations,
    weather_restrictions,
)
from railora.errors import ValidationError
from railora.store import Store


def effective_limit(
    store: Store, section_from: str, section_to: str, *, on_date: str, at_min: int = 0
) -> dict[str, object]:
    """Line speed as slowed by asset and weather restrictions together."""
    day = values.parse_date(on_date, field="on").isoformat()
    minute = values.int_range(at_min, "at_min", 0, 2879)
    section = network.require_section(store, section_from, section_to)
    weather_live = weather_restrictions.list_restrictions(
        store,
        status="active",
        section_from=section.from_code,
        section_to=section.to_code,
        on_date=day,
        at_min=minute,
    )
    asset_live = [
        row
        for row in asset_restrictions.list_restrictions(
            store, section_from=section.from_code, section_to=section.to_code
        )
        if row.in_force_on(values.parse_date(day, field="on"))
    ]
    covering = weather_activations.covering_activations(store, day)
    seasonal_caps = [row.speed_cap_kmh for row in covering if row.speed_cap_kmh is not None]
    closed = any(row.kind == "closure" for row in weather_live)
    limits = [section.max_speed_kmh, *seasonal_caps]
    limits += [row.limit_kmh for row in weather_live if row.limit_kmh is not None]
    limits += [row.limit_kmh for row in asset_live]
    return {
        "section": f"{section.from_code}-{section.to_code}",
        "on_date": day,
        "at": values.format_clock(minute),
        "line_speed_kmh": section.max_speed_kmh,
        "closed": closed,
        "effective_kmh": None if closed else min(limits),
        "weather_restrictions": [row.to_dict() for row in weather_live],
        "asset_restrictions": [row.to_dict() for row in asset_live],
        "seasonal_cap_kmh": min(seasonal_caps) if seasonal_caps else None,
        "seasonal_activations": [row.to_dict() for row in covering],
        "partial": closed,
    }


def _leg_minutes(length_m: int, speed_kmh: int) -> float:
    return length_m / 1000.0 / speed_kmh * 60.0


def service_impact(
    store: Store,
    section_from: str,
    section_to: str,
    *,
    on_date: str,
    start_min: int,
    end_min: int,
    limit_kmh: int | None = None,
    closure: bool = False,
) -> dict[str, object]:
    """Published services a limit or closure would catch, priced in minutes.

    With no limit stated the section's effective limit at the window
    start is judged, so the same command previews a proposed
    restriction and audits one already imposed.
    """
    day = values.parse_date(on_date, field="on").isoformat()
    start = values.int_range(start_min, "start_min", 0, 2879)
    end = values.int_range(end_min, "end_min", 1, 2879)
    if end <= start:
        raise ValidationError("the impact window runs forward", code="weather_window")
    section = network.require_section(store, section_from, section_to)
    if limit_kmh is None and not closure:
        effective = effective_limit(
            store, section.from_code, section.to_code, on_date=day, at_min=min(start, 1439)
        )
        closure = bool(effective["closed"])
        stated = effective["effective_kmh"]
        limit_kmh = stated if isinstance(stated, int) else None
    if limit_kmh is not None:
        limit_kmh = values.int_range(limit_kmh, "limit_kmh", 5, 350)
    sections = network.sections_by_pair(store)
    entries: list[dict[str, object]] = []
    for service in timetable.list_services(store, service_date=day, status="published"):
        for leg in scheduling.traversals(store, service, sections):
            if leg.section_id != section.id:
                continue
            if not weather.windows_overlap((leg.start_min, leg.end_min), (start, end)):
                continue
            scheduled = leg.end_min - leg.start_min
            entry: dict[str, object] = {
                **service.identity_fields(),
                "leg": f"{leg.from_code}-{leg.to_code}",
                "departs": values.format_clock(leg.start_min),
                "scheduled_minutes": scheduled,
            }
            if closure or limit_kmh is None:
                entry.update(
                    verdict="must_cancel_or_divert", extra_minutes=None, slack_minutes=None
                )
            else:
                needed = _leg_minutes(section.length_m, limit_kmh)
                slack = scheduled - needed
                entry.update(
                    verdict="conflict" if slack < 0 else "tight" if slack < 2 else "ok",
                    extra_minutes=max(
                        0, math.ceil(needed - _leg_minutes(section.length_m, section.max_speed_kmh))
                    ),
                    slack_minutes=round(slack, 1),
                )
            entries.append(entry)
    verdicts = [str(entry["verdict"]) for entry in entries]
    return {
        "section": f"{section.from_code}-{section.to_code}",
        "on_date": day,
        "window": values.clock_window(start, end),
        "limit_kmh": limit_kmh,
        "closure": closure,
        "services": entries,
        "affected": len(entries),
        "conflicts": verdicts.count("conflict") + verdicts.count("must_cancel_or_divert"),
        "tight": verdicts.count("tight"),
        "extra_minutes_total": sum(
            records.as_int(entry["extra_minutes"])
            for entry in entries
            if entry["extra_minutes"] is not None
        ),
        "partial": any(verdict in ("conflict", "must_cancel_or_divert") for verdict in verdicts),
    }
