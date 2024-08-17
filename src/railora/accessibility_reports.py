"""Derived accessibility answers: verdicts, journeys, SLA, compliance.

The core module records profiles, audits and outages; this one derives
what they mean. A station verdict separates blockers (no step-free
route, no open lift or ramp, a failed audit) from warnings (partial
route, stale audit, an escalator outage) so a step-free journey check
can refuse the first and merely flag the second. The assistance SLA
report measures lead time and fulfilment from the bookings themselves,
with missed assistance and its compensation stated beside completed
work, and compliance rolls every station -- or one service's stops --
up to compliant, attention or non-compliant with reasons named.
"""

from __future__ import annotations

from collections import Counter
from datetime import date
from typing import cast

from railora import (
    accessibility,
    accessibility_outages,
    assistance_reports,
    facilities,
    journeys,
    network,
    timetable,
    values,
)
from railora.errors import ValidationError
from railora.store import Store


def audit_state(audit: accessibility.AccessibilityAudit | None, on_date: date) -> str:
    """One word for an audit as of a day: none, expired, or its outcome."""
    if audit is None:
        return "none"
    if audit.expires_on < on_date.isoformat():
        return "expired"
    return audit.outcome


def station_verdict(store: Store, station_code: str, on_date: date) -> values.Report:
    """Blockers and warnings for step-free travel through one station now."""
    verdict_station = network.get_station(store, station_code)
    profile = accessibility.profile_for(store, verdict_station.code)
    access = facilities.station_accessibility(store, verdict_station.code)
    state = audit_state(
        accessibility.active_audit(store, verdict_station.code), on_date
    )
    open_outages = accessibility_outages.list_outages(
        store, station_code=verdict_station.code, status="open"
    )
    route = profile.step_free_route if profile else None
    # A full profile route that depends on recorded lifts/ramps gaps the
    # same way an advertised station does when none of them is open; a
    # level-access station with no such facility recorded does not.
    recorded = [
        item
        for item in cast("list[values.Report]", access["facilities"])
        if item["kind"] in facilities.STEP_FREE_KINDS
    ]
    gap = bool(access["access_gap"]) or (
        route == "full" and bool(recorded) and not access["open_step_free_facilities"]
    )
    blockers: list[str] = []
    warnings: list[str] = []
    if route == "none":
        blockers.append(f"{verdict_station.code} has no step-free route")
    elif route == "partial":
        warnings.append(f"{verdict_station.code} step-free route is only partial")
    elif route is None:
        if verdict_station.step_free:
            warnings.append(f"{verdict_station.code} has no accessibility profile")
        else:
            blockers.append(f"{verdict_station.code} is not advertised step-free")
    if gap:
        blockers.append(f"{verdict_station.code} has no open lift or ramp")
    if profile is not None and route == "full" and not verdict_station.step_free:
        warnings.append(
            f"{verdict_station.code} profile is full but station is not advertised step-free"
        )
    if profile is not None and route != "full" and verdict_station.step_free:
        warnings.append(
            f"{verdict_station.code} is advertised step-free but profile route is {route}"
        )
    for outage in open_outages:
        message = (
            f"{verdict_station.code} {outage.facility_kind} {outage.facility_code} "
            f"outage {outage.reference}"
        )
        if outage.facility_kind in facilities.STEP_FREE_KINDS and gap:
            blockers.append(message)
        else:
            warnings.append(message)
    if state in ("none", "expired", "conditional"):
        warnings.append(f"{verdict_station.code} accessibility audit is {state}")
    elif state == "fail":
        blockers.append(f"{verdict_station.code} accessibility audit failed")
    step_free_now = not gap and (
        route == "full" or (route is None and verdict_station.step_free)
    )
    return {
        "station": verdict_station.code,
        "advertised_step_free": verdict_station.step_free,
        "profile_route": route,
        "profile": profile.to_dict() if profile else None,
        "step_free_now": step_free_now,
        "access_gap": gap,
        "audit_state": state,
        "open_outages": [outage.to_dict() for outage in open_outages],
        "staffed_from_min": profile.staffed_from_min if profile else None,
        "staffed_to_min": profile.staffed_to_min if profile else None,
        "blockers": blockers,
        "warnings": warnings,
    }


def station_profile(
    store: Store, station_code: str, *, on_date: str | None = None
) -> values.Report:
    """The full accessibility picture for one station as of a day."""
    day = values.date_or_today(on_date, field="date")
    profile_station = network.get_station(store, station_code)
    audit = accessibility.active_audit(store, profile_station.code)
    verdict = station_verdict(store, profile_station.code, day)
    shared = (
        "station",
        "advertised_step_free",
        "profile",
        "audit_state",
        "step_free_now",
        "access_gap",
        "open_outages",
        "blockers",
        "warnings",
    )
    return {
        **{key: verdict[key] for key in shared},
        "name": profile_station.name,
        "on_date": day.isoformat(),
        "audit": audit.to_dict() if audit else None,
        "facilities": facilities.station_accessibility(store, profile_station.code),
        "partial": bool(verdict["blockers"]),
    }


def _staffing_warning(verdict: values.Report, minute: int, role: str) -> str | None:
    staffed_from = verdict["staffed_from_min"]
    staffed_to = verdict["staffed_to_min"]
    if not isinstance(staffed_from, int) or not isinstance(staffed_to, int):
        return f"{verdict['station']} staffing hours unknown at {role}"
    clock = minute % 1440
    if staffed_from <= clock < staffed_to:
        return None
    return f"{verdict['station']} is unstaffed at {role} ({values.format_clock(clock)})"


def _clock_min(formatted: str) -> int:
    return values.parse_clock(formatted.removesuffix("+1d"))


def step_free_journey(
    store: Store,
    origin_code: str,
    destination_code: str,
    on_date: str,
    *,
    earliest_min: int = 0,
    min_connection_min: int = journeys.DEFAULT_MIN_CONNECTION_MIN,
) -> values.Report:
    """Planned itineraries judged for step-free feasibility station by station.

    An itinerary is not feasible when any station it touches -- origin,
    interchange or destination -- carries a blocker; warnings (partial
    route, stale audit, unstaffed at the travel minute) leave it
    feasible with warnings rather than silently clean.
    """
    step_day = values.parse_date(on_date, field="date")
    plan = journeys.plan_journey(
        store,
        origin_code,
        destination_code,
        step_day.isoformat(),
        earliest_min=earliest_min,
        min_connection_min=min_connection_min,
    )
    verdicts: dict[str, values.Report] = {}

    def verdict_for(code: str) -> values.Report:
        if code not in verdicts:
            verdicts[code] = station_verdict(store, code, step_day)
        return verdicts[code]

    annotated: list[values.Report] = []
    planned = cast("list[values.Report]", plan["itineraries"])
    for itinerary in planned:
        legs = cast("list[dict[str, str]]", itinerary["legs"])
        # Staffing is judged on the leg clocks the planner formatted.
        stops: list[tuple[str, int, str]] = [
            (legs[0]["origin"], _clock_min(legs[0]["departure"]), "departure"),
            (legs[-1]["destination"], _clock_min(legs[-1]["arrival"]), "arrival"),
        ]
        if len(legs) > 1:
            stops.insert(
                1,
                (legs[0]["destination"], _clock_min(legs[0]["arrival"]), "interchange"),
            )
        blockers, warnings = [], []
        for code, minute, role in stops:
            verdict = verdict_for(code)
            blockers.extend(cast("list[str]", verdict["blockers"]))
            warnings.extend(cast("list[str]", verdict["warnings"]))
            staffing = _staffing_warning(verdict, minute, role)
            if staffing:
                warnings.append(staffing)
        outcome = (
            "not_feasible"
            if blockers
            else "feasible_with_warnings"
            if warnings
            else "feasible"
        )
        annotated.append(
            {
                **itinerary,
                "step_free": outcome,
                "stations_checked": [code for code, _minute, _role in stops],
                "blockers": sorted(set(blockers)),
                "warnings": sorted(set(warnings)),
            }
        )
    feasible = sum(1 for item in annotated if item["step_free"] != "not_feasible")
    return {
        "origin": plan["origin"],
        "destination": plan["destination"],
        "date": plan["date"],
        "itineraries": annotated,
        "feasible": feasible,
        "partial": feasible == 0,
    }

    # The SLA view is the assistance report itself: one computation in
    # assistance_reports.py, so report and SLA figures cannot drift apart.


assistance_sla = assistance_reports.assistance_report


def _compliance_entry(store: Store, station_code: str, day: date) -> values.Report:
    verdict = station_verdict(store, station_code, day)
    profile = accessibility.profile_for(store, station_code)
    reasons = cast("list[str]", verdict["blockers"]) + cast(
        "list[str]", verdict["warnings"]
    )
    if profile is not None:
        for flag, label in (
            (profile.tactile_paving, "tactile paving"),
            (profile.hearing_loops, "hearing loops"),
            (profile.accessible_toilets, "accessible toilets"),
        ):
            if not flag:
                reasons.append(f"{station_code} has no {label}")
    level = (
        "non_compliant"
        if verdict["blockers"]
        else "attention"
        if reasons
        else "compliant"
    )
    return {
        "station": station_code,
        "level": level,
        "profile_route": verdict["profile_route"],
        "audit_state": verdict["audit_state"],
        "step_free_now": verdict["step_free_now"],
        "open_outages": len(cast("list[object]", verdict["open_outages"])),
        "reasons": reasons,
    }


def compliance_report(
    store: Store,
    on_date: str,
    *,
    station_code: str | None = None,
    service_code: str | None = None,
    service_date: str | None = None,
) -> values.Report:
    """Accessibility compliance by station, or along one service's route."""
    as_of = values.parse_date(on_date, field="date")
    if bool(service_code) != bool(service_date):
        raise ValidationError("route compliance needs both a service and its date")
    if service_code and service_date:
        compliance_service = timetable.get_service(store, service_code, service_date)
        codes = [stop.station_code for stop in compliance_service.stops]
        route: values.Report | None = {
            "service": compliance_service.code,
            "date": compliance_service.service_date,
            "stations": codes,
        }
    else:
        codes = (
            [network.require_station_code(store, station_code)]
            if station_code
            else [station.code for station in network.list_stations(store)]
        )
        route = None
    entries = [_compliance_entry(store, code, as_of) for code in codes]
    levels = Counter(str(entry["level"]) for entry in entries)
    report: values.Report = {
        "on_date": as_of.isoformat(),
        "stations": entries,
        "compliant": levels["compliant"],
        "attention": levels["attention"],
        "non_compliant": levels["non_compliant"],
        "compliant_percent": (
            round(100 * levels["compliant"] / len(entries), 1) if entries else 0.0
        ),
        "partial": bool(levels["non_compliant"]),
    }
    if route is not None:
        report["route"] = route
    return report
