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

from datetime import date, timedelta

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
    health_day = values.on_day(on_date)
    health_section = electrification.get_electrical(store, electrical_code)
    health_components: dict[str, int | None] = {
        "condition": _CONDITION_SCORE[health_section.condition_grade],
        "status": _STATUS_SCORE[health_section.status],
        "feeder": (
            _FEEDER_SCORE[health_section.feeder_status]
            if health_section.feeder_status
            else None
        ),
        "open_events": max(0, 100 - 25 * health_section.open_events),
        "active_permits": 60 if health_section.active_permits else 100,
    }
    judged_scores = [score for score in health_components.values() if score is not None]
    health_score = (
        round(sum(judged_scores) / len(judged_scores), 1) if judged_scores else 0.0
    )
    return {
        "electrical": health_section.code,
        "kind": health_section.kind,
        "section": health_section.section,
        "status": health_section.status,
        "condition_grade": health_section.condition_grade,
        "as_of": health_day.isoformat(),
        "health_index": health_score,
        "grade": values.score_grade(health_score),
        "components": health_components,
        "open_events": health_section.open_events,
        "active_permits": health_section.active_permits,
        "partial": health_section.status != "energised"
        or health_section.open_events > 0,
    }


def health_register(store: Store, *, on_date: str) -> values.Report:
    """Every live electrical section ranked worst health first."""
    register_day = values.on_day(on_date)
    register_entries = [
        health_index(store, register_section.code, on_date=register_day.isoformat())
        for register_section in electrification.list_electrical(store)
        if register_section.status != "retired"
    ]
    register_entries.sort(
        key=lambda register_entry: values.as_float(register_entry["health_index"])
    )
    return {
        "as_of": register_day.isoformat(),
        "sections": register_entries,
        "count": len(register_entries),
        "partial": any(
            bool(register_entry["partial"]) for register_entry in register_entries
        ),
    }


def snapshot(store: Store, *, on_date: str) -> values.Report:
    """Register counts and open risk across the power estate."""
    snapshot_day = values.on_day(on_date)
    snapshot_feeders = power_feeders.list_feeders(store)
    snapshot_sections = electrification.list_electrical(store)
    snapshot_permits = power_permits.list_permits(store)
    snapshot_events = power_events.list_events(store)
    return {
        "as_of": snapshot_day.isoformat(),
        "feeders": len(snapshot_feeders),
        "feeders_offline": sum(
            1
            for snapshot_feeder in snapshot_feeders
            if snapshot_feeder.status == "offline"
        ),
        "feeders_degraded": sum(
            1
            for snapshot_feeder in snapshot_feeders
            if snapshot_feeder.status == "degraded"
        ),
        "total_capacity_kw": sum(
            snapshot_feeder.capacity_kw
            for snapshot_feeder in snapshot_feeders
            if snapshot_feeder.status != "retired"
        ),
        "firm_capacity_kw": sum(
            snapshot_feeder.firm_capacity_kw
            for snapshot_feeder in snapshot_feeders
            if snapshot_feeder.status != "retired"
        ),
        "electrical_sections": len(snapshot_sections),
        "energised": sum(
            1
            for snapshot_section in snapshot_sections
            if snapshot_section.status == "energised"
        ),
        "degraded": sum(
            1
            for snapshot_section in snapshot_sections
            if snapshot_section.status == "degraded"
        ),
        "isolated": sum(
            1
            for snapshot_section in snapshot_sections
            if snapshot_section.status == "isolated"
        ),
        "neutral_sections": sum(
            1
            for snapshot_section in snapshot_sections
            if snapshot_section.kind == "neutral"
        ),
        "route_km_electrified": round(
            sum(
                snapshot_section.length_m
                for snapshot_section in snapshot_sections
                if snapshot_section.kind != "neutral"
            )
            / 1000,
            3,
        ),
        "active_permits": sum(
            1
            for snapshot_permit in snapshot_permits
            if snapshot_permit.status == "active"
        ),
        "open_events": sum(
            1
            for snapshot_event in snapshot_events
            if snapshot_event.status in ("open", "investigating")
        ),
        "poor_condition": sum(
            1
            for snapshot_section in snapshot_sections
            if snapshot_section.condition_grade in ("poor", "critical")
            and snapshot_section.status != "retired"
        ),
        "partial": any(
            snapshot_section.status in ("degraded", "isolated")
            for snapshot_section in snapshot_sections
        ),
    }


def power_plan(store: Store, *, on_date: str, horizon_days: int = 90) -> values.Report:
    """What falls due inside the horizon: inspections, permits, feeders."""
    plan_day, plan_horizon = values.plan_window(on_date, horizon_days)
    plan_until = plan_day + timedelta(days=plan_horizon)
    pantograph_due_board = power_capacity.pantograph_due(store, plan_day.isoformat())
    open_permits = [
        open_permit.to_dict()
        for open_permit in power_permits.list_permits(store)
        if open_permit.status in ("requested", "approved", "active")
    ]
    attention_feeders = [
        attention_feeder.to_dict()
        for attention_feeder in power_feeders.list_feeders(store)
        if attention_feeder.status in ("degraded", "offline")
        or attention_feeder.condition_grade in ("poor", "critical")
    ]
    attention_sections = [
        attention_section.to_dict()
        for attention_section in electrification.list_electrical(store)
        if attention_section.status in ("degraded", "isolated")
        or attention_section.condition_grade in ("poor", "critical")
    ]
    return values.plan_fields(
        plan_day,
        plan_horizon,
        until=plan_until.isoformat(),
        pantograph_due=pantograph_due_board["due"],
        open_permits=open_permits,
        feeders_needing_attention=attention_feeders,
        sections_needing_attention=attention_sections,
        partial=bool(
            pantograph_due_board["partial"]
            or open_permits
            or attention_feeders
            or attention_sections
        ),
    )


@values.range_report
def power_report(store: Store, report_start: date, report_end: date) -> values.Report:
    """Power activity over a range: events, outages, delay, permits."""
    range_events = [
        range_event
        for range_event in power_events.list_events(store)
        if report_start.isoformat() <= range_event.occurred_on <= report_end.isoformat()
    ]
    all_permits = power_permits.list_permits(store)
    events_by_kind: dict[str, int] = {}
    events_by_severity: dict[str, int] = {}
    for range_event in range_events:
        events_by_kind[range_event.kind] = events_by_kind.get(range_event.kind, 0) + 1
        events_by_severity[range_event.severity] = (
            events_by_severity.get(range_event.severity, 0) + 1
        )
    total_outage_minutes = sum(
        range_event.outage_minutes or 0 for range_event in range_events
    )
    restored_events = [
        range_event
        for range_event in range_events
        if range_event.outage_minutes is not None
    ]
    return {
        "events": len(range_events),
        "by_kind": records.ranked_counter(events_by_kind, key="kind"),
        "by_severity": records.ranked_counter(events_by_severity, key="severity"),
        "delay_min": sum(range_event.delay_min for range_event in range_events),
        "outage_minutes": total_outage_minutes,
        "mean_restore_minutes": round(total_outage_minutes / len(restored_events), 1)
        if restored_events
        else None,
        "still_open": sum(
            1
            for range_event in range_events
            if range_event.status in ("open", "investigating")
        ),
        "permits_requested": len(all_permits),
        "permits_active": sum(
            1 for counted_permit in all_permits if counted_permit.status == "active"
        ),
        "permits_surrendered": sum(
            1
            for counted_permit in all_permits
            if counted_permit.status == "surrendered"
        ),
        "partial": any(
            range_event.status in ("open", "investigating")
            for range_event in range_events
        ),
    }


@values.range_report
def event_profile(
    store: Store, profile_start: date, profile_end: date
) -> values.Report:
    """Events by electrical section over a range, worst delay first."""
    events_by_section: dict[str, list[power_events.PowerEvent]] = {}
    for profile_event in power_events.list_events(store):
        if (
            profile_start.isoformat()
            <= profile_event.occurred_on
            <= profile_end.isoformat()
        ):
            events_by_section.setdefault(profile_event.electrical_code, []).append(
                profile_event
            )
    profile_entries = [
        {
            "electrical": profile_code,
            "events": len(section_events),
            "delay_min": sum(
                profile_event.delay_min for profile_event in section_events
            ),
            "outage_minutes": sum(
                profile_event.outage_minutes or 0 for profile_event in section_events
            ),
            "critical": sum(
                1
                for profile_event in section_events
                if profile_event.severity == "critical"
            ),
        }
        for profile_code, section_events in events_by_section.items()
    ]
    profile_entries.sort(
        key=lambda profile_entry: (
            -records.as_int(profile_entry["delay_min"]),
            str(profile_entry["electrical"]),
        )
    )
    return {
        "sections": profile_entries,
        "count": len(profile_entries),
        "partial": bool(profile_entries),
    }


def condition_profile(store: Store, *, on_date: str) -> values.Report:
    """The estate by condition grade and kind, as of a day."""
    condition_day = values.on_day(on_date)
    condition_sections = [
        condition_section
        for condition_section in electrification.list_electrical(store)
        if condition_section.status != "retired"
    ]
    sections_by_condition: dict[str, int] = dict.fromkeys(assets.CONDITION_GRADES, 0)
    sections_by_kind: dict[str, int] = {}
    for condition_section in condition_sections:
        sections_by_condition[condition_section.condition_grade] += 1
        sections_by_kind[condition_section.kind] = (
            sections_by_kind.get(condition_section.kind, 0) + 1
        )
    return {
        "as_of": condition_day.isoformat(),
        "by_condition": records.ranked_counter(
            sections_by_condition, key="condition_grade"
        ),
        "by_kind": records.ranked_counter(sections_by_kind, key="kind"),
        "route_km_by_kind": {
            condition_kind: round(
                sum(
                    condition_section.length_m
                    for condition_section in condition_sections
                    if condition_section.kind == condition_kind
                )
                / 1000,
                3,
            )
            for condition_kind in sorted(sections_by_kind)
        },
        "partial": sections_by_condition["poor"] + sections_by_condition["critical"]
        > 0,
    }
