"""Freight flow reporting: corridors, hub load and bottlenecks.

Split from :mod:`railora.freight_flows` at the reporting seam. One
range report answers where tonnage ran (by terminal corridor), how
hard each hub worked against its daily handling capacity, and which
sections are the bottlenecks against their daily freight capacity.
Cancelled flows carry no tonnage anywhere in it; revenue is distance
price plus handling, dwell stated apart.
"""

from __future__ import annotations

from railora import freight_flows, freight_terminals, network, records, values
from railora.store import Store


def _percent(used: int, capacity: int) -> float:
    return round(100.0 * used / capacity, 1) if capacity else 0.0


def flow_report(store: Store, from_date: str, to_date: str) -> dict[str, object]:
    """Tonnage by corridor and hub, bottleneck sections, over a range."""
    start, end = values.parse_date_range(from_date, to_date, max_days=366)
    days = (end - start).days + 1
    flows = [
        flow
        for flow in freight_flows.list_flows(store)
        if flow.status != "cancelled" and start.isoformat() <= flow.planned_on <= end.isoformat()
    ]
    corridors: dict[tuple[str, str], dict[str, object]] = {}
    hub_kg: dict[str, int] = {}
    section_kg: dict[int, int] = {}
    terminals = {t.station_code: t for t in freight_terminals.list_terminals(store)}
    for flow in flows:
        corridor = corridors.setdefault(
            (flow.origin_terminal, flow.destination_terminal),
            {
                "origin_terminal": flow.origin_terminal,
                "destination_terminal": flow.destination_terminal,
                "flows": 0,
                "weight_kg": 0,
                "revenue_cents": 0,
            },
        )
        corridor["flows"] = records.as_int(corridor["flows"]) + 1
        corridor["weight_kg"] = records.as_int(corridor["weight_kg"]) + flow.weight_kg
        corridor["revenue_cents"] = records.as_int(corridor["revenue_cents"]) + flow.total_cents
        legs = freight_flows.flow_legs(store, flow.id)
        stations = freight_flows.route_stations(legs)
        for station_code in stations:
            hub_terminal = terminals.get(station_code)
            if hub_terminal is not None:
                hub_kg[hub_terminal.code] = hub_kg.get(hub_terminal.code, 0) + flow.weight_kg
        for leg in legs:
            section_id = records.as_int(leg["section_id"])
            section_kg[section_id] = section_kg.get(section_id, 0) + flow.weight_kg
    hubs = []
    for terminal in freight_terminals.list_terminals(store):
        handled = hub_kg.get(terminal.code, 0)
        capacity = terminal.handling_capacity_kg * days
        hubs.append(
            {
                "terminal": terminal.code,
                "station": terminal.station_code,
                "handled_kg": handled,
                "capacity_kg": capacity,
                "utilization_percent": _percent(handled, capacity),
            }
        )
    bottlenecks = []
    for section in network.list_sections(store):
        used = section_kg.get(section.id, 0)
        if not used:
            continue
        capacity = section.freight_capacity_kg * days
        bottlenecks.append(
            {
                "section_id": section.id,
                "section": "-".join((section.from_code, section.to_code)),
                "weight_kg": used,
                "capacity_kg": capacity,
                "utilization_percent": _percent(used, capacity),
            }
        )
    bottlenecks.sort(key=lambda entry: -float(str(entry["utilization_percent"])))
    flow_revenue = sum(flow.total_cents for flow in flows)
    return {
        **values.range_fields(start, end),
        "corridors": [corridors[key] for key in sorted(corridors)],
        "hubs": hubs,
        "bottlenecks": bottlenecks,
        "flows": len(flows),
        "weight_kg": sum(flow.weight_kg for flow in flows),
        "revenue_cents": flow_revenue,
        "revenue": values.format_money(flow_revenue),
        "dwell_cents": sum(freight_flows.dwell_cents(store, flow) for flow in flows),
        "partial": any(float(str(entry["utilization_percent"])) > 100 for entry in bottlenecks),
    }
