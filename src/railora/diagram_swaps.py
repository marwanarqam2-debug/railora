"""Set swaps and short-formation management.

A set swap is one unit stepping up for another on a service --
the failed set comes off, the spare goes on -- planned first,
then applied to the formation in one transaction so the service
is never left unitless by a half-finished exchange. Seat figures
are frozen at planning: what the swap did to capacity stays
auditable after formations move again. A short formation is a
service running with fewer seats than planned; recording one
states the shortfall, its cause, the mitigation and whether
passengers were told, and detection derives candidates from
diagram legs whose planned seats the formation no longer fields.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar

from railora import diagram_legs, diagrams, records, stock, timetable, values
from railora.errors import ConflictError, StateError, require_transition
from railora.store import Store, utc_now_iso

_SERVICE_RENAME: dict[str, str] = {
    "diagram_reference": "diagram",
    "service_code": "service",
    "service_date": "date",
}

SWAP_REASONS = ("failure", "maintenance", "short_formation", "step_up", "contingency")
SWAP_STATUSES = ("planned", "applied", "cancelled")
_SWAP_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "planned": ("applied", "cancelled"),
    "applied": (),
    "cancelled": (),
}
SHORT_CAUSES = ("stock_failure", "maintenance", "crew_shortage", "disruption", "other")
SHORT_MITIGATIONS = ("none", "step_up", "strengthen", "cancel_service", "accept")
SHORT_STATUSES = ("open", "mitigated", "closed")
_SHORT_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "open": ("mitigated", "closed"),
    "mitigated": ("closed",),
    "closed": (),
}


@dataclass(frozen=True)
class DiagramSwap(records.ReferencedRecord):
    id: int
    reference: str
    diagram_id: int | None
    service_id: int
    out_unit_id: int
    in_unit_id: int
    reason: str
    status: str
    seats_before: int
    seats_after: int
    notice_issued: bool
    planned_by: str
    created_at: str
    applied_by: str | None = None
    applied_at: str | None = None
    diagram_reference: str | None = None
    service_code: str = ""
    service_date: str = ""
    out_unit_code: str = ""
    in_unit_code: str = ""

    presentation_drop_extra = ("diagram_id", "service_id", "out_unit_id", "in_unit_id")
    presentation_rename: ClassVar[dict[str, str]] = {
        **_SERVICE_RENAME,
        "out_unit_code": "out_unit",
        "in_unit_code": "in_unit",
    }

    presentation_computed = (("seats_delta", "seats_delta"),)

    @property
    def seats_delta(self) -> int:
        return self.seats_after - self.seats_before


@dataclass(frozen=True)
class ShortFormation(records.ReferencedRecord):
    id: int
    reference: str
    service_id: int
    diagram_id: int | None
    planned_seats: int
    actual_seats: int
    cause: str
    mitigation: str
    status: str
    notice_issued: bool
    recorded_by: str
    created_at: str
    closed_by: str | None = None
    closed_at: str | None = None
    diagram_reference: str | None = None
    service_code: str = ""
    service_date: str = ""

    presentation_drop_extra = ("service_id", "diagram_id")
    presentation_rename: ClassVar[dict[str, str]] = _SERVICE_RENAME

    presentation_computed = (
        ("shortfall_seats", "shortfall_seats"),
        ("shortfall_percent", "shortfall_percent"),
    )

    @property
    def shortfall_seats(self) -> int:
        return self.planned_seats - self.actual_seats

    @property
    def shortfall_percent(self) -> float:
        return round(self.shortfall_seats * 100 / self.planned_seats, 1)


_SWAP_SELECT = (
    "SELECT w.*, d.reference AS diagram_reference, s.code AS service_code, "
    "s.service_date AS service_date, o.code AS out_unit_code, i.code AS in_unit_code "
    "FROM diagram_swaps w JOIN services s ON s.id = w.service_id "
    "JOIN stock_units o ON o.id = w.out_unit_id "
    "JOIN stock_units i ON i.id = w.in_unit_id "
    "LEFT JOIN unit_diagrams d ON d.id = w.diagram_id "
)
_swap_from_row = records.row_factory(DiagramSwap)
get_swap = records.reference_getter(
    _SWAP_SELECT + "WHERE w.reference = ?", _swap_from_row, "diagram swap"
)

_SHORT_SELECT = (
    "SELECT f.*, d.reference AS diagram_reference, s.code AS service_code, "
    "s.service_date AS service_date FROM short_formations f "
    "JOIN services s ON s.id = f.service_id "
    "LEFT JOIN unit_diagrams d ON d.id = f.diagram_id "
)
_short_from_row = records.row_factory(ShortFormation)
get_short_formation = records.reference_getter(
    _SHORT_SELECT + "WHERE f.reference = ?", _short_from_row, "short formation"
)


def list_swaps(
    store: Store, *, status: str | None = None, on_date: str | None = None
) -> list[DiagramSwap]:
    """Set swaps by status and service date."""
    swap_status = values.choice_or_none(status, SWAP_STATUSES, field="status")
    swap_day = values.date_or_none(on_date, field="date")
    return store.query(
        _SWAP_SELECT + "WHERE (? IS NULL OR w.status = ?) AND (? IS NULL OR s.service_date = ?) "
        "ORDER BY s.service_date, s.code, w.reference",
        records.nullable_params(swap_status, swap_day),
        _swap_from_row,
    )


def plan_swap(
    store: Store,
    actor: str | None,
    service_code: str,
    service_date: str,
    out_unit_code: str,
    in_unit_code: str,
    *,
    reason: str,
    diagram_reference: str | None = None,
    notice_issued: bool = False,
) -> DiagramSwap:
    """Plan one unit stepping up for another on a service.

    The outgoing unit must be in the formation and the incoming
    unit must not be; seat figures freeze here. A named diagram
    must be the outgoing unit's diagram for that service, so a
    swap cannot be filed against a plan it does not change.
    """
    swap_reason = values.require_choice(reason, SWAP_REASONS, field="reason")
    with store.mutation(actor) as who:
        swap_service = timetable.get_service(store, service_code, service_date)
        if swap_service.status in ("completed", "cancelled"):
            raise StateError(
                f"cannot swap stock on a {swap_service.status} service",
                code="swap_service_closed",
            )
        out_unit = stock.get_unit(store, out_unit_code)
        in_unit = stock.get_unit(store, in_unit_code)
        if out_unit.id == in_unit.id:
            raise ConflictError("a swap needs two different units", code="swap_same_unit")
        formation_units = stock.formation(store, swap_service)
        formation_ids = {formed.id for formed in formation_units}
        if out_unit.id not in formation_ids:
            raise ConflictError(
                f"unit {out_unit.code} is not in the formation of {swap_service.code}",
                code="swap_out_not_formed",
            )
        if in_unit.id in formation_ids:
            raise ConflictError(
                f"unit {in_unit.code} is already in the formation of {swap_service.code}",
                code="swap_in_formed",
            )
        swap_diagram = diagrams.diagram_or_none(store, diagram_reference)
        if swap_diagram is not None:
            if swap_diagram.unit_id != out_unit.id:
                raise ConflictError(
                    f"diagram {swap_diagram.reference} is {swap_diagram.unit_code}'s, "
                    f"not {out_unit.code}'s",
                    code="swap_diagram_unit",
                )
            diagram_service_ids = {
                leg.service_id for leg in diagram_legs.diagram_legs(store, swap_diagram)
            }
            if swap_service.id not in diagram_service_ids:
                raise ConflictError(
                    f"service {swap_service.code} is not a leg of {swap_diagram.reference}",
                    code="swap_diagram_service",
                )
        seats_before = sum(formed.seats for formed in formation_units)
        seats_after = seats_before - out_unit.seats + in_unit.seats
        swap_reference = records.new_reference(store, "diagram_swaps", "SWP")
        store.insert_audited(
            who,
            "INSERT INTO diagram_swaps(reference, diagram_id, service_id, "
            "out_unit_id, in_unit_id, reason, status, seats_before, seats_after, "
            "notice_issued, planned_by, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, 'planned', ?, ?, ?, ?, ?)",
            (
                swap_reference,
                swap_diagram.id if swap_diagram else None,
                swap_service.id,
                out_unit.id,
                in_unit.id,
                swap_reason,
                seats_before,
                seats_after,
                int(notice_issued),
            ),
            ("diagram.swap_plan", "diagram_swap", swap_reference, swap_service.ref),
        )
    return get_swap(store, swap_reference)


def transition_swap(store: Store, actor: str | None, reference: str, target: str) -> DiagramSwap:
    """Apply or cancel a planned swap.

    Applying exchanges the formation in the same transaction:
    the outgoing unit comes off and the incoming unit goes on
    through the ordinary assignment checks, so a unit that has
    become unavailable, defective or double-booked since planning
    refuses the swap whole rather than leaving the service short.
    """
    wanted_swap_status = values.require_choice(target, SWAP_STATUSES, field="status")
    with store.mutation(actor) as who:
        swap = get_swap(store, reference)
        require_transition(
            f"swap {swap.reference}", swap.status, wanted_swap_status, _SWAP_TRANSITIONS
        )
        if wanted_swap_status == "applied":
            stock.unassign_unit(
                store, who, swap.service_code, swap.service_date, swap.out_unit_code
            )
            stock.assign_unit(store, who, swap.service_code, swap.service_date, swap.in_unit_code)
            store.execute(
                "UPDATE diagram_swaps SET status = 'applied', applied_by = ?, "
                "applied_at = ? WHERE id = ?",
                (who, utc_now_iso(), swap.id),
            )
        else:
            store.execute("UPDATE diagram_swaps SET status = 'cancelled' WHERE id = ?", (swap.id,))
        store.audit(
            who,
            f"diagram.swap_{wanted_swap_status}",
            "diagram_swap",
            swap.reference,
            f"{swap.out_unit_code}->{swap.in_unit_code}",
        )
    return get_swap(store, reference)


def list_short_formations(
    store: Store, *, status: str | None = None, on_date: str | None = None
) -> list[ShortFormation]:
    """Short formations by status and service date, worst first."""
    short_status = values.choice_or_none(status, SHORT_STATUSES, field="status")
    short_day = values.date_or_none(on_date, field="date")
    return store.query(
        _SHORT_SELECT + "WHERE (? IS NULL OR f.status = ?) AND (? IS NULL OR s.service_date = ?) "
        "ORDER BY (f.planned_seats - f.actual_seats) DESC, s.service_date, s.code",
        records.nullable_params(short_status, short_day),
        _short_from_row,
    )


def _planned_seats_for(
    store: Store,
    service: timetable.Service,
    diagram: diagrams.UnitDiagram | None,
    stated_planned: int | None,
) -> int:
    """Planned seats: stated, else the diagram leg, else required."""
    if stated_planned is not None:
        return values.int_range(stated_planned, "planned_seats", 1, 5000)
    if diagram is not None:
        for planned_leg in diagram_legs.diagram_legs(store, diagram):
            if planned_leg.service_id == service.id and planned_leg.planned_seats:
                return planned_leg.planned_seats
        if diagram.required_seats:
            return diagram.required_seats
    raise ConflictError(
        "planned seats unstated: pass --planned-seats or name a diagram that states them",
        code="short_planned_unstated",
    )


def record_short_formation(
    store: Store,
    actor: str | None,
    service_code: str,
    service_date: str,
    *,
    cause: str,
    planned_seats: int | None = None,
    actual_seats: int | None = None,
    mitigation: str = "none",
    notice_issued: bool = False,
    diagram_reference: str | None = None,
) -> ShortFormation:
    """Record a service running short of its planned seats.

    Actual seats derive from the formation when unstated, planned
    seats from the diagram leg when unstated; a formation that
    fields its plan refuses the record, because a full train is
    not a short formation however it was formed.
    """
    short_cause = values.require_choice(cause, SHORT_CAUSES, field="cause")
    short_mitigation = values.require_choice(mitigation, SHORT_MITIGATIONS, field="mitigation")
    with store.mutation(actor) as who:
        short_service = timetable.get_service(store, service_code, service_date)
        short_diagram = diagrams.diagram_or_none(store, diagram_reference)
        planned = _planned_seats_for(store, short_service, short_diagram, planned_seats)
        actual = (
            values.int_range(actual_seats, "actual_seats", 0, 5000)
            if actual_seats is not None
            else stock.formation_seats(store, short_service)
        )
        if actual >= planned:
            raise ConflictError(
                f"{short_service.code} fields {actual} seats against planned "
                f"{planned}; not a short formation",
                code="short_not_short",
            )
        open_short_duplicate = store.fetchone(
            "SELECT reference FROM short_formations WHERE service_id = ? AND status <> 'closed'",
            (short_service.id,),
        )
        if open_short_duplicate is not None:
            raise ConflictError(
                f"{short_service.code} already has open short formation "
                f"{open_short_duplicate['reference']}",
                code="short_exists",
            )
        short_reference = records.new_reference(store, "short_formations", "SHF")
        store.insert_audited(
            who,
            "INSERT INTO short_formations(reference, service_id, diagram_id, "
            "planned_seats, actual_seats, cause, mitigation, status, "
            "notice_issued, recorded_by, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                short_reference,
                short_service.id,
                short_diagram.id if short_diagram else None,
                planned,
                actual,
                short_cause,
                short_mitigation,
                "mitigated" if short_mitigation != "none" else "open",
                int(notice_issued),
            ),
            ("diagram.short_record", "short_formation", short_reference, short_service.ref),
        )
    return get_short_formation(store, short_reference)


def transition_short_formation(
    store: Store,
    actor: str | None,
    reference: str,
    target: str,
    *,
    mitigation: str | None = None,
    notice_issued: bool | None = None,
) -> ShortFormation:
    """Mitigate or close a short formation, stating what was done."""
    wanted_short_status = values.require_choice(target, SHORT_STATUSES, field="status")
    chosen_mitigation = values.choice_or_none(mitigation, SHORT_MITIGATIONS, field="mitigation")
    with store.mutation(actor) as who:
        short = get_short_formation(store, reference)
        require_transition(
            f"short formation {short.reference}",
            short.status,
            wanted_short_status,
            _SHORT_TRANSITIONS,
        )
        effective_mitigation = chosen_mitigation or short.mitigation
        if wanted_short_status == "mitigated" and effective_mitigation == "none":
            raise ConflictError(
                "mitigating states the mitigation: step_up, strengthen, cancel_service or accept",
                code="short_mitigation_unstated",
            )
        store.execute(
            "UPDATE short_formations SET status = ?, mitigation = ?, "
            "notice_issued = ?, closed_by = ?, closed_at = ? WHERE id = ?",
            (
                wanted_short_status,
                effective_mitigation,
                int(short.notice_issued if notice_issued is None else notice_issued),
                who if wanted_short_status == "closed" else None,
                utc_now_iso() if wanted_short_status == "closed" else None,
                short.id,
            ),
        )
        store.audit(
            who,
            f"diagram.short_{wanted_short_status}",
            "short_formation",
            short.reference,
            effective_mitigation,
        )
    return get_short_formation(store, reference)


def detect_short_formations(store: Store, on_date: str) -> values.Report:
    """Diagram legs whose formation no longer fields planned seats.

    Detection only: recording stays a human act with a cause, so
    a candidate here is a prompt, never an auto-filed record.
    """
    detect_day = values.on_day(on_date)
    candidates: list[values.Report] = []
    for detect_diagram in diagrams.list_diagrams(store, on_date=detect_day.isoformat()):
        if detect_diagram.status not in ("published", "completed"):
            continue
        for detect_leg in diagram_legs.diagram_legs(store, detect_diagram):
            if detect_leg.leg_kind != "service" or not detect_leg.service_code:
                continue
            seat_floor = max(detect_leg.planned_seats, detect_diagram.required_seats)
            if not seat_floor:
                continue
            detect_service = timetable.get_service(
                store, detect_leg.service_code, detect_day.isoformat()
            )
            if detect_service.status == "cancelled":
                continue
            actual_seats = stock.formation_seats(store, detect_service)
            if actual_seats >= seat_floor:
                continue
            recorded_short = store.fetchone(
                "SELECT reference FROM short_formations WHERE service_id = ? "
                "AND status <> 'closed'",
                (detect_service.id,),
            )
            candidates.append(
                {
                    **detect_service.identity_fields(),
                    "diagram": detect_diagram.reference,
                    "unit": detect_diagram.unit_code,
                    "planned_seats": seat_floor,
                    "actual_seats": actual_seats,
                    "shortfall_seats": seat_floor - actual_seats,
                    "recorded": recorded_short["reference"] if recorded_short else None,
                }
            )
    return {
        "as_of": detect_day.isoformat(),
        "candidates": candidates,
        "count": len(candidates),
        "unrecorded": sum(1 for candidate in candidates if not candidate["recorded"]),
        "partial": bool(candidates),
    }
