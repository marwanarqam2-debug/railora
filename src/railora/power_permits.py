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

from railora import electrification, possessions, records, values
from railora.errors import (
    ConflictError,
    StateError,
    ValidationError,
    require_second_person,
    require_transition,
)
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
        records.store_filter(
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
    why = values.require_text(reason, field="reason", max_length=500)
    wanted_possession = values.int_range(possession_id, "possession_id", 1, 10**9)
    with store.mutation(actor) as who:
        electrical = electrification.live_electrical(store, electrical_code, "isolated")
        if electrical.kind == "neutral":
            raise ConflictError(
                f"{electrical.code} is a neutral section and already dead; "
                "no isolation permit applies",
                code="permit_neutral",
            )
        possession = possessions.get_possession(store, wanted_possession)
        if possession.section_id != electrical.section_id:
            raise ConflictError(
                f"possession {possession.id} does not close {electrical.section}, "
                f"where {electrical.code} lies",
                code="permit_possession_section",
            )
        if possession.status in ("completed", "cancelled"):
            raise ConflictError(
                f"possession {possession.id} is {possession.status} and cannot "
                "carry an isolation permit",
                code="permit_possession_state",
            )
        reference = records.new_reference(store, "isolation_permits", "IP")
        store.insert_audited(
            who,
            "INSERT INTO isolation_permits(reference, electrical_code, possession_id, "
            "reason, status, requested_by, created_at) "
            "VALUES (?, ?, ?, ?, 'requested', ?, ?)",
            (reference, electrical.code, possession.id, why),
            ("power.permit_request", "isolation_permit", reference, electrical.code),
        )
    return get_permit(store, reference)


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
    wanted = values.require_choice(target, PERMIT_STATUSES, field="status")
    earths = values.int_range(earth_points, "earth_points", 0, 100)
    day = values.parse_date(on_date, field="on") if on_date else None
    minute = values.int_range(at_min, "at_min", 0, 1439) if at_min is not None else None
    if wanted in ("active", "surrendered") and (day is None or minute is None):
        raise ValidationError(
            f"marking a permit {wanted} needs a date and time", code="permit_moment"
        )
    with store.mutation(actor) as who:
        permit = get_permit(store, reference)
        require_transition(
            f"isolation permit {permit.reference}", permit.status, wanted, _PERMIT_TRANSITIONS
        )
        electrical = electrification.get_electrical(store, permit.electrical_code)
        if wanted == "approved":
            require_second_person(
                who,
                permit.requested_by,
                "an isolation permit must be approved by someone other than its requester",
            )
            store.execute(
                "UPDATE isolation_permits SET status = 'approved', approved_by = ? "
                "WHERE reference = ?",
                (who, permit.reference),
            )
        elif wanted == "active":
            if earths < 1:
                raise ConflictError(
                    "a permit cannot go active without earth points applied",
                    code="permit_unearthed",
                )
            possession = possessions.get_possession(store, permit.possession_id)
            if possession.status not in ("approved", "active"):
                raise StateError(
                    f"possession {possession.id} is {possession.status}; a permit "
                    "can only go active under an approved or active possession",
                    code="permit_possession_state",
                )
            store.execute(
                "UPDATE isolation_permits SET status = 'active', activated_by = ?, "
                "earth_points = ?, isolated_on = ?, isolated_min = ? WHERE reference = ?",
                (who, earths, day.isoformat() if day else None, minute, permit.reference),
            )
            store.execute(
                "UPDATE electrical_sections SET status = 'isolated' WHERE code = ?",
                (electrical.code,),
            )
        elif wanted == "surrendered":
            require_second_person(
                who,
                permit.activated_by,
                "an isolation permit must be surrendered by someone other than who activated it",
            )
            if day is not None and permit.isolated_on and day.isoformat() < permit.isolated_on:
                raise ValidationError(
                    "a permit cannot be surrendered before it was isolated",
                    code="permit_moment",
                )
            store.execute(
                "UPDATE isolation_permits SET status = 'surrendered', surrendered_by = ?, "
                "surrendered_on = ?, surrendered_min = ? WHERE reference = ?",
                (who, day.isoformat() if day else None, minute, permit.reference),
            )
            remaining = store.scalar_int(
                "SELECT COUNT(*) AS n FROM isolation_permits WHERE electrical_code = ? "
                "AND status = 'active'",
                (electrical.code,),
                "n",
            )
            darkening = store.scalar_int(
                "SELECT COUNT(*) AS n FROM power_events WHERE electrical_code = ? "
                "AND status IN ('open', 'investigating') AND kind IN "
                "('dewirement', 'outage', 'arc_flash')",
                (electrical.code,),
                "n",
            )
            if not remaining and electrical.status == "isolated":
                restored = "isolated" if darkening else "energised"
                store.execute(
                    "UPDATE electrical_sections SET status = ? WHERE code = ?",
                    (restored, electrical.code),
                )
        else:
            store.execute(
                "UPDATE isolation_permits SET status = 'cancelled' WHERE reference = ?",
                (permit.reference,),
            )
        store.audit(
            who,
            f"power.permit_{wanted}",
            "isolation_permit",
            permit.reference,
            f"{permit.status}->{wanted} {electrical.code}",
        )
    return get_permit(store, reference)
