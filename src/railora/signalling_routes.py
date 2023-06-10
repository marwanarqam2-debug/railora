"""Interlocking routes and degraded working over a section.

Setting a route between two signals on one section locks that
section for a dated window: another set route, or an approved
possession closing the section then, conflicts and is refused, as
is an open signal failure anywhere on the section -- unless degraded
working has been authorised over it. Degraded working is the
fallback when signalling cannot be trusted: pilotman working on
single track, single-line working where a second track exists to
run both ways on. It takes a second person (the authoriser is
never the requester, and never the pilotman), a stated reason, and
a justification on record -- an open failure on the section or a
possession closing it in the window -- and only one authorisation
may cover a section at a time.
"""

from __future__ import annotations

from dataclasses import dataclass

from railora import network, records, signalling, timetable, values
from railora.errors import (
    ConflictError,
    Transitions,
    ValidationError,
    require_transition,
)
from railora.store import Store, utc_now_iso

ROUTE_STATUSES = ("set", "released", "cancelled")
_ROUTE_TRANSITIONS: Transitions = {
    "set": ("released", "cancelled"),
    "released": (),
    "cancelled": (),
}
MAX_WINDOW_MIN = 720


def window(start_min: int, end_min: int, *, what: str) -> tuple[int, int]:
    start = values.int_range(start_min, "start_min", 0, 2879)
    end = values.int_range(end_min, "end_min", 0, 2879)
    if end <= start:
        raise ValidationError(f"{what} end must be after its start", code="window_order")
    if end - start > MAX_WINDOW_MIN:
        raise ValidationError(
            f"{what} window is over {MAX_WINDOW_MIN} minutes; split it",
            code="window_too_long",
        )
    return start, end


@dataclass(frozen=True)
class InterlockingRoute(records.Record):
    id: int
    reference: str
    from_signal: str
    to_signal: str
    section_id: int
    route_date: str
    start_min: int
    end_min: int
    service_id: int | None
    status: str
    set_by: str
    released_by: str | None
    section: str | None = None
    service: str | None = None

    presentation_drop = ("id", "section_id", "service_id", "start_min", "end_min")

    def presentation_extra(self) -> dict[str, object]:
        return {
            **values.clock_window(self.start_min, self.end_min),
            "date": self.route_date,
        }


_ROUTE_SELECT = (
    "SELECT r.*, sec.from_code || '-' || sec.to_code AS section, "
    "CASE WHEN svc.id IS NULL THEN NULL "
    "ELSE svc.code || ' ' || svc.service_date END AS service "
    "FROM interlocking_routes r JOIN sections sec ON sec.id = r.section_id "
    "LEFT JOIN services svc ON svc.id = r.service_id "
)
_route_from_row = records.row_factory(InterlockingRoute)

get_route = records.reference_getter(
    _ROUTE_SELECT + "WHERE r.reference = ?", _route_from_row, "interlocking route"
)


def degraded_covering(store: Store, section_id: int, day: str, start: int, end: int) -> str | None:
    row = store.fetchone(
        "SELECT reference FROM degraded_authorisations WHERE section_id = ? "
        "AND status = 'active' AND auth_date = ? AND start_min < ? "
        "AND ? < end_min ORDER BY id",
        (section_id, day, end, start),
    )
    return str(row["reference"]) if row is not None else None


def route_conflicts(
    store: Store, section_id: int, day: str, start: int, end: int
) -> list[dict[str, object]]:
    """Set routes, possessions and open failures clashing with a window."""
    conflicts: list[dict[str, object]] = []
    for row in store.fetchall(
        "SELECT reference FROM interlocking_routes WHERE section_id = ? "
        "AND status = 'set' AND route_date = ? AND start_min < ? AND ? < end_min",
        (section_id, day, end, start),
    ):
        conflicts.append(
            {
                "kind": "route",
                "reference": row["reference"],
                "detail": f"route {row['reference']} is already set over this section then",
            }
        )
    for row in store.fetchall(
        "SELECT id FROM possessions WHERE section_id = ? "
        "AND status IN ('approved', 'active') AND possession_date = ? "
        "AND start_min < ? AND ? < end_min",
        (section_id, day, end, start),
    ):
        conflicts.append(
            {
                "kind": "possession",
                "possession_id": row["id"],
                "detail": f"possession {row['id']} closes this section then",
            }
        )
    return conflicts


def _service_over_section(
    store: Store,
    service_code: str | None,
    service_date: str | None,
    section: network.Section,
) -> int | None:
    if not service_code and not service_date:
        return None
    if not service_code or not service_date:
        raise ValidationError(
            "a route service needs both its code and its date", code="route_service"
        )
    service = timetable.get_service(store, service_code, service_date)
    pairs = {
        frozenset((first.station_code, second.station_code))
        for first, second in zip(service.stops, service.stops[1:], strict=False)
    }
    if frozenset((section.from_code, section.to_code)) not in pairs:
        raise ConflictError(
            f"service {service.ref} does not traverse {section.from_code}-{section.to_code}",
            code="route_service_section",
        )
    return service.id


def set_route(
    store: Store,
    actor: str | None,
    from_signal: str,
    to_signal: str,
    *,
    route_date: str,
    start_min: int,
    end_min: int,
    service_code: str | None = None,
    service_date: str | None = None,
) -> InterlockingRoute:
    """Set an interlocking route, refusing every conflict on the section."""
    day = values.parse_date(route_date, field="route_date").isoformat()
    start, end = window(start_min, end_min, what="route")
    with store.mutation(actor) as who:
        origin = signalling.live_signal(store, from_signal, "routed from")
        target = signalling.live_signal(store, to_signal, "routed to")
        if origin.code == target.code:
            raise ValidationError("a route needs two different signals", code="route_same_signal")
        if origin.section_id is None or origin.section_id != target.section_id:
            raise ConflictError(
                f"signals {origin.code} and {target.code} are not on one section",
                code="route_section",
            )
        if {origin.direction, target.direction} == {"up", "down"}:
            raise ConflictError(
                f"signals {origin.code} ({origin.direction}) and {target.code} "
                f"({target.direction}) face opposite ways",
                code="route_direction",
            )
        if origin.position_m is not None and origin.position_m == target.position_m:
            raise ConflictError(
                "both signals stand at the same position on the section",
                code="route_position",
            )
        section = network.get_section(store, origin.section_id)
        service_id = _service_over_section(store, service_code, service_date, section)
        conflicts = route_conflicts(store, section.id, day, start, end)
        if conflicts:
            raise ConflictError(
                f"setting a route over {section.from_code}-{section.to_code} "
                f"would conflict: {conflicts[0]['detail']}",
                code="route_conflict",
            )
        failed = store.fetchone(
            "SELECT f.reference, f.signal_code FROM signal_failures f "
            "JOIN signals s ON s.code = f.signal_code "
            "WHERE s.section_id = ? AND f.status = 'open' ORDER BY f.id LIMIT 1",
            (section.id,),
        )
        degraded = degraded_covering(store, section.id, day, start, end)
        if failed is not None and degraded is None:
            raise ConflictError(
                f"signal {failed['signal_code']} has open failure "
                f"{failed['reference']}; restore it or authorise degraded "
                "working before setting a route",
                code="route_signal_failed",
            )
        reference = records.new_reference(store, "interlocking_routes", "IR")
        store.execute(
            "INSERT INTO interlocking_routes(reference, from_signal, to_signal, "
            "section_id, route_date, start_min, end_min, service_id, status, "
            "set_by, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'set', ?, ?)",
            (
                reference,
                origin.code,
                target.code,
                section.id,
                day,
                start,
                end,
                service_id,
                who,
                utc_now_iso(),
            ),
        )
        detail = f"{origin.code}->{target.code} {day}"
        if degraded:
            detail += f" under degraded {degraded}"
        store.audit(who, "signal.route_set", "signal", origin.code, detail)
    return get_route(store, reference)


def transition_route(
    store: Store, actor: str | None, reference: str, target: str
) -> InterlockingRoute:
    """Release or cancel a set route; a released route frees the section."""
    wanted = values.require_choice(target, ROUTE_STATUSES, field="status")
    with store.mutation(actor) as who:
        route = get_route(store, reference)
        require_transition(f"route {route.reference}", route.status, wanted, _ROUTE_TRANSITIONS)
        store.execute(
            "UPDATE interlocking_routes SET status = ?, released_by = ? WHERE reference = ?",
            (wanted, who, route.reference),
        )
        store.audit(who, f"signal.route_{wanted}", "signal", route.from_signal, route.reference)
    return get_route(store, reference)


def list_routes(
    store: Store,
    *,
    status: str | None = None,
    on_date: str | None = None,
    section_from: str | None = None,
    section_to: str | None = None,
) -> list[InterlockingRoute]:
    """Interlocking routes, set ones first, optionally filtered."""
    section_id: int | None = None
    if section_from or section_to:
        if not section_from or not section_to:
            raise ValidationError("a section filter needs both ends", code="signal_location")
        section_id = network.require_section(store, section_from, section_to).id
    filters = (
        values.choice_or_none(status, ROUTE_STATUSES, field="status"),
        values.date_or_none(on_date, field="on"),
    )
    return store.query(
        _ROUTE_SELECT + "WHERE (? IS NULL OR r.status = ?) AND (? IS NULL OR r.route_date = ?) "
        "AND (? IS NULL OR r.section_id = ?) ORDER BY CASE r.status "
        "WHEN 'set' THEN 0 ELSE 1 END, r.route_date, r.start_min, r.id",
        (*records.nullable_params(*filters), section_id, section_id),
        _route_from_row,
    )
