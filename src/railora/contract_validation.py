"""Shared data-contract validation: field tables judged row by row.

The interchange import contract and the passenger feed contract
state different arrays, but the judgement shape is one: a field
table maps each field to a JSON type (``!`` marking required),
and a payload row is checked for unknown fields, missing
required fields, wrong JSON types and value-level semantics
(non-negative cents/minutes, real ISO dates, non-blank codes) -- a boolean is not an
integer, a string of digits is not a number. Problems are
reported by array, row and field so an operator can fix a file
in one pass. Stating that once here means a second contract
cannot quietly accept what the first refuses.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from railora import values
from railora.errors import ValidationError

#: array name -> (allowed, required, integer, text, boolean) sets.
FieldSpecs = dict[str, tuple[set[str], set[str], set[str], set[str], set[str]]]


def specs_from_field_types(field_types: dict[str, dict[str, str]]) -> FieldSpecs:
    """Derive the judged field sets from one stated field table.

    Optional fields may be null where the domain accepts absence;
    required fields may not. The allowed set is exactly the keys
    stated, so the contract cannot restate itself.
    """
    return {
        array: (
            set(types),
            {field for field, kind in types.items() if kind.endswith("!")},
            {field for field, kind in types.items() if kind.startswith("int")},
            {field for field, kind in types.items() if kind.startswith("text")},
            {field for field, kind in types.items() if kind.startswith("bool")},
        )
        for array, types in field_types.items()
    }


def problem(array: str, row: int, field: str, message: str) -> values.Report:
    """One contract problem, addressed by array, row and field."""
    return {"array": array, "row": row, "field": field, "problem": message}


def type_problem(value: Any, kind: str) -> bool:
    """Whether a JSON value fails its contracted type."""
    if value is None:
        return False
    if kind == "int":
        return not isinstance(value, int) or isinstance(value, bool)
    if kind == "bool":
        return not isinstance(value, bool)
    return not isinstance(value, str)


def row_problems(
    specs: FieldSpecs, array: str, index: int, checked_row: Any
) -> list[values.Report]:
    """Every field-level problem in one payload row, in field order."""
    allowed, required, int_fields, text_fields, bool_fields = specs[array]
    found: list[values.Report] = []

    def add(field: str, message: str) -> None:
        found.append(problem(array, index, field, message))

    if not isinstance(checked_row, dict):
        add("", "row must be an object")
        return found
    for field in sorted(set(checked_row) - allowed):
        add(field, "unknown field")
    for field in sorted(required):
        if checked_row.get(field) is None:
            add(field, "required field is missing or null")
    for kind, fields in (
        ("int", int_fields),
        ("text", text_fields),
        ("bool", bool_fields),
    ):
        for field in sorted(fields & set(checked_row)):
            if type_problem(checked_row[field], kind):
                add(
                    field,
                    f"must be a JSON {kind}, got {type(checked_row[field]).__name__}",
                )
    for field in sorted(set(checked_row)):
        message = semantic_problem(field, checked_row[field])
        if message is not None:
            add(field, message)
    return found


def semantic_problem(field: str, value: Any) -> str | None:
    """Value-level contract judgement beyond JSON type.

    Field names carry the domain's units, so a contract row can
    be judged on them without restating a schema per register:
    ``*_cents`` amounts are non-negative integer cents, ``*_min``
    clock/duration minutes are non-negative (``delay_min`` may be
    negative -- early is a fact), ``*_date``/``*_on`` text is a
    real ISO calendar date, and code fields are non-blank without
    whitespace. A wrong-typed value is left to the type check.
    """
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        if field.endswith("_cents") and value < 0:
            return f"must be non-negative cents, got {value}"
        if field.endswith("_min") and field != "delay_min" and value < 0:
            return f"must be non-negative minutes, got {value}"
        # Basis points and percents are shares, but not always of
        # a whole: benefit-cost and utilisation legitimately pass
        # 10000bp/100%, and a first-class fare passes 100%. Only
        # the sign is judged here, and a pricing adjustment is
        # signed by design, so it is excluded by name.
        if field.endswith("_bp") and field != "adjustment_bp" and value < 0:
            return f"must be non-negative basis points, got {value}"
        if field.endswith("_percent") and value < 0:
            return f"must be a non-negative percent, got {value}"
        # Physical measures, counts and score points are
        # magnitudes; a negative length, weight, day count or
        # point score names nothing the domain can store.
        if (
            field.endswith(
                (
                    "_kg",
                    "_litres",
                    "_days",
                    "_count",
                    "_points",
                    "_kmh",
                    "_seats",
                    "_mm",
                    "_hours",
                )
            )
            and value < 0
        ):
            return f"must be a non-negative measure, got {value}"
        if field.endswith("_m") and not field.endswith("_min") and value < 0:
            return f"must be a non-negative length in metres, got {value}"
        # Quantities and rates are magnitudes too: a negative
        # trains-per-day, scaled quantity or power rating names
        # nothing a register can hold, mirroring the stored-data
        # quantity family. ``quantity_kg``/``_litres`` already
        # drew the measure message above.
        if (
            field.startswith("quantity_")
            or field.endswith(("_per_day", "_per_hour", "_per_leg", "_kw"))
            or field in ("life_km", "planned_units", "separation_wagons")
        ) and value < 0:
            return f"must be a non-negative quantity, got {value}"
        # Register dimensions carry declared bounds, as the
        # writers enforce them: platforms, fare zone, tracks.
        dimension = {"platforms": (1, 40), "zone": (1, 99), "tracks": (1, 4)}.get(field)
        if dimension is not None and not dimension[0] <= value <= dimension[1]:
            return f"must be between {dimension[0]} and {dimension[1]}, got {value}"
        # A year field is a calendar year, not a duration: the
        # span fields are named *_years and rates *_per_year, while
        # starts_year/target_year/built_year must name a year a
        # railway could plausibly record.
        if (
            (field == "year" or field.endswith("_year"))
            and not field.endswith("_per_year")
            and not 1800 <= value <= 2200
        ):
            return f"must be a calendar year between 1800 and 2200, got {value}"
    if isinstance(value, str):
        if field.endswith(("_date", "_on")):
            try:
                values.parse_date(value, field=field)
            except ValidationError:
                return f"must be an ISO date (YYYY-MM-DD), got {value!r}"
        if (field == "code" or field.endswith("_code")) and (
            not value.strip() or any(char.isspace() for char in value)
        ):
            return f"must be a non-blank code without whitespace, got {value!r}"
        # References address a row and lifecycle words state it;
        # both are single tokens in every register, so a spaced
        # or blank one cannot be looked up or transitioned.
        if field in ("reference", "status", "kind") and (
            not value.strip() or any(char.isspace() for char in value)
        ):
            return f"must be a non-blank {field} without whitespace, got {value!r}"
        # A label may contain spaces -- "Alpine Central" -- but
        # a blank one renders as an unnamed row in every list.
        if field in ("name", "title") and not value.strip():
            return f"must be a non-blank {field}, got {value!r}"
        # A *_at field is an instant the audit trail or a feed
        # stamped; a value no ISO parser can read back cannot be
        # ordered against any other stamp in the payload.
        if field.endswith("_at") and value.strip():
            # A bare date parses as midnight, but it names a day,
            # not the instant the stamp claims to record.
            if "T" not in value:
                return f"must be an ISO timestamp with a time, got {value!r}"
            try:
                datetime.fromisoformat(value)
            except ValueError:
                return f"must be an ISO timestamp, got {value!r}"
    return None


def duplicate_key_problems(array: str, rows: list[Any]) -> list[values.Report]:
    """Repeated natural keys inside one payload array.

    Row-by-row judging cannot see that two station rows both
    claim code ``ALP`` or two notices share one reference; the
    importer would meet the second as a uniqueness conflict
    halfway through writing, after earlier arrays landed. The
    contract arrays that carry a ``code`` or ``reference`` are
    keyed registers, so a repeat inside the array is a contract
    problem stated at the later row, naming the first. Null and
    blank keys are the required/token checks' business, and a
    wrong-typed key is the type check's; neither is counted
    here, so one bad row draws one problem per defect.
    """
    found: list[values.Report] = []
    first_seen: dict[tuple[str, str], int] = {}
    for index, row in enumerate(rows, 1):
        if not isinstance(row, dict):
            continue
        for field in ("code", "reference"):
            value = row.get(field)
            if not isinstance(value, str) or not value.strip():
                continue
            key = (field, value)
            if key in first_seen:
                found.append(
                    problem(
                        array,
                        index,
                        field,
                        f"duplicate {field} {value!r}, first stated at row {first_seen[key]}",
                    )
                )
            else:
                first_seen[key] = index
    return found


def array_problems(
    specs: FieldSpecs, payload: dict[str, Any]
) -> tuple[list[values.Report], dict[str, int]]:
    """Field-level problems and row counts for every stated array."""
    found: list[values.Report] = []
    counts: dict[str, int] = {}
    for array in specs:
        rows = payload.get(array, [])
        if not isinstance(rows, list):
            found.append(problem(array, 0, "", "must be an array"))
            counts[array] = 0
            continue
        counts[array] = len(rows)
        for index, row in enumerate(rows, 1):
            found.extend(row_problems(specs, array, index, row))
        found.extend(duplicate_key_problems(array, rows))
    return found, counts


def verdict(problems: list[values.Report], counts: dict[str, int]) -> values.Report:
    """The shared contract verdict envelope, partial when refused."""
    return {
        "valid": not problems,
        "counts": counts,
        "problems": problems,
        "problem_count": len(problems),
        "partial": bool(problems),
    }


# -- Snapshot contracts -------------------------------------------------
# A domain snapshot contract states each register's fields as a
# compact spec (``name:s`` string, ``name:i`` integer, ``name:b``
# boolean, ``name:a`` array, ``?`` suffix nullable). Parsing,
# judging and JSON Schema rendering are one shape for every domain
# publishing a snapshot; a domain supplies only its spec and title.

_SNAPSHOT_KINDS = {"s": "string", "i": "integer", "b": "boolean", "a": "array"}
_TABLE_KINDS = {"string": "text", "integer": "int", "boolean": "bool", "array": "array"}


def snapshot_contract(spec_table: dict[str, str]) -> dict[str, dict[str, str]]:
    """Parse a register field-spec table into declared JSON types."""
    contract: dict[str, dict[str, str]] = {}
    for register, spec in spec_table.items():
        declared: dict[str, str] = {}
        for token in spec.split():
            field, marker = token.rsplit(":", 1)
            json_kind = _SNAPSHOT_KINDS[marker[0]]
            declared[field] = json_kind + "|null" if marker.endswith("?") else json_kind
        contract[register] = declared
    return contract


def _snapshot_specs(contract: dict[str, dict[str, str]]) -> FieldSpecs:
    """Field-table spelling of a snapshot contract for row judging.

    Nullable declarations drop the required marker so a present
    null passes; presence itself is checked by the caller below,
    because absence is never a synonym for null in money data.
    """
    return specs_from_field_types(
        {
            register: {
                field: _TABLE_KINDS[declared.removesuffix("|null")]
                + ("" if declared.endswith("|null") else "!")
                for field, declared in fields.items()
            }
            for register, fields in contract.items()
        }
    )


def validate_snapshot_contract(
    snapshot: values.Report, contract: dict[str, dict[str, str]]
) -> values.Report:
    """Judge a snapshot against its contract, violation by violation."""
    specs = _snapshot_specs(contract)
    found: list[values.Report] = []

    def flag(register: str, row: int | None, field: str, problem: str) -> None:
        found.append(
            {"register": register, "row": row, "field": field, "problem": problem}
        )

    for register, fields in contract.items():
        rows = snapshot.get(register)
        if not isinstance(rows, list):
            problem = (
                "register missing from snapshot" if rows is None else "must be an array"
            )
            flag(register, None, register, problem)
            continue
        for position, row in enumerate(rows):
            for issue in row_problems(specs, register, position, row):
                flag(register, position, str(issue["field"]), str(issue["problem"]))
            if not isinstance(row, dict):
                continue
            for field, declared in fields.items():
                if field not in row and declared.endswith("|null"):
                    flag(register, position, field, "required field missing")
                elif declared == "array" and not isinstance(row.get(field), list):
                    flag(register, position, field, "must be a JSON array")
    return {
        "format": snapshot.get("format"),
        "registers_checked": list(contract),
        "violation_count": len(found),
        "violations": found,
        "valid": not found,
        "partial": bool(found),
    }


def field_constraints(field: str) -> dict[str, object]:
    """The JSON Schema fragment stating one field's semantics.

    The published schema and the row validator must not drift:
    every bound :func:`semantic_problem` enforces that JSON
    Schema can state is stated here from the same field-name
    rules, so an outside consumer validating against the schema
    refuses the same negative cents, impossible years and
    spaced codes the importer refuses. Bounds JSON Schema
    cannot state exactly (a real calendar date, a parseable
    timestamp) are carried as ``format`` plus the shape pattern.
    """
    if field.endswith("_cents_per_year"):
        return {"minimum": 0}
    dimension = {"platforms": (1, 40), "zone": (1, 99), "tracks": (1, 4)}.get(field)
    if dimension is not None:
        return {"minimum": dimension[0], "maximum": dimension[1]}
    if (
        field.startswith("quantity_")
        or field.endswith(("_per_day", "_per_hour", "_per_leg", "_kw"))
        or field in ("life_km", "planned_units", "separation_wagons")
    ):
        return {"minimum": 0}
    if field == "year" or (field.endswith("_year") and not field.endswith("_per_year")):
        return {"minimum": 1800, "maximum": 2200}
    magnitude = field.endswith(
        (
            "_cents",
            "_percent",
            "_kg",
            "_litres",
            "_days",
            "_count",
            "_points",
            "_kmh",
            "_seats",
            "_mm",
            "_hours",
        )
    )
    signed_minute = field.endswith("_min") and field != "delay_min"
    signed_share = field.endswith("_bp") and field != "adjustment_bp"
    length = field.endswith("_m") and not field.endswith("_min")
    if magnitude or signed_minute or signed_share or length:
        return {"minimum": 0}
    if field.endswith(("_date", "_on")):
        return {"format": "date", "pattern": r"^\d{4}-\d{2}-\d{2}$"}
    if field.endswith("_at"):
        return {"format": "date-time"}
    if field == "code" or field.endswith("_code"):
        return {"pattern": r"^\S+$"}
    if field in ("reference", "status", "kind"):
        return {"pattern": r"^\S+$"}
    if field in ("name", "title"):
        return {"pattern": r"\S"}
    return {}


def snapshot_json_schema(
    contract: dict[str, dict[str, str]], *, title: str
) -> values.Report:
    """A snapshot contract as JSON Schema for outside consumers."""
    register_schemas: dict[str, object] = {}
    for register, fields in contract.items():
        properties = {
            field: {
                "type": declared.split("|") if "|" in declared else declared,
                **field_constraints(field),
            }
            for field, declared in fields.items()
        }
        register_schemas[register] = {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": list(fields),
                "properties": properties,
            },
        }
    envelope: dict[str, object] = {
        "format": {"type": "string"},
        "version": {"type": "integer"},
        "schema_version": {"type": "integer"},
        "counts": {"type": "object"},
    }
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": title,
        "type": "object",
        "properties": {**envelope, **register_schemas},
        "required": ["format", "version", *contract],
    }
