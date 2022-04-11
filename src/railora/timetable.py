"""Timetabled train services: stops, validation and conflict detection.

A service is built as a draft, then published. Publishing is the moment the
timetable must be physically and operationally possible:

* consecutive stops are joined by a real track section;
* scheduled running time is at least the section's minimum at its speed
  limit (a timetable that requires breaking the limit is refused, not
  silently accepted);
* no two published services occupy the same platform at the same station
  with less than the platform buffer between them;
* on a single-track section, traversals in either direction must not
  overlap; on multi-track sections, same-direction traversals keep a
  minimum headway.

Times are minutes since midnight of the service date and may exceed 1439 for
overnight trains, which keeps ordering arithmetic trivial and unambiguous.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import timedelta

from railora import network, records
from railora.errors import (
    ConflictError,
    StateError,
    ValidationError,
    require_transition,
)
from railora.store import Store, utc_now_iso
from railora.values import format_clock, parse_date, require_choice, require_code, require_int_range

SERVICE_KINDS = ("passenger", "freight", "empty")
SERVICE_STATUSES = ("draft", "published", "completed", "cancelled")
PLATFORM_BUFFER_MIN = 3
HEADWAY_MIN = 3
_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "draft": ("published", "cancelled"),
    "published": ("completed", "cancelled"),
    "completed": (),
    "cancelled": (),
}


@dataclass(frozen=True)
class Stop:
    seq: int
    station_code: str
    arrival_min: int | None
    departure_min: int | None
    platform: int

    @property
    def start_min(self) -> int:
        return self.arrival_min if self.arrival_min is not None else (self.departure_min or 0)

    @property
    def end_min(self) -> int:
        return self.departure_min if self.departure_min is not None else (self.arrival_min or 0)

    def to_dict(self) -> dict[str, object]:
        return {
            "seq": self.seq,
            "station": self.station_code,
            "arrival": format_clock(self.arrival_min) if self.arrival_min is not None else None,
            "departure": (
                format_clock(self.departure_min) if self.departure_min is not None else None
            ),
            "platform": self.platform,
        }


@dataclass(frozen=True)
class Service:
    id: int
    code: str
    service_date: str
    kind: str
    status: str
    stops: tuple[Stop, ...] = ()

    @property
    def ref(self) -> str:
        """Audit-trail identity of one dated service, e.g. ``IC1@2026-12-24``."""
        return f"{self.code}@{self.service_date}"

    @property
    def origin(self) -> str | None:
        return self.stops[0].station_code if self.stops else None

    @property
    def destination(self) -> str | None:
        return self.stops[-1].station_code if self.stops else None

    def to_dict(self, *, with_stops: bool = True) -> dict[str, object]:
        result: dict[str, object] = {
            "id": self.id,
            "code": self.code,
            "date": self.service_date,
            "kind": self.kind,
            "status": self.status,
            "origin": self.origin,
            "destination": self.destination,
        }
        if with_stops:
            result["stops"] = [stop.to_dict() for stop in self.stops]
        return result


def _service_from_row(row: sqlite3.Row, stops: tuple[Stop, ...] = ()) -> Service:
    return Service(
        id=row["id"],
        code=row["code"],
        service_date=row["service_date"],
        kind=row["kind"],
        status=row["status"],
        stops=stops,
    )


def _stop_from_row(row: sqlite3.Row) -> Stop:
    return Stop(
        seq=row["seq"],
        station_code=row["station_code"],
        arrival_min=row["arrival_min"],
        departure_min=row["departure_min"],
        platform=row["platform"],
    )


def _stops_for_many(store: Store, service_ids: list[int]) -> dict[int, tuple[Stop, ...]]:
    """Stops for many services in one query, grouped by service.

    Listing services used to query stops once per service; the IN-list is
    bound as one JSON parameter so the query count stays constant.
    """
    if not service_ids:
        return {}
    rows = store.fetchall(
        "SELECT * FROM stops WHERE service_id IN "
        "(SELECT value FROM json_each(?)) ORDER BY service_id, seq",
        (json.dumps(service_ids),),
    )
    grouped: dict[int, list[Stop]] = {service_id: [] for service_id in service_ids}
    for row in rows:
        grouped[row["service_id"]].append(_stop_from_row(row))
    return {service_id: tuple(stops) for service_id, stops in grouped.items()}


def _stops_for(store: Store, service_id: int) -> tuple[Stop, ...]:
    return _stops_for_many(store, [service_id])[service_id]


def get_service(store: Store, code: str, service_date: str) -> Service:
    wanted = require_code(code, field="service code")
    day = parse_date(service_date, field="service date").isoformat()
    row = store.fetchone(
        "SELECT * FROM services WHERE code = ? AND service_date = ?", (wanted, day)
    )
    row = records.require_found(
        row, f"service {wanted} on {day} does not exist", "service_not_found"
    )
    return _service_from_row(row, _stops_for(store, row["id"]))


def list_services(
    store: Store, *, service_date: str | None = None, status: str | None = None
) -> list[Service]:
    day = parse_date(service_date, field="service date").isoformat() if service_date else None
    wanted_status = require_choice(status, SERVICE_STATUSES, field="status") if status else None
    rows = store.fetchall(
        "SELECT * FROM services WHERE (? IS NULL OR service_date = ?) "
        "AND (? IS NULL OR status = ?) ORDER BY service_date, code",
        (day, day, wanted_status, wanted_status),
    )
    stops = _stops_for_many(store, [row["id"] for row in rows])
    return [_service_from_row(row, stops[row["id"]]) for row in rows]


def services_by_ids(store: Store, service_ids: list[int]) -> list[Service]:
    """Services with stops for many ids in two queries, in id order given."""
    if not service_ids:
        return []
    rows = store.fetchall(
        "SELECT * FROM services WHERE id IN (SELECT value FROM json_each(?))",
        (json.dumps(service_ids),),
    )
    by_id = {row["id"]: row for row in rows}
    stops = _stops_for_many(store, service_ids)
    return [
        _service_from_row(by_id[service_id], stops[service_id])
        for service_id in service_ids
        if service_id in by_id
    ]


def create_service(
    store: Store, actor: str | None, code: str, service_date: str, *, kind: str = "passenger"
) -> Service:
    wanted = require_code(code, field="service code")
    day = parse_date(service_date, field="service date").isoformat()
    service_kind = require_choice(kind, SERVICE_KINDS, field="kind")
    with store.mutation(actor) as who:
        if store.fetchone(
            "SELECT id FROM services WHERE code = ? AND service_date = ?", (wanted, day)
        ):
            raise ConflictError(f"service {wanted} already exists on {day}", code="service_exists")
        cursor = store.execute(
            "INSERT INTO services(code, service_date, kind, status, created_by, created_at) "
            "VALUES (?, ?, ?, 'draft', ?, ?)",
            (wanted, day, service_kind, who, utc_now_iso()),
        )
        store.audit(who, "service.create", "service", f"{wanted}@{day}", service_kind)
        service_id = int(cursor.lastrowid or 0)
    row = store.fetchone("SELECT * FROM services WHERE id = ?", (service_id,))
    row = records.require_row(row, "service")
    return _service_from_row(row)


def add_stop(
    store: Store,
    actor: str | None,
    code: str,
    service_date: str,
    station_code: str,
    *,
    arrival_min: int | None = None,
    departure_min: int | None = None,
    platform: int = 1,
) -> Service:
    if arrival_min is None and departure_min is None:
        raise ValidationError("a stop needs an arrival, a departure, or both")
    for label, value in (("arrival", arrival_min), ("departure", departure_min)):
        if value is not None:
            require_int_range(value, field=label, minimum=0, maximum=2879)
    if arrival_min is not None and departure_min is not None and departure_min < arrival_min:
        raise ValidationError("departure must not be before arrival at the same stop")
    platform_number = require_int_range(platform, field="platform", minimum=1, maximum=40)
    with store.mutation(actor) as who:
        service = get_service(store, code, service_date)
        if service.status != "draft":
            raise StateError(
                f"stops can only change while {service.code} is a draft (it is {service.status})",
                code="service_not_draft",
            )
        station = network.get_station(store, station_code)
        if platform_number > station.platforms:
            raise ValidationError(
                f"station {station.code} has {station.platforms} platforms; "
                f"platform {platform_number} does not exist"
            )
        if service.stops:
            previous = service.stops[-1]
            if previous.station_code == station.code:
                raise ValidationError("consecutive stops at the same station are not a journey")
            if previous.departure_min is None:
                raise ValidationError(
                    "the previous stop has no departure, so the service cannot continue"
                )
            # One of the two is set: add_stop refused a stop with neither.
            first_time = arrival_min if arrival_min is not None else departure_min
            if first_time is None:  # pragma: no cover - guarded above
                raise ValidationError("a stop needs an arrival, a departure, or both")
            if first_time <= previous.departure_min:
                raise ValidationError(
                    "stop times must increase along the service; "
                    f"{station.code} at {format_clock(first_time)} is not after "
                    f"{previous.station_code} departure {format_clock(previous.departure_min)}"
                )
            section = network.section_between(store, previous.station_code, station.code)
            if section is None:
                raise ConflictError(
                    f"no track section connects {previous.station_code} and {station.code}",
                    code="no_section",
                )
            scheduled = first_time - previous.departure_min
            if scheduled < section.min_running_minutes:
                raise ConflictError(
                    f"{previous.station_code} to {station.code} needs at least "
                    f"{section.min_running_minutes:.1f} minutes at the speed limit; "
                    f"the timetable allows {scheduled}",
                    code="running_time_too_short",
                )
        seq = len(service.stops) + 1
        store.execute(
            "INSERT INTO stops(service_id, seq, station_code, arrival_min, departure_min, "
            "platform) VALUES (?, ?, ?, ?, ?, ?)",
            (service.id, seq, station.code, arrival_min, departure_min, platform_number),
        )
        store.audit(
            who,
            "service.stop.add",
            "service",
            service.ref,
            f"{seq}:{station.code}",
        )
    return get_service(store, code, service_date)


@dataclass(frozen=True)
class Traversal:
    service_code: str
    section_id: int
    from_code: str
    to_code: str
    start_min: int
    end_min: int
    tracks: int


def traversals(store: Store, service: Service) -> list[Traversal]:
    result: list[Traversal] = []
    for previous, current in zip(service.stops, service.stops[1:], strict=False):
        section = network.section_between(store, previous.station_code, current.station_code)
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
            )
        )
    return result


def _overlaps(
    first_start: int, first_end: int, second_start: int, second_end: int, buffer: int
) -> bool:
    return first_start < second_end + buffer and second_start < first_end + buffer


def find_conflicts(store: Store, service: Service) -> list[dict[str, object]]:
    """Conflicts between ``service`` and other published services that day."""
    conflicts: list[dict[str, object]] = []
    others = [
        other
        for other in list_services(store, service_date=service.service_date, status="published")
        if other.id != service.id
    ]
    for other in others:
        for stop in service.stops:
            for other_stop in other.stops:
                if (
                    stop.station_code == other_stop.station_code
                    and stop.platform == other_stop.platform
                    and _overlaps(
                        stop.start_min,
                        stop.end_min,
                        other_stop.start_min,
                        other_stop.end_min,
                        PLATFORM_BUFFER_MIN,
                    )
                ):
                    conflicts.append(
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
        for mine in traversals(store, service):
            for theirs in traversals(store, other):
                if mine.section_id != theirs.section_id:
                    continue
                same_direction = mine.from_code == theirs.from_code
                if mine.tracks == 1:
                    clash = _overlaps(
                        mine.start_min, mine.end_min, theirs.start_min, theirs.end_min, 0
                    )
                    reason = "single-track section occupied in both directions at once"
                elif same_direction:
                    clash = _overlaps(
                        mine.start_min,
                        mine.end_min,
                        theirs.start_min,
                        theirs.end_min,
                        HEADWAY_MIN,
                    )
                    reason = f"same-direction headway under {HEADWAY_MIN} minutes"
                else:
                    clash = False
                    reason = ""
                if clash:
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
    return conflicts


def transition_service(
    store: Store, actor: str | None, code: str, service_date: str, target: str
) -> Service:
    wanted = require_choice(target, SERVICE_STATUSES, field="status")
    with store.mutation(actor) as who:
        service = get_service(store, code, service_date)
        require_transition(f"service {service.code}", service.status, wanted, _TRANSITIONS)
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
    return get_service(store, code, service_date)


def require_served_leg(
    store: Store, service: Service, origin: str, destination: str
) -> tuple[network.Station, network.Station]:
    """Validate that a service calls at origin then destination, in order.

    Shared by ticket sales and freight booking so the two can never drift
    on what a sellable leg is.
    """
    start = network.get_station(store, origin)
    end = network.get_station(store, destination)
    stop_codes = [stop.station_code for stop in service.stops]
    if start.code not in stop_codes or end.code not in stop_codes:
        raise ConflictError(
            f"service {service.code} does not call at both {start.code} and {end.code}",
            code="stop_not_served",
        )
    if stop_codes.index(start.code) >= stop_codes.index(end.code):
        raise ConflictError(
            f"service {service.code} reaches {end.code} before {start.code}",
            code="wrong_direction",
        )
    return start, end


def copy_service(
    store: Store,
    actor: str | None,
    code: str,
    service_date: str,
    new_code: str,
    new_date: str,
) -> Service:
    """Copy a service and its stops as a new draft on another date."""
    with store.mutation(actor):
        source = get_service(store, code, service_date)
        created = create_service(store, actor, new_code, new_date, kind=source.kind)
        for stop in source.stops:
            add_stop(
                store,
                actor,
                created.code,
                created.service_date,
                stop.station_code,
                arrival_min=stop.arrival_min,
                departure_min=stop.departure_min,
                platform=stop.platform,
            )
    return get_service(store, new_code, new_date)


def repeat_service(
    store: Store,
    actor: str | None,
    code: str,
    service_date: str,
    *,
    start_date: str,
    end_date: str,
    weekdays: tuple[int, ...] = (0, 1, 2, 3, 4, 5, 6),
) -> dict[str, object]:
    """Copy a service onto every matching weekday in a date range.

    Dates where the service already exists are reported as skipped and the
    result is marked partial, rather than failing the whole range or
    silently pretending every date was created.
    """
    start = parse_date(start_date, field="start date")
    end = parse_date(end_date, field="end date")
    if end < start:
        raise ValidationError("end date must not be before start date")
    if (end - start).days > 366:
        raise ValidationError("repeat range must be at most 366 days")
    if not weekdays or any(day < 0 or day > 6 for day in weekdays):
        raise ValidationError("weekdays must be numbers 0 (Monday) to 6 (Sunday)")
    created: list[str] = []
    skipped: list[str] = []
    with store.mutation(actor):
        source = get_service(store, code, service_date)
        current = start
        while current <= end:
            if current.weekday() in weekdays:
                day = current.isoformat()
                try:
                    with store.savepoint("repeat_one"):
                        copy_service(
                            store,
                            actor,
                            source.code,
                            source.service_date,
                            source.code,
                            day,
                        )
                    created.append(day)
                except ConflictError:
                    skipped.append(day)
            current += timedelta(days=1)
    return {
        "service": code,
        "created": created,
        "skipped_existing": skipped,
        "partial": bool(skipped),
    }
