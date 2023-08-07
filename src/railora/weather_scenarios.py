"""Weather scenarios: stress tests, briefings and recovery judging.

Reports say what the weather did; scenarios say what it would do.
A stress test prices one hypothetical phenomenon -- a gust front, a
heatwave, a flood -- against every section and every published
service on a day, before the reading is real. The morning briefing
gathers the day's readings, restrictions, adhesion risk, heat watch,
seasonal activations and treatment into one answer control can read
aloud. Recovery judging looks at restrictions in force and says
which are ready to lift, which expire soon, and which still guard a
live reading. The treatment gap sets each section's last treatment
against the interval its running season demands.
"""

from __future__ import annotations

import collections
from datetime import timedelta

from railora import network, records, values, weather
from railora import weather_activations as activations
from railora import weather_coverage as coverage
from railora import weather_impact as impact
from railora import weather_reports as reports
from railora import weather_restrictions as restrictions
from railora import weather_seasons as seasons
from railora import weather_treatment as treatment
from railora.store import Store


def stress_test(
    store: Store,
    on_date: str,
    *,
    phenomenon: str,
    severity: str,
    measures: dict[str, int | None],
) -> dict[str, object]:
    """One hypothetical phenomenon priced against the whole day.

    The assessment every section would carry is applied section by
    section over the full day, so the answer counts affected and
    conflicting services, total extra minutes, and the section that
    suffers most -- the case for a seasonal timetable, made before
    the season arrives.
    """
    stress_day = values.parse_date(on_date, field="on").isoformat()
    judged = weather.assess(phenomenon, severity, measures)
    section_entries: list[dict[str, object]] = []
    affected_services: set[str] = set()
    for section in network.list_sections(store):
        priced = impact.service_impact(
            store,
            section.from_code,
            section.to_code,
            on_date=stress_day,
            start_min=0,
            end_min=1440,
            limit_kmh=judged.limit_kmh,
            closure=judged.closure,
        )
        priced_services = priced["services"]
        if isinstance(priced_services, list):
            for entry in priced_services:
                if isinstance(entry, dict):
                    affected_services.add(str(entry["service"]))
        section_entries.append(
            {
                "section": f"{section.from_code}-{section.to_code}",
                "line_speed_kmh": section.max_speed_kmh,
                "affected": priced["affected"],
                "conflicts": priced["conflicts"],
                "tight": priced["tight"],
                "extra_minutes_total": priced["extra_minutes_total"],
            }
        )
    section_entries.sort(
        key=lambda entry: (
            -records.as_int(entry["conflicts"]),
            -records.as_int(entry["extra_minutes_total"]),
            str(entry["section"]),
        )
    )
    total_conflicts = sum(records.as_int(entry["conflicts"]) for entry in section_entries)
    return {
        "on_date": stress_day,
        "phenomenon": phenomenon,
        "severity": severity,
        "recommended_limit_kmh": judged.limit_kmh,
        "closure_recommended": judged.closure,
        "rationale": judged.rationale,
        "sections": section_entries,
        "sections_total": len(section_entries),
        "affected_services": sorted(affected_services),
        "conflicting_legs": total_conflicts,
        "extra_minutes_total": sum(
            records.as_int(entry["extra_minutes_total"]) for entry in section_entries
        ),
        "worst_section": section_entries[0]["section"] if section_entries else None,
        "partial": total_conflicts > 0,
    }


def morning_briefing(store: Store, on_date: str) -> dict[str, object]:
    """The day's weather in one answer: sky, limits, risk, readiness."""
    briefing_day = values.parse_date(on_date, field="on").isoformat()
    active = weather.list_readings(store, status="active", on_date=briefing_day)
    by_phenomenon: collections.Counter[str] = collections.Counter(
        reading.phenomenon for reading in active
    )
    critical = [reading for reading in active if reading.severity == "critical"]
    in_force = [
        row
        for row in restrictions.list_restrictions(store, status="active")
        if row.in_force(briefing_day, 12 * 60)
    ]
    closures = [row for row in in_force if row.kind == "closure"]
    adhesion = reports.adhesion_report(store, briefing_day, at_min=12 * 60)
    heat = reports.heat_watch(store, briefing_day)
    readiness = reports.seasonal_readiness(store, briefing_day)
    treated = coverage.treatment_coverage(store, briefing_day)
    running = activations.covering_activations(store, briefing_day)
    return {
        "on_date": briefing_day,
        "active_readings": len(active),
        "readings_by_phenomenon": records.ranked_counter(dict(by_phenomenon), key="phenomenon"),
        "critical_readings": [reading.reference for reading in critical],
        "restrictions_in_force": [row.reference for row in in_force],
        "closures_in_force": [row.reference for row in closures],
        "untreated_high_risk": adhesion["untreated_high_risk"],
        "inspect_first_assets": heat["inspect_first"],
        "seasonal_activations": [row.reference for row in running],
        "planned_treatment_next_7_days": treated["planned_next_7_days"],
        "readiness_partial": readiness["partial"],
        "partial": bool(critical or closures or adhesion["partial"] or heat["partial"]),
    }


def recovery_judging(store: Store, on_date: str, *, at_min: int = 0) -> dict[str, object]:
    """Restrictions in force, judged ready to lift, expiring, or holding.

    A restriction is ready to lift when its reading has ended or
    been withdrawn; it expires soon inside six hours; otherwise it
    holds. Closures carry their disruption and possession state so
    reopening paperwork is visible before the lift.
    """
    recovery_day = values.parse_date(on_date, field="on").isoformat()
    minute = values.int_range(at_min, "at_min", 0, 1439)
    judged_at = weather.moment(recovery_day, minute)
    recovery_entries: list[dict[str, object]] = []
    for row in restrictions.list_restrictions(store, status="active"):
        if not row.in_force(recovery_day, minute):
            continue
        reading = weather.get_reading(store, row.reading_reference)
        reading_ended = weather.moment(reading.valid_on, reading.end_min) <= judged_at
        minutes_left = weather.moment(row.expires_on, row.expires_min) - judged_at
        if reading.status != "active" or reading_ended:
            verdict = "ready_to_lift"
        elif minutes_left <= 6 * 60:
            verdict = "expires_soon"
        else:
            verdict = "holding"
        recovery_entries.append(
            {
                "reference": row.reference,
                "section": row.section,
                "kind": row.kind,
                "phenomenon": row.phenomenon,
                "limit_kmh": row.limit_kmh,
                "reading": row.reading_reference,
                "reading_status": reading.status,
                "minutes_until_expiry": minutes_left,
                "disruption": row.disruption_reference,
                "possession_id": row.possession_id,
                "verdict": verdict,
            }
        )
    verdicts = collections.Counter(str(entry["verdict"]) for entry in recovery_entries)
    return {
        "on_date": recovery_day,
        "at": values.format_clock(minute),
        "restrictions": recovery_entries,
        "in_force": len(recovery_entries),
        "ready_to_lift": verdicts["ready_to_lift"],
        "expires_soon": verdicts["expires_soon"],
        "holding": verdicts["holding"],
        "closures_holding": sum(
            1
            for entry in recovery_entries
            if entry["kind"] == "closure" and entry["verdict"] == "holding"
        ),
        "partial": verdicts["ready_to_lift"] > 0 or verdicts["holding"] > 0,
    }


def treatment_gap(store: Store, on_date: str) -> dict[str, object]:
    """Each section's last treatment against its season's interval.

    While a seasonal activation covers the day, its plan's treatment
    interval is the promise: a section treated longer ago than the
    interval, with nothing planned inside it, is a gap. Sections at
    high adhesion risk with no recent treatment gap regardless.
    """
    gap_day = values.parse_date(on_date, field="on")
    intervals = []
    for activation in activations.covering_activations(store, gap_day.isoformat()):
        plan = seasons.get_plan(store, activation.plan_code)
        if plan.treatment_interval_days is not None:
            intervals.append(plan.treatment_interval_days)
    interval = min(intervals) if intervals else None
    completed = treatment.list_runs(store, status="completed")
    upcoming = [
        run
        for run in treatment.list_runs(store)
        if run.status in ("planned", "authorised")
        and gap_day.isoformat()
        <= run.run_on
        <= (gap_day + timedelta(days=interval or 7)).isoformat()
    ]
    adhesion = reports.adhesion_report(store, gap_day.isoformat(), at_min=12 * 60)
    untreated_raw = adhesion["untreated_high_risk"]
    untreated = (
        {str(label) for label in untreated_raw} if isinstance(untreated_raw, list) else set()
    )
    gap_entries: list[dict[str, object]] = []
    for section in network.list_sections(store):
        label = f"{section.from_code}-{section.to_code}"
        mine = [run for run in completed if run.section == label]
        last = max(mine, key=lambda run: run.ends_at, default=None)
        days_since = None
        if last is not None:
            days_since = (gap_day - values.parse_date(last.run_on, field="on")).days
        planned = any(run.section == label for run in upcoming)
        overdue = interval is not None and (days_since is None or days_since > interval)
        gap_entries.append(
            {
                "section": label,
                "last_treatment": last.reference if last else None,
                "last_treated_on": last.run_on if last else None,
                "days_since_treatment": days_since,
                "interval_days": interval,
                "planned_within_interval": planned,
                "untreated_high_risk": label in untreated,
                "gap": bool((overdue and not planned) or label in untreated),
            }
        )
    gaps = [str(entry["section"]) for entry in gap_entries if entry["gap"]]
    return {
        "on_date": gap_day.isoformat(),
        "interval_days": interval,
        "sections": gap_entries,
        "gap_sections": gaps,
        "partial": bool(gaps),
    }
