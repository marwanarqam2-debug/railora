"""Freight flow routing: section capacity, terminal handling and price.

Split from :mod:`railora.freight_flows` at the routing seam: given an
origin and destination terminal, this module decides which sections are
usable on the planned day (possessions and daily freight capacity),
enforces terminal handling caps, prices distance tonnage plus handling,
and stores the chosen legs. The flow lifecycle itself -- planning,
rerouting, hub events, delivery -- stays in ``freight_flows``, which
calls in here whenever a route must be found or refound.
"""

from __future__ import annotations

import math

from railora import freight_terminals, network
from railora.errors import ConflictError, NotFoundError
from railora.freight_terminals import FreightTerminal
from railora.store import Store


def blocked_sections(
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


def handled_kg(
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


def route_and_price(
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
    blocked = blocked_sections(store, planned_on, weight_kg, exclude_flow_id=exclude_flow_id)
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
        already = handled_kg(store, terminal, planned_on, exclude_flow_id=exclude_flow_id)
        if already + weight_kg > terminal.handling_capacity_kg:
            raise ConflictError(
                f"terminal {terminal.code} handles {terminal.handling_capacity_kg} kg/day, "
                f"{already} kg already planned on {planned_on}; {weight_kg} kg does not fit",
                code="terminal_capacity_exceeded",
            )
        handling += terminal.handling_fee_cents_per_tonne * tonnes
    price = math.ceil(weight_kg * route.distance_m * rate_cents_per_tonne_km / 1000000)
    return route, price, handling


def store_legs(store: Store, flow_id: int, route: network.Route) -> None:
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
