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

from railora import accessibility, assistance, facilities, journeys, network, timetable, values
from railora.errors import ValidationError
from railora.store import Store


def audit_state(audit: accessibility.AccessibilityAudit | None, on_date: date) -> str:
    """One word for an audit as of a day: none, expired, or its outcome."""
    if audit is None:
        return "none"
    if audit.expires_on < on_date.isoformat():
        return "expired"
    return audit.outcome


def station_verdict(store: Store, station_code: str, on_date: date) -> dict[str, object]:
    """Blockers and warnings for step-free travel through one station now."""
    station = network.get_station(store, station_code)
    profile = accessibility.profile_for(store, station.code)
    access = facilities.station_accessibility(store, station.code)
    state = audit_state(accessibility.active_audit(store, station.code), on_date)
    open_outages = accessibility.list_outages(store, station_code=station.code, status="open")
    route = profile.step_free_route if profile else None
    # A full profile route that depends on recorded lifts/ramps gaps the
    # same way an advertised station does when none of them is open; a
    # level-access station with no such facility recorded does not.
    recorded = [
        item
        for item in cast("list[dict[str, object]]", access["facilities"])
        if item["kind"] in facilities.STEP_FREE_KINDS
    ]
    gap = bool(access["access_gap"]) or (
        route == "full" and bool(recorded) and not access["open_step_free_facilities"]
    )
    blockers: list[str] = []
    warnings: list[str] = []
    if route == "none":
        blockers.append(f"{station.code} has no step-free route")
    elif route == "partial":
        warnings.append(f"{station.code} step-free route is only partial")
    elif route is None:
        if station.step_free:
            warnings.append(f"{station.code} has no accessibility profile")
        else:
            blockers.append(f"{station.code} is not advertised step-free")
    if gap:
        blockers.append(f"{station.code} has no open lift or ramp")
    if profile is not None and route == "full" and not station.step_free:
        warnings.append(f"{station.code} profile is full but station is not advertised step-free")
    if profile is not None and route != "full" and station.step_free:
        warnings.append(f"{station.code} is advertised step-free but profile route is {route}")
    for outage in open_outages:
        message = (
            f"{station.code} {outage.facility_kind} {outage.facility_code} "
            f"outage {outage.reference}"
        )
        if outage.facility_kind in facilities.STEP_FREE_KINDS and gap:
            blockers.append(message)
        else:
            warnings.append(message)
    if state in ("none", "expired", "conditional"):
        warnings.append(f"{station.code} accessibility audit is {state}")
    elif state == "fail":
        blockers.append(f"{station.code} accessibility audit failed")
    step_free_now = not gap and (route == "full" or (route is None and station.step_free))
    return {
        "station": station.code,
        "advertised_step_free": station.step_free,
        "profile_route": route,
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
) -> dict[str, object]:
    """The full accessibility picture for one station as of a day."""
    day = values.parse_date(on_date, field="date") if on_date else date.today()
    station = network.get_station(store, station_code)
    profile = accessibility.profile_for(store, station.code)
    audit = accessibility.active_audit(store, station.code)
    verdict = station_verdict(store, station.code, day)
    return {
        "station": station.code,
        "name": station.name,
        "on_date": day.isoformat(),
        "advertised_step_free": station.step_free,
        "profile": profile.to_dict() if profile else None,
        "audit": audit.to_dict() if audit else None,
        "audit_state": verdict["audit_state"],
        "step_free_now": verdict["step_free_now"],
        "access_gap": verdict["access_gap"],
        "open_outages": verdict["open_outages"],
        "facilities": facilities.station_accessibility(store, station.code),
        "blockers": verdict["blockers"],
        "warnings": verdict["warnings"],
        "partial": bool(verdict["blockers"]),
    }


def _staffing_warning(verdict: dict[str, object], minute: int, role: str) -> str | None:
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
    origin: str,
    destination: str,
    service_date: str,
    *,
    earliest_min: int = 0,
    min_connection_min: int = journeys.DEFAULT_MIN_CONNECTION_MIN,
) -> dict[str, object]:
    """Planned itineraries judged for step-free feasibility station by station.

    An itinerary is not feasible when any station it touches -- origin,
    interchange or destination -- carries a blocker; warnings (partial
    route, stale audit, unstaffed at the travel minute) leave it
    feasible with warnings rather than silently clean.
    """
    day = values.parse_date(service_date, field="date")
    plan = journeys.plan_journey(
        store,
        origin,
        destination,
        day.isoformat(),
        earliest_min=earliest_min,
        min_connection_min=min_connection_min,
    )
    verdicts: dict[str, dict[str, object]] = {}

    def verdict_for(code: str) -> dict[str, object]:
        if code not in verdicts:
            verdicts[code] = station_verdict(store, code, day)
        return verdicts[code]

    annotated: list[dict[str, object]] = []
    planned = cast("list[dict[str, object]]", plan["itineraries"])
    for itinerary in planned:
        legs = cast("list[dict[str, str]]", itinerary["legs"])
        # Staffing is judged on the leg clocks the planner formatted.
        stops: list[tuple[str, int, str]] = [
            (legs[0]["origin"], _clock_min(legs[0]["departure"]), "departure"),
            (legs[-1]["destination"], _clock_min(legs[-1]["arrival"]), "arrival"),
        ]
        if len(legs) > 1:
            stops.insert(1, (legs[0]["destination"], _clock_min(legs[0]["arrival"]), "interchange"))
        blockers: list[str] = []
        warnings: list[str] = []
        for code, minute, role in stops:
            verdict = verdict_for(code)
            blockers.extend(cast("list[str]", verdict["blockers"]))
            warnings.extend(cast("list[str]", verdict["warnings"]))
            staffing = _staffing_warning(verdict, minute, role)
            if staffing:
                warnings.append(staffing)
        outcome = (
            "not_feasible" if blockers else "feasible_with_warnings" if warnings else "feasible"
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


def _lead_bucket(lead_days: int) -> str:
    if lead_days <= 0:
        return "same_day"
    if lead_days == 1:
        return "one_day"
    if lead_days < 7:
        return "two_to_six_days"
    return "week_plus"


def assistance_sla(store: Store, from_date: str, to_date: str) -> dict[str, object]:
    """Lead time, fulfilment and missed-assistance money over a range."""
    start, end = values.parse_date_range(from_date, to_date)
    bookings = [
        booking
        for booking in assistance.list_bookings(store)
        if start.isoformat() <= booking.service_date <= end.isoformat()
    ]
    statuses = Counter(booking.status for booking in bookings)
    leads = [
        (date.fromisoformat(booking.service_date) - date.fromisoformat(booking.requested_on)).days
        for booking in bookings
        if booking.status != "cancelled"
    ]
    buckets = Counter(_lead_bucket(lead) for lead in leads)
    settled = statuses["completed"] + statuses["missed"] + statuses["no_show"]
    by_station: dict[str, Counter[str]] = {}
    for booking in bookings:
        by_station.setdefault(booking.from_station, Counter())[booking.status] += 1
    money = {
        status: sum(
            booking.compensation_cents
            for booking in bookings
            if booking.compensation_status == status
        )
        for status in ("due", "paid", "waived")
    }
    return {
        **values.range_entry(start, end),
        "bookings": len(bookings),
        "by_status": dict(sorted(statuses.items())),
        "lead_time_buckets": {
            bucket: buckets[bucket]
            for bucket in ("same_day", "one_day", "two_to_six_days", "week_plus")
        },
        "booked_in_advance_percent": (
            round(100 * sum(1 for lead in leads if lead >= 1) / len(leads), 1) if leads else 0.0
        ),
        "fulfilment_percent": (round(100 * statuses["completed"] / settled, 1) if settled else 0.0),
        "missed": statuses["missed"],
        "unconfirmed": statuses["requested"],
        "compensation_due_cents": money["due"],
        "compensation_paid_cents": money["paid"],
        "compensation_waived_cents": money["waived"],
        "by_station": [
            {"station": station, **dict(sorted(counts.items()))}
            for station, counts in sorted(by_station.items())
        ],
        "partial": bool(statuses["missed"] or money["due"]),
    }


def _compliance_entry(store: Store, station_code: str, day: date) -> dict[str, object]:
    verdict = station_verdict(store, station_code, day)
    profile = accessibility.profile_for(store, station_code)
    reasons = cast("list[str]", verdict["blockers"]) + cast("list[str]", verdict["warnings"])
    if profile is not None:
        for flag, label in (
            (profile.tactile_paving, "tactile paving"),
            (profile.hearing_loops, "hearing loops"),
            (profile.accessible_toilets, "accessible toilets"),
        ):
            if not flag:
                reasons.append(f"{station_code} has no {label}")
    level = "non_compliant" if verdict["blockers"] else "attention" if reasons else "compliant"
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
) -> dict[str, object]:
    """Accessibility compliance by station, or along one service's route."""
    day = values.parse_date(on_date, field="date")
    if bool(service_code) != bool(service_date):
        raise ValidationError("route compliance needs both a service and its date")
    if service_code and service_date:
        service = timetable.get_service(store, service_code, service_date)
        codes = [stop.station_code for stop in service.stops]
        route: dict[str, object] | None = {
            "service": service.code,
            "date": service.service_date,
            "stations": codes,
        }
    else:
        codes = (
            [network.require_station_code(store, station_code)]
            if station_code
            else [station.code for station in network.list_stations(store)]
        )
        route = None
    entries = [_compliance_entry(store, code, day) for code in codes]
    levels = Counter(str(entry["level"]) for entry in entries)
    report: dict[str, object] = {
        "on_date": day.isoformat(),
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
