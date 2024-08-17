"""Register listing factories: filters declared as data.

Split from railora.records at the seam between record mapping and
register listing: every domain register lists by some mix of
choices, dates, codes and validated register keys, and declaring
each filter once as a specification replaces the signature,
validation tuple and column tuple each listing restated. Names
are re-exported from railora.records so callers keep one import.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from typing import TYPE_CHECKING, Any, TypeVar, cast

from railora import values
from railora.errors import NotFoundError, ValidationError
from railora.range_reports import dict_factory

if TYPE_CHECKING:
    from railora.store import Store

T = TypeVar("T")


def filtered_list(
    store: Store,
    select: str,
    columns: tuple[str, ...],
    filters: tuple[object, ...],
    order: str,
    factory: Callable[[sqlite3.Row], T],
    group_by: str = "",
) -> list[T]:
    """A filtered listing: nullable-parameter clauses over named columns.

    Every register list was the same ``(? IS NULL OR col = ?)`` chain
    assembled by hand; the column names are literals from the calling
    module (never caller input) and every filter value stays a bound
    parameter. A column naming several columns joined by ``OR``
    matches any of them (a booking at either end station, a swap
    involving either crew member), binding the value once per column.
    """
    clauses = []
    params: list[object] = []
    for column, value in zip(columns, filters, strict=True):
        alternatives = column.split(" OR ")
        clauses.append(
            "(? IS NULL OR " + " OR ".join(f"{alt} = ?" for alt in alternatives) + ")"
        )
        params.extend([value] * (len(alternatives) + 1))
    grouping = f" GROUP BY {group_by}" if group_by else ""
    return store.query(
        select + "WHERE " + " AND ".join(clauses) + grouping + " ORDER BY " + order,
        tuple(params),
        factory,
    )


def int_dict_factory(
    *fields: str, text_fields: tuple[str, ...] = ()
) -> Callable[[sqlite3.Row], values.Report]:
    """dict_factory where every field but the named text ones is an int.

    Aggregate report queries alias counts and sums that SQLite may
    hand back as floats; naming only the text columns keeps the
    field list stated once instead of twice.
    """
    return dict_factory(
        *fields, int_fields=tuple(field for field in fields if field not in text_fields)
    )


def station_filtered_list(
    store: Store,
    select: str,
    factory: Callable[[sqlite3.Row], T],
    order: str,
    station: str | None,
    *filters: tuple[str, object],
    station_column: str = "station_code",
) -> list[T]:
    """A station register listing: station filter plus named filters.

    Every station-operations register lists by station and a handful
    of validated choices or dates; stating the column/value pairs at
    the call site keeps each listing one expression instead of a
    restated nullable-parameter chain. Column names are literals
    from the calling module, values stay bound parameters.
    """
    columns = (station_column, *(column for column, _value in filters))
    bound = (station, *(value for _column, value in filters))
    return filtered_list(store, select, columns, bound, order, factory)


def station_code_or_none(store: Store, code: str | None) -> str | None:
    """An optional station filter, validated when given, None when absent.

    Lives here, below the network module that re-exports it, so the
    listing factory can validate station filters without a cycle.
    """
    if not code:
        return None
    wanted = values.require_code(code, field="station code")
    row = store.fetchone("SELECT code FROM stations WHERE code = ?", (wanted,))
    if row is None:
        raise NotFoundError(
            f"station {wanted} does not exist", code="station_not_found"
        )
    return str(row["code"])


FilterSpec = tuple[str, str, Callable[[str | None], object]]


def register_list_factory(
    select: str,
    factory: Callable[[sqlite3.Row], T],
    order: str,
    filters: tuple[FilterSpec, ...],
    *,
    key_keyword: str,
    key_column: str,
    key_validator: Callable[[Store, str | None], str | None],
) -> Callable[..., list[T]]:
    """A register listing declared as filter specifications.

    Each spec is (keyword, column, validator): the keyword callers
    pass, the column it filters, and how the value is validated
    before binding. The register's own key (a station, a structure)
    is validated against the register itself. Declaring the specs
    as data keeps register listings from restating one
    signature-and-clause shape; unknown keywords are refused loudly
    instead of silently ignored.
    """

    def listing(store: Store, **kwargs: str | None) -> list[T]:
        allowed = {key_keyword, *(name for name, _column, _validate in filters)}
        unknown = sorted(set(kwargs) - allowed)
        if unknown:
            raise ValidationError(f"unknown list filter(s): {', '.join(unknown)}")
        key = key_validator(store, kwargs.get(key_keyword))
        bound = tuple(
            (column, validate(kwargs.get(name))) for name, column, validate in filters
        )
        return station_filtered_list(
            store, select, factory, order, key, *bound, station_column=key_column
        )

    return listing


def station_list_factory(
    select: str,
    factory: Callable[[sqlite3.Row], T],
    order: str,
    filters: tuple[FilterSpec, ...],
    *,
    station_column: str = "station_code",
) -> Callable[..., list[T]]:
    """register_list_factory keyed by station, for station operations."""
    return register_list_factory(
        select,
        factory,
        order,
        filters,
        key_keyword="station_code",
        key_column=station_column,
        key_validator=station_code_or_none,
    )


# A store-aware list filter: the keywords it consumes, the column it
# binds, and how those keywords become the bound value. Most filters
# consume one keyword; a section filter consumes the from/to pair.
StoreFilterSpec = tuple[
    tuple[str, ...], str, Callable[[Any, dict[str, object]], object]
]


def choice_filter(
    keyword: str, column: str, choices: tuple[str, ...], *, field: str
) -> StoreFilterSpec:
    """A validated-choice list filter, declared in one line."""
    return (
        (keyword,),
        column,
        lambda _store, kw: values.choice_or_none(
            cast("str | None", kw.get(keyword)), choices, field=field
        ),
    )


def choice_filters(
    *specs: tuple[str, str, tuple[str, ...]] | tuple[str, str, tuple[str, ...], str],
) -> tuple[StoreFilterSpec, ...]:
    """Several choice filters declared as data, field defaulting to keyword.

    Registers filtering by status, reason, channel and the like
    restated one ``choice_filter`` call per column; the table of
    (keyword, column, choices[, field]) states the same once.
    """
    return tuple(
        choice_filter(
            spec[0], spec[1], spec[2], field=spec[3] if len(spec) > 3 else spec[0]
        )
        for spec in specs
    )


def date_filter(keyword: str, column: str, *, field: str = "on") -> StoreFilterSpec:
    """An optional-date list filter, bound as ISO text."""
    return (
        (keyword,),
        column,
        lambda _store, kw: values.date_or_none(
            cast("str | None", kw.get(keyword)), field=field
        ),
    )


def code_filter(keyword: str, column: str, *, field: str) -> StoreFilterSpec:
    """An optional-code list filter, canonicalised but not looked up."""
    return (
        (keyword,),
        column,
        lambda _store, kw: values.code_or_none(
            cast("str | None", kw.get(keyword)), field=field
        ),
    )


def value_filter(keyword: str, column: str) -> StoreFilterSpec:
    """A list filter bound exactly as passed, for integer keys."""
    return (keyword,), column, lambda _store, kw: kw.get(keyword)


def store_filter(
    keyword: str,
    column: str,
    validator: Callable[[Store, str | None], object],
) -> StoreFilterSpec:
    """A list filter validated against the register it names."""
    return (
        (keyword,),
        column,
        lambda store, kw: validator(store, cast("str | None", kw.get(keyword))),
    )


def _crew_id(store: Store, code: str | None) -> int | None:
    """A crew code as its member id, refused when no such member."""
    if not code:
        return None
    wanted = values.require_code(code, field="crew code")
    row = store.fetchone("SELECT id FROM crew_members WHERE code = ?", (wanted,))
    if row is None:
        raise NotFoundError(
            f"crew member {wanted} does not exist", code="crew_not_found"
        )
    return int(row["id"])


def crew_filter(column: str) -> StoreFilterSpec:
    """The crew_code list filter every crew register shares."""
    return store_filter("crew_code", column, _crew_id)


def section_filter(
    column: str,
    resolver: Callable[[Store, str | None, str | None], object],
) -> StoreFilterSpec:
    """The section from/to pair as one filter over a section column."""
    return (
        ("section_from", "section_to"),
        column,
        lambda store, kw: resolver(
            store,
            cast("str | None", kw.get("section_from")),
            cast("str | None", kw.get("section_to")),
        ),
    )


def station_filter(column: str, keyword: str = "station_code") -> StoreFilterSpec:
    """A list filter naming a station, validated when given."""
    return store_filter(keyword, column, station_code_or_none)


def list_factory(
    select: str,
    factory: Callable[[sqlite3.Row], T],
    order: str,
    filters: tuple[StoreFilterSpec, ...],
    *,
    group_by: str = "",
) -> Callable[..., list[T]]:
    """A register listing declared as store-aware filter specifications.

    The keyed factories above suit registers listed by one owner key;
    the older registers filter by any mix of choices, dates, codes
    and a section pair, some validated against other registers.
    Declaring each filter once as data replaces the signature,
    validation tuple and column tuple every such listing restated,
    and unknown keywords are refused instead of silently ignored.
    """

    def listing(store: Store, **kwargs: object) -> list[T]:
        allowed = {name for keywords, _column, _resolve in filters for name in keywords}
        unknown = sorted(set(kwargs) - allowed)
        if unknown:
            raise ValidationError(f"unknown list filter(s): {', '.join(unknown)}")
        columns = tuple(column for _keywords, column, _resolve in filters)
        bound = tuple(resolve(store, kwargs) for _keywords, _column, resolve in filters)
        return filtered_list(store, select, columns, bound, order, factory, group_by)

    return listing


def crew_register_list(
    select: str,
    factory: Callable[[sqlite3.Row], T],
    order: str,
    crew_column: str,
    choices: tuple[tuple[str, str, tuple[str, ...]], ...],
) -> Callable[..., list[T]]:
    """A crew register listing: member filter plus validated choices.

    Fatigue reports, welfare checks, support cases, competence
    assessments and certificates all list by member and a handful
    of closed vocabularies; stating the columns and vocabularies
    as data keeps each declaration to the parts that differ.
    """
    filters = (crew_filter(crew_column), *choice_filters(*choices))
    return list_factory(select, factory, order, filters)


# Tables whose rows carry a minted human reference. The lookup query
# is built only from this closed tuple -- never from caller input --
# and the candidate reference itself stays a bound parameter.
REFERENCE_TABLES = (
    "tickets",
    "consignments",
    "season_passes",
    "penalty_notices",
    "waitlist_entries",
    "freight_invoices",
    "group_bookings",
    "loyalty_vouchers",
    "catering_orders",
    "lost_property",
    "assistance_bookings",
    "bike_reservations",
    "disruptions",
    "disruption_alterations",
    "disruption_notices",
    "retail_leases",
    "denied_boardings",
    "duty_swap_requests",
    "freight_flows",
    "freight_loads",
    "accessibility_audits",
    "accessibility_outages",
    "safety_hazards",
    "safety_actions",
    "safety_assessments",
    "complaints",
    "inspection_shifts",
    "ticket_inspections",
    "validator_faults",
    "stabling_allocations",
    "shunt_moves",
    "asset_inspections",
    "asset_work_orders",
    "speed_restrictions",
    "signal_failures",
    "interlocking_routes",
    "degraded_authorisations",
    "spad_events",
    "weather_readings",
    "weather_restrictions",
    "treatment_runs",
    "seasonal_checklist_items",
    "seasonal_activations",
    "sand_movements",
    "weather_notices",
    "weather_drills",
    "weather_equipment_checks",
    "crossing_events",
    "crossing_assessments",
    "crossing_proposals",
    "lineside_inspections",
    "trespass_reports",
    "station_shifts",
    "platform_dispatches",
    "crowd_counts",
    "crowd_controls",
    "evacuation_drills",
    "vulnerable_cases",
    "cleaning_inspections",
    "gateline_counts",
    "gateline_failures",
    "information_checks",
    "structure_inspections",
    "structure_defects",
    "structure_works",
    "tunnel_system_tests",
    "bridge_strikes",
    "structure_watches",
    "structure_restrictions",
    "isolation_permits",
    "power_events",
    "pantograph_inspections",
    "unit_diagrams",
    "maintenance_windows",
    "diagram_swaps",
    "short_formations",
    "running_records",
    "predictions",
    "passenger_notices",
    "feed_publications",
    "performance_regimes",
    "delay_attributions",
    "improvement_plans",
    "improvement_actions",
    "regulatory_packs",
    "fatigue_reports",
    "fatigue_mitigations",
    "crew_support_cases",
    "welfare_checks",
    "competence_assessments",
    "wagon_inspections",
    "wagon_defects",
    "wagon_detentions",
    "wagon_assignments",
    "terminal_handling_slots",
    "terminal_slot_bookings",
    "terminal_shunt_links",
    "terminal_shunt_jobs",
    "demurrage_assessments",
    "dg_segregation_rules",
    "freight_service_levels",
    "freight_sla_assessments",
    "funding_tranches",
    "renewal_candidates",
    "candidate_assessments",
    "capital_allocations",
    "renewal_possession_links",
    "renewal_deferrals",
    "capital_spend",
    "pricing_rules",
    "advance_quotas",
    "corporate_charges",
    "allocation_agreements",
    "allocation_runs",
    "revenue_forecasts",
    "evasion_surveys",
    "path_requests",
    "capacity_allocations",
    "engineering_access",
    "robustness_assessments",
)
