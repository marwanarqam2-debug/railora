"""Scheduling rules: traversals, conflicts, publishing and validation.

Split from :mod:`railora.timetable` (which owns service/stop records)
because conflict detection is a different concern from record keeping:
it reasons about every published service and approved possession that
shares a platform, a section, or a closure window with the candidate.

Publishing is refused while any conflict stands -- platform clashes,
single-track occupation, same-direction headway, or an approved
engineering possession closing a traversed section. The same checks
back ``validate_service``, which reports every problem at once instead
of failing on the first.

Section lookups are batched: one ``sections_by_pair`` query serves a
whole conflict scan, however many services and legs it examines, so
publishing cost grows with the timetable it checks, not with the
square of it.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from railora import network, timetable
from railora.errors import ConflictError, StateError, Transitions, require_transition
from railora.store import Store
from railora.values import format_clock, require_choice

PLATFORM_BUFFER_MIN = 3
HEADWAY_MIN = 3
_SERVICE_TRANSITIONS: Transitions = {
    "draft": ("published", "cancelled"),
    "published": ("completed", "cancelled"),
    "completed": (),
    "cancelled": (),
}
SectionMap = dict[tuple[str, str], network.Section]


@dataclass(frozen=True)
class Traversal:
    service_code: str
    section_id: int
    from_code: str
    to_code: str
    start_min: int
    end_min: int
    tracks: int
    electrified: bool


def traversals(
    store: Store, service: timetable.Service, sections: SectionMap | None = None
) -> list[Traversal]:
    """Legs of ``service`` that run over a known section, in stop order.

    Callers scanning many services pass one preloaded ``sections`` map;
    a lone caller lets this load the map once for its own legs. Either
    way there is no query per leg.
    """
    leg_sections = network.sections_by_pair(store) if sections is None else sections
    result: list[Traversal] = []
    for previous, current in zip(service.stops, service.stops[1:], strict=False):
        section = leg_sections.get((previous.station_code, current.station_code))
        if section is None or previous.departure_min is None:
            continue
        result.append(
            Traversal(
                service_code=service.code,
                section_id=section.id,
                from_code=previous.station_code,
                to_code=current.station_code,
                start_min=previous.departure_min,
                end_min=current.start_min,
                tracks=section.tracks,
                electrified=section.electrified,
            )
        )
    return result


def overlaps(
    first_start: int, first_end: int, second_start: int, second_end: int, buffer: int
) -> bool:
    return first_start < second_end + buffer and second_start < first_end + buffer


def _platform_clashes(
    service: timetable.Service, other: timetable.Service
) -> list[dict[str, object]]:
    clashes: list[dict[str, object]] = []
    for stop in service.stops:
        for other_stop in other.stops:
            same_platform = (
                stop.station_code == other_stop.station_code
                and stop.platform == other_stop.platform
            )
            if same_platform and overlaps(
                stop.start_min,
                stop.end_min,
                other_stop.start_min,
                other_stop.end_min,
                PLATFORM_BUFFER_MIN,
            ):
                clashes.append(
                    {
                        "kind": "platform",
                        "station": stop.station_code,
                        "platform": stop.platform,
                        "with_service": other.code,
                        "detail": (
                            f"{service.code} and {other.code} both need platform "
                            f"{stop.platform} at {stop.station_code} within "
                            f"{PLATFORM_BUFFER_MIN} minutes"
                        ),
                    }
                )
    return clashes


def _section_clash_reason(mine: Traversal, theirs: Traversal) -> str | None:
    """Why two traversals of one section clash, or None when they coexist."""
    if mine.tracks == 1:
        if overlaps(mine.start_min, mine.end_min, theirs.start_min, theirs.end_min, 0):
            return "single-track section occupied in both directions at once"
        return None
    if mine.from_code == theirs.from_code and overlaps(
        mine.start_min, mine.end_min, theirs.start_min, theirs.end_min, HEADWAY_MIN
    ):
        return f"same-direction headway under {HEADWAY_MIN} minutes"
    return None


def find_conflicts(store: Store, service: timetable.Service) -> list[dict[str, object]]:
    """Conflicts between ``service`` and other published services that day."""
    scan_sections = network.sections_by_pair(store)
    my_legs = traversals(store, service, scan_sections)
    conflicts: list[dict[str, object]] = []
    others = [
        other
        for other in timetable.list_services(
            store, service_date=service.service_date, status="published"
        )
        if other.id != service.id
    ]
    for other in others:
        conflicts.extend(_platform_clashes(service, other))
        for mine in my_legs:
            for theirs in traversals(store, other, scan_sections):
                if mine.section_id != theirs.section_id:
                    continue
                reason = _section_clash_reason(mine, theirs)
                if reason is not None:
                    conflicts.append(
                        {
                            "kind": "section",
                            "section_id": mine.section_id,
                            "from": mine.from_code,
                            "to": mine.to_code,
                            "with_service": other.code,
                            "detail": f"{service.code} and {other.code}: {reason}",
                        }
                    )
    conflicts.extend(possession_conflicts_for(store, service, scan_sections))
    return conflicts


def approved_possessions(store: Store, possession_date: str) -> list[sqlite3.Row]:
    """Approved/active possession rows for one date, earliest first.

    Shared by conflict detection and disruption retime validation so
    the closure window query exists exactly once.
    """
    return store.fetchall(
        "SELECT * FROM possessions WHERE possession_date = ? "
        "AND status IN ('approved', 'active') ORDER BY start_min",
        (possession_date,),
    )


def possession_conflicts_for(
    store: Store, service: timetable.Service, sections: SectionMap | None = None
) -> list[dict[str, object]]:
    """Approved/active possessions closing a section this service traverses."""
    mine = traversals(store, service, sections)
    if not mine:
        return []
    possession_rows = approved_possessions(store, service.service_date)
    conflicts: list[dict[str, object]] = []
    for row in possession_rows:
        for traversal in mine:
            if traversal.section_id != row["section_id"]:
                continue
            if overlaps(
                traversal.start_min,
                traversal.end_min,
                row["start_min"],
                row["end_min"],
                0,
            ):
                conflicts.append(
                    {
                        "kind": "possession",
                        "possession_id": row["id"],
                        "from": traversal.from_code,
                        "to": traversal.to_code,
                        "detail": (
                            f"possession {row['id']} closes "
                            f"{traversal.from_code}-{traversal.to_code} "
                            f"{format_clock(row['start_min'])}-"
                            f"{format_clock(row['end_min'])} while "
                            f"{service.code} traverses it"
                        ),
                    }
                )
    return conflicts


def services_traversing(
    store: Store, section_id: int, service_date: str, start_min: int, end_min: int
) -> list[dict[str, object]]:
    """Published services traversing a section inside a window.

    The possession side of the same question ``find_conflicts`` asks
    from the service side, sharing the traversal and overlap logic and
    the one preloaded section map.
    """
    window_sections = network.sections_by_pair(store)
    conflicts: list[dict[str, object]] = []
    services = timetable.list_services(store, service_date=service_date, status="published")
    for service in services:
        for traversal in traversals(store, service, window_sections):
            if traversal.section_id != section_id:
                continue
            if overlaps(traversal.start_min, traversal.end_min, start_min, end_min, 0):
                conflicts.append(
                    {
                        "kind": "service",
                        "service": service.code,
                        "detail": (
                            f"{service.code} traverses {traversal.from_code}-"
                            f"{traversal.to_code} "
                            f"{format_clock(traversal.start_min)}-"
                            f"{format_clock(traversal.end_min)} during the possession"
                        ),
                    }
                )
    return conflicts


def validate_service(store: Store, service: timetable.Service) -> dict[str, object]:
    """Every structural and conflict problem with a service, at once."""
    problems: list[str] = []
    if len(service.stops) < 2:
        problems.append("needs at least an origin and a destination stop")
    else:
        if service.stops[0].departure_min is None:
            problems.append("first stop has no departure")
        if service.stops[-1].arrival_min is None:
            problems.append("last stop has no arrival")
    conflicts = find_conflicts(store, service)
    problems.extend(str(conflict["detail"]) for conflict in conflicts)
    return {
        "service": service.code,
        "date": service.service_date,
        "status": service.status,
        "stops": len(service.stops),
        "valid": not problems,
        "problems": problems,
        "conflicts": conflicts,
        "partial": bool(problems),
    }


def transition_service(
    store: Store, actor: str | None, code: str, service_date: str, target: str
) -> timetable.Service:
    wanted = require_choice(target, timetable.SERVICE_STATUSES, field="status")
    with store.mutation(actor) as who:
        service = timetable.get_service(store, code, service_date)
        require_transition(f"service {service.code}", service.status, wanted, _SERVICE_TRANSITIONS)
        if wanted == "published":
            if len(service.stops) < 2:
                raise StateError(
                    "a published service needs at least an origin and a destination stop",
                    code="service_incomplete",
                )
            if service.stops[0].departure_min is None or service.stops[-1].arrival_min is None:
                raise StateError(
                    "the first stop needs a departure and the last an arrival",
                    code="service_incomplete",
                )
            conflicts = find_conflicts(store, service)
            if conflicts:
                raise ConflictError(
                    f"publishing {service.code} would conflict: {conflicts[0]['detail']}",
                    code="timetable_conflict",
                )
        store.execute("UPDATE services SET status = ? WHERE id = ?", (wanted, service.id))
        store.audit(
            who,
            f"service.{wanted}",
            "service",
            service.ref,
            f"{service.status}->{wanted}",
        )
    return timetable.get_service(store, code, service_date)
