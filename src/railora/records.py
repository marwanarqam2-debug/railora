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
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import TYPE_CHECKING, Any, ClassVar, TypeVar, cast

from railora import values
from railora.errors import (
    NotFoundError,
    StorageError,
)
from railora.range_reports import as_int as as_int
from railora.range_reports import dict_factory as dict_factory
from railora.range_reports import grouped_range_report as grouped_range_report
from railora.range_reports import range_groups as range_groups
from railora.range_reports import range_report as range_report
from railora.record_lists import FilterSpec as FilterSpec
from railora.record_lists import StoreFilterSpec as StoreFilterSpec
from railora.record_lists import choice_filter as choice_filter
from railora.record_lists import choice_filters as choice_filters
from railora.record_lists import code_filter as code_filter
from railora.record_lists import crew_filter as crew_filter
from railora.record_lists import crew_register_list as crew_register_list
from railora.record_lists import date_filter as date_filter
from railora.record_lists import filtered_list as filtered_list
from railora.record_lists import int_dict_factory as int_dict_factory
from railora.record_lists import list_factory as list_factory
from railora.record_lists import register_list_factory as register_list_factory
from railora.record_lists import section_filter as section_filter
from railora.record_lists import station_code_or_none as station_code_or_none
from railora.record_lists import station_filter as station_filter
from railora.record_lists import station_filtered_list as station_filtered_list
from railora.record_lists import station_list_factory as station_list_factory
from railora.record_lists import store_filter as store_filter
from railora.record_lists import value_filter as value_filter
from railora.record_presentation import money_fields as money_fields
from railora.record_presentation import money_pair as money_pair
from railora.record_presentation import money_presentation as money_presentation
from railora.record_presentation import overdue_entries as overdue_entries
from railora.record_presentation import to_dict as to_dict
from railora.record_presentation import variance_fields as variance_fields
from railora.record_references import linked_reference as linked_reference
from railora.record_references import linked_reference_id as linked_reference_id
from railora.record_references import new_reference as new_reference
from railora.record_transitions import StatusRecord as StatusRecord
from railora.record_transitions import TransitionSpec as TransitionSpec
from railora.record_transitions import closing_evidence_extra as closing_evidence_extra
from railora.record_transitions import closing_extra as closing_extra
from railora.record_transitions import update_by_code as update_by_code
from railora.record_transitions import update_status as update_status
from railora.values import clock_window, normalise_reference

if TYPE_CHECKING:
    from railora.store import Store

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


def require_found(row: sqlite3.Row | None, message: str, code: str) -> sqlite3.Row:
    """Return a looked-up row, or raise the entity's typed not-found error."""
    if row is None:
        raise NotFoundError(message, code=code)
    return row


def get_one(
    store: Store,
    query: str,
    key: object,
    factory: Callable[[sqlite3.Row], T],
    what: str,
    code: str | None = None,
) -> T:
    """Fetch one entity by its single key, or raise its not-found error.

    Every domain getter was the same fetch/require/map trio with the
    same wording; this is the one home for it, so a getter is now just
    its query, its factory and what it was looking for.
    """
    message = f"{what} {key} does not exist"
    error_code = code or f"{what.replace(' ', '_')}_not_found"
    return factory(require_found(store.fetchone(query, (key,)), message, error_code))


def get_by_reference(
    store: Store,
    query: str,
    reference: str,
    factory: Callable[[sqlite3.Row], T],
    what: str,
    code: str | None = None,
) -> T:
    """Fetch one entity by its human reference, normalised as typed."""
    return get_one(store, query, normalise_reference(reference), factory, what, code)


def key_getter(
    query: str,
    factory: Callable[[sqlite3.Row], T],
    what: str,
    code: str | None = None,
    prepare: Callable[[object], object] | None = None,
) -> Callable[[Store, object], T]:
    """A by-key getter for one entity: query, factory, noun.

    Modules whose getter is exactly that trio declare it in one line
    instead of restating the same wrapper body per entity. ``prepare``
    validates/normalises the key first, as a hand-written getter did.
    """
    return lambda store, key: get_one(
        store, query, prepare(key) if prepare else key, factory, what, code
    )


def reference_getter(
    query: str, factory: Callable[[sqlite3.Row], T], what: str, code: str | None = None
) -> Callable[[Store, str], T]:
    """key_getter for human references, normalised as typed."""
    by_key = key_getter(query, factory, what, code)
    return lambda store, reference: by_key(store, normalise_reference(reference))


def nullable_params(*values: object) -> tuple[object, ...]:
    """Each filter value twice, for ``(? IS NULL OR col = ?)`` clauses."""
    return tuple(value for value in values for _ in (0, 1))


class Record:
    """Dataclass model whose presentation is the shared field mapping.

    A model customises presentation by declaring ``presentation_drop`` /
    ``presentation_rename`` or overriding ``presentation_extra``; the
    mapping itself stays in one place.
    """

    presentation_drop: ClassVar[tuple[str, ...]] = ()
    # Fields dropped on top of a base class's own presentation_drop,
    # so a subclass adds to the inherited set instead of restating it.
    presentation_drop_extra: ClassVar[tuple[str, ...]] = ()
    presentation_rename: ClassVar[dict[str, str]] = {}
    # (presented name, cents attribute) pairs formatted as money.
    presentation_money: ClassVar[tuple[tuple[str, str], ...]] = ()
    # (presented name, attribute) pairs presented exactly as held:
    # computed properties and joined names a model adds to its row.
    presentation_computed: ClassVar[tuple[tuple[str, str], ...]] = ()
    # Date attributes presented as ISO text under their own name.
    presentation_dates: ClassVar[tuple[str, ...]] = ()
    # (presented name, minutes attribute) pairs as clock text;
    # an unset minutes attribute presents as None.
    presentation_clocks: ClassVar[tuple[tuple[str, str], ...]] = ()

    def presentation_extra(self) -> values.Report:
        extra = money_fields(
            **{name: getattr(self, attr) for name, attr in self.presentation_money}
        )
        extra.update(
            {name: getattr(self, attr) for name, attr in self.presentation_computed}
        )
        extra.update(
            {name: getattr(self, name).isoformat() for name in self.presentation_dates}
        )
        extra.update(
            {
                name: values.format_clock(minutes) if minutes is not None else None
                for name, attr in self.presentation_clocks
                for minutes in (getattr(self, attr),)
            }
        )
        return extra

    def to_dict(self) -> values.Report:
        return to_dict(
            self,
            drop=self.presentation_drop + self.presentation_drop_extra,
            rename=self.presentation_rename,
            extra=self.presentation_extra(),
        )


class ReferencedRecord(Record):
    """A record addressed by a minted human reference, not its row id.

    The surrogate ``id`` stays in the database and out of every
    presentation; subclasses drop further fields via
    ``presentation_drop_extra`` instead of restating ``id``.
    """

    presentation_drop = ("id",)


@dataclass(frozen=True)
class LegRecord(ReferencedRecord):
    """A priced leg on one service: the shape tickets and waitlist share."""

    id: int
    reference: str
    service_code: str
    service_date: str
    fare_code: str
    origin_code: str
    destination_code: str
    travel_class: str
    price_cents: int
    status: str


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


def row_factory(cls: type[T]) -> Callable[[sqlite3.Row], T]:
    """A ``store.query`` factory mapping rows to ``cls`` by field name."""
    return lambda row: from_row(cls, row)


class AmountRecord(Record):
    """Record whose one money field is ``amount_cents``, presented paired."""

    amount_cents: int
    presentation_drop = ("amount_cents",)

    def presentation_extra(self) -> values.Report:
        return money_fields(amount=self.amount_cents)


def spec_row(record: object, spec: str) -> values.Report:
    """One export row from a record, fields stated as a spec.

    ``key`` reads the same-named attribute; ``key:attribute``
    renames. Feed rows and interchange export rows state their
    shape once as a spec instead of restating dict literals.
    """
    row: values.Report = {}
    for pair in spec.split():
        key, _, attribute = pair.partition(":")
        row[key] = getattr(record, attribute or key)
    return row


def dict_rows(
    store: Store, sql: str, params: tuple[object, ...]
) -> list[values.Report]:
    """Query rows as plain dicts, for detail views assembled from joins."""
    return [dict(row) for row in store.fetchall(sql, params)]


def inspection_dated(
    entry: values.Report, *, status: str, due_on: date, on_day: date
) -> values.Report:
    """Add inspection-overdue flags to a presentation dict, as of a day.

    Assets and signals both carry an inspection clock; judging it
    here keeps the overdue rule identical for both registers.
    """
    entry["inspection_overdue"] = status == "active" and due_on < on_day
    entry["inspection_overdue_days"] = max(0, (on_day - due_on).days)
    return entry


def clock_presentation(
    start_min: int, end_min: int, day: str, **extra: object
) -> values.Report:
    """A dated clock window plus its date, for route-like records."""
    return {**clock_window(start_min, end_min), "date": day, **extra}


def tally(rows: list[T], field: str) -> dict[str, int]:
    """Counts of one attribute across records, the report grouping shape."""
    counts: dict[str, int] = {}
    for row in rows:
        label = str(getattr(row, field))
        counts[label] = counts.get(label, 0) + 1
    return counts


def ranked_counter(counter: dict[str, int], key: str = "name") -> list[values.Report]:
    """Counter entries under a named key, busiest first, name tie-break."""
    ordered = sorted(counter.items(), key=lambda item: (-item[1], item[0]))
    return [{key: name, "count": count} for name, count in ordered]


def sort_entries_by_int(entries: list[values.Report], key: str) -> None:
    """Sort presentation entries by one integer field, in place."""
    entries.sort(key=lambda entry: cast(int, entry[key]))


def in_date_range(items: list[T], date_attr: str, first: str, last: str) -> list[T]:
    """Records whose ISO date attribute falls inside a report range.

    Station reports load a register and judge one range of it; the
    attribute name is the only difference between those filters.
    """
    return [item for item in items if first <= str(getattr(item, date_attr)) <= last]


def range_filter(
    items: list[T], date_attr: str, from_date: str, to_date: str
) -> tuple[str, str, list[T]]:
    """A report range validated once, with the register filtered to it."""
    first, last = values.year_range_text(from_date, to_date)
    return first, last, in_date_range(items, date_attr, first, last)


def insert_register(
    store: Store,
    who: str,
    table: str,
    audit: tuple[str, str, str | Callable[[int], str], str],
    reference: str | None = None,
    *,
    stamp: tuple[str, str] = ("created_by", "created_at"),
    **columns: object,
) -> int:
    """Insert one stamped register row from named values, audited.

    Register creations restated the same INSERT column list, value
    tuple and audit tail per table, with the column order stated
    twice and free to drift from the values. Naming the values once
    derives both; the stamp pair names the by/at columns the actor
    and clock fill. Table and column names are checked against the
    live schema allowlist before SQL text is built; every value
    stays a bound parameter. A minted ``reference`` is stated
    positionally, as the audit tuple already names it.
    """
    if reference is not None:
        columns = {"reference": reference, **columns}
    store.require_table_columns(table, (*columns, *stamp))
    names = ", ".join(columns)
    placeholders = ", ".join("?" for _ in columns)
    sql = (
        f"INSERT INTO {table}({names}, {stamp[0]}, {stamp[1]}) "  # noqa: S608
        f"VALUES ({placeholders}, ?, ?)"
    )
    return store.insert_audited(who, sql, tuple(columns.values()), audit)


def overlap_clash(
    store: Store,
    table: str,
    columns: tuple[str, ...],
    equals: tuple[tuple[str, object], ...],
    starts_min: int,
    ends_min: int,
    *,
    live_statuses: tuple[str, ...] = (),
) -> sqlite3.Row | None:
    """First live row whose minute window overlaps a proposed window.

    Shifts, crowd controls, gate counts and handling slots all
    refuse overlapping windows over the same key. The key is
    declared structurally -- equality columns with bound values,
    plus an optional live-status set -- never as a free-form SQL
    fragment: the old ``where`` string was guarded only by a
    substring blacklist for separators and comment markers, so
    its safety rested on every caller passing a literal. Table,
    selected, equality and status columns are all checked
    against the live schema allowlist before SQL text is built,
    and every value (statuses included) stays a bound parameter.
    """
    checked = (*columns, *(name for name, _value in equals), "starts_min", "ends_min")
    if live_statuses:
        checked = (*checked, "status")
    store.require_table_columns(table, checked)
    clauses = [f"{name} = ?" for name, _value in equals]
    params: list[object] = [value for _name, value in equals]
    if live_statuses:
        clauses.append(f"status IN ({', '.join('?' for _status in live_statuses)})")
        params.extend(live_statuses)
    clauses.append("starts_min < ? AND ? < ends_min")
    params.extend((ends_min, starts_min))
    query = (
        f"SELECT {', '.join(columns)} FROM {table} "  # noqa: S608
        f"WHERE {' AND '.join(clauses)} ORDER BY starts_min LIMIT 1"
    )
    return store.fetchone(query, tuple(params))
