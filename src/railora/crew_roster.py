"""Rostering crew onto services: rule checks and assignment writes.

Split from :mod:`railora.crew` at the rostering seam -- members,
qualifications and unavailability stay there, while judging whether
a member may work a service (:func:`violations_for`) and the
assign/unassign/replace writes that enforce that judgement live
here.
"""

from __future__ import annotations

from datetime import date

from railora import crew, duty_rules, stock, timetable
from railora.errors import (
    ConflictError,
    IntegrityConflictError,
    NotFoundError,
    StateError,
)
from railora.store import Store


def violations_for(
    store: Store, service: timetable.Service, member: crew.CrewMember
) -> list[duty_rules.Violation]:
    """Every rostering rule rostering this member would break.

    Gathers the member's other duties, active absences and certificate
    gaps and hands them to the duty-rules engine with the limits of
    any roster period covering the service date. The service itself is
    excluded from the other duties, which is what makes replacing a
    member with themselves a no-op rather than a clash.
    """
    service_day = date.fromisoformat(service.service_date)
    rules = duty_rules.rules_for_date(store, service_day)
    return duty_rules.evaluate(
        crew_code=member.code,
        qualifications=member.qualifications,
        stations={stop.station_code for stop in service.stops},
        service_code=service.code,
        service_date=service_day,
        window=stock.service_window(service),
        other_duties=[
            (other.code, date.fromisoformat(other.service_date), window)
            for other, window in crew.duties_for(store, member)
            if other.id != service.id
        ],
        absences=[
            (item.kind, item.from_date, item.to_date)
            for item in crew.active_unavailability(store, member)
        ],
        cert_gaps=duty_rules.certificate_gaps(
            store,
            member.id,
            member.role,
            service_day,
            require_all=rules.require_certificates,
        ),
        rules=rules,
    )


def check_assignable(
    store: Store, service: timetable.Service, member: crew.CrewMember
) -> None:
    """Refuse a rostering on its first violated rule, in priority order.

    Shared by assign and replace so a swap can never smuggle in a member
    a direct assignment would have refused.
    """
    violations = violations_for(store, service, member)
    if violations:
        first = violations[0]
        raise ConflictError(first.message, code=first.code)


def _open_unlocked_service(
    store: Store, service_code: str, service_date: str
) -> timetable.Service:
    service = _open_service(store, service_code, service_date)
    locked = duty_rules.locked_period_for(
        store, date.fromisoformat(service.service_date)
    )
    if locked is not None:
        raise StateError(
            f"roster period {locked} is locked; {service.ref} cannot change",
            code="roster_locked",
        )
    return service


def _roster_after(
    store: Store, service_code: str, service_date: str
) -> list[crew.CrewMember]:
    return crew.roster_for(
        store, timetable.get_service(store, service_code, service_date)
    )


def _open_service(
    store: Store, service_code: str, service_date: str
) -> timetable.Service:
    service = timetable.get_service(store, service_code, service_date)
    if service.status in ("completed", "cancelled"):
        raise StateError(
            f"cannot roster crew on a {service.status} service", code="service_closed"
        )
    return service


def assign_crew(
    store: Store,
    actor: str | None,
    service_code: str,
    service_date: str,
    crew_code: str,
) -> list[crew.CrewMember]:
    with store.mutation(actor) as who:
        service = _open_unlocked_service(store, service_code, service_date)
        assign_member = crew.get_member(store, crew_code)
        check_assignable(store, service, assign_member)
        try:
            store.execute(
                "INSERT INTO roster(service_id, crew_id) VALUES (?, ?)",
                (service.id, assign_member.id),
            )
        except IntegrityConflictError as exc:
            raise ConflictError(
                f"{assign_member.code} is already rostered on {service.code}",
                code="crew_already_rostered",
            ) from exc
        store.audit(who, "roster.assign", "service", service.ref, assign_member.code)
    return _roster_after(store, service_code, service_date)


def unassign_crew(
    store: Store,
    actor: str | None,
    service_code: str,
    service_date: str,
    crew_code: str,
) -> list[crew.CrewMember]:
    with store.mutation(actor) as who:
        service = _open_unlocked_service(store, service_code, service_date)
        unassign_member = crew.get_member(store, crew_code)
        deleted = store.delete_count(
            "DELETE FROM roster WHERE service_id = ? AND crew_id = ?",
            (service.id, unassign_member.id),
        )
        if deleted == 0:
            raise NotFoundError(
                f"{unassign_member.code} is not rostered on {service.code}",
                code="crew_not_rostered",
            )
        store.audit(
            who, "roster.unassign", "service", service.ref, unassign_member.code
        )
    return _roster_after(store, service_code, service_date)


def replace_crew(
    store: Store,
    actor: str | None,
    service_code: str,
    service_date: str,
    old_code: str,
    new_code: str,
) -> list[crew.CrewMember]:
    """Swap one rostered member for another, atomically and rule-checked.

    The replacement is validated before the old member is removed, and
    both changes commit together: a refused swap leaves the original
    roster untouched rather than a service with nobody driving it.
    """
    with store.mutation(actor) as who:
        service = _open_unlocked_service(store, service_code, service_date)
        old = crew.get_member(store, old_code)
        new = crew.get_member(store, new_code)
        rostered = {member.code for member in crew.roster_for(store, service)}
        if old.code not in rostered:
            raise NotFoundError(
                f"{old.code} is not rostered on {service.code}",
                code="crew_not_rostered",
            )
        if new.code != old.code:
            if new.code in rostered:
                raise ConflictError(
                    f"{new.code} is already rostered on {service.code}",
                    code="crew_already_rostered",
                )
            check_assignable(store, service, new)
            store.execute(
                "DELETE FROM roster WHERE service_id = ? AND crew_id = ?",
                (service.id, old.id),
            )
            store.execute(
                "INSERT INTO roster(service_id, crew_id) VALUES (?, ?)",
                (service.id, new.id),
            )
        store.audit(
            who, "roster.replace", "service", service.ref, f"{old.code}->{new.code}"
        )
    return _roster_after(store, service_code, service_date)
