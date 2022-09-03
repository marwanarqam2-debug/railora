"""Crew coverage gaps, candidate ranking and gap filling.

Readiness answers for one service; coverage answers for a planning
horizon. A gap is a required role with nobody rostered on a draft or
published service. Candidates for a gap are every member of that role,
assessed with exactly the rules a direct assignment would apply --
qualification for every stop, unavailability, duty length, weekly cap,
overlap and rest -- so a ranked candidate can never be someone the
roster would then refuse. Eligible candidates rank by home station at
the service origin first, then lightest week, then widest rest margin:
the planner sees the least disruptive fill first, and ineligible
members stay visible with the reason they cannot take the duty.
"""

from __future__ import annotations

from datetime import date

from railora import crew, stock, timetable, values
from railora.errors import ConflictError, RailoraError, ValidationError
from railora.store import Store

_COVERABLE = ("draft", "published")


def missing_roles(store: Store, service: timetable.Service) -> list[str]:
    """Required roles with nobody rostered, in requirement order."""
    present = {member.role for member in crew.roster_for(store, service)}
    return [
        role for role in crew.REQUIRED_ROLES.get(service.kind, ("driver",)) if role not in present
    ]


def _weekly_minutes(store: Store, member: crew.CrewMember, service: timetable.Service) -> int:
    week = crew.week_key(date.fromisoformat(service.service_date))
    total = 0
    for other, window in crew.duties_for(store, member):
        if crew.week_key(date.fromisoformat(other.service_date)) == week:
            total += window[1] - window[0]
    return total


def _rest_margin(store: Store, member: crew.CrewMember, service: timetable.Service) -> int | None:
    """Minutes of rest to the nearest other duty, or None with no duties."""
    window = stock.service_window(service)
    if window is None:
        return None
    gaps = [
        max(window[0] - other_window[1], other_window[0] - window[1])
        for other, other_window in crew.duties_for(store, member)
        if other.id != service.id
    ]
    return min(gaps) if gaps else None


def _assess(store: Store, service: timetable.Service, member: crew.CrewMember) -> dict[str, object]:
    rostered = {item.code for item in crew.roster_for(store, service)}
    reason: str | None = None
    message: str | None = None
    if member.code in rostered:
        reason, message = "crew_already_rostered", f"{member.code} is already rostered"
    else:
        try:
            crew.check_assignable(store, service, member)
        except RailoraError as exc:
            reason, message = exc.code, str(exc)
    weekly = _weekly_minutes(store, member, service)
    margin = _rest_margin(store, member, service)
    return {
        "crew": member.code,
        "name": member.name,
        "role": member.role,
        "home_station": member.home_station,
        "home_at_origin": member.home_station == service.origin,
        "eligible": reason is None,
        "reason": reason,
        "reason_message": message,
        "weekly_minutes": weekly,
        "weekly_remaining_min": crew.MAX_WEEKLY_MIN - weekly,
        "rest_margin_min": margin,
        "qualifications": list(member.qualifications),
        "_rank": (
            reason is not None,
            member.home_station != service.origin,
            weekly,
            -(margin if margin is not None else 10**9),
            member.code,
        ),
    }


def _ranked(store: Store, service: timetable.Service, role: str) -> list[dict[str, object]]:
    assessed = [_assess(store, service, member) for member in crew.list_members(store, role=role)]
    assessed.sort(key=lambda item: item["_rank"])  # type: ignore[arg-type,return-value]
    for item in assessed:
        del item["_rank"]
    return assessed


def _gap_role(service: timetable.Service, role: str) -> str:
    wanted = values.require_choice(role, crew.CREW_ROLES, field="role")
    required = crew.REQUIRED_ROLES.get(service.kind, ("driver",))
    if wanted not in required:
        raise ValidationError(
            f"a {service.kind} service does not require a {wanted}",
            code="coverage_role_not_required",
        )
    return wanted


def _require_gap(
    store: Store, service_code: str, service_date: str, role: str
) -> tuple[timetable.Service, str]:
    service = timetable.get_service(store, service_code, service_date)
    wanted = _gap_role(service, role)
    if wanted not in missing_roles(store, service):
        raise ConflictError(
            f"{service.ref} already has a {wanted} rostered", code="role_already_covered"
        )
    return service, wanted


def candidates(store: Store, service_code: str, service_date: str, role: str) -> dict[str, object]:
    """Ranked members for one missing role, eligible first."""
    service, wanted = _require_gap(store, service_code, service_date, role)
    ranked = _ranked(store, service, wanted)
    return {
        **service.summary_fields(),
        "role": wanted,
        "candidates": ranked,
        "eligible": sum(1 for item in ranked if item["eligible"]),
    }


def _scan_gaps(
    store: Store, from_date: str, to_date: str
) -> tuple[date, date, int, list[tuple[timetable.Service, list[str]]]]:
    """Coverable services in range and those with missing roles."""
    start, end = values.parse_date_range(from_date, to_date, max_days=366)
    services = 0
    uncovered: list[tuple[timetable.Service, list[str]]] = []
    for service in timetable.list_services(store):
        if service.status not in _COVERABLE:
            continue
        if not start.isoformat() <= service.service_date <= end.isoformat():
            continue
        services += 1
        missing = missing_roles(store, service)
        if missing:
            uncovered.append((service, missing))
    return start, end, services, uncovered


def coverage_gaps(store: Store, from_date: str, to_date: str) -> dict[str, object]:
    """Uncovered required roles on draft/published services in a range."""
    start, end, services, uncovered = _scan_gaps(store, from_date, to_date)
    gaps: list[dict[str, object]] = []
    by_role: dict[str, int] = {}
    for service, missing in uncovered:
        roles = []
        for role in missing:
            by_role[role] = by_role.get(role, 0) + 1
            ranked = _ranked(store, service, role)
            roles.append(
                {
                    "role": role,
                    "eligible_candidates": sum(1 for item in ranked if item["eligible"]),
                    "best_candidate": next(
                        (item["crew"] for item in ranked if item["eligible"]), None
                    ),
                }
            )
        gaps.append({**service.summary_fields(), "missing_roles": roles})
    return {
        **values.range_fields(start, end),
        "services": services,
        "uncovered_services": len(gaps),
        "gaps": sum(by_role.values()),
        "gaps_by_role": by_role,
        "partial": bool(gaps),
        "entries": gaps,
    }


def fill_gap(
    store: Store,
    actor: str | None,
    service_code: str,
    service_date: str,
    role: str,
    *,
    crew_code: str | None = None,
) -> dict[str, object]:
    """Roster one member into a missing role, best candidate by default.

    A named member must hold the missing role; an unnamed fill takes
    the top-ranked eligible candidate. Either way the assignment goes
    through the ordinary rostering rules, never around them.
    """
    service, wanted = _require_gap(store, service_code, service_date, role)
    if crew_code is not None:
        member = crew.get_member(store, crew_code)
        if member.role != wanted:
            raise ValidationError(
                f"{member.code} is a {member.role}, not a {wanted}",
                code="coverage_role_mismatch",
            )
        chosen = member.code
    else:
        ranked = _ranked(store, service, wanted)
        best = next((item for item in ranked if item["eligible"]), None)
        if best is None:
            raise ConflictError(
                f"no eligible {wanted} can cover {service.ref}", code="no_eligible_crew"
            )
        chosen = str(best["crew"])
    roster = crew.assign_crew(store, actor, service_code, service_date, chosen)
    refreshed = timetable.get_service(store, service_code, service_date)
    return {
        **service.identity_fields(),
        "role": wanted,
        "assigned": chosen,
        "roster": [member.code for member in roster],
        "remaining_missing_roles": missing_roles(store, refreshed),
    }


def auto_fill(store: Store, actor: str | None, from_date: str, to_date: str) -> dict[str, object]:
    """Fill every gap in a range with the best candidate at that moment.

    Gaps are taken in service order and candidates re-ranked after each
    assignment, so one member is never promised to two duties the rest
    rules would then refuse. Gaps nobody eligible can cover are reported
    with their reason rather than silently skipped.
    """
    start, end, _services, uncovered = _scan_gaps(store, from_date, to_date)
    filled: list[dict[str, object]] = []
    unfilled: list[dict[str, object]] = []
    for service, missing in uncovered:
        for role in missing:
            outcome: dict[str, object] = {**service.identity_fields(), "role": role}
            try:
                result = fill_gap(store, actor, service.code, service.service_date, role)
            except RailoraError as exc:
                unfilled.append({**outcome, "reason": exc.code, "reason_message": str(exc)})
            else:
                filled.append({**outcome, "assigned": result["assigned"]})
    return {
        **values.range_fields(start, end),
        "filled": filled,
        "filled_count": len(filled),
        "unfilled": unfilled,
        "unfilled_count": len(unfilled),
        "partial": bool(unfilled),
    }
