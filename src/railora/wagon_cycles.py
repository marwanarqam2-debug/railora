"""Wagon assignments: loaded and empty flows, cycle times.

An assignment is one wagon moving between two terminals, loaded
for a customer (optionally the wagon behind a freight flow) or
empty on repositioning. Planning judges the whole wagon: profile
compatibility for the load, fitness on the departure day, and no
other live assignment overlapping the planned window -- a wagon is
never in two places at once. The lifecycle then records what
actually happened: loaded, departed, arrived, unloading, released.
Planned dates judge the service level; actual dates judge the
cycle.

A cycle is the wagon's round trip read from its released
assignments: loaded days, empty days, terminal dwell between
arrival and release, and turnaround between one release and the
next departure. Empty running is stated as a share of legs and of
days, because a fleet that runs half its legs empty is a planning
fact, not a footnote.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from itertools import pairwise

from railora import (
    freight_flows,
    freight_terminals,
    invoicing_customers,
    records,
    values,
    wagon_inspections,
    wagons,
)
from railora.errors import ConflictError, Transitions, require_transition
from railora.store import Store

LOAD_STATES = ("loaded", "empty")
ASSIGNMENT_STATUSES = (
    "planned",
    "loaded",
    "in_transit",
    "arrived",
    "unloading",
    "released",
    "cancelled",
)
_TRANSITIONS: Transitions = {
    "planned": ("loaded", "in_transit", "cancelled"),
    "loaded": ("in_transit", "cancelled"),
    "in_transit": ("arrived",),
    "arrived": ("unloading", "released"),
    "unloading": ("released",),
    "released": (),
    "cancelled": (),
}
LIVE_STATUSES = ("planned", "loaded", "in_transit", "arrived", "unloading")


@dataclass(frozen=True)
class WagonAssignment(records.ReferencedRecord):
    id: int
    reference: str
    unit_code: str
    flow_reference: str | None
    customer_code: str | None
    origin_terminal: str
    destination_terminal: str
    load_state: str
    commodity: str
    hazard_class: str
    weight_kg: int
    planned_depart_on: str
    planned_arrive_on: str
    departed_on: str | None
    arrived_on: str | None
    released_on: str | None
    status: str
    created_by: str

    @property
    def transit_days(self) -> int | None:
        if not (self.departed_on and self.arrived_on):
            return None
        return (date.fromisoformat(self.arrived_on) - date.fromisoformat(self.departed_on)).days

    @property
    def dwell_days(self) -> int | None:
        if not (self.arrived_on and self.released_on):
            return None
        return (date.fromisoformat(self.released_on) - date.fromisoformat(self.arrived_on)).days

    @property
    def late_days(self) -> int | None:
        if not self.arrived_on:
            return None
        return (
            date.fromisoformat(self.arrived_on) - date.fromisoformat(self.planned_arrive_on)
        ).days

    def presentation_extra(self) -> values.Report:
        return {
            "transit_days": self.transit_days,
            "dwell_days": self.dwell_days,
            "late_days": self.late_days,
            "on_time": None if self.late_days is None else self.late_days <= 0,
        }


_SELECT = (
    "SELECT a.id, a.reference, u.code AS unit_code, "
    "f.reference AS flow_reference, a.customer_code, a.origin_terminal, "
    "a.destination_terminal, a.load_state, a.commodity, a.hazard_class, "
    "a.weight_kg, a.planned_depart_on, a.planned_arrive_on, a.departed_on, "
    "a.arrived_on, a.released_on, a.status, a.created_by "
    "FROM wagon_assignments a JOIN stock_units u ON u.id = a.unit_id "
    "LEFT JOIN freight_flows f ON f.id = a.flow_id "
)
_from_row = records.row_factory(WagonAssignment)
get_assignment = records.reference_getter(
    _SELECT + "WHERE a.reference = ?", _from_row, "wagon assignment"
)
list_assignments = records.list_factory(
    _SELECT,
    _from_row,
    "a.planned_depart_on, a.reference",
    (
        records.store_filter(
            "unit_code", "a.unit_id", lambda s, c: wagons.require_wagon(s, c).id if c else None
        ),
        records.choice_filter("status", "a.status", ASSIGNMENT_STATUSES, field="status"),
        records.choice_filter("load_state", "a.load_state", LOAD_STATES, field="load_state"),
        records.code_filter("customer_code", "a.customer_code", field="customer code"),
        records.code_filter("origin_terminal", "a.origin_terminal", field="terminal code"),
        records.code_filter(
            "destination_terminal", "a.destination_terminal", field="terminal code"
        ),
    ),
)


@dataclass(frozen=True)
class AssignmentDraft:
    unit_code: str
    origin_terminal: str
    destination_terminal: str
    load_state: str
    planned_depart_on: str
    planned_arrive_on: str
    commodity: str = ""
    hazard_class: str = "none"
    weight_kg: int = 0
    customer_code: str | None = None
    flow_reference: str | None = None


def _overlap(store: Store, unit_id: int, depart: date, arrive: date) -> WagonAssignment | None:
    rows = store.query(
        _SELECT + "WHERE a.unit_id = ? AND a.status IN "
        "('planned', 'loaded', 'in_transit', 'arrived', 'unloading') "
        "AND a.planned_depart_on <= ? AND ? <= a.planned_arrive_on "
        "ORDER BY a.planned_depart_on LIMIT 1",
        (unit_id, arrive.isoformat(), depart.isoformat()),
        _from_row,
    )
    return rows[0] if rows else None


def plan_assignment(store: Store, actor: str | None, draft: AssignmentDraft) -> WagonAssignment:
    """Plan one loaded or empty leg, judging wagon, load and diary."""
    load_state = values.require_choice(draft.load_state, LOAD_STATES, field="load_state")
    hazard = values.require_choice(
        draft.hazard_class, freight_flows.HAZARD_CLASSES, field="hazard_class"
    )
    weight = values.int_range(draft.weight_kg, "weight_kg", 0, 200000)
    commodity = values.optional_text(draft.commodity, field="commodity", max_length=200)
    depart = values.parse_date(draft.planned_depart_on, field="planned departure date")
    arrive = values.parse_date(draft.planned_arrive_on, field="planned arrival date")
    if arrive < depart:
        raise ConflictError("planned arrival is before departure", code="assignment_dates")
    if load_state == "empty" and (weight or hazard != "none" or commodity):
        raise ConflictError(
            "an empty leg carries no weight, hazard or commodity", code="empty_leg_loaded"
        )
    if load_state == "loaded" and not weight:
        raise ConflictError("a loaded leg states its weight", code="loaded_leg_weight")
    if load_state == "loaded" and not commodity:
        raise ConflictError("a loaded leg states its commodity", code="loaded_leg_commodity")
    with store.mutation(actor) as who:
        origin, destination = freight_terminals.terminal_corridor(
            store, draft.origin_terminal, draft.destination_terminal
        )
        profile = wagons.require_compatible(
            store, draft.unit_code, hazard_class=hazard, weight_kg=weight
        )
        wagon_inspections.require_fit(store, profile, depart)
        clash = _overlap(store, profile.unit_id, depart, arrive)
        if clash is not None:
            raise ConflictError(
                f"wagon {profile.unit_code} is already assigned on {clash.reference} "
                f"({clash.planned_depart_on} to {clash.planned_arrive_on})",
                code="wagon_assignment_overlap",
            )
        customer = (
            invoicing_customers.get_customer(store, draft.customer_code).code
            if draft.customer_code
            else None
        )
        flow_id = None
        if draft.flow_reference:
            flow = freight_flows.get_flow(store, draft.flow_reference)
            if (flow.origin_terminal, flow.destination_terminal) != (origin.code, destination.code):
                raise ConflictError(
                    f"flow {flow.reference} runs {flow.origin_terminal}->"
                    f"{flow.destination_terminal}, not this corridor",
                    code="assignment_flow_corridor",
                )
            if flow.hazard_class != hazard:
                raise ConflictError(
                    f"flow {flow.reference} is {flow.hazard_class} freight; "
                    f"the assignment states {hazard}",
                    code="assignment_flow_hazard",
                )
            flow_id = flow.id
            customer = customer or flow.customer_code
        reference = records.new_reference(store, "wagon_assignments", "WAS")
        store.insert_audited(
            who,
            "INSERT INTO wagon_assignments(reference, unit_id, flow_id, customer_code, "
            "origin_terminal, destination_terminal, load_state, commodity, "
            "hazard_class, weight_kg, planned_depart_on, planned_arrive_on, "
            "created_by, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                reference,
                profile.unit_id,
                flow_id,
                customer,
                origin.code,
                destination.code,
                load_state,
                commodity,
                hazard,
                weight,
                depart.isoformat(),
                arrive.isoformat(),
            ),
            (
                "wagon.assignment_plan",
                "wagon_assignment",
                reference,
                f"{profile.unit_code} {load_state} {origin.code}->{destination.code}",
            ),
        )
    return get_assignment(store, reference)


def transition_assignment(
    store: Store,
    actor: str | None,
    reference: str,
    target: str,
    *,
    on_date: str | None = None,
) -> WagonAssignment:
    """Move an assignment, stamping the actual date each step states."""
    wanted = values.require_choice(target, ASSIGNMENT_STATUSES, field="status")
    day = values.parse_date(on_date, field="on date") if on_date else date.today()
    with store.mutation(actor) as who:
        assignment = get_assignment(store, reference)
        require_transition(
            f"wagon assignment {assignment.reference}",
            assignment.status,
            wanted,
            _TRANSITIONS,
        )
        stamps: dict[str, str] = {}
        if wanted == "in_transit":
            stamps["departed_on"] = day.isoformat()
        elif wanted == "arrived":
            if assignment.departed_on and day.isoformat() < assignment.departed_on:
                raise ConflictError("arrival is before departure", code="assignment_arrival_date")
            stamps["arrived_on"] = day.isoformat()
        elif wanted == "released":
            arrived_on = assignment.arrived_on or day.isoformat()
            if day.isoformat() < arrived_on:
                raise ConflictError("release is before arrival", code="assignment_release_date")
            stamps["arrived_on"] = arrived_on
            stamps["released_on"] = day.isoformat()
        assignments_sql = ", ".join(f"{column} = ?" for column in stamps)
        store.execute(
            "UPDATE wagon_assignments SET status = ?"  # noqa: S608
            + (f", {assignments_sql}" if assignments_sql else "")
            + " WHERE id = ?",
            (wanted, *stamps.values(), assignment.id),
        )
        store.audit(
            who,
            f"wagon.assignment_{wanted}",
            "wagon_assignment",
            assignment.reference,
            f"{assignment.unit_code} {day.isoformat()}",
        )
    return get_assignment(store, reference)


def assignment_detail(store: Store, reference: str) -> values.Report:
    assignment = get_assignment(store, reference)
    bookings = records.dict_rows(
        store,
        "SELECT b.reference AS reference, b.status AS status, "
        "s.reference AS slot, s.terminal_code AS terminal, s.slot_date AS slot_date, "
        "s.kind AS kind FROM terminal_slot_bookings b "
        "JOIN terminal_handling_slots s ON s.id = b.slot_id "
        "WHERE b.assignment_id = ? ORDER BY s.slot_date",
        (assignment.id,),
    )
    demurrage = store.fetchone(
        "SELECT reference, status, amount_cents, chargeable_days "
        "FROM demurrage_assessments WHERE assignment_id = ?",
        (assignment.id,),
    )
    return {
        **assignment.to_dict(),
        "slot_bookings": bookings,
        "demurrage": dict(demurrage) if demurrage is not None else None,
    }


def cycle_times(store: Store, unit_code: str, from_date: str, to_date: str) -> values.Report:
    """One wagon's cycle: loaded, empty, dwell and turnaround days."""
    first, last = values.year_range_text(from_date, to_date)
    profile = wagons.get_profile(store, unit_code)
    legs = [
        leg
        for leg in list_assignments(store, unit_code=profile.unit_code)
        if leg.status == "released"
        and leg.released_on is not None
        and first <= leg.released_on <= last
    ]
    loaded = [leg for leg in legs if leg.load_state == "loaded"]
    empty = [leg for leg in legs if leg.load_state == "empty"]
    loaded_days = sum(leg.transit_days or 0 for leg in loaded)
    empty_days = sum(leg.transit_days or 0 for leg in empty)
    dwell_days = sum(leg.dwell_days or 0 for leg in legs)
    turnarounds: list[int] = []
    ordered = sorted(legs, key=lambda leg: leg.released_on or "")
    for previous, following in pairwise(ordered):
        if previous.released_on and following.departed_on:
            gap = (
                date.fromisoformat(following.departed_on) - date.fromisoformat(previous.released_on)
            ).days
            if gap >= 0:
                turnarounds.append(gap)
    total_days = loaded_days + empty_days + dwell_days
    return {
        **values.range_fields(first, last),
        "wagon": profile.unit_code,
        "wagon_type": profile.wagon_type,
        "legs": len(legs),
        "loaded_legs": len(loaded),
        "empty_legs": len(empty),
        "empty_leg_percent": values.ratio_percent(len(empty), len(legs)),
        "loaded_days": loaded_days,
        "empty_days": empty_days,
        "dwell_days": dwell_days,
        "cycle_days": total_days,
        "mean_cycle_days": values.mean_or_none(total_days, len(legs)),
        "mean_loaded_transit_days": values.mean_or_none(loaded_days, len(loaded)),
        "mean_empty_transit_days": values.mean_or_none(empty_days, len(empty)),
        "mean_dwell_days": values.mean_or_none(dwell_days, len(legs)),
        "mean_turnaround_days": values.mean_or_none(sum(turnarounds), len(turnarounds)),
        "weight_kg": sum(leg.weight_kg for leg in loaded),
        "on_time_percent": values.ratio_percent(
            sum(1 for leg in legs if leg.late_days is not None and leg.late_days <= 0),
            sum(1 for leg in legs if leg.late_days is not None),
        ),
        "legs_detail": [leg.to_dict() for leg in ordered],
        "partial": bool(empty) and len(empty) > len(loaded),
    }


def flow_balance(store: Store, from_date: str, to_date: str) -> values.Report:
    """Loaded against empty legs by corridor, the repositioning bill."""
    first, last = values.year_range_text(from_date, to_date)
    corridors: dict[tuple[str, str], values.Report] = {}
    for leg in list_assignments(store):
        if leg.status == "cancelled" or not (first <= leg.planned_depart_on <= last):
            continue
        row = corridors.setdefault(
            (leg.origin_terminal, leg.destination_terminal),
            {
                "origin_terminal": leg.origin_terminal,
                "destination_terminal": leg.destination_terminal,
                "loaded_legs": 0,
                "empty_legs": 0,
                "weight_kg": 0,
                "wagons": set(),
            },
        )
        row["loaded_legs" if leg.load_state == "loaded" else "empty_legs"] = (
            records.as_int(row["loaded_legs" if leg.load_state == "loaded" else "empty_legs"]) + 1
        )
        row["weight_kg"] = records.as_int(row["weight_kg"]) + leg.weight_kg
        wagons_seen = row["wagons"]
        if isinstance(wagons_seen, set):
            wagons_seen.add(leg.unit_code)
    rows: list[values.Report] = []
    for key in sorted(corridors):
        row = corridors[key]
        loaded_legs = records.as_int(row["loaded_legs"])
        empty_legs = records.as_int(row["empty_legs"])
        seen = row.pop("wagons")
        rows.append(
            {
                **row,
                "wagons": len(seen) if isinstance(seen, set) else 0,
                "empty_percent": values.ratio_percent(empty_legs, loaded_legs + empty_legs),
            }
        )
    loaded_total = sum(records.as_int(row["loaded_legs"]) for row in rows)
    empty_total = sum(records.as_int(row["empty_legs"]) for row in rows)
    return {
        **values.range_fields(first, last),
        "corridors": rows,
        "loaded_legs": loaded_total,
        "empty_legs": empty_total,
        "empty_percent": values.ratio_percent(empty_total, loaded_total + empty_total),
        "weight_kg": sum(records.as_int(row["weight_kg"]) for row in rows),
        "partial": empty_total > loaded_total and loaded_total > 0,
    }
