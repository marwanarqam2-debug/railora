"""Import row machinery: normalisation, idempotency, savepoints.

Split from :mod:`railora.interchange` (which states what each
array imports into) so the row-level judgement -- unknown fields
refused, defaults filled for the idempotency comparison, a
canonical key per row, one savepoint per row with errors by
number -- is stated once, apart from the per-kind adders.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from railora import values
from railora.errors import RailoraError, ValidationError
from railora.store import Store


def _require_row_object(row: Any, kind: str, index: int) -> dict[str, Any]:
    if not isinstance(row, dict):
        raise ValidationError(f"{kind} row {index} must be an object")
    return row


def _reject_unknown(
    row: dict[str, Any], allowed: set[str], kind: str, index: int
) -> None:
    unknown = sorted(set(row) - allowed)
    if unknown:
        raise ValidationError(
            f"{kind} row {index} has unknown fields: {', '.join(unknown)}",
            code="unknown_field",
        )


def _normalised_row(kind: str, row: dict[str, Any]) -> dict[str, Any]:
    """One import/export row in the shape idempotency judges.

    Station and section rows may omit defaulted fields in an
    import file but never in an export, so defaults are filled on
    both sides. A seasonal plan's status is dropped: plans land
    as drafts on import whatever the file says, so status is not
    part of the row's identity.
    """
    normalised = dict(row)
    if kind == "station":
        normalised.setdefault("zone", 1)
        normalised.setdefault("step_free", False)
        normalised.setdefault("opened_on", None)
    elif kind == "section":
        normalised.setdefault("tracks", 2)
        normalised.setdefault("max_speed_kmh", 100)
        normalised.setdefault("electrified", False)
    elif kind == "seasonal_plan":
        normalised.pop("status", None)
    return normalised


def _row_key(kind: str, row: dict[str, Any]) -> str:
    """Canonical identity of a normalised import row.

    Sorted-key JSON is the equality the old list scan judged,
    stated as a hashable key so the seen-set can answer in O(1).
    """
    return json.dumps(_normalised_row(kind, row), sort_keys=True, default=str)


def import_rows(
    store: Store,
    kind: str,
    rows: list[Any],
    fields: set[str],
    add: Callable[[dict[str, Any]], None],
    existing: list[dict[str, Any]],
) -> tuple[int, int, list[values.Report]]:
    """Apply one kind of import row, savepoint per row, errors by number.

    A row identical to one already present -- or to an earlier
    row in the same file -- is skipped and counted, making a
    retried import a no-op rather than a page of conflicts.
    """
    imported = 0
    skipped = 0
    errors: list[values.Report] = []
    # Canonical JSON keys in a set: idempotency judgement stays
    # O(1) per row instead of scanning every existing row, which
    # made re-importing a large file quadratic.
    seen = {_row_key(kind, row) for row in existing}
    for index, raw in enumerate(rows, 1):
        try:
            row = _require_row_object(raw, kind, index)
            _reject_unknown(row, fields, kind, index)
            key = _row_key(kind, row)
            if key in seen:
                skipped += 1
                continue
            with store.savepoint(f"{kind}_{index}"):
                add(row)
            seen.add(key)
            imported += 1
        except (RailoraError, KeyError, TypeError, ValueError) as exc:
            errors.append({"kind": kind, "row": index, "error": _error_text(exc)})
    return imported, skipped, errors


def _error_text(exc: BaseException) -> str:
    if isinstance(exc, RailoraError):
        return f"{exc.code}: {exc.message}"
    if isinstance(exc, KeyError):
        return f"missing_field: {exc.args[0]}"
    return f"invalid_row: {exc}"
