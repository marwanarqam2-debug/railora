"""Diagram feasibility and maintenance windows.

A chained diagram can still be unworkable: the unit may not fit
the structures on its route, may not collect current from the
electrical sections over it, may be due at a depot for an exam
halfway through the day, or may stable overnight on a road too
short or unelectrified for it. Feasibility judges the whole day
against those registers at once, reusing the same compatibility
answers stock assignment and power planning already trust, so a
diagram cannot pass here and fail there. Maintenance windows --
when a unit must be at a depot, and why -- are registered here
because feasibility is their consumer.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import ClassVar

from railora import (
    depots,
    diagram_legs,
    diagrams,
    electrification,
    power_compatibility,
    records,
    scheduling,
    stock,
    structures,
    timetable,
    values,
)
from railora.errors import ConflictError
from railora.records import insert_register
from railora.store import Store

WINDOW_KINDS = ("exam", "repair", "fuel", "wash", "clean")
WINDOW_STATUSES = ("planned", "booked", "in_progress", "completed", "cancelled")
_WINDOW_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "planned": ("booked", "cancelled"),
    "booked": ("in_progress", "cancelled"),
    "in_progress": ("completed", "cancelled"),
    "completed": (),
    "cancelled": (),
}
# Kinds that take the unit out of traffic for their whole span.
_HARD_WINDOW_KINDS = ("exam", "repair")


@dataclass(frozen=True)
class MaintenanceWindow(records.ReferencedRecord):
    id: int
    reference: str
    unit_id: int
    depot_code: str
    kind: str
    starts_on: str
    starts_min: int
    ends_on: str
    ends_min: int
    status: str
    maintenance_record_id: int | None
    notes: str
    created_by: str
    created_at: str
    unit_code: str = ""

    presentation_drop_extra = ("unit_id", "maintenance_record_id")
    presentation_rename: ClassVar[dict[str, str]] = {"unit_code": "unit"}
    presentation_clocks = (("starts", "starts_min"), ("ends", "ends_min"))
    presentation_computed = (("duration_min", "duration_min"),)

    @property
    def duration_min(self) -> int:
        start_moment = (
            date.fromisoformat(self.starts_on).toordinal() * 1440 + self.starts_min
        )
        end_moment = date.fromisoformat(self.ends_on).toordinal() * 1440 + self.ends_min
        return end_moment - start_moment


_WINDOW_SELECT = (
    "SELECT w.*, u.code AS unit_code FROM maintenance_windows w "
    "JOIN stock_units u ON u.id = w.unit_id "
)
_window_from_row = records.row_factory(MaintenanceWindow)

get_window = records.reference_getter(
    _WINDOW_SELECT + "WHERE w.reference = ?", _window_from_row, "maintenance window"
)


def list_windows(
    store: Store,
    *,
    unit_code: str | None = None,
    depot_code: str | None = None,
    status: str | None = None,
    on_date: str | None = None,
) -> list[MaintenanceWindow]:
    """Maintenance windows by unit, depot, status or covering date."""
    window_unit = stock.get_unit(store, unit_code).code if unit_code else None
    window_depot = depots.get_depot(store, depot_code).code if depot_code else None
    window_status = values.choice_or_none(status, WINDOW_STATUSES, field="status")
    window_day = values.date_or_none(on_date, field="date")
    return store.query(
        _WINDOW_SELECT
        + "WHERE (? IS NULL OR u.code = ?) AND (? IS NULL OR w.depot_code = ?) "
        "AND (? IS NULL OR w.status = ?) "
        "AND (? IS NULL OR (w.starts_on <= ? AND w.ends_on >= ?)) "
        "ORDER BY w.starts_on, w.starts_min, u.code",
        (
            *records.nullable_params(window_unit, window_depot, window_status),
            window_day,
            window_day,
            window_day,
        ),
        _window_from_row,
    )


def book_window(
    store: Store,
    actor: str | None,
    unit_code: str,
    depot_code: str,
    kind: str,
    *,
    starts_on: str,
    starts_min: int,
    ends_on: str,
    ends_min: int,
    maintenance_record_id: int | None = None,
    notes: str = "",
) -> MaintenanceWindow:
    """Book a depot window for one unit; hard windows may not overlap."""
    window_kind = values.require_choice(kind, WINDOW_KINDS, field="kind")
    window_start_day = values.parse_date(starts_on, field="starts_on")
    window_end_day = values.parse_date(ends_on, field="ends_on")
    window_start_min = values.int_range(starts_min, "starts_min", 0, 1439)
    window_end_min = values.int_range(ends_min, "ends_min", 0, 1439)
    window_notes = values.optional_text(notes, field="notes", max_length=500)
    start_moment = window_start_day.toordinal() * 1440 + window_start_min
    end_moment = window_end_day.toordinal() * 1440 + window_end_min
    if end_moment <= start_moment:
        raise ConflictError(
            "a maintenance window must end after it starts", code="window_span"
        )
    with store.mutation(actor) as who:
        window_unit = stock.get_unit(store, unit_code)
        window_depot = depots.active_depot(store, depot_code)
        if maintenance_record_id is not None:
            linked_record = store.fetchone(
                "SELECT unit_id FROM maintenance_records WHERE id = ?",
                (maintenance_record_id,),
            )
            if linked_record is None or int(linked_record["unit_id"]) != window_unit.id:
                raise ConflictError(
                    f"maintenance record {maintenance_record_id} is not "
                    f"{window_unit.code}'s record",
                    code="window_record",
                )
        if window_kind in _HARD_WINDOW_KINDS:
            for existing_window in list_windows(store, unit_code=window_unit.code):
                if existing_window.status in ("completed", "cancelled"):
                    continue
                if existing_window.kind not in _HARD_WINDOW_KINDS:
                    continue
                existing_start = (
                    date.fromisoformat(existing_window.starts_on).toordinal() * 1440
                    + existing_window.starts_min
                )
                existing_end = existing_start + existing_window.duration_min
                if start_moment < existing_end and existing_start < end_moment:
                    raise ConflictError(
                        f"unit {window_unit.code} already has {existing_window.kind} "
                        f"window {existing_window.reference} overlapping this span",
                        code="window_overlap",
                    )
        window_reference = records.new_reference(store, "maintenance_windows", "MW")
        insert_register(
            store,
            who,
            "maintenance_windows",
            (
                "diagram.window",
                "maintenance_window",
                window_reference,
                window_unit.code,
            ),
            reference=window_reference,
            unit_id=window_unit.id,
            depot_code=window_depot.code,
            kind=window_kind,
            starts_on=window_start_day.isoformat(),
            starts_min=window_start_min,
            ends_on=window_end_day.isoformat(),
            ends_min=window_end_min,
            status="planned",
            maintenance_record_id=maintenance_record_id,
            notes=window_notes,
        )
    return get_window(store, window_reference)


def transition_window(
    store: Store, actor: str | None, reference: str, target: str
) -> MaintenanceWindow:
    """Book, start, complete or cancel a maintenance window."""
    wanted = values.require_choice(target, WINDOW_STATUSES, field="status")
    window_spec = records.TransitionSpec(
        statuses=WINDOW_STATUSES,
        transitions=_WINDOW_TRANSITIONS,
        table="maintenance_windows",
        label="maintenance window",
        action_prefix="diagram.window",
        entity="maintenance_window",
    )
    return window_spec.move(
        store,
        actor,
        wanted,
        lambda: get_window(store, reference),
        lambda row, _move: row.unit_code,
    )


def _route_problems(
    store: Store, unit: stock.StockUnit, service: timetable.Service
) -> list[str]:
    """Power and structure bars on one service leg's route."""
    route_problems: list[str] = []
    electrical_by_section: dict[int, list[electrification.ElectricalSection]] = {}
    for electrical_section in electrification.list_electrical(store):
        if electrical_section.status != "retired":
            electrical_by_section.setdefault(electrical_section.section_id, []).append(
                electrical_section
            )
    unit_shape: values.Report = {
        "code": unit.code,
        "axle_load_tenths_t": unit.axle_load_tenths_t,
        "gauge_mm": unit.gauge_mm,
        "height_mm": unit.height_mm,
    }
    for traversal in scheduling.traversals(store, service):
        if unit.power == "electric" and not traversal.electrified:
            route_problems.append(
                f"{service.code}: electric unit {unit.code} over unelectrified "
                f"{traversal.from_code}-{traversal.to_code}"
            )
        if unit.power == "electric":
            live_sections = [
                section
                for section in electrical_by_section.get(traversal.section_id, [])
                if section.kind != "neutral"
            ]
            if traversal.electrified and not live_sections:
                route_problems.append(
                    f"{service.code}: no electrical section registered over "
                    f"{traversal.from_code}-{traversal.to_code}; supply unstated"
                )
            for live_section in live_sections:
                for fit_problem in power_compatibility.unit_problems(
                    live_section, unit
                ):
                    route_problems.append(f"{service.code}: {fit_problem}")
        for route_structure in structures.structures_on_section(
            store, traversal.section_id
        ):
            if route_structure.status == "closed":
                route_problems.append(
                    f"{service.code}: structure {route_structure.code} is closed"
                )
            for fit_problem in structures.unit_fit_problems(
                route_structure, unit_shape
            ):
                route_problems.append(f"{service.code}: {fit_problem}")
    return route_problems


def _window_problems(
    store: Store, diagram: diagrams.UnitDiagram, legs: list[diagrams.DiagramLeg]
) -> list[str]:
    """Maintenance windows the diagram works through or misses."""
    window_problems: list[str] = []
    diagram_day = date.fromisoformat(diagram.diagram_date)
    day_start_moment = diagram_day.toordinal() * 1440
    for window in list_windows(store, unit_code=diagram.unit_code):
        if window.status in ("completed", "cancelled"):
            continue
        window_start = (
            date.fromisoformat(window.starts_on).toordinal() * 1440 + window.starts_min
        )
        window_end = window_start + window.duration_min
        if window_end <= day_start_moment or window_start >= day_start_moment + 2880:
            continue
        for window_leg in legs:
            leg_start = day_start_moment + window_leg.starts_min
            leg_end = day_start_moment + window_leg.ends_min
            if leg_start >= window_end or window_start >= leg_end:
                continue
            if (
                window_leg.leg_kind == "maintenance"
                and window_leg.depot_code == window.depot_code
            ):
                continue
            window_problems.append(
                f"leg {window_leg.seq} ({window_leg.leg_kind}) works through "
                f"{window.kind} window {window.reference} at {window.depot_code}"
            )
            break
        if (
            window.kind in _HARD_WINDOW_KINDS
            and window.starts_on == (diagram_day + timedelta(days=1)).isoformat()
            and legs
            and legs[-1].to_station
            != depots.get_depot(store, window.depot_code).station_code
        ):
            window_problems.append(
                f"diagram ends at {legs[-1].to_station} but {window.kind} window "
                f"{window.reference} needs the unit at {window.depot_code} next morning"
            )
    return window_problems


def _stabling_problems(
    store: Store, unit: stock.StockUnit, legs: list[diagrams.DiagramLeg]
) -> list[str]:
    """Depot roads the diagram stables on that cannot take the unit."""
    stabling_problems: list[str] = []
    for stabling_leg in legs:
        if stabling_leg.leg_kind not in ("stabling", "maintenance"):
            continue
        if stabling_leg.depot_code is None:
            continue
        depot = depots.get_depot(store, stabling_leg.depot_code)
        if depot.status != "active":
            stabling_problems.append(
                f"leg {stabling_leg.seq}: depot {depot.code} is closed"
            )
            continue
        if stabling_leg.road_code:
            road = depots.get_road(
                store, stabling_leg.depot_code, stabling_leg.road_code
            )
            if road.status != "open":
                stabling_problems.append(
                    f"leg {stabling_leg.seq}: road {road.code} at {depot.code} is closed"
                )
            if unit.power == "electric" and not road.electrified:
                stabling_problems.append(
                    f"leg {stabling_leg.seq}: electric unit {unit.code} on "
                    f"unelectrified road {road.code} at {depot.code}"
                )
            free_m = road.length_m - depots.road_used_m(store, road.id)
            if unit.length_m > free_m:
                stabling_problems.append(
                    f"leg {stabling_leg.seq}: road {road.code} at {depot.code} has "
                    f"{free_m} m free; unit {unit.code} is {unit.length_m} m"
                )
    return stabling_problems


def feasibility(store: Store, reference: str) -> values.Report:
    """Judge one diagram whole: chain, unit, route, windows, roads.

    Problems bar the day as planned; warnings are what a planner
    should still see -- the unit not yet in a leg's formation, a
    leg planned below the diagram's required seats. Nothing is
    stored: re-run it after any register moves and the answer
    moves with the truth.
    """
    checked_diagram = diagrams.get_diagram(store, reference)
    checked_legs = diagram_legs.diagram_legs(store, checked_diagram)
    checked_unit = stock.get_unit(store, checked_diagram.unit_code)
    problems = diagram_legs.chain_problems(checked_diagram, checked_legs)
    feasibility_warnings: list[str] = []
    if checked_unit.status != "available":
        problems.append(
            f"unit {checked_unit.code} is {checked_unit.status}, not available"
        )
    if checked_diagram.depot_code:
        home_depot = depots.get_depot(store, checked_diagram.depot_code)
        if home_depot.status != "active":
            problems.append(f"home depot {home_depot.code} is closed")
    for feasibility_leg in checked_legs:
        if feasibility_leg.leg_kind != "service" or not feasibility_leg.service_code:
            continue
        leg_service = timetable.get_service(
            store, feasibility_leg.service_code, checked_diagram.diagram_date
        )
        problems.extend(_route_problems(store, checked_unit, leg_service))
        formation_units = stock.formation(store, leg_service)
        if checked_unit.id not in {formed.id for formed in formation_units}:
            feasibility_warnings.append(
                f"leg {feasibility_leg.seq}: unit {checked_unit.code} is not in "
                f"the formation of {leg_service.code} yet"
            )
        formation_seats = sum(formed.seats for formed in formation_units)
        seat_floor = max(feasibility_leg.planned_seats, checked_diagram.required_seats)
        if seat_floor and formation_seats and formation_seats < seat_floor:
            feasibility_warnings.append(
                f"leg {feasibility_leg.seq}: formation seats {formation_seats} "
                f"below planned {seat_floor} on {leg_service.code}"
            )
    problems.extend(_window_problems(store, checked_diagram, checked_legs))
    problems.extend(_stabling_problems(store, checked_unit, checked_legs))
    # One unit, one day: another live diagram overlapping in time.
    for other_diagram in diagrams.list_diagrams(
        store, on_date=checked_diagram.diagram_date, unit_code=checked_unit.code
    ):
        if (
            other_diagram.id == checked_diagram.id
            or other_diagram.status == "cancelled"
        ):
            continue
        other_legs = diagram_legs.diagram_legs(store, other_diagram)
        if not other_legs or not checked_legs:
            continue
        if (
            checked_legs[0].starts_min < other_legs[-1].ends_min
            and other_legs[0].starts_min < checked_legs[-1].ends_min
            and other_diagram.kind == checked_diagram.kind
        ):
            problems.append(
                f"unit {checked_unit.code} also works diagram "
                f"{other_diagram.reference} overlapping this day"
            )
    return {
        "diagram": checked_diagram.reference,
        "date": checked_diagram.diagram_date,
        "unit": checked_unit.code,
        "kind": checked_diagram.kind,
        "status": checked_diagram.status,
        "feasible": not problems,
        "problems": problems,
        "warnings": feasibility_warnings,
        "legs_checked": len(checked_legs),
        "partial": bool(problems or feasibility_warnings),
    }


def day_board(store: Store, on_date: str) -> values.Report:
    """Every diagram on a date with its feasibility verdict."""
    feasibility_board_day = values.on_day(on_date)
    board_entries = [
        feasibility(store, board_diagram.reference)
        for board_diagram in diagrams.list_diagrams(
            store, on_date=feasibility_board_day.isoformat()
        )
        if board_diagram.status != "cancelled"
    ]
    return {
        "as_of": feasibility_board_day.isoformat(),
        "diagrams": board_entries,
        "count": len(board_entries),
        "feasible": sum(1 for board_entry in board_entries if board_entry["feasible"]),
        "partial": any(bool(board_entry["partial"]) for board_entry in board_entries),
    }
