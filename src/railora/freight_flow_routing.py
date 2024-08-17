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


def handled_kg_by_terminal(
    store: Store,
    terminals: list[FreightTerminal],
    planned_on: str,
    *,
    exclude_flow_id: int = 0,
) -> dict[str, int]:
    """Tonnage each terminal already handles that day, in two queries.

    A flow counts once per terminal it touches -- as origin, as
    destination, or passing through the terminal's station as a
    hub leg. Routing used to ask this per station on the route,
    one query each; the day's flows and their leg stations are
    fetched once and judged in memory, so route length no longer
    multiplies query count.
    """
    flows = store.fetchall(
        "SELECT id, weight_kg, origin_terminal, destination_terminal "
        "FROM freight_flows WHERE planned_on = ? AND status <> 'cancelled' AND id <> ?",
        (planned_on, exclude_flow_id),
    )
    leg_stations: dict[int, set[str]] = {}
    for row in store.fetchall(
        "SELECT l.flow_id AS flow_id, l.from_code AS from_code, l.to_code AS to_code "
        "FROM freight_flow_legs l JOIN freight_flows f ON f.id = l.flow_id "
        "WHERE f.planned_on = ? AND f.status <> 'cancelled' AND f.id <> ?",
        (planned_on, exclude_flow_id),
    ):
        leg_stations.setdefault(int(row["flow_id"]), set()).update(
            (str(row["from_code"]), str(row["to_code"]))
        )
    handled: dict[str, int] = {}
    for terminal in terminals:
        handled[terminal.code] = sum(
            int(flow["weight_kg"])
            for flow in flows
            if terminal.code in (flow["origin_terminal"], flow["destination_terminal"])
            or terminal.station_code in leg_stations.get(int(flow["id"]), set())
        )
    return handled


def handled_kg(
    store: Store,
    terminal: FreightTerminal,
    planned_on: str,
    *,
    exclude_flow_id: int = 0,
) -> int:
    """Tonnage one terminal already handles that day, hub passes once."""
    return handled_kg_by_terminal(
        store, [terminal], planned_on, exclude_flow_id=exclude_flow_id
    )[terminal.code]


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
    blocked = blocked_sections(
        store, planned_on, weight_kg, exclude_flow_id=exclude_flow_id
    )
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
    route_terminals = [
        terminal
        for station_code in route.stations
        if (terminal := terminals.get(station_code)) is not None
        and terminal.status == "active"
    ]
    handled = handled_kg_by_terminal(
        store, route_terminals, planned_on, exclude_flow_id=exclude_flow_id
    )
    tonnes = math.ceil(weight_kg / 1000)
    handling = 0
    for terminal in route_terminals:
        already = handled[terminal.code]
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
