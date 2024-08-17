"""Record presentation: dataclass-to-dict mapping and money pairs.

Split from :mod:`railora.records` at the seam between row mapping
and presentation: how a record presents itself -- renames, drops,
computed extras, formatted money beside exact cents -- is stated
here once, and records re-exports these names so callers keep one
import.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Callable
from datetime import date
from typing import Any, TypeVar

from railora import values
from railora.values import format_money

T = TypeVar("T")


_PRESENTATION_RENAMES = {
    "service_code": "service",
    "service_date": "date",
    "possession_date": "date",
    "fare_code": "fare",
    "origin_code": "origin",
    "destination_code": "destination",
    "travel_class": "class",
}


def variance_fields(estimate_cents: int, actual_cents: int) -> values.Report:
    """Derived variance of actual against estimate, cents and percent."""
    variance = actual_cents - estimate_cents
    return {
        "variance_cents": variance,
        "variance_percent": (
            round(variance / estimate_cents * 100, 1) if estimate_cents else None
        ),
    }


def money_fields(**fields: int) -> values.Report:
    """Formatted + cents pairs for money fields, one shared shape.

    ``money_fields(amount=2200)`` presents ``amount: "22.00"`` and
    ``amount_cents: 2200``; models with several money fields declare them
    once here instead of repeating the pair per field.
    """
    presented: values.Report = {}
    for name, cents in fields.items():
        presented[name] = format_money(cents)
        presented[f"{name}_cents"] = cents
    return presented


def overdue_entries(
    items: list[T], day: date, due_on: Callable[[T], str]
) -> list[values.Report]:
    """Presentation dicts for overdue items, with days overdue derived.

    Facilities and penalty notices both list what is past its due date;
    the day count is computed here so the two lists cannot disagree
    about what "overdue" means.
    """
    entries: list[values.Report] = []
    for item in items:
        entry = item.to_dict()  # type: ignore[attr-defined]
        entry["days_overdue"] = (day - date.fromisoformat(due_on(item))).days
        entries.append(entry)
    return entries


def money_pair(price_cents: int, refund_cents: int | None) -> values.Report:
    """Formatted price/refund extras shared by tickets and season passes."""
    return {
        "price": format_money(price_cents),
        "refund": format_money(refund_cents) if refund_cents is not None else None,
    }


def to_dict(
    obj: object,
    *,
    rename: dict[str, str] | None = None,
    drop: tuple[str, ...] = (),
    extra: dict[str, Any] | None = None,
) -> values.Report:
    """Shallow dataclass-to-dict with renames, drops and computed extras.

    Tuples become lists so the result is JSON-shaped; nested dataclasses are
    left to the caller, which knows their presentation.
    """
    rename = {**_PRESENTATION_RENAMES, **(rename or {})}
    result: values.Report = {}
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


money_presentation = money_fields
