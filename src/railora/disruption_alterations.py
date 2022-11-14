"""Service alterations and passenger notices attached to a disruption.

Split from :mod:`railora.disruptions` (which owns the declared event
and its lifecycle) because rewriting dated services and telling
passengers about it is a different concern from declaring that
something has gone wrong. Everything here requires a live parent
disruption; applying a cancellation cancels the service itself.
"""

from __future__ import annotations

from dataclasses import dataclass

from railora import disruptions, network, records, scheduling, timetable, values
from railora.disruptions import get_disruption, service_affected
from railora.errors import (
    ConflictError,
    NotFoundError,
    StateError,
    Transitions,
    ValidationError,
    require_transition,
)
from railora.records import get_one
from railora.store import Store, utc_now_iso

ALTERATION_KINDS = ("cancel", "short_turn", "divert", "retime")
ALTERATION_STATUSES = ("planned", "applied", "withdrawn")
NOTICE_CHANNELS = ("station", "onboard", "online")
_ALTERATION_TRANSITIONS: Transitions = {
    "planned": ("applied", "withdrawn"),
    "applied": (),
    "withdrawn": (),
}


@dataclass(frozen=True)
class Alteration(records.Record):
    id: int
    reference: str
    disruption_reference: str
    service_code: str
    service_date: str
    kind: str
    status: str
    at_station: str | None
    via_station: str | None
    delay_min: int
    note: str
    created_by: str


@dataclass(frozen=True)
class Notice(records.Record):
    id: int
    reference: str
    disruption_reference: str
    channel: str
    station_code: str | None
    message: str
    issued_on: str
    issued_min: int
    status: str
    issued_by: str

    presentation_drop = ("issued_min",)

    def presentation_extra(self) -> dict[str, object]:
        return {"issued_at": values.format_clock(self.issued_min)}


_alteration_from_row = records.row_factory(Alteration)
_notice_from_row = records.row_factory(Notice)
_ALTERATION_SELECT = (
    "SELECT a.*, d.reference AS disruption_reference FROM disruption_alterations a "
    "JOIN disruptions d ON d.id = a.disruption_id "
)
_NOTICE_SELECT = (
    "SELECT n.*, d.reference AS disruption_reference FROM disruption_notices n "
    "JOIN disruptions d ON d.id = n.disruption_id "
)


def _check_alteration_shape(
    store: Store,
    service: timetable.Service,
    kind: str,
    at_station: str | None,
    via_station: str | None,
    delay_min: int,
) -> tuple[str | None, str | None, int]:
    """Kind-specific shape: what each alteration must and must not carry."""
    stop_codes = [stop.station_code for stop in service.stops]
    if kind == "retime":
        if at_station is not None or via_station is not None:
            raise ValidationError("a retime carries a delay, not a station")
        retime_delay = values.require_int_range(
            delay_min, field="delay_min", minimum=1, maximum=720
        )
        _check_retime_possessions(store, service, retime_delay)
        return None, None, retime_delay
    if delay_min:
        raise ValidationError(f"a {kind} alteration carries no delay")
    if kind == "cancel":
        if at_station is not None or via_station is not None:
            raise ValidationError("a cancellation carries no station")
        return None, None, 0
    if kind == "short_turn":
        if via_station is not None or at_station is None:
            raise ValidationError("a short-turn needs the station it turns at")
        turn_code = network.require_station_code(store, at_station)
        if turn_code not in stop_codes[1:-1]:
            raise ConflictError(
                f"{service.code} cannot short-turn at {turn_code}: not an intermediate stop",
                code="alteration_short_turn_station",
            )
        return turn_code, None, 0
    if at_station is not None or via_station is None:
        raise ValidationError("a diversion needs the station it runs via")
    via_code = network.require_station_code(store, via_station)
    if via_code in stop_codes:
        raise ConflictError(
            f"{service.code} already calls at {via_code}; nothing to divert",
            code="alteration_divert_already_calls",
        )
    try:
        network.find_route(store, stop_codes[0], via_code)
        network.find_route(store, via_code, stop_codes[-1])
    except NotFoundError as exc:
        raise ConflictError(
            f"no diversion route for {service.code} via {via_code}",
            code="alteration_divert_no_route",
        ) from exc
    return None, via_code, 0


def _check_retime_possessions(store: Store, service: timetable.Service, delay_min: int) -> None:
    """A retimed service must not be pushed into an approved possession."""
    possession_rows = store.fetchall(
        "SELECT * FROM possessions WHERE possession_date = ? "
        "AND status IN ('approved', 'active') ORDER BY start_min",
        (service.service_date,),
    )
    if not possession_rows:
        return
    for leg in scheduling.traversals(store, service):
        for row in possession_rows:
            if leg.section_id != row["section_id"]:
                continue
            if scheduling.overlaps(
                leg.start_min + delay_min,
                leg.end_min + delay_min,
                row["start_min"],
                row["end_min"],
                0,
            ):
                raise ConflictError(
                    f"retiming {service.code} by {delay_min} minutes pushes it into "
                    f"possession {row['id']} closing {leg.from_code}-{leg.to_code}",
                    code="alteration_possession_conflict",
                )


def add_alteration(
    store: Store,
    actor: str | None,
    reference: str,
    service_code: str,
    service_date: str,
    *,
    kind: str,
    at_station: str | None = None,
    via_station: str | None = None,
    delay_min: int = 0,
    note: str = "",
) -> Alteration:
    """Plan one alteration of a published, affected service."""
    alteration_kind = values.require_choice(kind, ALTERATION_KINDS, field="kind")
    alteration_note = values.require_text(note, field="note", max_length=300) if note else ""
    with store.mutation(actor) as who:
        parent = get_disruption(store, reference)
        if not parent.live:
            raise StateError(
                f"disruption {parent.reference} is {parent.status}; no new alterations",
                code="disruption_not_live",
            )
        target_service = timetable.get_service(store, service_code, service_date)
        if target_service.status != "published":
            raise StateError(
                f"service {target_service.code} is {target_service.status}; "
                "only published services are altered",
                code="alteration_service_not_published",
            )
        if target_service.service_date < parent.declared_on:
            raise ValidationError("an alteration cannot predate its disruption")
        if not service_affected(parent, target_service, network.sections_by_pair(store)):
            raise ConflictError(
                f"service {target_service.code} does not touch the disruption location",
                code="alteration_service_unaffected",
            )
        live_alteration = store.fetchone(
            "SELECT reference FROM disruption_alterations WHERE service_code = ? "
            "AND service_date = ? AND status IN ('planned', 'applied')",
            (target_service.code, target_service.service_date),
        )
        if live_alteration is not None:
            raise ConflictError(
                f"service {target_service.code} already has live alteration "
                f"{live_alteration['reference']}",
                code="alteration_conflict",
            )
        shaped_at, shaped_via, shaped_delay = _check_alteration_shape(
            store, target_service, alteration_kind, at_station, via_station, delay_min
        )
        alteration_reference = records.new_reference(store, "disruption_alterations", "A")
        store.insert_id(
            "INSERT INTO disruption_alterations(reference, disruption_id, service_code, "
            "service_date, kind, at_station, via_station, delay_min, note, created_by, "
            "created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                alteration_reference,
                parent.id,
                target_service.code,
                target_service.service_date,
                alteration_kind,
                shaped_at,
                shaped_via,
                shaped_delay,
                alteration_note,
                who,
                utc_now_iso(),
            ),
        )
        store.audit(
            who,
            "disruption.alter",
            "disruption",
            parent.reference,
            f"{alteration_kind} {target_service.ref}",
        )
    return get_alteration(store, alteration_reference)


def get_alteration(store: Store, reference: str) -> Alteration:
    return get_one(
        store,
        _ALTERATION_SELECT + "WHERE a.reference = ?",
        values.normalise_reference(reference),
        _alteration_from_row,
        "alteration",
    )


def list_alterations(
    store: Store,
    *,
    disruption_reference: str | None = None,
    service_code: str | None = None,
    status: str | None = None,
) -> list[Alteration]:
    wanted_status = (
        values.require_choice(status, ALTERATION_STATUSES, field="status") if status else None
    )
    wanted_service = (
        values.require_code(service_code, field="service code") if service_code else None
    )
    wanted_parent = (
        values.normalise_reference(disruption_reference) if disruption_reference else None
    )
    return store.query(
        _ALTERATION_SELECT
        + "WHERE (? IS NULL OR d.reference = ?) AND (? IS NULL OR a.service_code = ?) "
        "AND (? IS NULL OR a.status = ?) ORDER BY a.service_date, a.reference",
        (
            wanted_parent,
            wanted_parent,
            wanted_service,
            wanted_service,
            wanted_status,
            wanted_status,
        ),
        _alteration_from_row,
    )


def transition_alteration(
    store: Store, actor: str | None, reference: str, target: str
) -> Alteration:
    """Apply or withdraw a planned alteration.

    Applying a cancellation cancels the dated service itself, in the
    same transaction, so the plan and the timetable cannot disagree.
    """
    wanted = values.require_choice(target, ("applied", "withdrawn"), field="status")
    with store.mutation(actor) as who:
        moving_alteration = get_alteration(store, reference)
        require_transition(
            f"alteration {moving_alteration.reference}",
            moving_alteration.status,
            wanted,
            _ALTERATION_TRANSITIONS,
        )
        if wanted == "applied" and moving_alteration.kind == "cancel":
            scheduling.transition_service(
                store,
                who,
                moving_alteration.service_code,
                moving_alteration.service_date,
                "cancelled",
            )
        store.execute(
            "UPDATE disruption_alterations SET status = ? WHERE id = ?",
            (wanted, moving_alteration.id),
        )
        store.audit(
            who,
            f"alteration.{wanted}",
            "disruption_alteration",
            moving_alteration.reference,
            f"{moving_alteration.kind} {moving_alteration.service_code}",
        )
    return get_alteration(store, reference)


def issue_notice(
    store: Store,
    actor: str | None,
    reference: str,
    *,
    channel: str,
    message: str,
    issued_on: str,
    issued_min: int,
    station: str | None = None,
) -> Notice:
    """Publish a passenger information notice for a live disruption."""
    notice_channel = values.require_choice(channel, NOTICE_CHANNELS, field="channel")
    notice_message = values.require_text(message, field="message", max_length=500)
    notice_day = values.parse_date(issued_on, field="issued date")
    notice_clock = values.require_int_range(issued_min, field="issued_min", minimum=0, maximum=1439)
    if notice_channel == "station" and station is None:
        raise ValidationError("a station notice needs the station it is shown at")
    with store.mutation(actor) as who:
        parent_notice = get_disruption(store, reference)
        if not parent_notice.live:
            raise StateError(
                f"disruption {parent_notice.reference} is {parent_notice.status}; no new notices",
                code="disruption_not_live",
            )
        if disruptions.moment(notice_day.isoformat(), notice_clock) < disruptions.moment(
            parent_notice.declared_on, parent_notice.declared_min
        ):
            raise ValidationError("a notice cannot predate its disruption")
        notice_station = network.require_station_code(store, station) if station else None
        notice_reference = records.new_reference(store, "disruption_notices", "N")
        store.insert_id(
            "INSERT INTO disruption_notices(reference, disruption_id, channel, "
            "station_code, message, issued_on, issued_min, issued_by, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                notice_reference,
                parent_notice.id,
                notice_channel,
                notice_station,
                notice_message,
                notice_day.isoformat(),
                notice_clock,
                who,
                utc_now_iso(),
            ),
        )
        store.audit(who, "disruption.notice", "disruption", parent_notice.reference, notice_channel)
    return get_notice(store, notice_reference)


def get_notice(store: Store, reference: str) -> Notice:
    return get_one(
        store,
        _NOTICE_SELECT + "WHERE n.reference = ?",
        values.normalise_reference(reference),
        _notice_from_row,
        "notice",
    )


def list_notices(store: Store, reference: str, *, status: str | None = None) -> list[Notice]:
    wanted_notice_status = (
        values.require_choice(status, ("issued", "withdrawn"), field="status") if status else None
    )
    parent_for_notices = get_disruption(store, reference)
    return store.query(
        _NOTICE_SELECT + "WHERE n.disruption_id = ? AND (? IS NULL OR n.status = ?) "
        "ORDER BY n.issued_on, n.issued_min, n.reference",
        (parent_for_notices.id, wanted_notice_status, wanted_notice_status),
        _notice_from_row,
    )


def withdraw_notice(store: Store, actor: str | None, reference: str) -> Notice:
    with store.mutation(actor) as who:
        moving_notice = get_notice(store, reference)
        if moving_notice.status != "issued":
            raise StateError(
                f"notice {moving_notice.reference} is already {moving_notice.status}",
                code="notice_not_issued",
            )
        store.execute(
            "UPDATE disruption_notices SET status = 'withdrawn' WHERE id = ?",
            (moving_notice.id,),
        )
        store.audit(who, "notice.withdrawn", "disruption_notice", moving_notice.reference, "")
    return get_notice(store, reference)
