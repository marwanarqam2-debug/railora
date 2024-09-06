"""Minted references: human-readable register identifiers.

Split from :mod:`railora.records`: the lookup query for each
reference table is built only from the closed tuple in
:mod:`railora.record_lists` -- never from caller input -- and the
candidate reference itself stays a bound parameter. Records
re-exports these names so callers keep one import.
"""

from __future__ import annotations

import secrets
from typing import TYPE_CHECKING

from railora.errors import ConflictError, ValidationError
from railora.record_lists import REFERENCE_TABLES as _REFERENCE_TABLES
from railora.values import normalise_reference

if TYPE_CHECKING:
    from railora.store import Store


_REFERENCE_QUERIES = {
    table: "SELECT id FROM TABLE WHERE reference = ?".replace("TABLE", table)
    for table in _REFERENCE_TABLES
}


def new_reference(store: Store, table: str, prefix: str) -> str:
    """Mint a unique human reference like ``T9F3AC21B`` for a table.

    Each table's lookup is built from the closed _REFERENCE_TABLES tuple,
    so no caller-supplied identifier ever reaches SQL text; the candidate
    reference itself is always a bound parameter.
    """
    query = _REFERENCE_QUERIES.get(table)
    if query is None:
        raise ValidationError(f"no references are minted for {table!r}")
    while True:
        reference = prefix + secrets.token_hex(4).upper()
        if store.fetchone(query, (reference,)) is None:
            return reference


def linked_reference_id(
    store: Store, table: str, reference: str | None, what: str, code: str
) -> int | None:
    """Resolve an optional cross-register reference to its row id.

    Strikes link incidents, watches link weather readings, crowd
    controls link disruptions: the refusal shape is one, and the
    lookup query comes from the same closed table tuple references
    are minted from, so no caller identifier reaches SQL text.
    """
    if not reference:
        return None
    query = _REFERENCE_QUERIES.get(table)
    if query is None:
        raise ValidationError(f"no references are linked for {table!r}")
    wanted = normalise_reference(reference)
    row = store.fetchone(query, (wanted,))
    if row is None:
        raise ConflictError(f"{what} {wanted} does not exist", code=code)
    return int(row["id"])


def linked_reference(
    store: Store, table: str, reference: str | None, what: str, code: str
) -> str | None:
    """As linked_reference_id, keeping the canonical reference text."""
    if not reference:
        return None
    linked_reference_id(store, table, reference, what, code)
    return normalise_reference(reference)
