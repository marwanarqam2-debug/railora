"""Unit diagrams: one unit's planned day, chained leg by leg.

A diagram chains the revenue services a unit works with the
joining work between them -- turnarounds at a station, empty-stock
moves, stabling and maintenance at a depot -- so the day can be
judged whole: does the unit start where the diagram says, arrive
where the next leg departs, get its minimum turnaround, and end
where tomorrow needs it? Leg chaining lives in :mod:`railora.diagram_legs`;
feasibility against power, structures, maintenance windows and
stabling lives in :mod:`railora.diagram_feasibility`, swaps and
short formations in :mod:`railora.diagram_swaps`, and efficiency,
contingency and crew linkage in :mod:`railora.diagram_reports`.
A contingency diagram is the same shape declared against a
disruption, never a second register.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar

from railora import depots, network, records, stock, values
from railora.errors import ConflictError, NotFoundError
from railora.store import Store

DIAGRAM_KINDS = ("base", "contingency")
DIAGRAM_STATUSES = ("draft", "published", "completed", "cancelled")
LEG_KINDS = ("service", "empty", "turnaround", "stabling", "maintenance")
DIAGRAM_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "draft": ("published", "cancelled"),
    "published": ("completed", "cancelled"),
    "completed": (),
    "cancelled": (),
}
DEFAULT_MIN_TURNAROUND_MIN = 8
MAX_MIN_TURNAROUND_MIN = 240


@dataclass(frozen=True)
class UnitDiagram(records.ReferencedRecord):
    id: int
    reference: str
    diagram_date: str
    unit_id: int
    kind: str
    disruption_id: int | None
    status: str
    start_station: str
    end_station: str | None
    depot_code: str | None
    min_turnaround_min: int
    required_seats: int
    notes: str
    created_by: str
    created_at: str
    published_by: str | None = None
    published_at: str | None = None
    unit_code: str = ""
    disruption_reference: str | None = None
    leg_count: int = 0
    service_legs: int = 0

    presentation_drop_extra = ("unit_id", "disruption_id")
    presentation_rename: ClassVar[dict[str, str]] = {"diagram_date": "date", "unit_code": "unit"}


@dataclass(frozen=True)
class DiagramLeg(records.Record):
    id: int
    diagram_id: int
    seq: int
    leg_kind: str
    service_id: int | None
    from_station: str
    to_station: str
    starts_min: int
    ends_min: int
    depot_code: str | None
    road_id: int | None
    planned_seats: int
    planned_units: int
    distance_m: int
    notes: str
    service_code: str | None = None
    service_date: str | None = None
    road_code: str | None = None

    presentation_drop = ("id", "diagram_id", "service_id", "road_id")
    presentation_rename: ClassVar[dict[str, str]] = {
        "from_station": "from",
        "to_station": "to",
        "service_code": "service",
        "road_code": "road",
    }
    presentation_clocks = (("starts", "starts_min"), ("ends", "ends_min"))

    @property
    def duration_min(self) -> int:
        return self.ends_min - self.starts_min

    def presentation_extra(self) -> values.Report:
        return {"duration_min": self.duration_min}


_DIAGRAM_SELECT = (
    "SELECT d.*, u.code AS unit_code, x.reference AS disruption_reference, "
    "(SELECT COUNT(*) FROM diagram_legs l WHERE l.diagram_id = d.id) AS leg_count, "
    "(SELECT COUNT(*) FROM diagram_legs l WHERE l.diagram_id = d.id "
    "AND l.leg_kind = 'service') AS service_legs "
    "FROM unit_diagrams d JOIN stock_units u ON u.id = d.unit_id "
    "LEFT JOIN disruptions x ON x.id = d.disruption_id "
)
_diagram_from_row = records.row_factory(UnitDiagram)

_diagram_by_reference = records.reference_getter(
    _DIAGRAM_SELECT + "WHERE d.reference = ?", _diagram_from_row, "unit diagram"
)


def get_diagram(store: Store, reference: str) -> UnitDiagram:
    """One diagram by minted reference or ``UNIT@DATE`` shorthand.

    The shorthand names the unit's live base diagram that day --
    the form a planner types from a printed diagram -- while the
    minted reference stays the canonical identity in audit rows.
    """
    if "@" not in reference:
        return _diagram_by_reference(store, reference)
    unit_code, _, diagram_date = reference.partition("@")
    diagram_day = values.parse_date(diagram_date, field="date")
    shorthand_row = store.fetchone(
        _DIAGRAM_SELECT + "WHERE u.code = ? AND d.diagram_date = ? AND d.kind = 'base' "
        "AND d.status <> 'cancelled'",
        (values.require_code(unit_code, field="unit code"), diagram_day.isoformat()),
    )
    if shorthand_row is None:
        raise NotFoundError(
            f"unit {unit_code} has no base diagram on {diagram_day.isoformat()}",
            code="diagram_not_found",
        )
    return _diagram_from_row(shorthand_row)


def diagram_or_none(store: Store, reference: str | None) -> UnitDiagram | None:
    """An optional diagram link, validated when given."""
    return get_diagram(store, reference) if reference else None


def list_diagrams(
    store: Store,
    *,
    on_date: str | None = None,
    unit_code: str | None = None,
    status: str | None = None,
    kind: str | None = None,
) -> list[UnitDiagram]:
    """Diagrams filtered by date, unit, status and kind, day order."""
    diagram_day = values.date_or_none(on_date, field="date")
    diagram_unit = stock.get_unit(store, unit_code).code if unit_code else None
    diagram_status = values.choice_or_none(status, DIAGRAM_STATUSES, field="status")
    diagram_kind = values.choice_or_none(kind, DIAGRAM_KINDS, field="kind")
    return store.query(
        _DIAGRAM_SELECT + "WHERE (? IS NULL OR d.diagram_date = ?) "
        "AND (? IS NULL OR u.code = ?) "
        "AND (? IS NULL OR d.status = ?) "
        "AND (? IS NULL OR d.kind = ?) "
        "ORDER BY d.diagram_date, u.code, d.reference",
        records.nullable_params(diagram_day, diagram_unit, diagram_status, diagram_kind),
        _diagram_from_row,
    )


def create_diagram(
    store: Store,
    actor: str | None,
    unit_code: str,
    diagram_date: str,
    *,
    start_station: str,
    kind: str = "base",
    disruption_reference: str | None = None,
    end_station: str | None = None,
    depot_code: str | None = None,
    min_turnaround_min: int = DEFAULT_MIN_TURNAROUND_MIN,
    required_seats: int = 0,
    notes: str = "",
) -> UnitDiagram:
    """Open a draft diagram for one unit on one date.

    A contingency diagram must name the disruption it answers; a
    base diagram must name none, so the two can never be confused
    in a report. One live diagram per unit per date and kind: a
    second base plan for the same unit-day is a planning error,
    while a contingency beside the base plan is the point.
    """
    diagram_day = values.parse_date(diagram_date, field="date")
    diagram_kind = values.require_choice(kind, DIAGRAM_KINDS, field="kind")
    turnaround_floor = values.int_range(
        min_turnaround_min, "min_turnaround_min", 1, MAX_MIN_TURNAROUND_MIN
    )
    seats_required = values.int_range(required_seats, "required_seats", 0, 5000)
    diagram_notes = values.optional_text(notes, field="notes", max_length=500)
    if diagram_kind == "contingency" and not disruption_reference:
        raise ConflictError(
            "a contingency diagram must name its disruption",
            code="diagram_contingency_disruption",
        )
    if diagram_kind == "base" and disruption_reference:
        raise ConflictError(
            "a base diagram names no disruption; use kind contingency",
            code="diagram_base_disruption",
        )
    with store.mutation(actor) as who:
        diagram_unit = stock.get_unit(store, unit_code)
        diagram_start = network.get_station(store, start_station).code
        diagram_end = network.get_station(store, end_station).code if end_station else None
        diagram_depot = depots.active_depot(store, depot_code).code if depot_code else None
        disruption_id = records.linked_reference_id(
            store, "disruptions", disruption_reference, "disruption", "disruption_missing"
        )
        clash = store.fetchone(
            "SELECT reference FROM unit_diagrams WHERE unit_id = ? "
            "AND diagram_date = ? AND kind = ? AND status <> 'cancelled'",
            (diagram_unit.id, diagram_day.isoformat(), diagram_kind),
        )
        if clash is not None:
            raise ConflictError(
                f"unit {diagram_unit.code} already has a {diagram_kind} diagram "
                f"{clash['reference']} on {diagram_day.isoformat()}",
                code="diagram_exists",
            )
        diagram_reference = records.new_reference(store, "unit_diagrams", "DIA")
        store.insert_audited(
            who,
            "INSERT INTO unit_diagrams(reference, diagram_date, unit_id, kind, "
            "disruption_id, status, start_station, end_station, depot_code, "
            "min_turnaround_min, required_seats, notes, created_by, created_at) "
            "VALUES (?, ?, ?, ?, ?, 'draft', ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                diagram_reference,
                diagram_day.isoformat(),
                diagram_unit.id,
                diagram_kind,
                disruption_id,
                diagram_start,
                diagram_end,
                diagram_depot,
                turnaround_floor,
                seats_required,
                diagram_notes,
            ),
            ("diagram.create", "unit_diagram", diagram_reference, diagram_unit.code),
        )
    return get_diagram(store, diagram_reference)
