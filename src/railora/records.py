"""One home for dataclass <-> row/dict mapping.

Domain models are frozen dataclasses whose field names match their table
columns. Mapping them by hand in every module duplicated the same logic and
let column renames drift; these helpers derive the mapping from the
dataclass declaration itself, with explicit overrides only where a model
genuinely differs from its row (joined names, formatted money, clocks).
"""

from __future__ import annotations

import dataclasses
import secrets
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import TYPE_CHECKING, Any, ClassVar, TypeVar, cast

from railora import values
from railora.errors import ConflictError, NotFoundError, StorageError, ValidationError
from railora.range_reports import as_int as as_int
from railora.range_reports import dict_factory as dict_factory
from railora.range_reports import grouped_range_report as grouped_range_report
from railora.range_reports import range_groups as range_groups
from railora.range_reports import range_report as range_report
from railora.record_lists import REFERENCE_TABLES as _REFERENCE_TABLES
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
from railora.values import clock_window, format_money, normalise_reference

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
        extra = money_presentation(
            **{name: getattr(self, attr) for name, attr in self.presentation_money}
        )
        extra.update({name: getattr(self, attr) for name, attr in self.presentation_computed})
        extra.update({name: getattr(self, name).isoformat() for name in self.presentation_dates})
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


_PRESENTATION_RENAMES = {
    "service_code": "service",
    "service_date": "date",
    "possession_date": "date",
    "fare_code": "fare",
    "origin_code": "origin",
    "destination_code": "destination",
    "travel_class": "class",
}


class AmountRecord(Record):
    """Record whose one money field is ``amount_cents``, presented paired."""

    amount_cents: int
    presentation_drop = ("amount_cents",)

    def presentation_extra(self) -> values.Report:
        return money_presentation(amount=self.amount_cents)


def variance_fields(estimate_cents: int, actual_cents: int) -> values.Report:
    """Derived variance of actual against estimate, cents and percent."""
    variance = actual_cents - estimate_cents
    return {
        "variance_cents": variance,
        "variance_percent": (round(variance / estimate_cents * 100, 1) if estimate_cents else None),
    }


def money_presentation(**fields: int) -> values.Report:
    """Formatted + cents pairs for money fields, one shared shape.

    ``money_presentation(amount=2200)`` presents ``amount: "22.00"`` and
    ``amount_cents: 2200``; models with several money fields declare them
    once here instead of repeating the pair per field.
    """
    presented: values.Report = {}
    for name, cents in fields.items():
        presented[name] = format_money(cents)
        presented[f"{name}_cents"] = cents
    return presented


def overdue_entries(items: list[T], day: date, due_on: Callable[[T], str]) -> list[values.Report]:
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


def dict_rows(store: Store, sql: str, params: tuple[object, ...]) -> list[values.Report]:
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


def clock_presentation(start_min: int, end_min: int, day: str, **extra: object) -> values.Report:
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
    values: dict[str, object],
    audit: tuple[str, str, str | Callable[[int], str], str],
    *,
    stamp: tuple[str, str] = ("created_by", "created_at"),
) -> int:
    """Insert one stamped register row from named values, audited.

    Register creations restated the same INSERT column list, value
    tuple and audit tail per table, with the column order stated
    twice and free to drift from the values. Naming the values once
    derives both; the stamp pair names the by/at columns the actor
    and clock fill. Table and column names are literals from the
    calling module; every value stays a bound parameter.
    """
    columns = ", ".join(values)
    placeholders = ", ".join("?" for _ in values)
    sql = (
        f"INSERT INTO {table}({columns}, {stamp[0]}, {stamp[1]}) "  # noqa: S608
        f"VALUES ({placeholders}, ?, ?)"
    )
    return store.insert_audited(who, sql, tuple(values.values()), audit)


def update_status(
    store: Store,
    who: str,
    table: str,
    row_id: int,
    status: str,
    audit: tuple[str, str, str, str],
    extra: dict[str, object] | None = None,
) -> None:
    """Set a register row's status (plus closing fields) and audit it.

    Every lifecycle transition ended with the same UPDATE-plus-audit
    pair, differing only in table, closing columns and audit words;
    stating the pair once keeps status and audit from drifting.
    Table and column names are literals from the calling module;
    every value stays a bound parameter.
    """
    columns = {"status": status, **(extra or {})}
    assignments = ", ".join(f"{column} = ?" for column in columns)
    store.execute(
        f"UPDATE {table} SET {assignments} WHERE id = ?",  # noqa: S608
        (*columns.values(), row_id),
    )
    store.audit(who, *audit)


def overlap_clash(
    store: Store,
    table: str,
    columns: str,
    where: str,
    params: tuple[object, ...],
    starts_min: int,
    ends_min: int,
) -> sqlite3.Row | None:
    """First live row whose minute window overlaps a proposed window.

    Shifts, crowd controls and gate counts all refuse overlapping
    windows over the same key; table and column names are literals
    from the calling module, values stay bound parameters.
    """
    query = (
        f"SELECT {columns} FROM {table} WHERE {where} "  # noqa: S608
        "AND starts_min < ? AND ? < ends_min ORDER BY starts_min LIMIT 1"
    )
    return store.fetchone(query, (*params, ends_min, starts_min))
