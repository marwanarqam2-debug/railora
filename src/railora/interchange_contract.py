"""The interchange data contract: what an import file may contain.

Exports are plain JSON an operator can read and diff, which means
imports arrive from hands and other systems, not only from our own
exporter. This module states the contract once -- per array, the
allowed fields, which are required, and the JSON type each must
carry -- and validates a payload against it without touching the
database: unknown fields, wrong types (a boolean is not an
integer, a string of digits is not a number), duplicate codes,
duplicate section pairs, and power rows whose feeder, voltage or
chainages disagree with each other are all reported by row before
anything is imported. The importer in :mod:`railora.interchange`
reads its field sets from here, so the contract validated and the
contract imported cannot drift apart.
"""

from __future__ import annotations

from typing import Any

from railora import values

# Per array, field -> JSON type, "!" marking required fields. The
# allowed field set is exactly the keys stated here, derived below,
# so the contract is stated once and cannot restate itself.
_FIELD_TYPES: dict[str, dict[str, str]] = {
    "stations": {
        "code": "text!",
        "name": "text!",
        "platforms": "int!",
        "zone": "int",
        "step_free": "bool",
        "opened_on": "text",
    },
    "sections": {
        "from": "text!",
        "to": "text!",
        "length_m": "int!",
        "tracks": "int",
        "max_speed_kmh": "int",
        "electrified": "bool",
    },
    "weather_readings": {
        "kind": "text!",
        "phenomenon": "text!",
        "severity": "text!",
        "source": "text",
        "valid_on": "text!",
        "start_min": "int!",
        "end_min": "int!",
        "station_code": "text",
        "section_from": "text",
        "section_to": "text",
        "adhesion_risk": "text",
        "visibility_m": "int",
        "snow_cm": "int",
        "precip_tenths_mm": "int",
        "gust_kmh": "int",
        "wind_kmh": "int",
        "temp_tenths_c": "int",
    },
    "seasonal_plans": {
        "code": "text!",
        "kind": "text!",
        "name": "text!",
        "valid_from": "text!",
        "valid_to": "text!",
        "status": "text",
        "trigger_phenomenon": "text!",
        "trigger_severity": "text",
        "adhesion_risk_at_least": "text",
        "temp_at_least_tenths": "int",
        "temp_at_most_tenths": "int",
        "gust_at_least_kmh": "int",
        "precip_at_least_tenths_mm": "int",
        "speed_cap_kmh": "int",
        "extra_minutes_per_leg": "int",
        "treatment_interval_days": "int",
    },
    "structures": {
        "code": "text!",
        "kind": "text!",
        "name": "text!",
        "section_from": "text!",
        "section_to": "text!",
        "chainage_m": "int!",
        "length_m": "int!",
        "max_axle_tenths_t": "int!",
        "span_m": "int",
        "height_m": "int",
        "clearance_mm": "int",
        "width_mm": "int",
        "gauge_mm": "int",
        "built_on": "text",
        "condition_grade": "text",
        "asset_code": "text",
        "watercourse": "text",
    },
    "feeder_stations": {
        "code": "text!",
        "name": "text!",
        "station_code": "text!",
        "supply_voltage_v": "int!",
        "capacity_kw": "int!",
        "firm_capacity_kw": "int!",
        "condition_grade": "text",
        "commissioned_on": "text",
    },
    "unit_diagrams": {
        "unit_code": "text!",
        "diagram_date": "text!",
        "start_station": "text!",
        "kind": "text",
        "disruption_reference": "text",
        "end_station": "text",
        "depot_code": "text",
        "min_turnaround_min": "int",
        "required_seats": "int",
        "notes": "text",
    },
    "diagram_legs": {
        "unit_code": "text!",
        "diagram_date": "text!",
        "diagram_kind": "text",
        "leg_kind": "text!",
        "service_code": "text",
        "from_station": "text",
        "to_station": "text",
        "starts_min": "int",
        "ends_min": "int",
        "depot_code": "text",
        "road_code": "text",
        "planned_seats": "int",
        "planned_units": "int",
        "distance_m": "int",
        "notes": "text",
    },
    "electrical_sections": {
        "code": "text!",
        "kind": "text!",
        "name": "text!",
        "section_from": "text!",
        "section_to": "text!",
        "start_chainage_m": "int!",
        "end_chainage_m": "int!",
        "feeder_code": "text",
        "voltage_v": "int",
        "max_current_a": "int",
        "contact_height_mm": "int",
        "condition_grade": "text",
        "asset_code": "text",
    },
}


def _fields(array: str) -> set[str]:
    return set(_FIELD_TYPES[array])


STATION_FIELDS = _fields("stations")
SECTION_FIELDS = _fields("sections")
READING_FIELDS = _fields("weather_readings")
STRUCTURE_FIELDS = _fields("structures")
PLAN_FIELDS = _fields("seasonal_plans")
FEEDER_FIELDS = _fields("feeder_stations")
ELECTRICAL_FIELDS = _fields("electrical_sections")
DIAGRAM_FIELDS = _fields("unit_diagrams")
DIAGRAM_LEG_FIELDS = _fields("diagram_legs")

# array name -> (allowed, required, integer, text, boolean) field
# sets, all derived from the one table above. Optional fields may
# be null where the domain accepts absence; required may not.
_SPECS: dict[str, tuple[set[str], set[str], set[str], set[str], set[str]]] = {
    array: (
        set(types),
        {field for field, kind in types.items() if kind.endswith("!")},
        {field for field, kind in types.items() if kind.startswith("int")},
        {field for field, kind in types.items() if kind.startswith("text")},
        {field for field, kind in types.items() if kind.startswith("bool")},
    )
    for array, types in _FIELD_TYPES.items()
}

_TOP_LEVEL = {"format", "version", "fares", *_SPECS}
_CODED_ARRAYS = (
    "stations",
    "seasonal_plans",
    "structures",
    "feeder_stations",
    "electrical_sections",
)


def _problem(array: str, row: int, field: str, problem: str) -> values.Report:
    """One contract problem, addressed by array, row and field."""
    return {"array": array, "row": row, "field": field, "problem": problem}


def _type_problem(value: Any, kind: str) -> bool:
    """Whether a JSON value fails its contracted type."""
    if value is None:
        return False
    if kind == "int":
        return not isinstance(value, int) or isinstance(value, bool)
    if kind == "bool":
        return not isinstance(value, bool)
    return not isinstance(value, str)


def _row_problems(array: str, index: int, checked_row: Any) -> list[values.Report]:
    allowed, required, int_fields, text_fields, bool_fields = _SPECS[array]
    row_problems: list[values.Report] = []

    def add(field: str, problem: str) -> None:
        row_problems.append(_problem(array, index, field, problem))

    if not isinstance(checked_row, dict):
        add("", "row must be an object")
        return row_problems
    for field in sorted(set(checked_row) - allowed):
        add(field, "unknown field")
    for field in sorted(required):
        if checked_row.get(field) is None:
            add(field, "required field is missing or null")
    for kind, fields in (("int", int_fields), ("text", text_fields), ("bool", bool_fields)):
        for field in sorted(fields & set(checked_row)):
            if _type_problem(checked_row[field], kind):
                add(field, f"must be a JSON {kind}, got {type(checked_row[field]).__name__}")
    return row_problems


def _duplicate_problems(payload: dict[str, Any]) -> list[values.Report]:
    duplicate_problems: list[values.Report] = []
    for array in _CODED_ARRAYS:
        seen: dict[str, int] = {}
        for index, row in enumerate(payload.get(array) or [], 1):
            if not isinstance(row, dict) or not isinstance(row.get("code"), str):
                continue
            code = str(row["code"])
            if code in seen:
                duplicate_problems.append(
                    _problem(
                        array, index, "code", f"duplicate code {code}, first at row {seen[code]}"
                    )
                )
            seen.setdefault(code, index)
    seen_pairs: dict[tuple[str, str], int] = {}
    for index, row in enumerate(payload.get("sections") or [], 1):
        if not isinstance(row, dict):
            continue
        pair = tuple(sorted((str(row.get("from")), str(row.get("to")))))
        if pair in seen_pairs:
            duplicate_problems.append(
                _problem(
                    "sections",
                    index,
                    "from",
                    f"duplicate section {pair[0]}-{pair[1]}, first at row {seen_pairs[pair]}",
                )
            )
        seen_pairs.setdefault(pair, index)  # type: ignore[arg-type]
    return duplicate_problems


def _power_problems(payload: dict[str, Any]) -> list[values.Report]:
    """Feeder/electrical rows judged against each other in the file."""
    power_problems: list[values.Report] = []
    feeders = {
        str(row["code"]): row
        for row in payload.get("feeder_stations") or []
        if isinstance(row, dict) and isinstance(row.get("code"), str)
    }
    for index, row in enumerate(payload.get("feeder_stations") or [], 1):
        if not isinstance(row, dict):
            continue
        capacity, firm = row.get("capacity_kw"), row.get("firm_capacity_kw")
        if isinstance(capacity, int) and isinstance(firm, int) and firm > capacity:
            power_problems.append(
                _problem(
                    "feeder_stations",
                    index,
                    "firm_capacity_kw",
                    "firm capacity exceeds total capacity",
                )
            )
    for index, row in enumerate(payload.get("electrical_sections") or [], 1):
        if not isinstance(row, dict):
            continue

        def add(field: str, problem: str, at: int = index) -> None:
            power_problems.append(_problem("electrical_sections", at, field, problem))

        start, end = row.get("start_chainage_m"), row.get("end_chainage_m")
        if isinstance(start, int) and isinstance(end, int) and end <= start:
            add("end_chainage_m", "end chainage must be after start chainage")
        kind = row.get("kind")
        if kind == "neutral":
            if row.get("feeder_code") or row.get("voltage_v") or row.get("max_current_a"):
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
                add("contact_height_mm", "an overhead section must state contact height")
            if kind == "third_rail" and row.get("contact_height_mm") is not None:
                add("contact_height_mm", "a third-rail section has no contact height")
    return power_problems


def _diagram_problems(payload: dict[str, Any]) -> list[values.Report]:
    """Diagram and leg rows judged against each other in the file."""
    diagram_problems: list[values.Report] = []
    diagram_keys: set[tuple[str, str, str]] = set()
    for index, row in enumerate(payload.get("unit_diagrams") or [], 1):
        if not isinstance(row, dict):
            continue
        key = (
            str(row.get("unit_code")),
            str(row.get("diagram_date")),
            str(row.get("kind") or "base"),
        )
        if key in diagram_keys:
            diagram_problems.append(
                _problem(
                    "unit_diagrams",
                    index,
                    "unit_code",
                    f"duplicate {key[2]} diagram for {key[0]} on {key[1]}",
                )
            )
        diagram_keys.add(key)
        if row.get("kind") == "contingency" and not row.get("disruption_reference"):
            diagram_problems.append(
                _problem(
                    "unit_diagrams",
                    index,
                    "disruption_reference",
                    "a contingency diagram must name its disruption",
                )
            )
        if row.get("kind") in (None, "base") and row.get("disruption_reference"):
            diagram_problems.append(
                _problem(
                    "unit_diagrams",
                    index,
                    "disruption_reference",
                    "a base diagram names no disruption",
                )
            )
    for index, row in enumerate(payload.get("diagram_legs") or [], 1):
        if not isinstance(row, dict):
            continue

        def add(field: str, problem: str, at: int = index) -> None:
            diagram_problems.append(_problem("diagram_legs", at, field, problem))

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
            add("starts_min", f"a {leg_kind} leg states from_station, starts_min and ends_min")
    return diagram_problems


def validate_payload(payload: Any, *, export_format: str, export_version: int) -> values.Report:
    """Validate an import payload against the contract, importing nothing.

    Answers ``partial: true`` with every problem by array, row and
    field when the file would not import cleanly, so an operator
    can fix the file in one pass instead of one row per attempt.
    References into the receiving database (a feeder already
    registered there) are not judged here; import reports those.
    """
    contract_problems: list[values.Report] = []
    if not isinstance(payload, dict):
        return {
            "valid": False,
            "problems": [_problem("", 0, "", "payload must be an object")],
            "problem_count": 1,
            "partial": True,
        }
    if payload.get("format") != export_format:
        contract_problems.append(_problem("", 0, "format", f"format must be {export_format!r}"))
    if payload.get("version") != export_version:
        contract_problems.append(
            _problem("", 0, "version", f"unsupported export version {payload.get('version')!r}")
        )
    for field in sorted(set(payload) - _TOP_LEVEL):
        contract_problems.append(_problem("", 0, field, "unknown top-level field"))
    array_counts: dict[str, int] = {}
    for array in _SPECS:
        rows = payload.get(array, [])
        if not isinstance(rows, list):
            contract_problems.append(_problem(array, 0, "", "must be an array"))
            array_counts[array] = 0
            continue
        array_counts[array] = len(rows)
        for index, row in enumerate(rows, 1):
            contract_problems.extend(_row_problems(array, index, row))
    contract_problems.extend(_duplicate_problems(payload))
    contract_problems.extend(_power_problems(payload))
    contract_problems.extend(_diagram_problems(payload))
    return {
        "valid": not contract_problems,
        "counts": array_counts,
        "problems": contract_problems,
        "problem_count": len(contract_problems),
        "partial": bool(contract_problems),
    }


_JSON_TYPES = {"int": "integer", "text": "string", "bool": "boolean"}


def json_schema(*, export_format: str, export_version: int) -> values.Report:
    """The contract as a JSON Schema other systems can validate with.

    Generated from the same field table the importer and the dry
    validator read, so the published schema, the checked contract
    and the imported contract are one statement in three forms.
    ``schemas/railora-export.schema.json`` in the repository is
    this output, guarded against drift by test. Cross-row rules
    JSON Schema cannot state (duplicates, feeder/voltage agreement,
    diagram leg shape) stay in :func:`validate_payload`.
    """
    array_schemas: dict[str, values.Report] = {}
    for array, types in _FIELD_TYPES.items():
        properties: dict[str, values.Report] = {}
        required: list[str] = []
        for field, kind in types.items():
            base_kind = kind.rstrip("!")
            json_type = _JSON_TYPES[base_kind]
            if kind.endswith("!"):
                required.append(field)
                properties[field] = {"type": json_type}
            else:
                properties[field] = {"type": [json_type, "null"]}
        array_schemas[array] = {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": required,
                "properties": properties,
            },
        }
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": "https://railora.example/schemas/railora-export.schema.json",
        "title": "Railora network export",
        "description": (
            "Import contract for railora-export files. Cross-row rules "
            "are checked by `railora validate-import`."
        ),
        "type": "object",
        "additionalProperties": False,
        "required": ["format", "version"],
        "properties": {
            "format": {"const": export_format},
            "version": {"const": export_version},
            "fares": {"type": "array", "items": {"type": "object"}},
            **array_schemas,
        },
    }
