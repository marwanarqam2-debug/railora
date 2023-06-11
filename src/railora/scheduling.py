"""Scheduling rules: publishing, validation and the service lifecycle.

Split from :mod:`railora.timetable` (which owns service/stop records).
Conflict detection -- platform clashes, single-track occupation,
same-direction headway and approved possessions closing a traversed
section -- lives in :mod:`railora.scheduling_conflicts` and is
re-exported here, so callers keep one import surface. Publishing is
refused while any conflict stands; the same checks back
``validate_service``, which reports every problem at once instead of
failing on the first.
"""

from __future__ import annotations

from railora import signalling_protection, timetable
from railora.errors import ConflictError, StateError, Transitions, require_transition
from railora.scheduling_conflicts import (
    HEADWAY_MIN,
    PLATFORM_BUFFER_MIN,
    SectionMap,
    Traversal,
    approved_possessions,
    find_conflicts,
    overlaps,
    possession_conflicts_for,
    services_traversing,
    traversals,
)
from railora.store import Store
from railora.values import require_choice

__all__ = [
    "HEADWAY_MIN",
    "PLATFORM_BUFFER_MIN",
    "SectionMap",
    "Traversal",
    "approved_possessions",
    "find_conflicts",
    "overlaps",
    "possession_conflicts_for",
    "services_traversing",
    "structural_problems",
    "transition_service",
    "traversals",
    "validate_service",
]

_SERVICE_TRANSITIONS: Transitions = {
    "draft": ("published", "cancelled"),
    "published": ("completed", "cancelled"),
    "completed": (),
    "cancelled": (),
}


def structural_problems(service: timetable.Service) -> list[str]:
    """Shape problems that stop a service publishing, conflict aside.

    Shared by validation, the publication transition and the conflict
    gate so the three can never disagree about what a complete
    service looks like.
    """
    if len(service.stops) < 2:
        return ["needs at least an origin and a destination stop"]
    problems = []
    if service.stops[0].departure_min is None:
        problems.append("first stop has no departure")
    if service.stops[-1].arrival_min is None:
        problems.append("last stop has no arrival")
    return problems


def validate_service(store: Store, service: timetable.Service) -> dict[str, object]:
    """Every structural and conflict problem with a service, at once."""
    conflicts = find_conflicts(store, service)
    problems = structural_problems(service)
    problems.extend(str(conflict["detail"]) for conflict in conflicts)
    problems.extend(signalling_protection.formation_problems(store, service))
    return {
        **service.summary_fields(),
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
            incomplete = structural_problems(service)
            if incomplete:
                raise StateError(
                    f"cannot publish {service.code}: {incomplete[0]}",
                    code="service_incomplete",
                )
            conflicts = find_conflicts(store, service)
            if conflicts:
                raise ConflictError(
                    f"publishing {service.code} would conflict: {conflicts[0]['detail']}",
                    code="timetable_conflict",
                )
            protection = signalling_protection.formation_problems(store, service)
            if protection:
                raise ConflictError(
                    f"publishing {service.code} is blocked: {protection[0]}",
                    code="protection_insufficient",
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
