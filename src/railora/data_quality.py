"""Cross-register data-quality checks, judged from the live schema.

Domain functions validate on the way in, but an operator still
needs one answer to "is what is already stored coherent?" after an
import, a restore, or a hand-edited database. The checks here are
declared as families over column shapes the schema itself exposes
-- a ``code`` column, a ``status`` column, a money column whose
name says it can never be negative, a ``station_code`` reference --
so a new register is covered the day its migration lands, with no
second list to keep in step. Each family runs as one UNION ALL
query; identifiers come from ``sqlite_master``/``PRAGMA`` only,
never from caller input, and are quoted as identifiers.

Severity is honest about what a finding means. A blank code or
status, an orphan station reference, or a foreign-key violation
is an ``error``: no domain path writes one. A negative amount in
a never-negative money column is a ``warning``: the column name
says it should not happen, but only the owning register can say
whether a signed correction was intended. The report is
``partial`` exactly when errors exist, so the CLI exit status
follows the same partial-answer rule as every other report.
Counts only -- never row contents -- so the answer is safe to
paste into a bug report beside the diagnostics bundle.
"""

from __future__ import annotations

from collections.abc import Callable

from railora import values
from railora.errors import ValidationError
from railora.store import Store

# Money columns whose name declares a magnitude, not a signed
# balance: a price, fee, cost, budget, limit, deposit, fare or
# value below zero is never a legitimate amount, whatever register
# holds it. Signed columns (amount_cents, balance-style totals,
# refund/extension adjustments) are deliberately not matched.
NEVER_NEGATIVE_TOKENS = (
    "price",
    "fee",
    "cost",
    "budget",
    "limit",
    "deposit",
    "fare",
    "value",
    "penalty",
    "compensation",
    "credit_limit",
    "base",
    "per_zone",
    "hourly",
    "gross",
    "estimated",
    "expected",
    "paid",
    "renewal",
    "residual",
    "disposal",
    "annual_benefit",
    "bonus",
)

SEVERITIES = ("error", "warning")


def _issues(finding: values.Report) -> int:
    """A finding's issue count, typed at the one place it is read."""
    issues = finding["issues"]
    return issues if isinstance(issues, int) else 0


def _schema(store: Store) -> dict[str, list[str]]:
    """Table name to column names, from the live schema only."""
    tables = store.table_names()
    return {
        table: [str(col["name"]) for col in store.fetchall(f'PRAGMA table_info("{table}")')]
        for table in tables
    }


def _count_family(store: Store, specs: list[tuple[str, str, str]]) -> list[values.Report]:
    """Run one UNION ALL count query for a family of checks.

    Each spec is ``(table, column, predicate_sql)``; the predicate
    is a literal fragment from this module and the identifiers
    come from the schema, so nothing caller-supplied reaches SQL.
    Only tables with findings are returned, worst first.
    """
    if not specs:
        return []
    query = " UNION ALL ".join(
        f'SELECT ? AS tbl, ? AS col, COUNT(*) AS issues FROM "{table}" WHERE {predicate}'  # noqa: S608
        for table, _column, predicate in specs
    )
    params = tuple(part for table, column, _p in specs for part in (table, column))
    findings = [
        {"table": str(row["tbl"]), "column": str(row["col"]), "issues": int(row["issues"])}
        for row in store.fetchall(query, params)
        if int(row["issues"]) > 0
    ]
    return sorted(findings, key=lambda f: (-_issues(f), str(f["table"])))


def blank_code_checks(store: Store, schema: dict[str, list[str]]) -> list[values.Report]:
    """Rows whose natural key is blank or only whitespace."""
    specs = [
        (table, "code", "code IS NULL OR trim(code) = ''")
        for table, columns in schema.items()
        if "code" in columns
    ]
    return _count_family(store, specs)


def blank_status_checks(store: Store, schema: dict[str, list[str]]) -> list[values.Report]:
    """Rows whose lifecycle status is blank: unstateable work."""
    specs = [
        (table, "status", "status IS NULL OR trim(status) = ''")
        for table, columns in schema.items()
        if "status" in columns
    ]
    return _count_family(store, specs)


def negative_money_checks(store: Store, schema: dict[str, list[str]]) -> list[values.Report]:
    """Negative amounts in never-negative money columns (cents)."""
    specs = [
        (table, column, f'"{column}" < 0')
        for table, columns in schema.items()
        for column in columns
        if column.endswith("_cents") and any(token in column for token in NEVER_NEGATIVE_TOKENS)
    ]
    return _count_family(store, specs)


def orphan_station_checks(store: Store, schema: dict[str, list[str]]) -> list[values.Report]:
    """``station_code`` references naming no station in the register.

    A null or blank reference is the blank checks' business, not
    this family's; here the reference is present but points at a
    station that does not exist, which no domain path writes.
    """
    if "stations" not in schema:
        return []
    specs = [
        (
            table,
            "station_code",
            "station_code IS NOT NULL AND trim(station_code) <> '' "
            "AND station_code NOT IN (SELECT code FROM stations)",
        )
        for table, columns in schema.items()
        if "station_code" in columns and table != "stations"
    ]
    return _count_family(store, specs)


def orphan_service_checks(store: Store, schema: dict[str, list[str]]) -> list[values.Report]:
    """``service_code`` references naming no timetabled service."""
    if "services" not in schema:
        return []
    specs = [
        (
            table,
            "service_code",
            "service_code IS NOT NULL AND trim(service_code) <> '' "
            "AND service_code NOT IN (SELECT code FROM services)",
        )
        for table, columns in schema.items()
        if "service_code" in columns and table != "services"
    ]
    return _count_family(store, specs)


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


def orphan_route_station_checks(store: Store, schema: dict[str, list[str]]) -> list[values.Report]:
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


def orphan_register_checks(store: Store, schema: dict[str, list[str]]) -> list[values.Report]:
    """Register references naming no row in their own register."""
    return _orphan_checks(store, schema, REGISTER_REFERENCE_COLUMNS, REGISTER_REFERENCE_OVERRIDES)


def _shaped_family(
    store: Store,
    schema: dict[str, list[str]],
    *,
    matches: Callable[[str], bool],
    predicate: Callable[[str], str],
) -> list[values.Report]:
    """One check family over every column of a declared shape.

    The value-shape families differ only in which column names
    they claim and what predicate judges them; stating that
    walk once keeps each family a declaration rather than a
    restated comprehension.
    """
    return _count_family(
        store,
        [
            (table, column, predicate(column))
            for table, columns in schema.items()
            for column in columns
            if matches(column)
        ],
    )


def invalid_date_checks(store: Store, schema: dict[str, list[str]]) -> list[values.Report]:
    """Stored dates that are not real ISO calendar dates.

    Every ``*_date``/``*_on`` column is written through the date
    parser, so a value SQLite cannot read back as the same date
    -- ``2026-02-30``, ``24/12/2026``, a timestamp in a date
    column -- arrived by hand edit or a damaged restore, and
    every range report over it silently misjudges. Null and
    blank stay unflagged: absence is a stated fact in registers
    whose end date is not known yet.
    """
    return _shaped_family(
        store,
        schema,
        matches=lambda column: column.endswith(("_date", "_on")),
        predicate=lambda column: (
            f'"{column}" IS NOT NULL AND trim("{column}") <> \'\' '
            f'AND (date("{column}") IS NULL OR "{column}" <> date("{column}"))'
        ),
    )


# Clock and duration minutes are magnitudes: a start, an end, a
# headway or a duty length below zero names no moment and no
# span. ``delay_min`` is the one signed minute in the schema --
# early is a fact -- so it is excluded by name, as the contract
# validator already excludes it.
SIGNED_MINUTE_COLUMNS = ("delay_min",)


def negative_minutes_checks(store: Store, schema: dict[str, list[str]]) -> list[values.Report]:
    """Negative clock/duration minutes (``delay_min`` excepted)."""
    return _shaped_family(
        store,
        schema,
        matches=lambda column: (
            column.endswith(("_min", "_minutes")) and column not in SIGNED_MINUTE_COLUMNS
        ),
        predicate=lambda column: f'"{column}" < 0',
    )


# Basis points are a share of a whole: 0 to 10000. The one
# signed basis-point column is a pricing adjustment, where a
# negative value is a discount and a value over 10000 a
# surcharge larger than the fare; the schema bounds it
# separately, so it is excluded by name here.
SIGNED_BP_COLUMNS = ("adjustment_bp",)


def basis_point_checks(store: Store, schema: dict[str, list[str]]) -> list[values.Report]:
    """Share basis points outside 0..10000 (adjustment excepted)."""
    return _shaped_family(
        store,
        schema,
        matches=lambda column: column.endswith("_bp") and column not in SIGNED_BP_COLUMNS,
        predicate=lambda column: f'"{column}" < 0 OR "{column}" > 10000',
    )


def blank_reference_checks(store: Store, schema: dict[str, list[str]]) -> list[values.Report]:
    """Rows whose public reference is blank: unaddressable work.

    A register keyed by ``reference`` is addressed by that
    reference in every CLI leaf, audit line and cross-register
    link; a blank one can be counted but never shown, settled
    or repaired by name, so it is an error wherever it sits.
    """
    return _shaped_family(
        store,
        schema,
        matches=lambda column: column == "reference",
        predicate=lambda column: f"trim(coalesce({column}, '')) = ''",
    )


# Date-range column pairs, by the spellings the registers use:
# a validity window, a reporting period, a freeze. Both ends are
# written through the date parser, so a stored window whose end
# precedes its start was inverted by hand edit or a damaged
# restore, and every "active on" judgement over it silently
# answers no. An open end (null) is a stated fact, not inversion.
DATE_RANGE_PAIRS = (
    ("valid_from", "valid_to"),
    ("period_from", "period_to"),
    ("period_start", "period_end"),
    ("starts_on", "ends_on"),
    ("from_date", "to_date"),
    ("start_date", "end_date"),
    ("effective_from", "effective_to"),
)


def inverted_date_range_checks(store: Store, schema: dict[str, list[str]]) -> list[values.Report]:
    """Stored date windows whose end precedes their start."""
    return _count_family(
        store,
        [
            (
                table,
                f"{start}..{end}",
                f'"{start}" IS NOT NULL AND "{end}" IS NOT NULL '
                f'AND date("{start}") IS NOT NULL AND date("{end}") IS NOT NULL '
                f'AND "{start}" > "{end}"',
            )
            for start, end in DATE_RANGE_PAIRS
            for table, columns in schema.items()
            if start in columns and end in columns
        ],
    )


def invalid_timestamp_checks(store: Store, schema: dict[str, list[str]]) -> list[values.Report]:
    """Stored ``*_at`` stamps no ISO parser can read as an instant.

    Every stamp is written as a full ISO timestamp, so a value
    SQLite cannot read back -- free text, a bare date with no
    time, a day that does not exist -- cannot be ordered against
    the audit trail or any other stamp in its register. Null and
    blank stay unflagged: an unset completion stamp is a stated
    fact. The date family judges ``*_date``/``*_on`` columns;
    this is its instant counterpart.
    """
    return _shaped_family(
        store,
        schema,
        matches=lambda column: column.endswith("_at"),
        predicate=lambda column: (
            f'"{column}" IS NOT NULL AND trim("{column}") <> \'\' '
            f'AND (instr("{column}", \'T\') = 0 OR datetime("{column}") IS NULL)'
        ),
    )


# Physical measures and tallies are magnitudes: a negative day
# count, seat count, weight, speed, score or volume names
# nothing a register can hold, whatever row it sits in. The
# contract validator already refuses these shapes on the way
# in; this family judges what is already stored, at warning
# severity because only the owning register can say whether a
# signed correction was intended.
MEASURE_SUFFIXES = ("_count", "_days", "_seats", "_kg", "_mm", "_kmh", "_points", "_litres")


def negative_measure_checks(store: Store, schema: dict[str, list[str]]) -> list[values.Report]:
    """Negative counts, weights, speeds and other magnitudes."""
    return _shaped_family(
        store,
        schema,
        matches=lambda column: column.endswith(MEASURE_SUFFIXES) or column == "capacity",
        predicate=lambda column: f'"{column}" < 0',
    )


# A percent is a share, but not always of a whole: a first-class
# fare at 150% and overtime at time-and-a-half are legitimate,
# so only the sign is judged in general. Two percents are
# shares of a whole by definition -- an assessment score and a
# booking discount -- and those are bounded above as well.
BOUNDED_PERCENT_COLUMNS = ("score_percent", "discount_percent")


def percent_checks(store: Store, schema: dict[str, list[str]]) -> list[values.Report]:
    """Negative percents, and whole-shares over 100%."""
    return _shaped_family(
        store,
        schema,
        matches=lambda column: column.endswith("_percent"),
        predicate=lambda column: (
            f'"{column}" < 0 OR "{column}" > 100'
            if column in BOUNDED_PERCENT_COLUMNS
            else f'"{column}" < 0'
        ),
    )


def blank_label_checks(store: Store, schema: dict[str, list[str]]) -> list[values.Report]:
    """Rows whose human label -- ``name`` or ``title`` -- is blank.

    A register row is addressed by code or reference, but it is
    read by its label in every list, board and report; a blank
    one renders as an unnamed entry an operator cannot tell
    from its neighbours. Warning rather than error: the row is
    still addressable, and only its register knows whether the
    label was ever required.
    """
    return _shaped_family(
        store,
        schema,
        matches=lambda column: column in ("name", "title"),
        predicate=lambda column: f"trim(coalesce({column}, '')) = ''",
    )


# A calendar-year column names a year a railway could record:
# a build year, a programme start, a renewal target. The span
# spelling is ``*_years`` and the rate spelling ``*_per_year``;
# neither is a year, and neither is judged here. The bounds
# match the contract validator's, stated once per layer.
YEAR_BOUNDS = (1800, 2200)


def implausible_year_checks(store: Store, schema: dict[str, list[str]]) -> list[values.Report]:
    """Calendar years outside the span a register can mean."""
    low, high = YEAR_BOUNDS
    return _shaped_family(
        store,
        schema,
        matches=lambda column: (
            (column == "year" or column.endswith("_year")) and not column.endswith("_per_year")
        ),
        predicate=lambda column: f'"{column}" < {low} OR "{column}" > {high}',
    )


def foreign_key_violations(store: Store) -> list[values.Report]:
    """SQLite's own foreign-key audit, grouped by child table."""
    grouped: dict[str, int] = {}
    for row in store.fetchall("PRAGMA foreign_key_check"):
        grouped[str(row["table"])] = grouped.get(str(row["table"]), 0) + 1
    return [
        {"table": table, "column": "", "issues": issues}
        for table, issues in sorted(grouped.items(), key=lambda item: (-item[1], item[0]))
    ]


# (family name, severity, runner) -- the declared check catalogue.
# A family is data here so the report, the CLI filter and the
# metrics gauge all read the same list.
FAMILIES = (
    ("blank_code", "error", blank_code_checks),
    ("blank_status", "error", blank_status_checks),
    ("blank_reference", "error", blank_reference_checks),
    ("orphan_station_code", "error", orphan_station_checks),
    ("orphan_service_code", "error", orphan_service_checks),
    ("orphan_route_station", "error", orphan_route_station_checks),
    ("orphan_register_code", "error", orphan_register_checks),
    ("invalid_date", "error", invalid_date_checks),
    ("inverted_date_range", "error", inverted_date_range_checks),
    ("invalid_timestamp", "error", invalid_timestamp_checks),
    ("negative_money", "warning", negative_money_checks),
    ("negative_minutes", "warning", negative_minutes_checks),
    ("basis_points_out_of_range", "warning", basis_point_checks),
    ("negative_measure", "warning", negative_measure_checks),
    ("percent_out_of_range", "warning", percent_checks),
    ("blank_label", "warning", blank_label_checks),
    ("implausible_year", "warning", implausible_year_checks),
)


# One plain sentence per family, for the catalogue an operator
# reads before deciding which family to repair first. The names
# and severities stay in FAMILIES; this states only what each
# family means, keyed by the same names so a family added
# without a description fails its catalogue test, not silently.
FAMILY_DESCRIPTIONS = {
    "blank_code": "rows whose natural key code is blank or only whitespace",
    "blank_status": "rows whose lifecycle status is blank, so the work cannot be stated",
    "blank_reference": "rows whose public reference is blank and cannot be addressed",
    "orphan_station_code": "station_code references naming no station in the register",
    "orphan_service_code": "service_code references naming no timetabled service",
    "orphan_route_station": "role-spelled station references (origin, home, via) naming no station",
    "orphan_register_code": "register references naming no row in their own register",
    "invalid_date": "stored dates that are not real ISO calendar dates",
    "inverted_date_range": "date windows whose end precedes their start",
    "invalid_timestamp": "stored *_at stamps no ISO parser can read as an instant",
    "negative_money": "negative amounts in money columns whose name declares a magnitude",
    "negative_minutes": "negative clock or duration minutes, signed delay excepted",
    "basis_points_out_of_range": "share basis points outside 0 to 10000, adjustment excepted",
    "negative_measure": "negative counts, weights, speeds, seats and other magnitudes",
    "percent_out_of_range": "negative percents, and score or discount shares over 100 percent",
    "blank_label": "rows whose name or title label is blank in every list that shows them",
    "implausible_year": "calendar years outside the span a railway register can mean",
    "foreign_key": "SQLite foreign-key violations, grouped by child table",
}


def catalogue() -> values.Report:
    """Every check family with its severity and plain meaning.

    The report states findings; this states the questions. An
    operator handed a ``--check`` name, or a probe author wiring
    an alert per family, should not need the source open to know
    what a family judges or whether it can make the answer
    partial. Errors are the families that can; warnings never
    do, and the catalogue says so per family rather than leaving
    it to be inferred from a findings list that may be empty.
    """
    entries = [
        {
            "check": family,
            "severity": severity,
            "description": FAMILY_DESCRIPTIONS[family],
            "makes_partial": severity == "error",
        }
        for family, severity, _runner in FAMILIES
    ]
    entries.append(
        {
            "check": "foreign_key",
            "severity": "error",
            "description": FAMILY_DESCRIPTIONS["foreign_key"],
            "makes_partial": True,
        }
    )
    return {
        "checks": entries,
        "count": len(entries),
        "errors": sum(1 for entry in entries if entry["severity"] == "error"),
        "warnings": sum(1 for entry in entries if entry["severity"] == "warning"),
        "partial": False,
    }


def check_names() -> tuple[str, ...]:
    """Every check the report runs, foreign keys included."""
    return (*(family for family, _severity, _runner in FAMILIES), "foreign_key")


def by_check(findings: list[values.Report]) -> list[values.Report]:
    """Per-family totals, every family stated even at zero.

    A probe or a dashboard should not have to infer a clean
    family from its absence in the findings list: absence could
    equally mean the family stopped running. Stating the whole
    catalogue with its severity makes a missing family visible
    as a shape change, not a silent zero.
    """
    catalogue = [(family, severity) for family, severity, _runner in FAMILIES]
    catalogue.append(("foreign_key", "error"))
    summary = []
    for family, severity in catalogue:
        own = [finding for finding in findings if finding["check"] == family]
        summary.append(
            {
                "check": family,
                "severity": severity,
                "tables": len(own),
                "issues": sum(_issues(finding) for finding in own),
            }
        )
    return summary


def worst_tables(findings: list[values.Report], *, limit: int = 10) -> list[values.Report]:
    """Tables carrying the most incoherence, worst first.

    Findings are per check and column; an operator deciding
    where to start repairs wants the same counts rolled up by
    register, with errors and warnings kept apart so a table
    with many warnings never outranks one with a hard error
    on the strength of the total alone.
    """
    rolled: dict[str, dict[str, int]] = {}
    for finding in findings:
        entry = rolled.setdefault(str(finding["table"]), {"issues": 0, "errors": 0, "warnings": 0})
        entry["issues"] += _issues(finding)
        entry["errors" if finding["severity"] == "error" else "warnings"] += _issues(finding)
    ranked = sorted(
        rolled.items(), key=lambda item: (-item[1]["errors"], -item[1]["issues"], item[0])
    )
    return [{"table": table, **counts} for table, counts in ranked[:limit]]


def report(
    store: Store, *, min_severity: str = "warning", check: str | None = None
) -> values.Report:
    """Every family's findings, summarised by severity.

    ``min_severity="error"`` drops warnings from the findings list
    for a probe that only branches on hard incoherence, and
    ``check`` narrows the findings to one named family for an
    operator repairing that family; the summary, the per-check
    catalogue and the worst-table roll-up always count every
    family, so filtering never hides that other findings exist.
    """
    if min_severity not in SEVERITIES:
        raise ValidationError(f"min_severity must be one of {', '.join(SEVERITIES)}")
    if check is not None and check not in check_names():
        raise ValidationError(f"check must be one of {', '.join(check_names())}")
    schema = _schema(store)
    findings: list[values.Report] = []
    totals = {"error": 0, "warning": 0}
    for family, severity, runner in FAMILIES:
        for finding in runner(store, schema):
            totals[severity] += _issues(finding)
            findings.append({"check": family, "severity": severity, **finding})
    for finding in foreign_key_violations(store):
        totals["error"] += _issues(finding)
        findings.append({"check": "foreign_key", "severity": "error", **finding})
    visible = [
        finding
        for finding in findings
        if (min_severity == "warning" or finding["severity"] == "error")
        and (check is None or finding["check"] == check)
    ]
    return {
        "tables_scanned": len(schema),
        "columns_scanned": sum(len(columns) for columns in schema.values()),
        "checks_run": len(FAMILIES) + 1,
        "errors": totals["error"],
        "warnings": totals["warning"],
        "issues": totals["error"] + totals["warning"],
        "partial": totals["error"] > 0,
        "min_severity": min_severity,
        "check": check,
        "by_check": by_check(findings),
        "worst_tables": worst_tables(findings),
        "findings": visible,
    }
