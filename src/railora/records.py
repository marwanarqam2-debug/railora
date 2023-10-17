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
from railora.errors import NotFoundError, StorageError, ValidationError
from railora.range_reports import as_int as as_int
from railora.range_reports import dict_factory as dict_factory
from railora.range_reports import grouped_range_report as grouped_range_report
from railora.range_reports import range_groups as range_groups
from railora.range_reports import range_report as range_report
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
    presentation_rename: ClassVar[dict[str, str]] = {}

    def presentation_extra(self) -> values.Report:
        return {}

    def to_dict(self) -> values.Report:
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
    "asset_inspections": "SELECT id FROM asset_inspections WHERE reference = ?",
    "asset_work_orders": "SELECT id FROM asset_work_orders WHERE reference = ?",
    "speed_restrictions": "SELECT id FROM speed_restrictions WHERE reference = ?",
    "signal_failures": "SELECT id FROM signal_failures WHERE reference = ?",
    "interlocking_routes": "SELECT id FROM interlocking_routes WHERE reference = ?",
    "degraded_authorisations": "SELECT id FROM degraded_authorisations WHERE reference = ?",
    "spad_events": "SELECT id FROM spad_events WHERE reference = ?",
    "weather_readings": "SELECT id FROM weather_readings WHERE reference = ?",
    "weather_restrictions": "SELECT id FROM weather_restrictions WHERE reference = ?",
    "treatment_runs": "SELECT id FROM treatment_runs WHERE reference = ?",
    "seasonal_checklist_items": "SELECT id FROM seasonal_checklist_items WHERE reference = ?",
    "seasonal_activations": "SELECT id FROM seasonal_activations WHERE reference = ?",
    "sand_movements": "SELECT id FROM sand_movements WHERE reference = ?",
    "weather_notices": "SELECT id FROM weather_notices WHERE reference = ?",
    "weather_drills": "SELECT id FROM weather_drills WHERE reference = ?",
    "weather_equipment_checks": "SELECT id FROM weather_equipment_checks WHERE reference = ?",
    "crossing_events": "SELECT id FROM crossing_events WHERE reference = ?",
    "crossing_assessments": "SELECT id FROM crossing_assessments WHERE reference = ?",
    "crossing_proposals": "SELECT id FROM crossing_proposals WHERE reference = ?",
    "lineside_inspections": "SELECT id FROM lineside_inspections WHERE reference = ?",
    "trespass_reports": "SELECT id FROM trespass_reports WHERE reference = ?",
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


def filtered_list(
    store: Store,
    select: str,
    columns: tuple[str, ...],
    filters: tuple[object, ...],
    order: str,
    factory: Callable[[sqlite3.Row], T],
) -> list[T]:
    """A filtered listing: nullable-parameter clauses over named columns.

    Every register list was the same ``(? IS NULL OR col = ?)`` chain
    assembled by hand; the column names are literals from the calling
    module (never caller input) and every filter value stays a bound
    parameter, bound twice by :func:`nullable_params`.
    """
    clauses = " AND ".join(f"(? IS NULL OR {column} = ?)" for column in columns)
    return store.query(
        select + "WHERE " + clauses + " ORDER BY " + order, nullable_params(*filters), factory
    )


def clock_presentation(start_min: int, end_min: int, day: str, **extra: object) -> values.Report:
    """A dated clock window plus its date, for route-like records."""
    return {**clock_window(start_min, end_min), "date": day, **extra}


def ranked_counter(counter: dict[str, int], key: str = "name") -> list[values.Report]:
    """Counter entries under a named key, busiest first, name tie-break."""
    ordered = sorted(counter.items(), key=lambda item: (-item[1], item[0]))
    return [{key: name, "count": count} for name, count in ordered]


def sort_entries_by_int(entries: list[values.Report], key: str) -> None:
    """Sort presentation entries by one integer field, in place."""
    entries.sort(key=lambda entry: cast(int, entry[key]))
