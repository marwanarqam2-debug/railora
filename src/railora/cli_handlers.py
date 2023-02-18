"""Shared CLI handler plumbing: the handler type and list presentation.

Dispatch tables are split by domain group; every handler is one
expression translating parsed arguments into one domain call, and list
handlers present every row through the one mapping here.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable

from railora.store import Store
from railora.values import parse_clock, parse_money_cents

Handler = Callable[[argparse.Namespace, Store], object]


def dicts(items: list) -> list[dict[str, object]]:  # type: ignore[type-arg]
    return [item.to_dict() for item in items]


def listed(fn: Callable[[argparse.Namespace, Store], list]) -> Handler:  # type: ignore[type-arg]
    """A list handler: run the domain listing, present every row."""
    return lambda a, s: dicts(fn(a, s))


def parse_weekdays(text: str) -> tuple[int, ...]:
    """Weekday-set option value as a tuple, shared by repeat/series."""
    return tuple(int(day) for day in text.split(",") if day.strip())


def amount_cents(args: object) -> dict[str, int]:
    """The ``--amount`` option as integer cents, as a keyword bundle."""
    return {"amount_cents": parse_money_cents(args.amount, field="amount")}  # type: ignore[attr-defined]


def clock_or_none(text: str | None, *, field: str) -> int | None:
    """An optional HH:MM option as minutes, or None when absent."""
    return parse_clock(text, field=field) if text else None
