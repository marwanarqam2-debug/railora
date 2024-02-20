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

STATION_FIELDS = {"code", "name", "platforms", "zone", "step_free", "opened_on"}
SECTION_FIELDS = {"from", "to", "length_m", "tracks", "max_speed_kmh", "electrified"}
READING_FIELDS = {
    "kind",
    "phenomenon",
    "severity",
    "source",
    "valid_on",
    "start_min",
    "end_min",
    "station_code",
    "section_from",
    "section_to",
    "adhesion_risk",
    "visibility_m",
    "snow_cm",
    "precip_tenths_mm",
    "gust_kmh",
    "wind_kmh",
    "temp_tenths_c",
}
STRUCTURE_FIELDS = {
    "code",
    "kind",
    "name",
    "section_from",
    "section_to",
    "chainage_m",
    "length_m",
    "max_axle_tenths_t",
    "span_m",
    "height_m",
    "clearance_mm",
    "width_mm",
    "gauge_mm",
    "built_on",
    "condition_grade",
    "asset_code",
    "watercourse",
}
PLAN_FIELDS = {
    "code",
    "kind",
    "name",
    "valid_from",
    "valid_to",
    "status",
    "trigger_phenomenon",
    "trigger_severity",
    "adhesion_risk_at_least",
    "temp_at_least_tenths",
    "temp_at_most_tenths",
    "gust_at_least_kmh",
    "precip_at_least_tenths_mm",
    "speed_cap_kmh",
    "extra_minutes_per_leg",
    "treatment_interval_days",
}
FEEDER_FIELDS = {
    "code",
    "name",
    "station_code",
    "supply_voltage_v",
    "capacity_kw",
    "firm_capacity_kw",
    "condition_grade",
    "commissioned_on",
}
ELECTRICAL_FIELDS = {
    "code",
    "kind",
    "name",
    "section_from",
    "section_to",
    "start_chainage_m",
    "end_chainage_m",
    "feeder_code",
    "voltage_v",
    "max_current_a",
    "contact_height_mm",
    "condition_grade",
    "asset_code",
}

# array name -> (allowed fields, required fields, integer fields,
# text fields, boolean fields). Optional fields may be null where
# the domain accepts absence; required fields may not.
_SPECS: dict[str, tuple[set[str], set[str], set[str], set[str], set[str]]] = {
    "stations": (
        STATION_FIELDS,
        {"code", "name", "platforms"},
        {"platforms", "zone"},
        {"code", "name", "opened_on"},
        {"step_free"},
    ),
    "sections": (
        SECTION_FIELDS,
        {"from", "to", "length_m"},
        {"length_m", "tracks", "max_speed_kmh"},
        {"from", "to"},
        {"electrified"},
    ),
    "weather_readings": (
        READING_FIELDS,
        {"kind", "phenomenon", "severity", "valid_on", "start_min", "end_min"},
        {
            "start_min",
            "end_min",
            "visibility_m",
            "snow_cm",
            "precip_tenths_mm",
            "gust_kmh",
            "wind_kmh",
            "temp_tenths_c",
        },
        {
            "kind",
            "phenomenon",
            "severity",
            "source",
            "valid_on",
            "station_code",
            "section_from",
            "section_to",
            "adhesion_risk",
        },
        set(),
    ),
    "seasonal_plans": (
        PLAN_FIELDS,
        {"code", "kind", "name", "valid_from", "valid_to", "trigger_phenomenon"},
        {
            "temp_at_least_tenths",
            "temp_at_most_tenths",
            "gust_at_least_kmh",
            "precip_at_least_tenths_mm",
            "speed_cap_kmh",
            "extra_minutes_per_leg",
            "treatment_interval_days",
        },
        {
            "code",
            "kind",
            "name",
            "valid_from",
            "valid_to",
            "status",
            "trigger_phenomenon",
            "trigger_severity",
            "adhesion_risk_at_least",
        },
        set(),
    ),
    "structures": (
        STRUCTURE_FIELDS,
        {
            "code",
            "kind",
            "name",
            "section_from",
            "section_to",
            "chainage_m",
            "length_m",
            "max_axle_tenths_t",
        },
        {
            "chainage_m",
            "length_m",
            "max_axle_tenths_t",
            "span_m",
            "height_m",
            "clearance_mm",
            "width_mm",
            "gauge_mm",
        },
        {
            "code",
            "kind",
            "name",
            "section_from",
            "section_to",
            "built_on",
            "condition_grade",
            "asset_code",
            "watercourse",
        },
        set(),
    ),
    "feeder_stations": (
        FEEDER_FIELDS,
        {"code", "name", "station_code", "supply_voltage_v", "capacity_kw", "firm_capacity_kw"},
        {"supply_voltage_v", "capacity_kw", "firm_capacity_kw"},
        {"code", "name", "station_code", "condition_grade", "commissioned_on"},
        set(),
    ),
    "electrical_sections": (
        ELECTRICAL_FIELDS,
        {
            "code",
            "kind",
            "name",
            "section_from",
            "section_to",
            "start_chainage_m",
            "end_chainage_m",
        },
        {
            "start_chainage_m",
            "end_chainage_m",
            "voltage_v",
            "max_current_a",
            "contact_height_mm",
        },
        {
            "code",
            "kind",
            "name",
            "section_from",
            "section_to",
            "feeder_code",
            "condition_grade",
            "asset_code",
        },
        set(),
    ),
}

_TOP_LEVEL = {"format", "version", "fares", *_SPECS}
_CODED_ARRAYS = (
    "stations",
    "seasonal_plans",
    "structures",
    "feeder_stations",
    "electrical_sections",
)


def _type_problem(value: Any, kind: str) -> bool:
    """Whether a JSON value fails its contracted type."""
    if value is None:
        return False
    if kind == "int":
        return not isinstance(value, int) or isinstance(value, bool)
    if kind == "bool":
        return not isinstance(value, bool)
    return not isinstance(value, str)


def _row_problems(array: str, index: int, row: Any) -> list[values.Report]:
    allowed, required, int_fields, text_fields, bool_fields = _SPECS[array]
    problems: list[values.Report] = []

    def add(field: str, problem: str) -> None:
        problems.append({"array": array, "row": index, "field": field, "problem": problem})

    if not isinstance(row, dict):
        add("", "row must be an object")
        return problems
    for field in sorted(set(row) - allowed):
        add(field, "unknown field")
    for field in sorted(required):
        if row.get(field) is None:
            add(field, "required field is missing or null")
    for kind, fields in (("int", int_fields), ("text", text_fields), ("bool", bool_fields)):
        for field in sorted(fields & set(row)):
            if _type_problem(row[field], kind):
                add(field, f"must be a JSON {kind}, got {type(row[field]).__name__}")
    return problems


def _duplicate_problems(payload: dict[str, Any]) -> list[values.Report]:
    problems: list[values.Report] = []
    for array in _CODED_ARRAYS:
        seen: dict[str, int] = {}
        for index, row in enumerate(payload.get(array) or [], 1):
            if not isinstance(row, dict) or not isinstance(row.get("code"), str):
                continue
            code = str(row["code"])
            if code in seen:
                problems.append(
                    {
                        "array": array,
                        "row": index,
                        "field": "code",
                        "problem": f"duplicate code {code}, first at row {seen[code]}",
                    }
                )
            seen.setdefault(code, index)
    seen_pairs: dict[tuple[str, str], int] = {}
    for index, row in enumerate(payload.get("sections") or [], 1):
        if not isinstance(row, dict):
            continue
        pair = tuple(sorted((str(row.get("from")), str(row.get("to")))))
        if pair in seen_pairs:
            problems.append(
                {
                    "array": "sections",
                    "row": index,
                    "field": "from",
                    "problem": f"duplicate section {pair[0]}-{pair[1]}, "
                    f"first at row {seen_pairs[pair]}",
                }
            )
        seen_pairs.setdefault(pair, index)  # type: ignore[arg-type]
    return problems


def _power_problems(payload: dict[str, Any]) -> list[values.Report]:
    """Feeder/electrical rows judged against each other in the file."""
    problems: list[values.Report] = []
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
            problems.append(
                {
                    "array": "feeder_stations",
                    "row": index,
                    "field": "firm_capacity_kw",
                    "problem": "firm capacity exceeds total capacity",
                }
            )
    for index, row in enumerate(payload.get("electrical_sections") or [], 1):
        if not isinstance(row, dict):
            continue

        def add(field: str, problem: str, at: int = index) -> None:
            problems.append(
                {"array": "electrical_sections", "row": at, "field": field, "problem": problem}
            )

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
    return problems


def validate_payload(payload: Any, *, export_format: str, export_version: int) -> values.Report:
    """Validate an import payload against the contract, importing nothing.

    Answers ``partial: true`` with every problem by array, row and
    field when the file would not import cleanly, so an operator
    can fix the file in one pass instead of one row per attempt.
    References into the receiving database (a feeder already
    registered there) are not judged here; import reports those.
    """
    problems: list[values.Report] = []
    if not isinstance(payload, dict):
        return {
            "valid": False,
            "problems": [
                {"array": "", "row": 0, "field": "", "problem": "payload must be an object"}
            ],
            "problem_count": 1,
            "partial": True,
        }
    if payload.get("format") != export_format:
        problems.append(
            {
                "array": "",
                "row": 0,
                "field": "format",
                "problem": f"format must be {export_format!r}",
            }
        )
    if payload.get("version") != export_version:
        problems.append(
            {
                "array": "",
                "row": 0,
                "field": "version",
                "problem": f"unsupported export version {payload.get('version')!r}",
            }
        )
    for field in sorted(set(payload) - _TOP_LEVEL):
        problems.append(
            {"array": "", "row": 0, "field": field, "problem": "unknown top-level field"}
        )
    counts: dict[str, int] = {}
    for array in _SPECS:
        rows = payload.get(array, [])
        if not isinstance(rows, list):
            problems.append({"array": array, "row": 0, "field": "", "problem": "must be an array"})
            counts[array] = 0
            continue
        counts[array] = len(rows)
        for index, row in enumerate(rows, 1):
            problems.extend(_row_problems(array, index, row))
    problems.extend(_duplicate_problems(payload))
    problems.extend(_power_problems(payload))
    return {
        "valid": not problems,
        "counts": counts,
        "problems": problems,
        "problem_count": len(problems),
        "partial": bool(problems),
    }
