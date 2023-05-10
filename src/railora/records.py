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
from typing import TYPE_CHECKING, Any, ClassVar, TypeVar

from railora.errors import NotFoundError, StorageError, ValidationError
from railora.values import format_money, normalise_reference, parse_date_range, range_fields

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
    presentation_rename: ClassVar[dict[str, str]] = {}

    def presentation_extra(self) -> dict[str, object]:
        return {}

    def to_dict(self) -> dict[str, object]:
        return to_dict(
            self,
            drop=self.presentation_drop,
            rename=self.presentation_rename,
            extra=self.presentation_extra(),
        )


@dataclass(frozen=True)
class LegRecord(Record):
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


def as_int(value: object) -> int:
    """Extract an integer from a presentation dict, or fail as damage.

    Report envelopes are ``dict[str, object]``; totals computed from their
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
    factory: Callable[[sqlite3.Row], dict[str, object]] | None = None,
) -> tuple[date, date, list[dict[str, object]]]:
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
    groups: list[dict[str, object]],
    total_fields: tuple[str, ...],
) -> dict[str, object]:
    """Range envelope plus groups plus summed totals, one shared shape.

    Freight, incident and maintenance range reports all present the
    same envelope; totals go through :func:`as_int` so a non-integer
    aggregate fails as storage damage instead of coercing silently.
    """
    report: dict[str, object] = {**range_fields(start, end), "groups": groups}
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
    factory: Callable[[sqlite3.Row], dict[str, object]] | None = None,
) -> tuple[dict[str, object], list[dict[str, object]]]:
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
) -> Callable[[sqlite3.Row], dict[str, object]]:
    """A ``store.query`` factory presenting aliased columns as a dict.

    Report queries alias every column to its presentation name, so the
    mapping is just the field list; ``int_fields`` names the columns
    SQLite may hand back as floats/None-free aggregates that must present
    as integers. One home for what used to be a hand-written dict literal
    per report.
    """
    ints = frozenset(int_fields)

    def build(row: sqlite3.Row) -> dict[str, object]:
        return {field: int(row[field]) if field in ints else row[field] for field in fields}

    return build


# Field names whose presentation name differs, shared by every model that
# carries them; a model's own rename argument overrides these.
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

    def presentation_extra(self) -> dict[str, object]:
        return money_presentation(amount=self.amount_cents)


def variance_fields(estimate_cents: int, actual_cents: int) -> dict[str, object]:
    """Derived variance of actual against estimate, cents and percent."""
    variance = actual_cents - estimate_cents
    return {
        "variance_cents": variance,
        "variance_percent": (round(variance / estimate_cents * 100, 1) if estimate_cents else None),
    }


def money_presentation(**fields: int) -> dict[str, object]:
    """Formatted + cents pairs for money fields, one shared shape.

    ``money_presentation(amount=2200)`` presents ``amount: "22.00"`` and
    ``amount_cents: 2200``; models with several money fields declare them
    once here instead of repeating the pair per field.
    """
    presented: dict[str, object] = {}
    for name, cents in fields.items():
        presented[name] = format_money(cents)
        presented[f"{name}_cents"] = cents
    return presented


def overdue_entries(
    items: list[T], day: date, due_on: Callable[[T], str]
) -> list[dict[str, object]]:
    """Presentation dicts for overdue items, with days overdue derived.

    Facilities and penalty notices both list what is past its due date;
    the day count is computed here so the two lists cannot disagree
    about what "overdue" means.
    """
    entries: list[dict[str, object]] = []
    for item in items:
        entry = item.to_dict()  # type: ignore[attr-defined]
        entry["days_overdue"] = (day - date.fromisoformat(due_on(item))).days
        entries.append(entry)
    return entries


def money_pair(price_cents: int, refund_cents: int | None) -> dict[str, object]:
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
) -> dict[str, object]:
    """Shallow dataclass-to-dict with renames, drops and computed extras.

    Tuples become lists so the result is JSON-shaped; nested dataclasses are
    left to the caller, which knows their presentation.
    """
    rename = {**_PRESENTATION_RENAMES, **(rename or {})}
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


_REFERENCE_QUERIES = {
    "tickets": "SELECT id FROM tickets WHERE reference = ?",
    "consignments": "SELECT id FROM consignments WHERE reference = ?",
    "season_passes": "SELECT id FROM season_passes WHERE reference = ?",
    "penalty_notices": "SELECT id FROM penalty_notices WHERE reference = ?",
    "waitlist_entries": "SELECT id FROM waitlist_entries WHERE reference = ?",
    "freight_invoices": "SELECT id FROM freight_invoices WHERE reference = ?",
    "group_bookings": "SELECT id FROM group_bookings WHERE reference = ?",
    "loyalty_vouchers": "SELECT id FROM loyalty_vouchers WHERE reference = ?",
    "catering_orders": "SELECT id FROM catering_orders WHERE reference = ?",
    "lost_property": "SELECT id FROM lost_property WHERE reference = ?",
    "assistance_bookings": "SELECT id FROM assistance_bookings WHERE reference = ?",
    "bike_reservations": "SELECT id FROM bike_reservations WHERE reference = ?",
    "disruptions": "SELECT id FROM disruptions WHERE reference = ?",
    "disruption_alterations": "SELECT id FROM disruption_alterations WHERE reference = ?",
    "disruption_notices": "SELECT id FROM disruption_notices WHERE reference = ?",
    "retail_leases": "SELECT id FROM retail_leases WHERE reference = ?",
    "denied_boardings": "SELECT id FROM denied_boardings WHERE reference = ?",
    "duty_swap_requests": "SELECT id FROM duty_swap_requests WHERE reference = ?",
    "freight_flows": "SELECT id FROM freight_flows WHERE reference = ?",
    "freight_loads": "SELECT id FROM freight_loads WHERE reference = ?",
    "accessibility_audits": "SELECT id FROM accessibility_audits WHERE reference = ?",
    "accessibility_outages": "SELECT id FROM accessibility_outages WHERE reference = ?",
    "safety_hazards": "SELECT id FROM safety_hazards WHERE reference = ?",
    "safety_actions": "SELECT id FROM safety_actions WHERE reference = ?",
    "safety_assessments": "SELECT id FROM safety_assessments WHERE reference = ?",
    "complaints": "SELECT id FROM complaints WHERE reference = ?",
    "inspection_shifts": "SELECT id FROM inspection_shifts WHERE reference = ?",
    "ticket_inspections": "SELECT id FROM ticket_inspections WHERE reference = ?",
    "validator_faults": "SELECT id FROM validator_faults WHERE reference = ?",
    "stabling_allocations": "SELECT id FROM stabling_allocations WHERE reference = ?",
    "shunt_moves": "SELECT id FROM shunt_moves WHERE reference = ?",
}


def new_reference(store: Store, table: str, prefix: str) -> str:
    """Mint a unique human reference like ``T9F3AC21B`` for a table.

    Each table's lookup is a literal query from a closed mapping, so no
    caller-supplied identifier ever reaches SQL text; the candidate
    reference itself is always a bound parameter.
    """
    query = _REFERENCE_QUERIES.get(table)
    if query is None:
        raise ValidationError(f"no references are minted for {table!r}")
    while True:
        reference = prefix + secrets.token_hex(4).upper()
        if store.fetchone(query, (reference,)) is None:
            return reference


def dict_rows(store: Store, sql: str, params: tuple[object, ...]) -> list[dict[str, object]]:
    """Query rows as plain dicts, for detail views assembled from joins."""
    return [dict(row) for row in store.fetchall(sql, params)]
