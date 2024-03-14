"""Unit diagrams: one unit's planned day, chained leg by leg.

A diagram chains the revenue services a unit works with the
joining work between them -- turnarounds at a station, empty-stock
moves, stabling and maintenance at a depot -- so the day can be
judged whole: does the unit start where the diagram says, arrive
where the next leg departs, get its minimum turnaround, and end
where tomorrow needs it? Chaining rules live here, once;
feasibility against power, structures, maintenance windows and
stabling lives in :mod:`railora.diagram_feasibility`, swaps and
short formations in :mod:`railora.diagram_swaps`, and efficiency,
contingency and crew linkage in :mod:`railora.diagram_reports`.
A contingency diagram is the same shape declared against a
disruption, never a second register.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from itertools import pairwise
from typing import ClassVar

from railora import depots, network, records, stock, timetable, values
from railora.errors import ConflictError, NotFoundError, StateError, require_transition
from railora.store import Store, utc_now_iso

DIAGRAM_KINDS = ("base", "contingency")
DIAGRAM_STATUSES = ("draft", "published", "completed", "cancelled")
LEG_KINDS = ("service", "empty", "turnaround", "stabling", "maintenance")
_DIAGRAM_TRANSITIONS: dict[str, tuple[str, ...]] = {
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

get_diagram = records.reference_getter(
    _DIAGRAM_SELECT + "WHERE d.reference = ?", _diagram_from_row, "unit diagram"
)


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


_LEG_SELECT = (
    "SELECT l.*, s.code AS service_code, s.service_date AS service_date, "
    "r.code AS road_code FROM diagram_legs l "
    "LEFT JOIN services s ON s.id = l.service_id "
    "LEFT JOIN depot_roads r ON r.id = l.road_id "
)
_leg_from_row = records.row_factory(DiagramLeg)


def diagram_legs(store: Store, diagram: UnitDiagram) -> list[DiagramLeg]:
    """Every leg of one diagram in sequence order."""
    return store.query(
        _LEG_SELECT + "WHERE l.diagram_id = ? ORDER BY l.seq",
        (diagram.id,),
        _leg_from_row,
    )


def _service_leg_shape(
    store: Store, diagram: UnitDiagram, service_code: str
) -> tuple[timetable.Service, int, int, str, str, int]:
    """A service leg's window, ends and distance, from the timetable."""
    leg_service = timetable.get_service(store, service_code, diagram.diagram_date)
    if leg_service.status == "cancelled":
        raise StateError(
            f"service {leg_service.code} is cancelled and cannot be diagrammed",
            code="diagram_service_cancelled",
        )
    if len(leg_service.stops) < 2:
        raise StateError(
            f"service {leg_service.code} needs origin and destination stops first",
            code="diagram_service_incomplete",
        )
    section_map = network.sections_by_pair(store)
    leg_distance_m = 0
    for previous_stop, current_stop in zip(leg_service.stops, leg_service.stops[1:], strict=False):
        leg_section = section_map.get((previous_stop.station_code, current_stop.station_code))
        if leg_section is not None:
            leg_distance_m += leg_section.length_m
    return (
        leg_service,
        leg_service.stops[0].end_min,
        leg_service.stops[-1].start_min,
        leg_service.stops[0].station_code,
        leg_service.stops[-1].station_code,
        leg_distance_m,
    )


def add_leg(
    store: Store,
    actor: str | None,
    reference: str,
    leg_kind: str,
    *,
    service_code: str | None = None,
    from_station: str | None = None,
    to_station: str | None = None,
    starts_min: int | None = None,
    ends_min: int | None = None,
    depot_code: str | None = None,
    road_code: str | None = None,
    planned_seats: int = 0,
    planned_units: int = 1,
    distance_m: int = 0,
    notes: str = "",
) -> DiagramLeg:
    """Append one leg to a draft diagram, chaining from the last.

    A service leg takes its window, ends and distance from the
    timetable, never from typed figures that could disagree with
    it. Joining legs state their own window and ends. Either way
    the leg must depart where the previous leg arrived and not
    before it arrived; a gap is stated as a turnaround or stabling
    leg, not left silent.
    """
    wanted_kind = values.require_choice(leg_kind, LEG_KINDS, field="leg_kind")
    seats_planned = values.int_range(planned_seats, "planned_seats", 0, 5000)
    units_planned = values.int_range(planned_units, "planned_units", 1, 20)
    stated_distance_m = values.int_range(distance_m, "distance_m", 0, 2000000)
    leg_notes = values.optional_text(notes, field="notes", max_length=500)
    with store.mutation(actor) as who:
        diagram = get_diagram(store, reference)
        if diagram.status != "draft":
            raise StateError(
                f"diagram {diagram.reference} is {diagram.status}; legs change only in draft",
                code="diagram_not_draft",
            )
        existing_legs = diagram_legs(store, diagram)
        service_id: int | None = None
        if wanted_kind == "service":
            if not service_code:
                raise ConflictError(
                    "a service leg must name its service", code="diagram_leg_service"
                )
            (
                leg_service,
                leg_starts,
                leg_ends,
                leg_from,
                leg_to,
                leg_distance,
            ) = _service_leg_shape(store, diagram, service_code)
            service_id = leg_service.id
            if any(leg.service_id == service_id for leg in existing_legs):
                raise ConflictError(
                    f"service {leg_service.code} is already a leg of {diagram.reference}",
                    code="diagram_leg_duplicate",
                )
        else:
            if service_code:
                raise ConflictError(
                    f"a {wanted_kind} leg names no service", code="diagram_leg_service"
                )
            if starts_min is None or ends_min is None or not from_station:
                raise ConflictError(
                    f"a {wanted_kind} leg states --from, --starts and --ends",
                    code="diagram_leg_window",
                )
            leg_starts = values.int_range(starts_min, "starts_min", 0, 2879)
            leg_ends = values.int_range(ends_min, "ends_min", 1, 2879)
            if leg_ends <= leg_starts:
                raise ConflictError("a leg must end after it starts", code="diagram_leg_window")
            leg_from = network.get_station(store, from_station).code
            leg_to = (
                leg_from
                if wanted_kind == "turnaround"
                else network.get_station(store, to_station or "").code
            )
            leg_distance = stated_distance_m
            if wanted_kind == "empty" and leg_from == leg_to:
                raise ConflictError(
                    "an empty-stock move goes somewhere; use turnaround to stay",
                    code="diagram_leg_empty",
                )
        leg_depot: str | None = None
        road_id: int | None = None
        if depot_code or wanted_kind in ("stabling", "maintenance"):
            if not depot_code:
                raise ConflictError(
                    f"a {wanted_kind} leg names its depot", code="diagram_leg_depot"
                )
            leg_depot = depots.active_depot(store, depot_code).code
            if road_code:
                road_id = depots.open_road(store, leg_depot, road_code).id
        expected_from = existing_legs[-1].to_station if existing_legs else diagram.start_station
        if leg_from != expected_from:
            raise ConflictError(
                f"leg departs {leg_from} but the diagram is at {expected_from}; "
                "chain an empty move first",
                code="diagram_leg_chain",
            )
        if existing_legs and leg_starts < existing_legs[-1].ends_min:
            raise ConflictError(
                f"leg starts {values.format_clock(leg_starts)} before the previous "
                f"leg ends {values.format_clock(existing_legs[-1].ends_min)}",
                code="diagram_leg_overlap",
            )
        leg_seq = len(existing_legs) + 1
        store.execute(
            "INSERT INTO diagram_legs(diagram_id, seq, leg_kind, service_id, "
            "from_station, to_station, starts_min, ends_min, depot_code, road_id, "
            "planned_seats, planned_units, distance_m, notes) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                diagram.id,
                leg_seq,
                wanted_kind,
                service_id,
                leg_from,
                leg_to,
                leg_starts,
                leg_ends,
                leg_depot,
                road_id,
                seats_planned,
                units_planned,
                leg_distance,
                leg_notes,
            ),
        )
        store.audit(
            who, "diagram.leg", "unit_diagram", diagram.reference, f"{leg_seq}:{wanted_kind}"
        )
    return diagram_legs(store, get_diagram(store, reference))[-1]


def remove_leg(store: Store, actor: str | None, reference: str, seq: int) -> values.Report:
    """Drop one leg from a draft diagram and renumber the rest."""
    leg_seq = values.int_range(seq, "seq", 1, 10000)
    with store.mutation(actor) as who:
        diagram = get_diagram(store, reference)
        if diagram.status != "draft":
            raise StateError(
                f"diagram {diagram.reference} is {diagram.status}; legs change only in draft",
                code="diagram_not_draft",
            )
        removed = store.delete_count(
            "DELETE FROM diagram_legs WHERE diagram_id = ? AND seq = ?",
            (diagram.id, leg_seq),
        )
        if removed == 0:
            raise NotFoundError(
                f"diagram {diagram.reference} has no leg {leg_seq}", code="diagram_leg_missing"
            )
        # Renumber through a negative offset so the unique
        # (diagram, seq) constraint never sees two legs share a seq.
        store.execute(
            "UPDATE diagram_legs SET seq = -seq WHERE diagram_id = ? AND seq > ?",
            (diagram.id, leg_seq),
        )
        store.execute(
            "UPDATE diagram_legs SET seq = -seq - 1 WHERE diagram_id = ? AND seq < 0",
            (diagram.id,),
        )
        store.audit(who, "diagram.unleg", "unit_diagram", diagram.reference, str(leg_seq))
    return diagram_detail(store, reference)


def chain_problems(diagram: UnitDiagram, legs: list[DiagramLeg]) -> list[str]:
    """Why a diagram's legs do not chain into one workable day."""
    problems: list[str] = []
    if not legs:
        return ["diagram has no legs"]
    if legs[0].from_station != diagram.start_station:
        problems.append(
            f"first leg departs {legs[0].from_station}, diagram starts at {diagram.start_station}"
        )
    for previous_leg, current_leg in pairwise(legs):
        if current_leg.from_station != previous_leg.to_station:
            problems.append(
                f"leg {current_leg.seq} departs {current_leg.from_station} but leg "
                f"{previous_leg.seq} arrived {previous_leg.to_station}"
            )
        if current_leg.starts_min < previous_leg.ends_min:
            problems.append(f"leg {current_leg.seq} starts before leg {previous_leg.seq} ends")
        if (
            previous_leg.leg_kind == "service"
            and current_leg.leg_kind == "service"
            and current_leg.starts_min - previous_leg.ends_min < diagram.min_turnaround_min
        ):
            problems.append(
                f"turnaround before leg {current_leg.seq} is "
                f"{current_leg.starts_min - previous_leg.ends_min} min; "
                f"{diagram.min_turnaround_min} required"
            )
    if diagram.end_station and legs[-1].to_station != diagram.end_station:
        problems.append(f"diagram ends at {legs[-1].to_station}, planned end {diagram.end_station}")
    return problems


def diagram_summary(legs: list[DiagramLeg]) -> values.Report:
    """Derived day shape: minutes by leg kind, distance, idle time."""
    minutes_by_kind: dict[str, int] = dict.fromkeys(LEG_KINDS, 0)
    for summary_leg in legs:
        minutes_by_kind[summary_leg.leg_kind] += summary_leg.duration_min
    span_min = legs[-1].ends_min - legs[0].starts_min if legs else 0
    busy_min = sum(minutes_by_kind.values())
    return {
        "legs": len(legs),
        "service_legs": minutes_by_kind["service"]
        and sum(1 for counted_leg in legs if counted_leg.leg_kind == "service"),
        "span_min": span_min,
        "minutes_by_kind": minutes_by_kind,
        "idle_min": span_min - busy_min,
        "distance_m": sum(summary_leg.distance_m for summary_leg in legs),
        "empty_distance_m": sum(
            summary_leg.distance_m for summary_leg in legs if summary_leg.leg_kind == "empty"
        ),
        "starts": values.format_clock(legs[0].starts_min) if legs else None,
        "ends": values.format_clock(legs[-1].ends_min) if legs else None,
        "end_station": legs[-1].to_station if legs else None,
    }


def diagram_detail(store: Store, reference: str) -> values.Report:
    """One diagram with its legs, summary and chaining problems."""
    detail_diagram = get_diagram(store, reference)
    detail_legs = diagram_legs(store, detail_diagram)
    detail_problems = chain_problems(detail_diagram, detail_legs)
    return {
        **detail_diagram.to_dict(),
        "legs": [detail_leg.to_dict() for detail_leg in detail_legs],
        "summary": diagram_summary(detail_legs),
        "problems": detail_problems,
        "partial": bool(detail_problems),
    }


def transition_diagram(store: Store, actor: str | None, reference: str, target: str) -> UnitDiagram:
    """Publish, complete or cancel a diagram.

    Publishing is refused while the legs do not chain, so a
    published diagram is a day the unit can physically work in
    sequence; deeper feasibility is judged separately and can be
    re-run as the registers move.
    """
    wanted_status = values.require_choice(target, DIAGRAM_STATUSES, field="status")
    with store.mutation(actor) as who:
        diagram = get_diagram(store, reference)
        require_transition(
            f"diagram {diagram.reference}", diagram.status, wanted_status, _DIAGRAM_TRANSITIONS
        )
        if wanted_status == "published":
            publish_problems = chain_problems(diagram, diagram_legs(store, diagram))
            if publish_problems:
                raise ConflictError(
                    f"cannot publish {diagram.reference}: {publish_problems[0]}",
                    code="diagram_chain",
                )
            store.execute(
                "UPDATE unit_diagrams SET status = 'published', published_by = ?, "
                "published_at = ? WHERE id = ?",
                (who, utc_now_iso(), diagram.id),
            )
        else:
            store.execute(
                "UPDATE unit_diagrams SET status = ? WHERE id = ?",
                (wanted_status, diagram.id),
            )
        store.audit(
            who, f"diagram.{wanted_status}", "unit_diagram", diagram.reference, diagram.unit_code
        )
    return get_diagram(store, reference)


def copy_diagram(
    store: Store,
    actor: str | None,
    reference: str,
    *,
    diagram_date: str,
    unit_code: str | None = None,
    kind: str | None = None,
    disruption_reference: str | None = None,
) -> UnitDiagram:
    """Copy a diagram to another date/unit as a fresh draft.

    Service legs rebind to the same service codes on the new
    date; a service that does not run that day refuses the copy
    rather than silently dropping the leg. This is how a base
    diagram becomes tomorrow's plan or a contingency variant.
    """
    source_diagram = get_diagram(store, reference)
    source_legs = diagram_legs(store, source_diagram)
    copied = create_diagram(
        store,
        actor,
        unit_code or source_diagram.unit_code,
        diagram_date,
        start_station=source_diagram.start_station,
        kind=kind or source_diagram.kind,
        disruption_reference=disruption_reference or source_diagram.disruption_reference,
        end_station=source_diagram.end_station,
        depot_code=source_diagram.depot_code,
        min_turnaround_min=source_diagram.min_turnaround_min,
        required_seats=source_diagram.required_seats,
        notes=source_diagram.notes,
    )
    for source_leg in source_legs:
        add_leg(
            store,
            actor,
            copied.reference,
            source_leg.leg_kind,
            service_code=source_leg.service_code,
            from_station=source_leg.from_station,
            to_station=source_leg.to_station,
            starts_min=source_leg.starts_min,
            ends_min=source_leg.ends_min,
            depot_code=source_leg.depot_code,
            road_code=source_leg.road_code,
            planned_seats=source_leg.planned_seats,
            planned_units=source_leg.planned_units,
            distance_m=source_leg.distance_m,
            notes=source_leg.notes,
        )
    return get_diagram(store, copied.reference)


def diagram_day(day_text: str) -> date:
    """A diagram date as a date, for callers doing day arithmetic."""
    return values.parse_date(day_text, field="date")
