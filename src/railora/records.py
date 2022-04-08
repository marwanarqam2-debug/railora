"""One home for dataclass <-> row/dict mapping.

Domain models are frozen dataclasses whose field names match their table
columns. Mapping them by hand in every module duplicated the same logic and
let column renames drift; these helpers derive the mapping from the
dataclass declaration itself, with explicit overrides only where a model
genuinely differs from its row (joined names, formatted money, clocks).
"""

from __future__ import annotations

import dataclasses
import sqlite3
from typing import Any, TypeVar

from railora.errors import StorageError

T = TypeVar("T")


def require_row(row: sqlite3.Row | None, what: str) -> sqlite3.Row:
    """Return a row a foreign key guarantees, or fail as storage damage.

    Replaces bare ``assert row is not None``: under ``python -O`` an assert
    vanishes and the failure becomes an AttributeError far from its cause,
    while a missing parent row is really a corrupt database.
    """
    if row is None:
        raise StorageError(f"database is inconsistent: missing {what} row")
    return row


def from_row(cls: type[T], row: sqlite3.Row, **overrides: Any) -> T:
    """Build ``cls`` from a row, converting SQLite integers to bools.

    Fields absent from the row must be supplied as overrides; an override
    always wins over the row value.
    """
    keys = set(row.keys())
    values: dict[str, Any] = {}
    for field in dataclasses.fields(cls):  # type: ignore[arg-type]
        if field.name in overrides:
            values[field.name] = overrides[field.name]
        elif field.name in keys:
            value = row[field.name]
            if field.type in ("bool", bool) and value is not None:
                value = bool(value)
            values[field.name] = value
    return cls(**values)


def to_dict(
    obj: object,
    *,
    rename: dict[str, str] | None = None,
    drop: tuple[str, ...] = (),
    extra: dict[str, Any] | None = None,
) -> dict[str, object]:
    """Shallow dataclass-to-dict with renames, drops and computed extras.

    Tuples become lists so the result is JSON-shaped; nested dataclasses are
    left to the caller, which knows their presentation.
    """
    rename = rename or {}
    result: dict[str, object] = {}
    for field in dataclasses.fields(obj):  # type: ignore[arg-type]
        if field.name in drop:
            continue
        value = getattr(obj, field.name)
        if isinstance(value, tuple):
            value = list(value)
        result[rename.get(field.name, field.name)] = value
    if extra:
        result.update(extra)
    return result
