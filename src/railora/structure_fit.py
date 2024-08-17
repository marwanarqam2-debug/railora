"""Unit-fit judgement for structures, split from the register.

Whether a stock unit may pass a structure -- axle load, gauge,
clearance, closed status -- is judged here once so assignment,
scheduling and reports cannot disagree. Re-exported from
:mod:`railora.structures` so call sites keep one import surface.
"""

from __future__ import annotations

from railora import records, structures, values
from railora.errors import ConflictError
from railora.store import Store


def unit_fit_problems(
    structure: structures.Structure, unit: values.Report
) -> list[str]:
    """Why one unit may not pass this structure, limit by limit.

    ``unit`` carries code, axle_load_tenths_t, gauge_mm and
    height_mm as stored on the stock register; a zero axle load or
    height is unstated and reported as such where the structure
    states a limit it must be judged against.
    """
    problems: list[str] = []
    code = str(unit["code"])
    axle = records.as_int(unit["axle_load_tenths_t"])
    if axle == 0:
        problems.append(
            f"unit {code} states no axle load; {structure.code} "
            f"allows {structures.axle_tonnes(structure.max_axle_tenths_t)}t"
        )
    elif axle > structure.max_axle_tenths_t:
        problems.append(
            f"unit {code} axle load {structures.axle_tonnes(axle)}t exceeds "
            f"{structure.code} limit {structures.axle_tonnes(structure.max_axle_tenths_t)}t"
        )
    if records.as_int(unit["gauge_mm"]) != structure.gauge_mm:
        problems.append(
            f"unit {code} gauge {unit['gauge_mm']}mm does not match "
            f"{structure.code} gauge {structure.gauge_mm}mm"
        )
    height = records.as_int(unit["height_mm"])
    if structure.clearance_mm is not None:
        if height == 0:
            problems.append(
                f"unit {code} states no height; {structure.code} "
                f"clearance is {structure.clearance_mm}mm"
            )
        elif height > structure.clearance_mm:
            problems.append(
                f"unit {code} height {height}mm exceeds "
                f"{structure.code} clearance {structure.clearance_mm}mm"
            )
    return problems


def check_unit(store: Store, structure_code: str, unit_code: str) -> values.Report:
    """Whether one stock unit may pass one structure, and why not."""
    structure = structures.get_structure(store, structure_code)
    wanted = values.require_code(unit_code, field="unit code")
    row = store.fetchone(
        "SELECT code, kind, status, axle_load_tenths_t, gauge_mm, height_mm "
        "FROM stock_units WHERE code = ?",
        (wanted,),
    )
    if row is None:
        raise ConflictError(f"unit {wanted} does not exist", code="unit_not_found")
    problems = unit_fit_problems(structure, dict(row))
    if structure.status == "closed":
        problems.append(f"structure {structure.code} is closed")
    return {
        "structure": structure.code,
        "kind": structure.kind,
        "section": structure.section,
        "unit": wanted,
        "max_axle_load_t": structures.axle_tonnes(structure.max_axle_tenths_t),
        "clearance_mm": structure.clearance_mm,
        "ok": not problems,
        "problems": problems,
        "partial": bool(problems),
    }
