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

import hashlib
import json
from typing import Any

from railora import contract_validation, interchange_crosscheck, values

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
    "running_records": {
        "service_code": "text!",
        "service_date": "text!",
        "stop_seq": "int!",
        "event_kind": "text!",
        "actual_min": "int!",
        "reason": "text",
        "source": "text",
        "note": "text",
    },
    "passenger_notices": {
        "headline": "text!",
        "body": "text!",
        "channel": "text!",
        "valid_on": "text!",
        "valid_from_min": "int!",
        "valid_to_min": "int!",
        "severity": "text",
        "station_code": "text",
        "service_code": "text",
        "service_date": "text",
        "disruption_reference": "text",
        "weather_notice_reference": "text",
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
RUNNING_FIELDS = _fields("running_records")
PASSENGER_NOTICE_FIELDS = _fields("passenger_notices")

# array name -> (allowed, required, integer, text, boolean) field
# sets, all derived from the one table above by the shared
# contract validation the passenger feed contract also reads.
_SPECS = contract_validation.specs_from_field_types(_FIELD_TYPES)

_TOP_LEVEL = {"format", "version", "fares", *_SPECS}


def payload_fingerprint(payload: Any) -> str:
    """SHA-256 of the payload in canonical JSON form: its lineage id.

    Key order and whitespace in the file do not change the
    fingerprint; any row, field or value change does. The dry
    validator and the importer both report it, so an operator can
    prove the file that was validated is the file that was
    imported -- and a retried import can be recognised as the
    same payload, not merely an idempotent one -- without storing
    the payload itself. Non-JSON values (only reachable by
    library callers) fingerprint by their text form.
    """
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def validate_payload(
    payload: Any, *, export_format: str, export_version: int
) -> values.Report:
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
            "problems": [
                contract_validation.problem("", 0, "", "payload must be an object")
            ],
            "problem_count": 1,
            "partial": True,
            "payload_sha256": payload_fingerprint(payload),
        }
    if payload.get("format") != export_format:
        contract_problems.append(
            contract_validation.problem(
                "", 0, "format", f"format must be {export_format!r}"
            )
        )
    if payload.get("version") != export_version:
        contract_problems.append(
            contract_validation.problem(
                "",
                0,
                "version",
                f"unsupported export version {payload.get('version')!r}",
            )
        )
    for field in sorted(set(payload) - _TOP_LEVEL):
        contract_problems.append(
            contract_validation.problem("", 0, field, "unknown top-level field")
        )
    array_found, array_counts = contract_validation.array_problems(_SPECS, payload)
    contract_problems.extend(array_found)
    contract_problems.extend(interchange_crosscheck.duplicate_problems(payload))
    contract_problems.extend(interchange_crosscheck.power_problems(payload))
    contract_problems.extend(interchange_crosscheck.diagram_problems(payload))
    contract_problems.extend(interchange_crosscheck.passenger_problems(payload))
    verdict = contract_validation.verdict(contract_problems, array_counts)
    verdict["payload_sha256"] = payload_fingerprint(payload)
    verdict["format"] = export_format
    verdict["version"] = export_version
    return verdict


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
            constraints = contract_validation.field_constraints(field)
            if kind.endswith("!"):
                required.append(field)
                properties[field] = {"type": json_type, **constraints}
            else:
                properties[field] = {"type": [json_type, "null"], **constraints}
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
