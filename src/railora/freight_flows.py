"""Freight network flows: multi-leg routing over sections and hubs.

A consignment rides one freight service; a flow is the network-level
movement behind it -- tonnes from an origin terminal to a destination
terminal, routed leg by leg over track sections. Routing is shortest
distance over the section graph, but a section is unavailable when an
approved or active possession closes it on the planned day, or when
the day's already-routed tonnage plus this flow would exceed the
section's daily freight capacity. Terminals cap the tonnage they
handle per day and charge handling per tonne at every active terminal
the route touches, so price is distance tonnage plus handling, both
frozen at planning and recomputed only by an explicit reroute.

Hub arrivals and departures are events on the flow; dwell past the
first free day charges per tonne-day. Consolidation into wagonloads
and billing a delivered flow live in :mod:`railora.freight_loads`;
corridor, hub and bottleneck reporting in
:mod:`railora.freight_flow_reports`.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from railora import errors, freight_terminals, invoicing_customers, network, records, values
from railora.errors import ConflictError, NotFoundError, StateError, ValidationError
from railora.freight_terminals import FreightTerminal
from railora.records import get_one
from railora.store import Store, utc_now_iso

HAZARD_CLASSES = ("none", "flammable", "corrosive", "toxic", "explosive")
FLOW_STATUSES = ("routed", "in_transit", "arrived", "delivered", "cancelled")
FLOW_TRANSITIONS: errors.Transitions = {
    "routed": ("in_transit", "cancelled"),
    "in_transit": ("arrived",),
    "arrived": ("delivered",),
    "delivered": (),
    "cancelled": (),
}


@dataclass(frozen=True)
class FreightFlow(records.Record):
    id: int
    reference: str
    customer_code: str | None
    origin_terminal: str
    destination_terminal: str
    commodity: str
    hazard_class: str
    weight_kg: int
    rate_cents_per_tonne_km: int
    distance_m: int
    price_cents: int
    handling_cents: int
    planned_on: str
    status: str
    created_by: str

    @property
    def total_cents(self) -> int:
        """Distance price plus terminal handling, before dwell."""
        return self.price_cents + self.handling_cents

    presentation_drop = ("id", "rate_cents_per_tonne_km", "price_cents", "handling_cents")

    def presentation_extra(self) -> dict[str, object]:
        return {
            **records.money_presentation(
                price=self.price_cents, handling=self.handling_cents, total=self.total_cents
            ),
            "price_cents": self.price_cents,
            "handling_cents": self.handling_cents,
            "total_cents": self.total_cents,
            "distance_km": round(self.distance_m / 1000, 3),
        }


_flow_from_row = records.row_factory(FreightFlow)


def get_flow(store: Store, reference: str) -> FreightFlow:
    return get_one(
        store,
        "SELECT * FROM freight_flows WHERE reference = ?",
        values.normalise_reference(reference),
        _flow_from_row,
        "freight flow",
        "flow_not_found",
    )


def list_flows(
    store: Store, *, status: str | None = None, planned_on: str | None = None
) -> list[FreightFlow]:
    wanted = values.choice_or_none(status, FLOW_STATUSES, field="status")
    day = values.date_or_none(planned_on, field="planned_on")
    return store.query(
        "SELECT * FROM freight_flows WHERE (? IS NULL OR status = ?) "
        "AND (? IS NULL OR planned_on = ?) ORDER BY id",
        (wanted, wanted, day, day),
        _flow_from_row,
    )


def _blocked_sections(
    store: Store, planned_on: str, weight_kg: int, *, exclude_flow_id: int = 0
) -> set[int]:
    """Sections unusable that day: possessed, or without spare capacity."""
    blocked = {
        int(row["section_id"])
        for row in store.fetchall(
            "SELECT section_id FROM possessions WHERE possession_date = ? "
            "AND status IN ('approved', 'active')",
            (planned_on,),
        )
    }
    loaded = {
        int(row["section_id"]): int(row["kg"])
        for row in store.fetchall(
            "SELECT l.section_id AS section_id, SUM(f.weight_kg) AS kg "
            "FROM freight_flow_legs l JOIN freight_flows f ON f.id = l.flow_id "
            "WHERE f.planned_on = ? AND f.id <> ? "
            "AND f.status <> 'cancelled' GROUP BY l.section_id",
            (planned_on, exclude_flow_id),
        )
    }
    for section in network.list_sections(store):
        if loaded.get(section.id, 0) + weight_kg > section.freight_capacity_kg:
            blocked.add(section.id)
    return blocked


def _handled_kg(
    store: Store, terminal: FreightTerminal, planned_on: str, *, exclude_flow_id: int = 0
) -> int:
    """Tonnage a terminal already handles that day, hub passes included once."""
    station = terminal.station_code
    return store.scalar_int(
        "SELECT COALESCE(SUM(weight_kg), 0) AS kg FROM freight_flows "
        "WHERE planned_on = ? AND status <> 'cancelled' AND id <> ? AND ("
        "origin_terminal = ? OR destination_terminal = ? OR id IN ("
        "SELECT flow_id FROM freight_flow_legs WHERE from_code = ? OR to_code = ?))",
        (
            planned_on,
            exclude_flow_id,
            terminal.code,
            terminal.code,
            station,
            station,
        ),
        "kg",
    )


def _route_and_price(
    store: Store,
    origin: FreightTerminal,
    destination: FreightTerminal,
    *,
    weight_kg: int,
    rate_cents_per_tonne_km: int,
    planned_on: str,
    exclude_flow_id: int = 0,
) -> tuple[network.Route, int, int]:
    """Route a flow and price it, enforcing leg and terminal capacity."""
    blocked = _blocked_sections(store, planned_on, weight_kg, exclude_flow_id=exclude_flow_id)
    try:
        route = network.find_route(
            store,
            origin.station_code,
            destination.station_code,
            blocked_section_ids=frozenset(blocked),
        )
    except NotFoundError as missing:
        raise ConflictError(
            f"no freight route from {origin.code} to {destination.code} on {planned_on}: "
            "every path is possessed or out of capacity",
            code="flow_no_route",
        ) from missing
    terminals = freight_terminals.terminals_by_station(store)
    tonnes = math.ceil(weight_kg / 1000)
    handling = 0
    for station_code in route.stations:
        terminal = terminals.get(station_code)
        if terminal is None or terminal.status != "active":
            continue
        already = _handled_kg(store, terminal, planned_on, exclude_flow_id=exclude_flow_id)
        if already + weight_kg > terminal.handling_capacity_kg:
            raise ConflictError(
                f"terminal {terminal.code} handles {terminal.handling_capacity_kg} kg/day, "
                f"{already} kg already planned on {planned_on}; {weight_kg} kg does not fit",
                code="terminal_capacity_exceeded",
            )
        handling += terminal.handling_fee_cents_per_tonne * tonnes
    price = math.ceil(weight_kg * route.distance_m * rate_cents_per_tonne_km / 1000000)
    return route, price, handling


def _store_legs(store: Store, flow_id: int, route: network.Route) -> None:
    store.execute("DELETE FROM freight_flow_legs WHERE flow_id = ?", (flow_id,))
    for seq, section in enumerate(route.sections, start=1):
        store.execute(
            "INSERT INTO freight_flow_legs(flow_id, seq, section_id, from_code, to_code, "
            "distance_m) VALUES (?, ?, ?, ?, ?, ?)",
            (
                flow_id,
                seq,
                section.id,
                route.stations[seq - 1],
                route.stations[seq],
                section.length_m,
            ),
        )


def record_flow_event(
    store: Store,
    flow_id: int,
    event: str,
    actor: str,
    *,
    terminal_code: str | None = None,
    event_on: str | None = None,
    note: str = "",
) -> None:
    store.execute(
        "INSERT INTO freight_flow_events(flow_id, event, terminal_code, event_on, actor, "
        "note, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (flow_id, event, terminal_code, event_on, actor, note, utc_now_iso()),
    )


def plan_flow(
    store: Store,
    actor: str | None,
    origin_terminal: str,
    destination_terminal: str,
    *,
    commodity: str,
    weight_kg: int,
    rate_cents_per_tonne_km: int,
    planned_on: str,
    hazard_class: str = "none",
    customer_code: str | None = None,
) -> FreightFlow:
    """Plan and route one multi-leg flow, freezing its price."""
    cargo = values.require_text(commodity, field="commodity")
    weight = values.int_range(weight_kg, "weight_kg", 1, 2000000)
    rate = values.int_range(rate_cents_per_tonne_km, "rate_cents_per_tonne_km", 0, 1000000)
    hazard = values.require_choice(hazard_class, HAZARD_CLASSES, field="hazard_class")
    day = values.parse_date(planned_on, field="planned_on").isoformat()
    with store.mutation(actor) as who:
        origin, destination = freight_terminals.terminal_corridor(
            store, origin_terminal, destination_terminal
        )
        customer = (
            invoicing_customers.get_customer(store, customer_code).code if customer_code else None
        )
        route, price, handling = _route_and_price(
            store,
            origin,
            destination,
            weight_kg=weight,
            rate_cents_per_tonne_km=rate,
            planned_on=day,
        )
        reference = records.new_reference(store, "freight_flows", "FL")
        flow_id = store.insert_id(
            "INSERT INTO freight_flows(reference, customer_code, origin_terminal, "
            "destination_terminal, commodity, hazard_class, weight_kg, "
            "rate_cents_per_tonne_km, distance_m, price_cents, handling_cents, planned_on, "
            "status, created_by, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, "
            "'routed', ?, ?)",
            (
                reference,
                customer,
                origin.code,
                destination.code,
                cargo,
                hazard,
                weight,
                rate,
                route.distance_m,
                price,
                handling,
                day,
                who,
                utc_now_iso(),
            ),
        )
        _store_legs(store, flow_id, route)
        record_flow_event(store, flow_id, "routed", who, event_on=day)
        store.audit(
            who,
            "freight.flow_plan",
            "freight_flow",
            reference,
            f"{origin.code}->{destination.code} {weight}kg via {'-'.join(route.stations)}",
        )
    return get_flow(store, reference)


def reroute_flow(
    store: Store, actor: str | None, reference: str, *, reason: str = ""
) -> FreightFlow:
    """Re-route a routed flow around possessions and full sections."""
    with store.mutation(actor) as who:
        flow = get_flow(store, reference)
        if flow.status != "routed":
            raise StateError(
                f"only a routed flow can reroute; this one is {flow.status}", code="flow_not_routed"
            )
        membership = load_membership(store, flow.id)
        if membership is not None and membership["status"] == "sealed":
            raise StateError(
                f"flow {flow.reference} is sealed in load {membership['reference']}",
                code="flow_in_load",
            )
        origin, destination = freight_terminals.terminal_corridor(
            store, flow.origin_terminal, flow.destination_terminal
        )
        route, price, handling = _route_and_price(
            store,
            origin,
            destination,
            weight_kg=flow.weight_kg,
            rate_cents_per_tonne_km=flow.rate_cents_per_tonne_km,
            planned_on=flow.planned_on,
            exclude_flow_id=flow.id,
        )
        current = [
            int(leg_row["section_id"])
            for leg_row in store.fetchall(
                "SELECT section_id FROM freight_flow_legs WHERE flow_id = ? ORDER BY seq",
                (flow.id,),
            )
        ]
        if current == [section.id for section in route.sections]:
            raise ConflictError(
                f"flow {flow.reference} already runs the best available route",
                code="flow_route_unchanged",
            )
        _store_legs(store, flow.id, route)
        store.execute(
            "UPDATE freight_flows SET distance_m = ?, price_cents = ?, handling_cents = ? "
            "WHERE id = ?",
            (route.distance_m, price, handling, flow.id),
        )
        record_flow_event(
            store, flow.id, "rerouted", who, event_on=flow.planned_on, note=reason.strip()
        )
        store.audit(
            who,
            "freight.flow_reroute",
            "freight_flow",
            flow.reference,
            f"via {'-'.join(route.stations)} {reason.strip()}".strip(),
        )
    return get_flow(store, flow.reference)


def flow_legs(store: Store, flow_id: int) -> list[dict[str, object]]:
    return records.dict_rows(
        store,
        "SELECT seq, section_id, from_code, to_code, distance_m FROM freight_flow_legs "
        "WHERE flow_id = ? ORDER BY seq",
        (flow_id,),
    )


def flow_events(store: Store, flow_id: int) -> list[dict[str, object]]:
    return records.dict_rows(
        store,
        "SELECT event, terminal_code, event_on, actor, note, created_at "
        "FROM freight_flow_events WHERE flow_id = ? ORDER BY id",
        (flow_id,),
    )


def route_stations(legs: list[dict[str, object]]) -> set[str]:
    """Every station a leg list touches, ends and hubs alike."""
    return {str(leg["from_code"]) for leg in legs} | {str(leg["to_code"]) for leg in legs}


def load_membership(store: Store, flow_id: int) -> dict[str, object] | None:
    """The load a flow is consolidated into, if any, with its status."""
    row = store.fetchone(
        "SELECT l.reference AS reference, l.status AS status FROM freight_loads l "
        "JOIN freight_load_flows lf ON lf.load_id = l.id WHERE lf.flow_id = ?",
        (flow_id,),
    )
    return dict(row) if row is not None else None


def dwell_cents(store: Store, flow: FreightFlow) -> int:
    """Hub dwell past the first free day, per tonne-day at each hub."""
    tonnes = math.ceil(flow.weight_kg / 1000)
    terminals = {t.code: t for t in freight_terminals.list_terminals(store)}
    arrivals: dict[str, str] = {}
    total = 0
    for event in flow_events(store, flow.id):
        terminal_code, event_on = event["terminal_code"], event["event_on"]
        if not isinstance(terminal_code, str) or not isinstance(event_on, str):
            continue
        if event["event"] == "hub_arrived":
            arrivals[terminal_code] = event_on
        elif event["event"] == "hub_departed" and terminal_code in arrivals:
            arrived = values.parse_date(arrivals.pop(terminal_code), field="event_on")
            departed = values.parse_date(event_on, field="event_on")
            chargeable = max(0, (departed - arrived).days - 1)
            total += chargeable * tonnes * terminals[terminal_code].dwell_fee_cents_per_tonne_day
    return total


def record_hub_event(
    store: Store,
    actor: str | None,
    reference: str,
    terminal_code: str,
    kind: str,
    *,
    event_on: str,
    note: str = "",
) -> dict[str, object]:
    """Record a hub arrival/departure for a flow passing that terminal."""
    wanted = values.require_choice(kind, ("hub_arrived", "hub_departed"), field="kind")
    day = values.parse_date(event_on, field="event_on")
    with store.mutation(actor) as who:
        flow = get_flow(store, reference)
        if flow.status not in ("in_transit", "arrived"):
            raise StateError(
                f"hub events need a moving flow; this one is {flow.status}", code="flow_not_moving"
            )
        terminal = freight_terminals.get_terminal(store, terminal_code)
        stations = route_stations(flow_legs(store, flow.id))
        if terminal.station_code not in stations:
            raise ConflictError(
                f"flow {flow.reference} does not pass terminal {terminal.code}",
                code="flow_not_via_terminal",
            )
        if day.isoformat() < flow.planned_on:
            raise ValidationError("hub event date must not be before the planned date")
        hub_events = [
            event
            for event in flow_events(store, flow.id)
            if event["terminal_code"] == terminal.code
            and event["event"] in ("hub_arrived", "hub_departed")
        ]
        last = hub_events[-1]["event"] if hub_events else None
        if wanted == "hub_arrived" and last == "hub_arrived":
            raise StateError(
                f"flow {flow.reference} is already dwelling at {terminal.code}",
                code="flow_already_at_hub",
            )
        if wanted == "hub_departed" and last != "hub_arrived":
            raise StateError(
                f"flow {flow.reference} has not arrived at {terminal.code}", code="flow_not_at_hub"
            )
        if hub_events and day.isoformat() < str(hub_events[-1]["event_on"]):
            raise ValidationError("hub event date must not go backwards")
        record_flow_event(
            store,
            flow.id,
            wanted,
            who,
            terminal_code=terminal.code,
            event_on=day.isoformat(),
            note=note.strip(),
        )
        store.audit(who, f"freight.flow_{wanted}", "freight_flow", flow.reference, terminal.code)
    return flow_detail(store, reference)


def flow_detail(store: Store, reference: str) -> dict[str, object]:
    """One flow with legs, events, dwell and the billable total."""
    flow = get_flow(store, reference)
    dwell = dwell_cents(store, flow)
    membership = load_membership(store, flow.id)
    return {
        **flow.to_dict(),
        "legs": flow_legs(store, flow.id),
        "events": flow_events(store, flow.id),
        "dwell_cents": dwell,
        "dwell": values.format_money(dwell),
        "billable_cents": flow.total_cents + dwell,
        "load": str(membership["reference"]) if membership is not None else None,
    }


def transition_flow(
    store: Store, actor: str | None, reference: str, target: str, *, note: str = ""
) -> FreightFlow:
    """Move a flow along routed -> in_transit -> arrived -> delivered."""
    wanted = values.require_choice(target, FLOW_STATUSES, field="status")
    with store.mutation(actor) as who:
        flow = get_flow(store, reference)
        errors.require_transition(f"flow {flow.reference}", flow.status, wanted, FLOW_TRANSITIONS)
        membership = load_membership(store, flow.id)
        if membership is not None and membership["status"] in ("open", "sealed"):
            raise StateError(
                f"flow {flow.reference} is consolidated in load {membership['reference']}; "
                "move the load, not the flow",
                code="flow_in_load",
            )
        if membership is not None and membership["status"] == "departed" and wanted == "cancelled":
            raise StateError(
                f"flow {flow.reference} departed in load {membership['reference']}",
                code="flow_in_load",
            )
        store.execute("UPDATE freight_flows SET status = ? WHERE id = ?", (wanted, flow.id))
        record_flow_event(store, flow.id, wanted, who, note=note.strip())
        store.audit(
            who,
            f"freight.flow_{wanted}",
            "freight_flow",
            flow.reference,
            f"{flow.status}->{wanted}",
        )
    return get_flow(store, flow.reference)
