"""Electrification health, forward plan and range reports.

The health index for one electrical section blends condition,
status, open power events, active isolation permits and feeder
state into one 0-100 score with every component stated, so the
number can be argued with. The register ranks worst first. The
forward plan lists what falls due inside a horizon: pantograph
inspections, permits still active, feeders degraded or offline.
Range reports count events, outage minutes, delay and permit
activity between two dates. Nothing here is stored; every figure
is derived from the registers on the day it is asked.
"""

from __future__ import annotations

from datetime import timedelta

from railora import (
    assets,
    electrification,
    power_capacity,
    power_events,
    power_feeders,
    power_permits,
    records,
    values,
)
from railora.store import Store

_CONDITION_SCORE = {"good": 100, "fair": 75, "poor": 40, "critical": 10}
_STATUS_SCORE = {"energised": 100, "degraded": 55, "isolated": 20, "retired": 0}
_FEEDER_SCORE = {"active": 100, "degraded": 55, "offline": 0, "retired": 0}


def health_index(store: Store, electrical_code: str, *, on_date: str) -> values.Report:
    """One electrical section's health index with its components."""
    day = values.on_day(on_date)
    electrical = electrification.get_electrical(store, electrical_code)
    components: dict[str, int | None] = {
        "condition": _CONDITION_SCORE[electrical.condition_grade],
        "status": _STATUS_SCORE[electrical.status],
        "feeder": (_FEEDER_SCORE[electrical.feeder_status] if electrical.feeder_status else None),
        "open_events": max(0, 100 - 25 * electrical.open_events),
        "active_permits": 60 if electrical.active_permits else 100,
    }
    judged = [score for score in components.values() if score is not None]
    index = round(sum(judged) / len(judged), 1) if judged else 0.0
    return {
        "electrical": electrical.code,
        "kind": electrical.kind,
        "section": electrical.section,
        "status": electrical.status,
        "condition_grade": electrical.condition_grade,
        "as_of": day.isoformat(),
        "health_index": index,
        "grade": values.score_grade(index),
        "components": components,
        "open_events": electrical.open_events,
        "active_permits": electrical.active_permits,
        "partial": electrical.status != "energised" or electrical.open_events > 0,
    }


def health_register(store: Store, *, on_date: str) -> values.Report:
    """Every live electrical section ranked worst health first."""
    day = values.on_day(on_date)
    entries = [
        health_index(store, electrical.code, on_date=day.isoformat())
        for electrical in electrification.list_electrical(store)
        if electrical.status != "retired"
    ]
    entries.sort(key=lambda entry: values.as_float(entry["health_index"]))
    return {
        "as_of": day.isoformat(),
        "sections": entries,
        "count": len(entries),
        "partial": any(bool(entry["partial"]) for entry in entries),
    }


def snapshot(store: Store, *, on_date: str) -> values.Report:
    """Register counts and open risk across the power estate."""
    day = values.on_day(on_date)
    feeders = power_feeders.list_feeders(store)
    sections = electrification.list_electrical(store)
    permits = power_permits.list_permits(store)
    events = power_events.list_events(store)
    return {
        "as_of": day.isoformat(),
        "feeders": len(feeders),
        "feeders_offline": sum(1 for feeder in feeders if feeder.status == "offline"),
        "feeders_degraded": sum(1 for feeder in feeders if feeder.status == "degraded"),
        "total_capacity_kw": sum(
            feeder.capacity_kw for feeder in feeders if feeder.status != "retired"
        ),
        "firm_capacity_kw": sum(
            feeder.firm_capacity_kw for feeder in feeders if feeder.status != "retired"
        ),
        "electrical_sections": len(sections),
        "energised": sum(1 for section in sections if section.status == "energised"),
        "degraded": sum(1 for section in sections if section.status == "degraded"),
        "isolated": sum(1 for section in sections if section.status == "isolated"),
        "neutral_sections": sum(1 for section in sections if section.kind == "neutral"),
        "route_km_electrified": round(
            sum(section.length_m for section in sections if section.kind != "neutral") / 1000, 3
        ),
        "active_permits": sum(1 for permit in permits if permit.status == "active"),
        "open_events": sum(1 for event in events if event.status in ("open", "investigating")),
        "poor_condition": sum(
            1
            for section in sections
            if section.condition_grade in ("poor", "critical") and section.status != "retired"
        ),
        "partial": any(section.status in ("degraded", "isolated") for section in sections),
    }


def power_plan(store: Store, *, on_date: str, horizon_days: int = 90) -> values.Report:
    """What falls due inside the horizon: inspections, permits, feeders."""
    day, horizon = values.plan_window(on_date, horizon_days)
    until = day + timedelta(days=horizon)
    due = power_capacity.pantograph_due(store, on_date=day.isoformat())
    permits = [
        permit.to_dict()
        for permit in power_permits.list_permits(store)
        if permit.status in ("requested", "approved", "active")
    ]
    feeders = [
        feeder.to_dict()
        for feeder in power_feeders.list_feeders(store)
        if feeder.status in ("degraded", "offline")
        or feeder.condition_grade in ("poor", "critical")
    ]
    sections = [
        section.to_dict()
        for section in electrification.list_electrical(store)
        if section.status in ("degraded", "isolated")
        or section.condition_grade in ("poor", "critical")
    ]
    return values.plan_fields(
        day,
        horizon,
        until=until.isoformat(),
        pantograph_due=due["due"],
        open_permits=permits,
        feeders_needing_attention=feeders,
        sections_needing_attention=sections,
        partial=bool(due["partial"] or permits or feeders or sections),
    )


def power_report(store: Store, from_date: str, to_date: str) -> values.Report:
    """Power activity over a range: events, outages, delay, permits."""
    start, end = values.parse_date_range(from_date, to_date, max_days=366)
    events = [
        event
        for event in power_events.list_events(store)
        if start.isoformat() <= event.occurred_on <= end.isoformat()
    ]
    permits = power_permits.list_permits(store)
    by_kind: dict[str, int] = {}
    by_severity: dict[str, int] = {}
    for event in events:
        by_kind[event.kind] = by_kind.get(event.kind, 0) + 1
        by_severity[event.severity] = by_severity.get(event.severity, 0) + 1
    outage_minutes = sum(event.outage_minutes or 0 for event in events)
    restored = [event for event in events if event.outage_minutes is not None]
    return values.range_entry(
        start,
        end,
        events=len(events),
        by_kind=records.ranked_counter(by_kind, key="kind"),
        by_severity=records.ranked_counter(by_severity, key="severity"),
        delay_min=sum(event.delay_min for event in events),
        outage_minutes=outage_minutes,
        mean_restore_minutes=(round(outage_minutes / len(restored), 1) if restored else None),
        still_open=sum(1 for event in events if event.status in ("open", "investigating")),
        permits_requested=len(permits),
        permits_active=sum(1 for permit in permits if permit.status == "active"),
        permits_surrendered=sum(1 for permit in permits if permit.status == "surrendered"),
        partial=any(event.status in ("open", "investigating") for event in events),
    )


def event_profile(store: Store, from_date: str, to_date: str) -> values.Report:
    """Events by electrical section over a range, worst delay first."""
    start, end = values.parse_date_range(from_date, to_date, max_days=366)
    grouped: dict[str, list[power_events.PowerEvent]] = {}
    for event in power_events.list_events(store):
        if start.isoformat() <= event.occurred_on <= end.isoformat():
            grouped.setdefault(event.electrical_code, []).append(event)
    entries = [
        {
            "electrical": code,
            "events": len(group),
            "delay_min": sum(event.delay_min for event in group),
            "outage_minutes": sum(event.outage_minutes or 0 for event in group),
            "critical": sum(1 for event in group if event.severity == "critical"),
        }
        for code, group in grouped.items()
    ]
    entries.sort(key=lambda entry: (-records.as_int(entry["delay_min"]), str(entry["electrical"])))
    return values.range_entry(
        start, end, sections=entries, count=len(entries), partial=bool(entries)
    )


def condition_profile(store: Store, *, on_date: str) -> values.Report:
    """The estate by condition grade and kind, as of a day."""
    day = values.on_day(on_date)
    sections = [
        section for section in electrification.list_electrical(store) if section.status != "retired"
    ]
    by_condition: dict[str, int] = dict.fromkeys(assets.CONDITION_GRADES, 0)
    by_kind: dict[str, int] = {}
    for section in sections:
        by_condition[section.condition_grade] += 1
        by_kind[section.kind] = by_kind.get(section.kind, 0) + 1
    return {
        "as_of": day.isoformat(),
        "by_condition": records.ranked_counter(by_condition, key="condition_grade"),
        "by_kind": records.ranked_counter(by_kind, key="kind"),
        "route_km_by_kind": {
            kind: round(
                sum(section.length_m for section in sections if section.kind == kind) / 1000, 3
            )
            for kind in sorted(by_kind)
        },
        "partial": by_condition["poor"] + by_condition["critical"] > 0,
    }
