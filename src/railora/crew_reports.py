"""Crew duty reporting and service readiness.

Split from :mod:`railora.crew` at the reporting seam: rostering rules
and absence records live there, while the derived views over them --
duty/rest/weekly totals for one member, and whether stock plus crew
make a service operable -- live here. Readiness is derived from the
formation and roster every time, never stored as a flag that could
drift from what it summarises.
"""

from __future__ import annotations

from datetime import date

from railora import crew, defects, stock, timetable
from railora.store import Store
from railora.values import format_clock, parse_date_range, range_fields


def duty_report(store: Store, crew_code: str, from_date: str, to_date: str) -> dict[str, object]:
    """Duties, rest gaps and weekly totals for one member over a range."""
    member = crew.get_member(store, crew_code)
    start, end = parse_date_range(from_date, to_date)
    duties = sorted(crew.duties_for(store, member), key=lambda item: item[1][0])
    entries: list[dict[str, object]] = []
    weekly: dict[str, int] = {}
    previous_end: int | None = None
    total = 0
    longest = 0
    for service, (window_start, window_end) in duties:
        rest_before = window_start - previous_end if previous_end is not None else None
        previous_end = window_end
        day = date.fromisoformat(service.service_date)
        if not start <= day <= end:
            continue
        minutes = window_end - window_start
        total += minutes
        longest = max(longest, minutes)
        iso_year, iso_week = crew.week_key(day)
        week = f"{iso_year}-W{iso_week:02d}"
        weekly[week] = weekly.get(week, 0) + minutes
        entries.append(
            {
                "service": service.code,
                "date": service.service_date,
                "starts": format_clock(service.stops[0].start_min),
                "ends": format_clock(service.stops[-1].end_min),
                "minutes": minutes,
                "rest_before_min": rest_before,
                "rest_ok": rest_before is None or rest_before >= crew.MIN_REST_MIN,
            }
        )
    return {
        "crew": member.code,
        "role": member.role,
        **range_fields(start, end),
        "duties": entries,
        "duty_count": len(entries),
        "total_minutes": total,
        "longest_duty_min": longest,
        "weekly_minutes": weekly,
        "max_weekly_min": crew.MAX_WEEKLY_MIN,
        "min_rest_min": crew.MIN_REST_MIN,
        "unavailability": [
            item.to_dict()
            for item in crew.list_unavailability(store, crew_code=member.code)
            if crew.overlaps_range(item, start.isoformat(), end.isoformat())
        ],
    }


def readiness(store: Store, service: timetable.Service) -> dict[str, object]:
    """Whether stock and crew make this service operable, and what is missing."""
    units = stock.formation(store, service)
    members = crew.roster_for(store, service)
    missing: list[str] = []
    if not any(unit.kind in ("locomotive", "dmu", "emu") for unit in units):
        missing.append("powered unit")
    present_roles = {member.role for member in members}
    for role in crew.REQUIRED_ROLES.get(service.kind, ("driver",)):
        if role not in present_roles:
            missing.append(role)
    warnings = stock.maintenance_warnings(store, service)
    missing.extend(f"maintenance due: {warning['unit']}" for warning in warnings)
    open_defects = defects.open_defects_for_service(store, service)
    missing.extend(
        f"open {item['severity']} defect: {item['unit']}"
        for item in open_defects
        if item["severity"] in defects.BLOCKING_SEVERITIES
    )
    return {
        "service": service.code,
        "date": service.service_date,
        "ready": not missing,
        "missing": missing,
        "units": [unit.code for unit in units],
        "seats": stock.formation_seats(store, service),
        "crew": [member.code for member in members],
        "maintenance_warnings": warnings,
        "open_defects": open_defects,
    }
