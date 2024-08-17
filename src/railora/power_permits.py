"""Isolation permits and power events: making sections safe, and dark.

An isolation permit is requested against one electrical section
under one possession, approved by a second person, activated only
with earth points applied while the possession is approved or
active, and surrendered by someone other than who activated it.
Activating isolates the electrical section; surrendering the last
active permit re-energises it. Power events and degraded working live in
:mod:`railora.power_events`.
"""

from __future__ import annotations

from dataclasses import dataclass

from railora import electrification, possessions, power_events, records, values
from railora.errors import (
    ConflictError,
    StateError,
    ValidationError,
    require_transition,
    second_person,
)
from railora.records import insert_register, store_filter
from railora.store import Store

PERMIT_STATUSES = ("requested", "approved", "active", "surrendered", "cancelled")
_PERMIT_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "requested": ("approved", "cancelled"),
    "approved": ("active", "cancelled"),
    "active": ("surrendered",),
    "surrendered": (),
    "cancelled": (),
}


@dataclass(frozen=True)
class IsolationPermit(records.ReferencedRecord):
    id: int
    reference: str
    electrical_code: str
    possession_id: int
    reason: str
    status: str
    requested_by: str
    approved_by: str | None
    activated_by: str | None
    surrendered_by: str | None
    earth_points: int
    isolated_on: str | None
    isolated_min: int | None
    surrendered_on: str | None
    surrendered_min: int | None
    section: str = ""
    possession_date: str = ""

    presentation_drop_extra = ("isolated_min", "surrendered_min")
    presentation_clocks = (
        ("isolated_at", "isolated_min"),
        ("surrendered_at", "surrendered_min"),
    )


_PERMIT_SELECT = (
    "SELECT i.*, s.from_code || '-' || s.to_code AS section, "
    "p.possession_date AS possession_date FROM isolation_permits i "
    "JOIN electrical_sections e ON e.code = i.electrical_code "
    "JOIN sections s ON s.id = e.section_id "
    "JOIN possessions p ON p.id = i.possession_id "
)
_permit_from_row = records.row_factory(IsolationPermit)

get_permit = records.reference_getter(
    _PERMIT_SELECT + "WHERE i.reference = ?", _permit_from_row, "isolation permit"
)

list_permits = records.list_factory(
    _PERMIT_SELECT,
    _permit_from_row,
    "i.id",
    (
        store_filter(
            "electrical_code",
            "i.electrical_code",
            lambda store, code: electrification.electrical_code_or_none(store, code),
        ),
        records.choice_filter("status", "i.status", PERMIT_STATUSES, field="status"),
    ),
)


def request_permit(
    store: Store,
    actor: str | None,
    electrical_code: str,
    possession_id: int,
    *,
    reason: str,
) -> IsolationPermit:
    """Request isolation of one electrical section under a possession.

    The possession must close the electrical section's own track
    section and still be live; a neutral section is already dead
    and needs no permit to be safe.
    """
    permit_reason = values.require_text(reason, field="reason", max_length=500)
    stated_possession_id = values.int_range(possession_id, "possession_id", 1, 10**9)
    with store.mutation(actor) as who:
        permit_section = electrification.live_electrical(
            store, electrical_code, "isolated"
        )
        if permit_section.kind == "neutral":
            raise ConflictError(
                f"{permit_section.code} is a neutral section and already dead; "
                "no isolation permit applies",
                code="permit_neutral",
            )
        permit_possession = possessions.get_possession(store, stated_possession_id)
        if permit_possession.section_id != permit_section.section_id:
            raise ConflictError(
                f"possession {permit_possession.id} does not close {permit_section.section}, "
                f"where {permit_section.code} lies",
                code="permit_possession_section",
            )
        if permit_possession.status in ("completed", "cancelled"):
            raise ConflictError(
                f"possession {permit_possession.id} is {permit_possession.status} and cannot "
                "carry an isolation permit",
                code="permit_possession_state",
            )
        permit_reference = records.new_reference(store, "isolation_permits", "IP")
        insert_register(
            store,
            who,
            "isolation_permits",
            (
                "power.permit_request",
                "isolation_permit",
                permit_reference,
                permit_section.code,
            ),
            reference=permit_reference,
            electrical_code=permit_section.code,
            possession_id=permit_possession.id,
            reason=permit_reason,
            status="requested",
            stamp=("requested_by", "created_at"),
        )
    return get_permit(store, permit_reference)


def transition_permit(
    store: Store,
    actor: str | None,
    reference: str,
    target: str,
    *,
    earth_points: int = 0,
    on_date: str | None = None,
    at_min: int | None = None,
) -> IsolationPermit:
    """Approve, activate, surrender or cancel an isolation permit.

    Approval is a second person's act. Activation needs earth
    points applied and the possession approved or active, and
    isolates the electrical section. Surrender is by someone other
    than who activated it; surrendering the last active permit
    re-energises the section unless a power event still darkens it.
    """
    target_status = values.require_choice(target, PERMIT_STATUSES, field="status")
    earth_point_count = values.int_range(earth_points, "earth_points", 0, 100)
    permit_day = values.parse_date(on_date, field="on") if on_date else None
    permit_minute = (
        values.int_range(at_min, "at_min", 0, 1439) if at_min is not None else None
    )
    if target_status in ("active", "surrendered") and (
        permit_day is None or permit_minute is None
    ):
        raise ValidationError(
            f"marking a permit {target_status} needs a date and time",
            code="permit_moment",
        )
    with store.mutation(actor) as who:
        moving_permit = get_permit(store, reference)
        require_transition(
            f"isolation permit {moving_permit.reference}",
            moving_permit.status,
            target_status,
            _PERMIT_TRANSITIONS,
        )
        permit_electrical = electrification.get_electrical(
            store, moving_permit.electrical_code
        )
        if target_status == "approved":
            second_person(
                who,
                moving_permit.requested_by,
                "an isolation permit must be approved by someone other than its requester",
            )
            store.execute(
                "UPDATE isolation_permits SET status = 'approved', approved_by = ? "
                "WHERE reference = ?",
                (who, moving_permit.reference),
            )
        elif target_status == "active":
            if earth_point_count < 1:
                raise ConflictError(
                    "a permit cannot go active without earth points applied",
                    code="permit_unearthed",
                )
            permit_possession = possessions.get_possession(
                store, moving_permit.possession_id
            )
            if permit_possession.status not in ("approved", "active"):
                raise StateError(
                    f"possession {permit_possession.id} is {permit_possession.status}; a permit "
                    "can only go active under an approved or active possession",
                    code="permit_possession_state",
                )
            store.execute(
                "UPDATE isolation_permits SET status = 'active', activated_by = ?, "
                "earth_points = ?, isolated_on = ?, isolated_min = ? WHERE reference = ?",
                (
                    who,
                    earth_point_count,
                    permit_day.isoformat() if permit_day else None,
                    permit_minute,
                    moving_permit.reference,
                ),
            )
            electrification.apply_electrical_status(
                store, permit_electrical.code, "isolated"
            )
        elif target_status == "surrendered":
            second_person(
                who,
                moving_permit.activated_by,
                "an isolation permit must be surrendered by someone other than who activated it",
            )
            if (
                permit_day is not None
                and moving_permit.isolated_on
                and permit_day.isoformat() < moving_permit.isolated_on
            ):
                raise ValidationError(
                    "a permit cannot be surrendered before it was isolated",
                    code="permit_moment",
                )
            store.execute(
                "UPDATE isolation_permits SET status = 'surrendered', surrendered_by = ?, "
                "surrendered_on = ?, surrendered_min = ? WHERE reference = ?",
                (
                    who,
                    permit_day.isoformat() if permit_day else None,
                    permit_minute,
                    moving_permit.reference,
                ),
            )
            remaining_permits = store.scalar_int(
                "SELECT COUNT(*) AS n FROM isolation_permits WHERE electrical_code = ? "
                "AND status = 'active'",
                (permit_electrical.code,),
                "n",
            )
            darkening_events = power_events.open_darkening_events(
                store, permit_electrical.code
            )
            if not remaining_permits and permit_electrical.status == "isolated":
                restored_status = "isolated" if darkening_events else "energised"
                electrification.apply_electrical_status(
                    store, permit_electrical.code, restored_status
                )
        else:
            store.execute(
                "UPDATE isolation_permits SET status = 'cancelled' WHERE reference = ?",
                (moving_permit.reference,),
            )
        store.audit(
            who,
            f"power.permit_{target_status}",
            "isolation_permit",
            moving_permit.reference,
            f"{moving_permit.status}->{target_status} {permit_electrical.code}",
        )
    return get_permit(store, reference)
