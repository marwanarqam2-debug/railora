"""Date-range report plumbing: grouped rows, envelopes and totals.

Split from :mod:`railora.records` (which owns dataclass/row mapping)
because range reporting is a different concern: every range report
was the same parse/query/dict-factory trio with its own SQL, so the
SQL and field list stay with the caller and the plumbing lives here.
Names are re-exported from :mod:`railora.records`, so report modules
keep one import surface.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from datetime import date
from typing import TYPE_CHECKING

from railora import values
from railora.errors import StorageError
from railora.values import parse_date_range, range_fields

if TYPE_CHECKING:
    from railora.store import Store


def as_int(value: object) -> int:
    """Extract an integer from a presentation dict, or fail as damage.

    Report envelopes are ``values.Report``; totals computed from their
    groups go through here instead of ``int(...)`` on an object, so a
    non-integer where an aggregate belongs is a typed storage error
    rather than a silent coercion.
    """
    if isinstance(value, bool) or not isinstance(value, int):
        raise StorageError(f"database is inconsistent: expected integer, got {value!r}")
    return value


def range_groups(
    store: Store,
    sql: str,
    from_date: str,
    to_date: str,
    *fields: str,
    int_fields: tuple[str, ...] = (),
    range_repeats: int = 1,
    max_days: int | None = 366,
    factory: Callable[[sqlite3.Row], values.Report] | None = None,
) -> tuple[date, date, list[values.Report]]:
    """Grouped rows for a date-range report, range parsed once here.

    Every range report was the same parse/query/dict-factory trio with
    its own SQL; the SQL and field list stay with the caller, the
    plumbing lives here. ``range_repeats`` covers queries whose range
    placeholders appear in a subquery as well as the outer WHERE.
    """
    start, end = parse_date_range(from_date, to_date, max_days=max_days)
    params = (start.isoformat(), end.isoformat()) * range_repeats
    row_factory = factory or dict_factory(*fields, int_fields=int_fields)
    groups = store.query(sql, params, row_factory)
    return start, end, groups


def grouped_range_report(
    start: date | str,
    end: date | str,
    groups: list[values.Report],
    total_fields: tuple[str, ...],
) -> values.Report:
    """Range envelope plus groups plus summed totals, one shared shape.

    Freight, incident and maintenance range reports all present the
    same envelope; totals go through :func:`as_int` so a non-integer
    aggregate fails as storage damage instead of coercing silently.
    """
    report: values.Report = {**range_fields(start, end), "groups": groups}
    for field in total_fields:
        report[field] = sum(as_int(group[field]) for group in groups)
    return report


def range_report(
    store: Store,
    sql: str,
    from_date: str,
    to_date: str,
    *fields: str,
    total_fields: tuple[str, ...],
    int_fields: tuple[str, ...] = (),
    range_repeats: int = 1,
    max_days: int | None = 366,
    factory: Callable[[sqlite3.Row], values.Report] | None = None,
) -> tuple[values.Report, list[values.Report]]:
    """A grouped range report and its groups, for callers adding derivations."""
    start, end, groups = range_groups(
        store,
        sql,
        from_date,
        to_date,
        *fields,
        int_fields=int_fields,
        range_repeats=range_repeats,
        max_days=max_days,
        factory=factory,
    )
    return grouped_range_report(start, end, groups, total_fields), groups


def dict_factory(
    *fields: str, int_fields: tuple[str, ...] = ()
) -> Callable[[sqlite3.Row], values.Report]:
    """A ``store.query`` factory presenting aliased columns as a dict.

    Report queries alias every column to its presentation name, so the
    mapping is just the field list; ``int_fields`` names the columns
    SQLite may hand back as floats/None-free aggregates that must present
    as integers. One home for what used to be a hand-written dict literal
    per report.
    """
    ints = frozenset(int_fields)

    def build(row: sqlite3.Row) -> values.Report:
        return {
            field: int(row[field]) if field in ints else row[field] for field in fields
        }

    return build


# Field names whose presentation name differs, shared by every model that
# carries them; a model's own rename argument overrides these.
