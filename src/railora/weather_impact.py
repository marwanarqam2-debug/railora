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
) -> values.Report:
    """Line speed as slowed by asset and weather restrictions together."""
    effective_day = values.judged_day(on_date)
    minute = values.int_range(at_min, "at_min", 0, 2879)
    judged_section = network.require_section(store, section_from, section_to)
    weather_live = weather_restrictions.list_restrictions(
        store,
        status="active",
        section_from=judged_section.from_code,
        section_to=judged_section.to_code,
        on_date=effective_day,
        at_min=minute,
    )
    asset_live = [
        impact_row
        for impact_row in asset_restrictions.list_restrictions(
            store,
            section_from=judged_section.from_code,
            section_to=judged_section.to_code,
        )
        if impact_row.in_force_on(values.parse_date(effective_day, field="on"))
    ]
    covering = weather_activations.covering_activations(store, effective_day)
    seasonal_caps = [
        impact_row.speed_cap_kmh
        for impact_row in covering
        if impact_row.speed_cap_kmh is not None
    ]
    closed = any(impact_row.kind == "closure" for impact_row in weather_live)
    limits = [judged_section.max_speed_kmh, *seasonal_caps]
    limits += [
        impact_row.limit_kmh
        for impact_row in weather_live
        if impact_row.limit_kmh is not None
    ]
    limits += [impact_row.limit_kmh for impact_row in asset_live]
    return {
        "section": f"{judged_section.from_code}-{judged_section.to_code}",
        "on_date": effective_day,
        "at": values.format_clock(minute),
        "line_speed_kmh": judged_section.max_speed_kmh,
        "closed": closed,
        "effective_kmh": None if closed else min(limits),
        "weather_restrictions": [impact_row.to_dict() for impact_row in weather_live],
        "asset_restrictions": [impact_row.to_dict() for impact_row in asset_live],
        "seasonal_cap_kmh": min(seasonal_caps) if seasonal_caps else None,
        "seasonal_activations": [impact_row.to_dict() for impact_row in covering],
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
) -> values.Report:
    """Published services a limit or closure would catch, priced in minutes.

    With no limit stated the priced_section's effective limit at the window
    window_start is judged, so the same command previews a proposed
    restriction and audits one already imposed.
    """
    impact_day = values.judged_day(on_date)
    window_start = values.int_range(start_min, "start_min", 0, 2879)
    window_end = values.int_range(end_min, "end_min", 1, 2879)
    if window_end <= window_start:
        raise ValidationError("the impact window runs forward", code="weather_window")
    priced_section = network.require_section(store, section_from, section_to)
    if limit_kmh is None and not closure:
        effective = effective_limit(
            store,
            priced_section.from_code,
            priced_section.to_code,
            on_date=impact_day,
            at_min=min(window_start, 1439),
        )
        closure = bool(effective["closed"])
        stated = effective["effective_kmh"]
        limit_kmh = stated if isinstance(stated, int) else None
    if limit_kmh is not None:
        limit_kmh = values.int_range(limit_kmh, "limit_kmh", 5, 350)
    sections = network.sections_by_pair(store)
    service_entries: list[values.Report] = []
    for impact_service in timetable.list_services(
        store, service_date=impact_day, status="published"
    ):
        for leg in scheduling.traversals(store, impact_service, sections):
            if leg.section_id != priced_section.id:
                continue
            if not weather.windows_overlap(
                (leg.start_min, leg.end_min), (window_start, window_end)
            ):
                continue
            scheduled = leg.end_min - leg.start_min
            impact_entry: values.Report = {
                **impact_service.identity_fields(),
                "leg": f"{leg.from_code}-{leg.to_code}",
                "departs": values.format_clock(leg.start_min),
                "scheduled_minutes": scheduled,
            }
            if closure or limit_kmh is None:
                impact_entry.update(
                    verdict="must_cancel_or_divert",
                    extra_minutes=None,
                    slack_minutes=None,
                )
            else:
                needed = _leg_minutes(priced_section.length_m, limit_kmh)
                slack = scheduled - needed
                impact_entry.update(
                    verdict="conflict" if slack < 0 else "tight" if slack < 2 else "ok",
                    extra_minutes=max(
                        0,
                        math.ceil(
                            needed
                            - _leg_minutes(
                                priced_section.length_m, priced_section.max_speed_kmh
                            )
                        ),
                    ),
                    slack_minutes=round(slack, 1),
                )
            service_entries.append(impact_entry)
    verdicts = [str(impact_entry["verdict"]) for impact_entry in service_entries]
    return {
        "section": f"{priced_section.from_code}-{priced_section.to_code}",
        "on_date": impact_day,
        "window": values.clock_window(window_start, window_end),
        "limit_kmh": limit_kmh,
        "closure": closure,
        "services": service_entries,
        "affected": len(service_entries),
        "conflicts": verdicts.count("conflict")
        + verdicts.count("must_cancel_or_divert"),
        "tight": verdicts.count("tight"),
        "extra_minutes_total": sum(
            records.as_int(impact_entry["extra_minutes"])
            for impact_entry in service_entries
            if impact_entry["extra_minutes"] is not None
        ),
        "partial": any(
            verdict in ("conflict", "must_cancel_or_divert") for verdict in verdicts
        ),
    }
