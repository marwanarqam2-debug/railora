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

_COLLECTORS = {
    "overhead": ("pantograph", "dual"),
    "third_rail": ("third_rail_shoe", "dual"),
}


def unit_problems(electrical: ElectricalSection, unit: stock.StockUnit) -> list[str]:
    """Why one unit cannot draw current from this electrical section."""
    fit_problems: list[str] = []
    if electrical.kind == "neutral":
        return [f"{electrical.code} is a neutral section; no current can be drawn"]
    if unit.power != "electric":
        fit_problems.append(
            f"unit {unit.code} is {unit.power} and draws no traction current"
        )
        return fit_problems
    if unit.collector_kind not in _COLLECTORS[electrical.kind]:
        fit_problems.append(
            f"unit {unit.code} collector {unit.collector_kind} cannot collect "
            f"from a {electrical.kind} section"
        )
    if unit.supply_voltage_v == 0:
        fit_problems.append(
            f"unit {unit.code} states no supply voltage; {electrical.code} "
            f"is {electrical.voltage_v}V"
        )
    elif unit.supply_voltage_v != electrical.voltage_v:
        fit_problems.append(
            f"unit {unit.code} is a {unit.supply_voltage_v}V unit; "
            f"{electrical.code} supplies {electrical.voltage_v}V"
        )
    if unit.max_current_a == 0:
        fit_problems.append(f"unit {unit.code} states no current limit")
    elif unit.max_current_a > electrical.max_current_a:
        fit_problems.append(
            f"unit {unit.code} may draw {unit.max_current_a}A; "
            f"{electrical.code} allows {electrical.max_current_a}A"
        )
    if not electrical.live:
        fit_problems.append(
            f"{electrical.code} is {electrical.status}"
            + (
                f" and its feeder is {electrical.feeder_status}"
                if electrical.feeder_status
                else ""
            )
        )
    return fit_problems


def check_unit(store: Store, electrical_code: str, unit_code: str) -> values.Report:
    """Whether one stock unit can draw current here, and why not."""
    checked_section = get_electrical(store, electrical_code)
    checked_unit = stock.get_unit(store, unit_code)
    check_problems = unit_problems(checked_section, checked_unit)
    return {
        "electrical": checked_section.code,
        "kind": checked_section.kind,
        "section": checked_section.section,
        "unit": checked_unit.code,
        "voltage_v": checked_section.voltage_v,
        "max_current_a": checked_section.max_current_a,
        "ok": not check_problems,
        "problems": check_problems,
        "partial": bool(check_problems),
    }


def clearance_check(store: Store, electrical_code: str) -> values.Report:
    """Electrical clearance against structures over the same span.

    An overhead contact wire must pass under every structure whose
    chainage span overlaps the electrical section with at least
    200mm to spare; a structure stating no clearance, or one the
    wire would touch, is named. Third rail and neutral sections
    have no wire to clear and say so.
    """
    clearance_section = get_electrical(store, electrical_code)
    if (
        clearance_section.kind != "overhead"
        or clearance_section.contact_height_mm is None
    ):
        return {
            "electrical": clearance_section.code,
            "kind": clearance_section.kind,
            "contact_height_mm": clearance_section.contact_height_mm,
            "structures": [],
            "ok": True,
            "partial": False,
            "note": "no overhead contact wire to clear",
        }
    structure_entries: list[values.Report] = []
    clearance_problems: list[str] = []
    for overlapping_structure in structures.structures_on_section(
        store, clearance_section.section_id
    ):
        structure_end_m = (
            overlapping_structure.chainage_m + overlapping_structure.length_m
        )
        if (
            structure_end_m <= clearance_section.start_chainage_m
            or overlapping_structure.chainage_m >= clearance_section.end_chainage_m
        ):
            continue
        clearance_margin_mm = (
            overlapping_structure.clearance_mm - clearance_section.contact_height_mm
            if overlapping_structure.clearance_mm is not None
            else None
        )
        structure_entries.append(
            {
                "structure": overlapping_structure.code,
                "kind": overlapping_structure.kind,
                "clearance_mm": overlapping_structure.clearance_mm,
                "margin_mm": clearance_margin_mm,
            }
        )
        if clearance_margin_mm is None:
            clearance_problems.append(
                f"{overlapping_structure.code} states no clearance over the contact wire"
            )
        elif clearance_margin_mm < 200:
            clearance_problems.append(
                f"{overlapping_structure.code} leaves {clearance_margin_mm}mm "
                "over the contact wire; 200mm required"
            )
    return {
        "electrical": clearance_section.code,
        "kind": clearance_section.kind,
        "contact_height_mm": clearance_section.contact_height_mm,
        "structures": structure_entries,
        "problems": clearance_problems,
        "ok": not clearance_problems,
        "partial": bool(clearance_problems),
    }
