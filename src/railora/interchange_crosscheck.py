"""Interchange cross-row checks: rows judged against each other.

Split from :mod:`railora.interchange_contract` (which states the
field table and validates payloads dry) because cross-row rules
-- duplicate codes, feeder and electrical agreement, diagram
leg shape -- are a different concern from field types, and the
shared contract validation in :mod:`railora.contract_validation`
already owns the field-level judgement both contracts read.
"""

from __future__ import annotations

from typing import Any

from railora import contract_validation, values
from railora.contract_validation import problem

CODED_ARRAYS = (
    "stations",
    "seasonal_plans",
    "structures",
    "feeder_stations",
    "electrical_sections",
)


_problem = contract_validation.problem


def _rows(payload: dict[str, Any], array: str) -> list[Any]:
    """One payload array as rows, empty when it is not an array.

    The field-level judgement already reports a non-array value
    by name; cross-row checks simply have no rows to judge, so a
    hostile shape (an int where stations belong) answers a
    verdict instead of raising TypeError out of validate-import.
    """
    rows = payload.get(array)
    return rows if isinstance(rows, list) else []


def duplicate_problems(payload: dict[str, Any]) -> list[values.Report]:
    duplicate_problems: list[values.Report] = []
    for array in CODED_ARRAYS:
        seen: dict[str, int] = {}
        for index, row in enumerate(_rows(payload, array), 1):
            if not isinstance(row, dict) or not isinstance(row.get("code"), str):
                continue
            code = str(row["code"])
            if code in seen:
                duplicate_problems.append(
                    problem(
                        array,
                        index,
                        "code",
                        f"duplicate code {code}, first at row {seen[code]}",
                    )
                )
            seen.setdefault(code, index)
    seen_pairs: dict[tuple[str, str], int] = {}
    for index, row in enumerate(_rows(payload, "sections"), 1):
        if not isinstance(row, dict):
            continue
        pair = tuple(sorted((str(row.get("from")), str(row.get("to")))))
        if pair in seen_pairs:
            duplicate_problems.append(
                problem(
                    "sections",
                    index,
                    "from",
                    f"duplicate section {pair[0]}-{pair[1]}, first at row {seen_pairs[pair]}",
                )
            )
        seen_pairs.setdefault(pair, index)  # type: ignore[arg-type]
    return duplicate_problems


def power_problems(payload: dict[str, Any]) -> list[values.Report]:
    """Feeder/electrical rows judged against each other in the file."""
    power_problems: list[values.Report] = []
    feeders = {
        str(row["code"]): row
        for row in _rows(payload, "feeder_stations")
        if isinstance(row, dict) and isinstance(row.get("code"), str)
    }
    for index, row in enumerate(_rows(payload, "feeder_stations"), 1):
        if not isinstance(row, dict):
            continue
        capacity, firm = row.get("capacity_kw"), row.get("firm_capacity_kw")
        if isinstance(capacity, int) and isinstance(firm, int) and firm > capacity:
            power_problems.append(
                problem(
                    "feeder_stations",
                    index,
                    "firm_capacity_kw",
                    "firm capacity exceeds total capacity",
                )
            )
    for index, row in enumerate(_rows(payload, "electrical_sections"), 1):
        if not isinstance(row, dict):
            continue

        def add(field: str, message: str, at: int = index) -> None:
            power_problems.append(problem("electrical_sections", at, field, message))

        start, end = row.get("start_chainage_m"), row.get("end_chainage_m")
        if isinstance(start, int) and isinstance(end, int) and end <= start:
            add("end_chainage_m", "end chainage must be after start chainage")
        kind = row.get("kind")
        if kind == "neutral":
            if (
                row.get("feeder_code")
                or row.get("voltage_v")
                or row.get("max_current_a")
            ):
                add("kind", "a neutral section is dead: no feeder, voltage or current")
            continue
        if kind in ("overhead", "third_rail"):
            feeder_code = row.get("feeder_code")
            if not feeder_code:
                add("feeder_code", f"a {kind} section must name its feeder")
            elif str(feeder_code) in feeders:
                feeder = feeders[str(feeder_code)]
                if row.get("voltage_v") != feeder.get("supply_voltage_v"):
                    add(
                        "voltage_v",
                        f"voltage does not match feeder {feeder_code} supply "
                        f"{feeder.get('supply_voltage_v')}V",
                    )
            if kind == "overhead" and row.get("contact_height_mm") is None:
                add(
                    "contact_height_mm", "an overhead section must state contact height"
                )
            if kind == "third_rail" and row.get("contact_height_mm") is not None:
                add("contact_height_mm", "a third-rail section has no contact height")
    return power_problems


def diagram_problems(payload: dict[str, Any]) -> list[values.Report]:
    """Diagram and leg rows judged against each other in the file."""
    diagram_problems: list[values.Report] = []
    diagram_keys: set[tuple[str, str, str]] = set()
    for index, row in enumerate(_rows(payload, "unit_diagrams"), 1):
        if not isinstance(row, dict):
            continue
        key = (
            str(row.get("unit_code")),
            str(row.get("diagram_date")),
            str(row.get("kind") or "base"),
        )
        if key in diagram_keys:
            diagram_problems.append(
                problem(
                    "unit_diagrams",
                    index,
                    "unit_code",
                    f"duplicate {key[2]} diagram for {key[0]} on {key[1]}",
                )
            )
        diagram_keys.add(key)
        if row.get("kind") == "contingency" and not row.get("disruption_reference"):
            diagram_problems.append(
                problem(
                    "unit_diagrams",
                    index,
                    "disruption_reference",
                    "a contingency diagram must name its disruption",
                )
            )
        if row.get("kind") in (None, "base") and row.get("disruption_reference"):
            diagram_problems.append(
                problem(
                    "unit_diagrams",
                    index,
                    "disruption_reference",
                    "a base diagram names no disruption",
                )
            )
    for index, row in enumerate(_rows(payload, "diagram_legs"), 1):
        if not isinstance(row, dict):
            continue

        def add(field: str, message: str, at: int = index) -> None:
            diagram_problems.append(problem("diagram_legs", at, field, message))

        leg_kind = row.get("leg_kind")
        if leg_kind == "service" and not row.get("service_code"):
            add("service_code", "a service leg must name its service")
        if leg_kind not in (None, "service") and row.get("service_code"):
            add("service_code", f"a {leg_kind} leg names no service")
        if leg_kind in ("stabling", "maintenance") and not row.get("depot_code"):
            add("depot_code", f"a {leg_kind} leg must name its depot")
        starts, ends = row.get("starts_min"), row.get("ends_min")
        if isinstance(starts, int) and isinstance(ends, int) and ends <= starts:
            add("ends_min", "a leg must end after it starts")
        if leg_kind not in (None, "service") and (
            starts is None or ends is None or not row.get("from_station")
        ):
            add(
                "starts_min",
                f"a {leg_kind} leg states from_station, starts_min and ends_min",
            )
    return diagram_problems


def passenger_problems(payload: dict[str, Any]) -> list[values.Report]:
    """Running and notice rows judged against each other in the file."""
    found: list[values.Report] = []
    seen: set[tuple[str, str, int, str]] = set()
    for index, row in enumerate(_rows(payload, "running_records"), 1):
        if not isinstance(row, dict):
            continue
        key = (
            str(row.get("service_code")),
            str(row.get("service_date")),
            row["stop_seq"] if isinstance(row.get("stop_seq"), int) else 0,
            str(row.get("event_kind")),
        )
        if key in seen:
            found.append(
                problem(
                    "running_records",
                    index,
                    "stop_seq",
                    f"duplicate live {key[3]} record for {key[0]} stop {key[2]}",
                )
            )
        seen.add(key)
        if row.get("event_kind") not in (None, "arrival", "departure"):
            found.append(
                problem(
                    "running_records",
                    index,
                    "event_kind",
                    "event must be arrival or departure",
                )
            )
    for index, row in enumerate(_rows(payload, "passenger_notices"), 1):
        if not isinstance(row, dict):
            continue

        def add(field: str, message: str, at: int = index) -> None:
            found.append(problem("passenger_notices", at, field, message))

        if row.get("channel") in ("station", "pa", "display") and not row.get(
            "station_code"
        ):
            add("station_code", f"a {row.get('channel')} notice must name its station")
        if bool(row.get("service_code")) != bool(row.get("service_date")):
            add("service_code", "a service link names code and date together")
        starts, ends = row.get("valid_from_min"), row.get("valid_to_min")
        if isinstance(starts, int) and isinstance(ends, int) and ends <= starts:
            add("valid_to_min", "validity must end after it starts")
    return found
