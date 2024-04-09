"""Shared data-contract validation: field tables judged row by row.

The interchange import contract and the passenger feed contract
state different arrays, but the judgement shape is one: a field
table maps each field to a JSON type (``!`` marking required),
and a payload row is checked for unknown fields, missing
required fields and wrong JSON types -- a boolean is not an
integer, a string of digits is not a number. Problems are
reported by array, row and field so an operator can fix a file
in one pass. Stating that once here means a second contract
cannot quietly accept what the first refuses.
"""

from __future__ import annotations

from typing import Any

from railora import values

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
    for kind, fields in (("int", int_fields), ("text", text_fields), ("bool", bool_fields)):
        for field in sorted(fields & set(checked_row)):
            if type_problem(checked_row[field], kind):
                add(field, f"must be a JSON {kind}, got {type(checked_row[field]).__name__}")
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
