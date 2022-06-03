"""Crew members, route qualifications and rostering rules.

Rostering enforces the rules that keep a timetable legal to operate: a crew
member must be qualified for every station on the service, duties must not
overlap, at least twelve hours of rest separate duties, and no single duty
exceeds twelve hours. Readiness is derived from the roster -- a passenger
service needs a driver and a conductor -- never stored as a flag that could
drift from the roster it summarises.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import date

from railora import network, records, stock, timetable
from railora.errors import ConflictError, NotFoundError, StateError
from railora.store import Store, utc_now_iso
from railora.values import (
    format_clock,
    parse_date_range,
    range_fields,
    require_choice,
    require_code,
    require_text,
)

CREW_ROLES = ("driver", "conductor", "shunter")
MIN_REST_MIN = 12 * 60
MAX_DUTY_MIN = 12 * 60
MAX_WEEKLY_MIN = 60 * 60
UNAVAILABILITY_KINDS = ("leave", "sick", "training", "other")
UNAVAILABILITY_STATUSES = ("active", "cancelled")
REQUIRED_ROLES: dict[str, tuple[str, ...]] = {
    "passenger": ("driver", "conductor"),
    "freight": ("driver",),
    "empty": ("driver",),
}


def _week_key(day: date) -> tuple[int, int]:
    """ISO (year, week) a duty counts toward for the weekly cap."""
    iso = day.isocalendar()
    return iso.year, iso.week


def _overlaps_range(item: Unavailability, start: str, end: str) -> bool:
    return item.from_date <= end and start <= item.to_date


@dataclass(frozen=True)
class CrewMember(records.Record):
    id: int
    code: str
    name: str
    role: str
    home_station: str
    qualifications: tuple[str, ...] = ()


@dataclass(frozen=True)
class Unavailability(records.Record):
    id: int
    crew_code: str
    kind: str
    from_date: str
    to_date: str
    reason: str
    status: str
    created_by: str

    @property
    def days(self) -> int:
        start = date.fromisoformat(self.from_date)
        return (date.fromisoformat(self.to_date) - start).days + 1

    def presentation_extra(self) -> dict[str, object]:
        return {"days": self.days}


_UNAVAILABILITY_SELECT = (
    "SELECT u.*, c.code AS crew_code FROM crew_unavailability u "
    "JOIN crew_members c ON c.id = u.crew_id "
)
_unavailability_from_row = records.row_factory(Unavailability)


def _members_from_rows(store: Store, rows: list[sqlite3.Row]) -> list[CrewMember]:
    """Members with qualifications from one batched query, not one each."""
    if not rows:
        return []
    qual_rows = store.fetchall(
        "SELECT crew_id, station_code FROM crew_qualifications "
        "WHERE crew_id IN (SELECT value FROM json_each(?)) "
        "ORDER BY crew_id, station_code",
        (json.dumps([row["id"] for row in rows]),),
    )
    grouped: dict[int, list[str]] = {row["id"]: [] for row in rows}
    for qual in qual_rows:
        grouped[qual["crew_id"]].append(qual["station_code"])
    return [
        records.from_row(CrewMember, row, qualifications=tuple(grouped[row["id"]])) for row in rows
    ]


def _member_from_row(store: Store, row: sqlite3.Row) -> CrewMember:
    return _members_from_rows(store, [row])[0]


def add_member(
    store: Store, actor: str | None, code: str, name: str, *, role: str, home_station: str
) -> CrewMember:
    member_code = require_code(code, field="crew code")
    member_name = require_text(name, field="crew name")
    member_role = require_choice(role, CREW_ROLES, field="role")
    with store.mutation(actor) as who:
        home = network.get_station(store, home_station)
        if store.fetchone("SELECT id FROM crew_members WHERE code = ?", (member_code,)):
            raise ConflictError(f"crew member {member_code} already exists", code="crew_exists")
        store.execute(
            "INSERT INTO crew_members(code, name, role, home_station, created_by, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (member_code, member_name, member_role, home.code, who, utc_now_iso()),
        )
        store.audit(who, "crew.add", "crew_member", member_code, member_role)
    return get_member(store, member_code)


def get_member(store: Store, code: str) -> CrewMember:
    wanted = require_code(code, field="crew code")
    row = store.fetchone("SELECT * FROM crew_members WHERE code = ?", (wanted,))
    row = records.require_found(row, f"crew member {wanted} does not exist", "crew_not_found")
    return _member_from_row(store, row)


def list_members(store: Store, *, role: str | None = None) -> list[CrewMember]:
    wanted = require_choice(role, CREW_ROLES, field="role") if role else None
    member_rows = store.fetchall(
        "SELECT * FROM crew_members WHERE (? IS NULL OR role = ?) ORDER BY code",
        (wanted, wanted),
    )
    return _members_from_rows(store, member_rows)


def qualify(store: Store, actor: str | None, code: str, station_code: str) -> CrewMember:
    with store.mutation(actor) as who:
        member = get_member(store, code)
        station = network.get_station(store, station_code)
        try:
            store.execute(
                "INSERT INTO crew_qualifications(crew_id, station_code) VALUES (?, ?)",
                (member.id, station.code),
            )
        except sqlite3.IntegrityError as exc:
            raise ConflictError(
                f"{member.code} is already qualified for {station.code}",
                code="already_qualified",
            ) from exc
        store.audit(who, "crew.qualify", "crew_member", member.code, station.code)
    return get_member(store, code)


def get_unavailability(store: Store, unavailability_id: int) -> Unavailability:
    row = store.fetchone(_UNAVAILABILITY_SELECT + "WHERE u.id = ?", (unavailability_id,))
    row = records.require_found(
        row, f"unavailability {unavailability_id} does not exist", "unavailability_not_found"
    )
    return _unavailability_from_row(row)


def list_unavailability(
    store: Store, *, crew_code: str | None = None, status: str | None = None
) -> list[Unavailability]:
    wanted = require_choice(status, UNAVAILABILITY_STATUSES, field="status") if status else None
    code = require_code(crew_code, field="crew code") if crew_code else None
    if code is not None:
        get_member(store, code)
    return store.query(
        _UNAVAILABILITY_SELECT + "WHERE (? IS NULL OR c.code = ?) AND (? IS NULL OR u.status = ?) "
        "ORDER BY u.from_date, c.code, u.id",
        (code, code, wanted, wanted),
        _unavailability_from_row,
    )


def _active_unavailability(store: Store, member: CrewMember) -> list[Unavailability]:
    return list_unavailability(store, crew_code=member.code, status="active")


def add_unavailability(
    store: Store,
    actor: str | None,
    crew_code: str,
    *,
    kind: str,
    from_date: str,
    to_date: str,
    reason: str,
) -> Unavailability:
    """Record leave/sickness/training, refusing clashes with real duties.

    An absence that overlaps a rostered duty is refused naming that
    duty: the roster must be changed first, so the two records can
    never disagree about whether the member was working.
    """
    chosen = require_choice(kind, UNAVAILABILITY_KINDS, field="kind")
    start, end = parse_date_range(from_date, to_date, max_days=366)
    why = require_text(reason, field="reason")
    with store.mutation(actor) as who:
        member = get_member(store, crew_code)
        for existing in _active_unavailability(store, member):
            if _overlaps_range(existing, start.isoformat(), end.isoformat()):
                raise ConflictError(
                    f"{member.code} already has {existing.kind} "
                    f"{existing.from_date} to {existing.to_date}",
                    code="unavailability_overlap",
                )
        for service, _window in _duties(store, member):
            if start.isoformat() <= service.service_date <= end.isoformat():
                raise ConflictError(
                    f"{member.code} is rostered on {service.code} "
                    f"on {service.service_date} inside that absence",
                    code="crew_rostered_during_absence",
                )
        record_id = store.insert_id(
            "INSERT INTO crew_unavailability(crew_id, kind, from_date, to_date, "
            "reason, status, created_by, created_at) "
            "VALUES (?, ?, ?, ?, ?, 'active', ?, ?)",
            (member.id, chosen, start.isoformat(), end.isoformat(), why, who, utc_now_iso()),
        )
        store.audit(who, "crew.unavailable", "crew_member", member.code, chosen)
    return get_unavailability(store, record_id)


def cancel_unavailability(
    store: Store, actor: str | None, unavailability_id: int
) -> Unavailability:
    with store.mutation(actor) as who:
        record = get_unavailability(store, unavailability_id)
        if record.status != "active":
            raise StateError(
                f"unavailability {record.id} is {record.status}", code="unavailability_closed"
            )
        store.execute(
            "UPDATE crew_unavailability SET status = 'cancelled', "
            "cancelled_by = ?, cancelled_at = ? WHERE id = ?",
            (who, utc_now_iso(), record.id),
        )
        store.audit(who, "crew.available", "crew_member", record.crew_code, record.kind)
    return get_unavailability(store, unavailability_id)


def roster_for(store: Store, service: timetable.Service) -> list[CrewMember]:
    roster_rows = store.fetchall(
        "SELECT c.* FROM roster r JOIN crew_members c ON c.id = r.crew_id "
        "WHERE r.service_id = ? ORDER BY c.role, c.code",
        (service.id,),
    )
    return _members_from_rows(store, roster_rows)


def _duties(store: Store, member: CrewMember) -> list[tuple[timetable.Service, tuple[int, int]]]:
    duty_rows = store.fetchall(
        "SELECT s.id AS id FROM roster r JOIN services s ON s.id = r.service_id "
        "WHERE r.crew_id = ? AND s.status <> 'cancelled'",
        (member.id,),
    )
    duties = []
    for service in timetable.services_by_ids(store, [row["id"] for row in duty_rows]):
        window = stock.service_window(service)
        if window is not None:
            duties.append((service, window))
    return duties


def _check_assignable(store: Store, service: timetable.Service, member: CrewMember) -> None:
    """Qualification, duty-length, overlap and rest rules for one rostering.

    Shared by assign and replace so a swap can never smuggle in a member
    a direct assignment would have refused. The service itself is
    excluded from the member's other duties, which is what makes
    replacing a member with themselves a no-op rather than a clash.
    """
    stations = {stop.station_code for stop in service.stops}
    missing = sorted(stations - set(member.qualifications))
    if missing:
        raise ConflictError(
            f"{member.code} is not qualified for {', '.join(missing)}",
            code="crew_not_qualified",
        )
    window = stock.service_window(service)
    if window is None:
        return
    if window[1] - window[0] > MAX_DUTY_MIN:
        raise ConflictError(
            f"service {service.code} runs {window[1] - window[0]} minutes, over the "
            f"{MAX_DUTY_MIN}-minute duty limit",
            code="duty_too_long",
        )
    for absence in _active_unavailability(store, member):
        if absence.from_date <= service.service_date <= absence.to_date:
            raise ConflictError(
                f"{member.code} is on {absence.kind} {absence.from_date} to {absence.to_date}",
                code="crew_unavailable",
            )
    service_day = date.fromisoformat(service.service_date)
    week = _week_key(service_day)
    weekly = window[1] - window[0]
    for other, other_window in _duties(store, member):
        if other.id == service.id:
            continue
        if _week_key(date.fromisoformat(other.service_date)) == week:
            weekly += other_window[1] - other_window[0]
    if weekly > MAX_WEEKLY_MIN:
        raise ConflictError(
            f"{member.code} would reach {weekly} duty minutes that week; {MAX_WEEKLY_MIN} allowed",
            code="weekly_duty_limit",
        )
    for other, other_window in _duties(store, member):
        if other.id == service.id:
            continue
        if window[0] < other_window[1] and other_window[0] < window[1]:
            raise ConflictError(
                f"{member.code} already works {other.code} on {other.service_date} "
                "at an overlapping time",
                code="crew_double_booked",
            )
        gap = max(window[0] - other_window[1], other_window[0] - window[1])
        if gap < MIN_REST_MIN:
            raise ConflictError(
                f"{member.code} would have only {gap} minutes rest around "
                f"{other.code} on {other.service_date}; {MIN_REST_MIN} required",
                code="insufficient_rest",
            )


def _roster_after(store: Store, service_code: str, service_date: str) -> list[CrewMember]:
    return roster_for(store, timetable.get_service(store, service_code, service_date))


def _open_service(store: Store, service_code: str, service_date: str) -> timetable.Service:
    service = timetable.get_service(store, service_code, service_date)
    if service.status in ("completed", "cancelled"):
        raise StateError(f"cannot roster crew on a {service.status} service", code="service_closed")
    return service


def assign_crew(
    store: Store, actor: str | None, service_code: str, service_date: str, crew_code: str
) -> list[CrewMember]:
    with store.mutation(actor) as who:
        service = _open_service(store, service_code, service_date)
        member = get_member(store, crew_code)
        _check_assignable(store, service, member)
        try:
            store.execute(
                "INSERT INTO roster(service_id, crew_id) VALUES (?, ?)",
                (service.id, member.id),
            )
        except sqlite3.IntegrityError as exc:
            raise ConflictError(
                f"{member.code} is already rostered on {service.code}",
                code="crew_already_rostered",
            ) from exc
        store.audit(who, "roster.assign", "service", service.ref, member.code)
    return _roster_after(store, service_code, service_date)


def unassign_crew(
    store: Store, actor: str | None, service_code: str, service_date: str, crew_code: str
) -> list[CrewMember]:
    with store.mutation(actor) as who:
        service = _open_service(store, service_code, service_date)
        member = get_member(store, crew_code)
        deleted = store.delete_count(
            "DELETE FROM roster WHERE service_id = ? AND crew_id = ?",
            (service.id, member.id),
        )
        if deleted == 0:
            raise NotFoundError(
                f"{member.code} is not rostered on {service.code}",
                code="crew_not_rostered",
            )
        store.audit(who, "roster.unassign", "service", service.ref, member.code)
    return _roster_after(store, service_code, service_date)


def replace_crew(
    store: Store,
    actor: str | None,
    service_code: str,
    service_date: str,
    old_code: str,
    new_code: str,
) -> list[CrewMember]:
    """Swap one rostered member for another, atomically and rule-checked.

    The replacement is validated before the old member is removed, and
    both changes commit together: a refused swap leaves the original
    roster untouched rather than a service with nobody driving it.
    """
    with store.mutation(actor) as who:
        service = _open_service(store, service_code, service_date)
        old = get_member(store, old_code)
        new = get_member(store, new_code)
        rostered = {member.code for member in roster_for(store, service)}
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
            _check_assignable(store, service, new)
            store.execute(
                "DELETE FROM roster WHERE service_id = ? AND crew_id = ?",
                (service.id, old.id),
            )
            store.execute(
                "INSERT INTO roster(service_id, crew_id) VALUES (?, ?)",
                (service.id, new.id),
            )
        store.audit(who, "roster.replace", "service", service.ref, f"{old.code}->{new.code}")
    return _roster_after(store, service_code, service_date)


def duty_report(store: Store, crew_code: str, from_date: str, to_date: str) -> dict[str, object]:
    """Duties, rest gaps and weekly totals for one member over a range."""
    member = get_member(store, crew_code)
    start, end = parse_date_range(from_date, to_date)
    duties = sorted(_duties(store, member), key=lambda item: item[1][0])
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
        iso_year, iso_week = _week_key(day)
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
                "rest_ok": rest_before is None or rest_before >= MIN_REST_MIN,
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
        "max_weekly_min": MAX_WEEKLY_MIN,
        "min_rest_min": MIN_REST_MIN,
        "unavailability": [
            item.to_dict()
            for item in list_unavailability(store, crew_code=member.code)
            if _overlaps_range(item, start.isoformat(), end.isoformat())
        ],
    }


def readiness(store: Store, service: timetable.Service) -> dict[str, object]:
    """Whether stock and crew make this service operable, and what is missing."""
    units = stock.formation(store, service)
    members = roster_for(store, service)
    missing: list[str] = []
    if not any(unit.kind in ("locomotive", "dmu", "emu") for unit in units):
        missing.append("powered unit")
    present_roles = {member.role for member in members}
    for role in REQUIRED_ROLES.get(service.kind, ("driver",)):
        if role not in present_roles:
            missing.append(role)
    warnings = stock.maintenance_warnings(store, service)
    missing.extend(f"maintenance due: {warning['unit']}" for warning in warnings)
    return {
        "service": service.code,
        "date": service.service_date,
        "ready": not missing,
        "missing": missing,
        "units": [unit.code for unit in units],
        "seats": stock.formation_seats(store, service),
        "crew": [member.code for member in members],
        "maintenance_warnings": warnings,
    }
