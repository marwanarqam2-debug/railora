"""Unit compatibility and electrical clearance, judged once.

Whether a formation can draw current from an electrical section --
collector, voltage, current limit, liveness -- and whether an
overhead contact wire clears the structures over its span. Capacity
planning, degraded working and the reports all read these answers
instead of re-deriving them.
"""

from __future__ import annotations

from railora import stock, structures, values
from railora.electrification import ElectricalSection, get_electrical
from railora.store import Store

_COLLECTORS = {"overhead": ("pantograph", "dual"), "third_rail": ("third_rail_shoe", "dual")}


def unit_problems(electrical: ElectricalSection, unit: stock.StockUnit) -> list[str]:
    """Why one unit cannot draw current from this electrical section."""
    problems: list[str] = []
    if electrical.kind == "neutral":
        return [f"{electrical.code} is a neutral section; no current can be drawn"]
    if unit.power != "electric":
        problems.append(f"unit {unit.code} is {unit.power} and draws no traction current")
        return problems
    if unit.collector_kind not in _COLLECTORS[electrical.kind]:
        problems.append(
            f"unit {unit.code} collector {unit.collector_kind} cannot collect "
            f"from a {electrical.kind} section"
        )
    if unit.supply_voltage_v == 0:
        problems.append(
            f"unit {unit.code} states no supply voltage; {electrical.code} "
            f"is {electrical.voltage_v}V"
        )
    elif unit.supply_voltage_v != electrical.voltage_v:
        problems.append(
            f"unit {unit.code} is a {unit.supply_voltage_v}V unit; "
            f"{electrical.code} supplies {electrical.voltage_v}V"
        )
    if unit.max_current_a == 0:
        problems.append(f"unit {unit.code} states no current limit")
    elif unit.max_current_a > electrical.max_current_a:
        problems.append(
            f"unit {unit.code} may draw {unit.max_current_a}A; "
            f"{electrical.code} allows {electrical.max_current_a}A"
        )
    if not electrical.live:
        problems.append(
            f"{electrical.code} is {electrical.status}"
            + (f" and its feeder is {electrical.feeder_status}" if electrical.feeder_status else "")
        )
    return problems


def check_unit(store: Store, electrical_code: str, unit_code: str) -> values.Report:
    """Whether one stock unit can draw current here, and why not."""
    electrical = get_electrical(store, electrical_code)
    unit = stock.get_unit(store, unit_code)
    problems = unit_problems(electrical, unit)
    return {
        "electrical": electrical.code,
        "kind": electrical.kind,
        "section": electrical.section,
        "unit": unit.code,
        "voltage_v": electrical.voltage_v,
        "max_current_a": electrical.max_current_a,
        "ok": not problems,
        "problems": problems,
        "partial": bool(problems),
    }


def clearance_check(store: Store, electrical_code: str) -> values.Report:
    """Electrical clearance against structures over the same span.

    An overhead contact wire must pass under every structure whose
    chainage span overlaps the electrical section with at least
    200mm to spare; a structure stating no clearance, or one the
    wire would touch, is named. Third rail and neutral sections
    have no wire to clear and say so.
    """
    electrical = get_electrical(store, electrical_code)
    if electrical.kind != "overhead" or electrical.contact_height_mm is None:
        return {
            "electrical": electrical.code,
            "kind": electrical.kind,
            "contact_height_mm": electrical.contact_height_mm,
            "structures": [],
            "ok": True,
            "partial": False,
            "note": "no overhead contact wire to clear",
        }
    entries: list[values.Report] = []
    problems: list[str] = []
    for structure in structures.structures_on_section(store, electrical.section_id):
        span_end = structure.chainage_m + structure.length_m
        if (
            span_end <= electrical.start_chainage_m
            or structure.chainage_m >= electrical.end_chainage_m
        ):
            continue
        margin = (
            structure.clearance_mm - electrical.contact_height_mm
            if structure.clearance_mm is not None
            else None
        )
        entries.append(
            {
                "structure": structure.code,
                "kind": structure.kind,
                "clearance_mm": structure.clearance_mm,
                "margin_mm": margin,
            }
        )
        if margin is None:
            problems.append(f"{structure.code} states no clearance over the contact wire")
        elif margin < 200:
            problems.append(
                f"{structure.code} leaves {margin}mm over the contact wire; 200mm required"
            )
    return {
        "electrical": electrical.code,
        "kind": electrical.kind,
        "contact_height_mm": electrical.contact_height_mm,
        "structures": entries,
        "problems": problems,
        "ok": not problems,
        "partial": bool(problems),
    }
