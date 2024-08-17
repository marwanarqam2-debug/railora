"""Orphan-reference families: references naming no register row.

Split from :mod:`railora.data_quality` at the reference seam:
the declared column-to-register mapping and the families that
judge role-spelled station references and register references
against it. The mapping is stated once, from the domain's own
lookups, so the check follows the meaning of a column rather
than guessing a table from its spelling.
"""

from __future__ import annotations

from railora import values
from railora.data_quality_core import _count_family
from railora.store import Store


def _orphan_checks(
    store: Store,
    schema: dict[str, list[str]],
    references: dict[str, str],
    overrides: dict[tuple[str, str], str] | None = None,
) -> list[values.Report]:
    """Present-but-dangling references, column by column.

    ``references`` maps a referencing column name to the register
    table whose ``code`` it must name. The mapping is declared
    here, once, from the domain's own lookups (a ``unit_code`` is
    resolved through the stock register, a ``depot_code`` through
    depots), so the check follows the meaning of the column
    rather than guessing a table from its spelling. Null and
    blank references are the blank checks' business; a reference
    to the register's own table is skipped, as a register does
    not reference itself by these column names. One column name
    can mean two registers in two tables -- ``depot_code`` is a
    train depot everywhere except the fuel ledger, where it is
    a fuel depot -- so ``overrides`` restates the target for a
    named (table, column) pair rather than splitting the map.
    """
    overrides = overrides or {}
    specs = [
        (
            table,
            column,
            # Identifiers are declared above / from the schema.
            f'"{column}" IS NOT NULL AND trim("{column}") <> \'\' '  # noqa: S608
            f'AND "{column}" NOT IN (SELECT code FROM "{target}")',
        )
        for column, declared in references.items()
        for table, columns in schema.items()
        if column in columns
        for target in (overrides.get((table, column), declared),)
        if target in schema and table != target
    ]
    return _count_family(store, specs)


# Station references spelled by role rather than by register:
# a ticket's origin, a section's ends, a unit's home. Each is
# resolved through the station register by its domain function,
# so a stored value naming no station is incoherent wherever
# it sits, exactly as a dangling ``station_code`` is.
STATION_REFERENCE_COLUMNS = {
    "origin_code": "stations",
    "destination_code": "stations",
    "from_code": "stations",
    "to_code": "stations",
    "from_station": "stations",
    "to_station": "stations",
    "home_station": "stations",
    "at_station": "stations",
    "via_station": "stations",
    "start_station": "stations",
    "end_station": "stations",
    "found_at_station": "stations",
}


def orphan_route_station_checks(
    store: Store, schema: dict[str, list[str]]
) -> list[values.Report]:
    """Role-spelled station references naming no station."""
    return _orphan_checks(store, schema, STATION_REFERENCE_COLUMNS)


# Register references beyond station/service: the column names
# a domain lookup, and the table is that lookup's register.
# Crew roles (driver, shunter, inspector, dispatcher) all
# resolve through the crew register, so they share its table.
REGISTER_REFERENCE_COLUMNS = {
    "unit_code": "stock_units",
    "asset_code": "infrastructure_assets",
    "structure_code": "structures",
    "depot_code": "depots",
    "crossing_code": "level_crossings",
    "terminal_code": "freight_terminals",
    "origin_terminal": "freight_terminals",
    "destination_terminal": "freight_terminals",
    "programme_code": "capital_programmes",
    "crew_code": "crew_members",
    "driver_code": "crew_members",
    "shunter_code": "crew_members",
    "inspector_code": "crew_members",
    "dispatcher_code": "crew_members",
    "signal_code": "signals",
    "pattern_code": "service_patterns",
    "catalogue_code": "fare_catalogue",
    "fare_code": "fare_products",
    "account_code": "corporate_accounts",
    "operator_code": "revenue_operators",
    "customer_code": "freight_customers",
    "freight_customer_code": "freight_customers",
    "retail_unit_code": "retail_units",
    "tenant_code": "retail_tenants",
    "loyalty_member_code": "loyalty_members",
    "plan_code": "seasonal_plans",
    "item_code": "catering_items",
    "feeder_code": "feeder_stations",
    "meter_code": "energy_meters",
    "electrical_code": "electrical_sections",
    "refund_policy_code": "refund_policies",
    "policy_code": "refund_policies",
    "owner_code": "freight_customers",
}


# The one column whose register depends on its table: the fuel
# ledger's depot is a fuel depot, not a train depot.
REGISTER_REFERENCE_OVERRIDES = {("fuel_movements", "depot_code"): "fuel_depots"}


def orphan_register_checks(
    store: Store, schema: dict[str, list[str]]
) -> list[values.Report]:
    """Register references naming no row in their own register."""
    return _orphan_checks(
        store, schema, REGISTER_REFERENCE_COLUMNS, REGISTER_REFERENCE_OVERRIDES
    )


def orphan_code_checks(
    store: Store, schema: dict[str, list[str]], column: str, target: str
) -> list[values.Report]:
    """One reference spelling naming no row in its register."""
    return _orphan_checks(store, schema, {column: target})
