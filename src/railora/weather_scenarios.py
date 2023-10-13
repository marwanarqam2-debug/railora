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
from collections.abc import Mapping
from datetime import timedelta

from railora import crew, network, records, stock, timetable, values, weather
from railora import weather_activations as activations
from railora import weather_coverage as coverage
from railora import weather_impact as impact
from railora import weather_notices as notices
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
    measures: Mapping[str, int | None],
) -> values.Report:
    """One hypothetical phenomenon priced against the whole day.

    The assessment every section would carry is applied section by
    section over the full day, so the answer counts affected and
    conflicting services, total extra minutes, and the section that
    suffers most -- the case for a seasonal timetable, made before
    the season arrives.
    """
    stress_day = values.judged_day(on_date)
    judged = weather.assess(phenomenon, severity, measures)
    section_entries: list[values.Report] = []
    affected_services: set[str] = set()
    for scenarios_section in network.list_sections(store):
        priced = impact.service_impact(
            store,
            scenarios_section.from_code,
            scenarios_section.to_code,
            on_date=stress_day,
            start_min=0,
            end_min=1440,
            limit_kmh=judged.limit_kmh,
            closure=judged.closure,
        )
        priced_services = priced["services"]
        if isinstance(priced_services, list):
            for scenarios_entry in priced_services:
                if isinstance(scenarios_entry, dict):
                    affected_services.add(str(scenarios_entry["service"]))
        section_entries.append(
            {
                "section": scenarios_section.label,
                "line_speed_kmh": scenarios_section.max_speed_kmh,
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
    total_conflicts = sum(
        records.as_int(scenarios_entry["conflicts"]) for scenarios_entry in section_entries
    )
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
            records.as_int(scenarios_entry["extra_minutes_total"])
            for scenarios_entry in section_entries
        ),
        "worst_section": section_entries[0]["section"] if section_entries else None,
        "partial": total_conflicts > 0,
    }


def morning_briefing(store: Store, on_date: str) -> values.Report:
    """The day's weather in one answer: sky, limits, risk, readiness."""
    briefing_day = values.judged_day(on_date)
    active = weather.list_readings(store, status="active", on_date=briefing_day)
    by_phenomenon: collections.Counter[str] = collections.Counter(
        scenarios_reading.phenomenon for scenarios_reading in active
    )
    critical = [
        scenarios_reading
        for scenarios_reading in active
        if scenarios_reading.severity == "critical"
    ]
    scenarios_in_force = [
        scenarios_row
        for scenarios_row in restrictions.list_restrictions(store, status="active")
        if scenarios_row.in_force(briefing_day, 12 * 60)
    ]
    closures = [
        scenarios_row for scenarios_row in scenarios_in_force if scenarios_row.kind == "closure"
    ]
    adhesion = reports.adhesion_report(store, briefing_day, at_min=12 * 60)
    heat = reports.heat_watch(store, briefing_day)
    readiness = reports.seasonal_readiness(store, briefing_day)
    scenarios_treated = coverage.treatment_coverage(store, briefing_day)
    running = activations.covering_activations(store, briefing_day)
    passenger = notices.notice_digest(store, briefing_day)
    return {
        "on_date": briefing_day,
        "active_readings": len(active),
        "readings_by_phenomenon": records.ranked_counter(dict(by_phenomenon), key="phenomenon"),
        "critical_readings": [scenarios_reading.reference for scenarios_reading in critical],
        "restrictions_in_force": [scenarios_row.reference for scenarios_row in scenarios_in_force],
        "closures_in_force": [scenarios_row.reference for scenarios_row in closures],
        "untreated_high_risk": adhesion["untreated_high_risk"],
        "inspect_first_assets": heat["inspect_first"],
        "seasonal_activations": [scenarios_row.reference for scenarios_row in running],
        "planned_treatment_next_7_days": scenarios_treated["planned_next_7_days"],
        "readiness_partial": readiness["partial"],
        "published_notices": passenger["published_total"],
        "draft_notices_waiting": passenger["drafts_waiting"],
        "partial": bool(critical or closures or adhesion["partial"] or heat["partial"]),
    }


def recovery_judging(store: Store, on_date: str, *, at_min: int = 0) -> values.Report:
    """Restrictions in force, judged ready to lift, expiring, or holding.

    A restriction is ready to lift when its reading has ended or
    been withdrawn; it expires soon inside six hours; otherwise it
    holds. Closures carry their disruption and possession state so
    reopening paperwork is visible before the lift.
    """
    recovery_day = values.judged_day(on_date)
    minute = values.int_range(at_min, "at_min", 0, 1439)
    judged_at = weather.moment(recovery_day, minute)
    recovery_entries: list[values.Report] = []
    for scenarios_row in restrictions.list_restrictions(store, status="active"):
        if not scenarios_row.in_force(recovery_day, minute):
            continue
        scenarios_reading = weather.get_reading(store, scenarios_row.reading_reference)
        reading_ended = (
            weather.moment(scenarios_reading.valid_on, scenarios_reading.end_min) <= judged_at
        )
        minutes_left = (
            weather.moment(scenarios_row.expires_on, scenarios_row.expires_min) - judged_at
        )
        if scenarios_reading.status != "active" or reading_ended:
            verdict = "ready_to_lift"
        elif minutes_left <= 6 * 60:
            verdict = "expires_soon"
        else:
            verdict = "holding"
        recovery_entries.append(
            {
                "reference": scenarios_row.reference,
                "section": scenarios_row.section,
                "kind": scenarios_row.kind,
                "phenomenon": scenarios_row.phenomenon,
                "limit_kmh": scenarios_row.limit_kmh,
                "reading": scenarios_row.reading_reference,
                "reading_status": scenarios_reading.status,
                "minutes_until_expiry": minutes_left,
                "disruption": scenarios_row.disruption_reference,
                "possession_id": scenarios_row.possession_id,
                "verdict": verdict,
            }
        )
    verdicts = collections.Counter(
        str(scenarios_entry["verdict"]) for scenarios_entry in recovery_entries
    )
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
            for scenarios_entry in recovery_entries
            if scenarios_entry["kind"] == "closure" and scenarios_entry["verdict"] == "holding"
        ),
        "partial": verdicts["ready_to_lift"] > 0 or verdicts["holding"] > 0,
    }


def treatment_gap(store: Store, on_date: str) -> values.Report:
    """Each section's last treatment against its season's interval.

    While a seasonal activation covers the day, its plan's treatment
    interval is the promise: a section treated longer ago than the
    interval, with nothing planned inside it, is a gap. Sections at
    high adhesion risk with no recent treatment gap regardless.
    """
    gap_day = values.parse_date(on_date, field="on")
    intervals = []
    for activation in activations.covering_activations(store, gap_day.isoformat()):
        scenarios_plan = seasons.get_plan(store, activation.plan_code)
        if scenarios_plan.treatment_interval_days is not None:
            intervals.append(scenarios_plan.treatment_interval_days)
    interval = min(intervals) if intervals else None
    completed = treatment.list_runs(store, status="completed")
    upcoming = [
        scenarios_run
        for scenarios_run in treatment.list_runs(store)
        if scenarios_run.status in ("planned", "authorised")
        and gap_day.isoformat()
        <= scenarios_run.run_on
        <= (gap_day + timedelta(days=interval or 7)).isoformat()
    ]
    adhesion = reports.adhesion_report(store, gap_day.isoformat(), at_min=12 * 60)
    untreated_raw = adhesion["untreated_high_risk"]
    untreated = (
        {str(label) for label in untreated_raw} if isinstance(untreated_raw, list) else set()
    )
    gap_entries: list[values.Report] = []
    for scenarios_section in network.list_sections(store):
        label = scenarios_section.label
        mine = [scenarios_run for scenarios_run in completed if scenarios_run.section == label]
        last = max(mine, key=lambda run: run.ends_at, default=None)
        days_since = None
        if last is not None:
            days_since = (gap_day - values.parse_date(last.run_on, field="on")).days
        planned = any(scenarios_run.section == label for scenarios_run in upcoming)
        scenarios_overdue = interval is not None and (days_since is None or days_since > interval)
        gap_entries.append(
            {
                "section": label,
                "last_treatment": last.reference if last else None,
                "last_treated_on": last.run_on if last else None,
                "days_since_treatment": days_since,
                "interval_days": interval,
                "planned_within_interval": planned,
                "untreated_high_risk": label in untreated,
                "gap": bool((scenarios_overdue and not planned) or label in untreated),
            }
        )
    scenarios_gaps = [
        str(scenarios_entry["section"]) for scenarios_entry in gap_entries if scenarios_entry["gap"]
    ]
    return {
        "on_date": gap_day.isoformat(),
        "interval_days": interval,
        "sections": gap_entries,
        "gap_sections": scenarios_gaps,
        "partial": bool(scenarios_gaps),
    }


def seasonal_variant(store: Store, on_date: str) -> values.Report:
    """The day's timetable as the running seasons rewrite it.

    Each published service's stops are re-timed leg by leg: the
    seasonal extra minutes accumulate, and a speed cap slower than
    the leg was scheduled for adds its shortfall on top. The answer
    is the variant timetable control would publish, with the final
    delay each service carries into its destination.
    """
    variant_day = values.judged_day(on_date)
    covering = activations.covering_activations(store, variant_day)
    caps = [
        scenarios_row.speed_cap_kmh
        for scenarios_row in covering
        if scenarios_row.speed_cap_kmh is not None
    ]
    cap = min(caps) if caps else None
    extra_per_leg = sum(scenarios_row.extra_minutes_per_leg for scenarios_row in covering)
    sections = network.sections_by_pair(store)
    variant_services: list[values.Report] = []
    for scenarios_service in timetable.list_services(
        store, service_date=variant_day, status="published"
    ):
        adjusted_stops: list[values.Report] = []
        cumulative_delay = 0
        previous = None
        for stop in scenarios_service.stops:
            if previous is not None:
                leg_section = sections.get((previous.station_code, stop.station_code))
                leg_delay = extra_per_leg
                if cap is not None and leg_section is not None:
                    scheduled_leg = (stop.arrival_min or 0) - (previous.departure_min or 0)
                    capped_leg = leg_section.length_m / 1000.0 / cap * 60.0
                    leg_delay += max(0, round(capped_leg - scheduled_leg))
                cumulative_delay += leg_delay
            adjusted_stops.append(
                {
                    "station": stop.station_code,
                    "platform": stop.platform,
                    "scheduled_arrival": (
                        values.format_clock(stop.arrival_min)
                        if stop.arrival_min is not None
                        else None
                    ),
                    "adjusted_arrival": (
                        values.format_clock(stop.arrival_min + cumulative_delay)
                        if stop.arrival_min is not None
                        else None
                    ),
                    "scheduled_departure": (
                        values.format_clock(stop.departure_min)
                        if stop.departure_min is not None
                        else None
                    ),
                    "adjusted_departure": (
                        values.format_clock(stop.departure_min + cumulative_delay)
                        if stop.departure_min is not None
                        else None
                    ),
                    "delay_minutes": cumulative_delay,
                }
            )
            previous = stop
        variant_services.append(
            {
                **scenarios_service.identity_fields(),
                "kind": scenarios_service.kind,
                "stops": adjusted_stops,
                "final_delay_minutes": cumulative_delay,
                "verdict": "severe" if cumulative_delay > 20 else "absorbed",
            }
        )
    return {
        "on_date": variant_day,
        "activations": [scenarios_row.reference for scenarios_row in covering],
        "speed_cap_kmh": cap,
        "extra_minutes_per_leg": extra_per_leg,
        "services": variant_services,
        "services_total": len(variant_services),
        "worst_final_delay_minutes": max(
            (
                records.as_int(scenarios_entry["final_delay_minutes"])
                for scenarios_entry in variant_services
            ),
            default=0,
        ),
        "partial": any(
            scenarios_entry["verdict"] == "severe" for scenarios_entry in variant_services
        ),
    }


def treatment_proposal(store: Store, on_date: str) -> values.Report:
    """Proposed treatment runs for gap sections, crewed on paper.

    For every section the treatment gap names, a run is proposed in
    the small hours of the next day with the first available powered
    unit and a driver qualified for both ends. A section with no
    unit or no qualified driver is named unproposable rather than
    silently dropped, so the roster problem is visible.
    """
    proposal_day = values.parse_date(on_date, field="on")
    run_day = (proposal_day + timedelta(days=1)).isoformat()
    scenarios_gap = treatment_gap(store, proposal_day.isoformat())
    gap_sections = scenarios_gap["gap_sections"]
    labels = [str(label) for label in gap_sections] if isinstance(gap_sections, list) else []
    scenarios_units = [
        scenarios_unit
        for scenarios_unit in stock.list_units(store)
        if scenarios_unit.kind in ("locomotive", "dmu", "emu")
        and scenarios_unit.status == "available"
    ]
    drivers = [
        scenarios_member
        for scenarios_member in crew.list_members(store)
        if scenarios_member.role == "driver"
    ]
    proposals: list[values.Report] = []
    used_units: set[str] = set()
    used_drivers: set[str] = set()
    for label in labels:
        from_code, to_code = label.split("-", 1)
        scenarios_unit = next(
            (candidate for candidate in scenarios_units if candidate.code not in used_units), None
        )
        driver = next(
            (
                candidate
                for candidate in drivers
                if candidate.code not in used_drivers
                and from_code in candidate.qualifications
                and to_code in candidate.qualifications
            ),
            None,
        )
        if scenarios_unit is not None:
            used_units.add(scenarios_unit.code)
        if driver is not None:
            used_drivers.add(driver.code)
        proposals.append(
            {
                "section": label,
                "kind": "railhead_treatment",
                "run_on": run_day,
                "window": values.clock_window(4 * 60, 6 * 60),
                "unit": scenarios_unit.code if scenarios_unit else None,
                "driver": driver.code if driver else None,
                "proposable": scenarios_unit is not None and driver is not None,
                "blocked_by": (
                    None
                    if scenarios_unit is not None and driver is not None
                    else "no available powered unit"
                    if scenarios_unit is None
                    else "no driver qualified for both ends"
                ),
            }
        )
    return {
        "on_date": proposal_day.isoformat(),
        "run_on": run_day,
        "proposals": proposals,
        "proposals_total": len(proposals),
        "proposable": sum(1 for scenarios_entry in proposals if scenarios_entry["proposable"]),
        "unproposable": [
            scenarios_entry["section"]
            for scenarios_entry in proposals
            if not scenarios_entry["proposable"]
        ],
        "partial": any(not scenarios_entry["proposable"] for scenarios_entry in proposals),
    }


def alert_digest(store: Store, on_date: str) -> values.Report:
    """Passenger-facing weather alerts for the day, worst first.

    Critical readings, closures and restrictions in force become
    alert lines a passenger information system can publish verbatim:
    phenomenon, place, window and what it means for trains. Minor
    weather with no restriction stays out of the digest.
    """
    digest_day = values.judged_day(on_date)
    scenarios_alerts: list[values.Report] = []
    for scenarios_reading in weather.list_readings(store, status="active", on_date=digest_day):
        judged = scenarios_reading.assessment
        if (
            scenarios_reading.severity != "critical"
            and judged.limit_kmh is None
            and not judged.closure
        ):
            continue
        scenarios_alerts.append(
            {
                "level": "closure" if judged.closure else scenarios_reading.severity,
                "phenomenon": scenarios_reading.phenomenon,
                "place": scenarios_reading.place,
                "window": values.clock_window(
                    scenarios_reading.start_min, scenarios_reading.end_min
                ),
                "message": (
                    f"{scenarios_reading.phenomenon} at {scenarios_reading.place}: "
                    + (
                        "line closed"
                        if judged.closure
                        else f"trains limited to {judged.limit_kmh} km/h"
                        if judged.limit_kmh is not None
                        else "delays possible"
                    )
                ),
                "reading": scenarios_reading.reference,
            }
        )
    for scenarios_row in restrictions.list_restrictions(store, status="active"):
        if not scenarios_row.in_force(digest_day, 12 * 60):
            continue
        scenarios_alerts.append(
            {
                "level": "closure" if scenarios_row.kind == "closure" else "restriction",
                "phenomenon": scenarios_row.phenomenon,
                "place": scenarios_row.section,
                "window": values.clock_window(scenarios_row.imposed_min, scenarios_row.expires_min),
                "message": (
                    f"{scenarios_row.section} closed for "
                    f"{scenarios_row.phenomenon}: {scenarios_row.reason}"
                    if scenarios_row.kind == "closure"
                    else f"{scenarios_row.section} limited to "
                    f"{scenarios_row.limit_kmh} km/h: {scenarios_row.reason}"
                ),
                "reading": scenarios_row.reading_reference,
            }
        )
    level_rank = {"closure": 0, "critical": 1, "restriction": 2, "major": 3, "minor": 4}
    scenarios_alerts.sort(
        key=lambda entry: (level_rank.get(str(entry["level"]), 9), str(entry["place"]))
    )
    return {
        "on_date": digest_day,
        "alerts": scenarios_alerts,
        "alerts_total": len(scenarios_alerts),
        "closures": sum(
            1 for scenarios_entry in scenarios_alerts if scenarios_entry["level"] == "closure"
        ),
        "partial": any(
            scenarios_entry["level"] == "closure" for scenarios_entry in scenarios_alerts
        ),
    }


def station_digest(store: Store, on_date: str) -> values.Report:
    """Weather by station: readings, touching restrictions, alerts.

    Station staff ask a narrower question than control: what is
    happening at my station today? Each station collects the active
    readings pinned to it, the restrictions on sections touching it,
    and the alert lines naming it, worst station first.
    """
    digest_day = values.judged_day(on_date)
    active = weather.list_readings(store, status="active", on_date=digest_day)
    scenarios_in_force = [
        scenarios_row
        for scenarios_row in restrictions.list_restrictions(store, status="active")
        if scenarios_row.in_force(digest_day, 12 * 60)
    ]
    scenarios_digest = alert_digest(store, digest_day)
    alert_rows = scenarios_digest["alerts"]
    scenarios_alerts = alert_rows if isinstance(alert_rows, list) else []
    station_entries: list[values.Report] = []
    for station in network.list_stations(store):
        station_readings = [
            scenarios_row for scenarios_row in active if scenarios_row.station_code == station.code
        ]
        touching = [
            scenarios_row
            for scenarios_row in scenarios_in_force
            if station.code in scenarios_row.section.split("-")
        ]
        station_alerts = [
            scenarios_entry
            for scenarios_entry in scenarios_alerts
            if isinstance(scenarios_entry, dict) and scenarios_entry.get("place") == station.code
        ]
        critical = [
            scenarios_row
            for scenarios_row in station_readings
            if scenarios_row.severity == "critical"
        ]
        station_entries.append(
            {
                "station": station.code,
                "name": station.name,
                "active_readings": len(station_readings),
                "critical_readings": [scenarios_row.reference for scenarios_row in critical],
                "phenomena": sorted(
                    {scenarios_row.phenomenon for scenarios_row in station_readings}
                ),
                "restrictions_touching": [scenarios_row.reference for scenarios_row in touching],
                "closures_touching": [
                    scenarios_row.reference
                    for scenarios_row in touching
                    if scenarios_row.kind == "closure"
                ],
                "alerts": len(station_alerts),
                "partial": bool(
                    critical or any(scenarios_row.kind == "closure" for scenarios_row in touching)
                ),
            }
        )
    station_entries.sort(
        key=lambda entry: (
            -len(entry["closures_touching"]),  # type: ignore[arg-type]
            -len(entry["critical_readings"]),  # type: ignore[arg-type]
            str(entry["station"]),
        )
    )
    return {
        "on_date": digest_day,
        "stations": station_entries,
        "stations_total": len(station_entries),
        "stations_partial": sum(
            1 for scenarios_entry in station_entries if scenarios_entry["partial"]
        ),
        "partial": any(scenarios_entry["partial"] for scenarios_entry in station_entries),
    }
