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


def _schema(store: Store) -> dict[str, list[str]]:
    """Table name to column names, from the live schema only."""
    tables = [
        str(row["name"])
        for row in store.fetchall(
            "SELECT name FROM sqlite_master WHERE type = 'table' "
            "AND name NOT LIKE 'sqlite_%' ORDER BY name"
        )
    ]
    return {
        table: [str(col["name"]) for col in store.fetchall(f'PRAGMA table_info("{table}")')]
        for table in tables
    }


def _count_family(
    store: Store, specs: list[tuple[str, str, str]]
) -> list[values.Report]:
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
    return sorted(findings, key=lambda f: (-int(f["issues"]), str(f["table"])))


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
        if column.endswith("_cents")
        and any(token in column for token in NEVER_NEGATIVE_TOKENS)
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
    ("orphan_station_code", "error", orphan_station_checks),
    ("orphan_service_code", "error", orphan_service_checks),
    ("negative_money", "warning", negative_money_checks),
)


def report(store: Store, *, min_severity: str = "warning") -> values.Report:
    """Every family's findings, summarised by severity.

    ``min_severity="error"`` drops warnings from the findings list
    for a probe that only branches on hard incoherence; the
    summary always counts both severities, so filtering never
    hides that warnings exist.
    """
    if min_severity not in SEVERITIES:
        raise ValidationError(f"min_severity must be one of {', '.join(SEVERITIES)}")
    schema = _schema(store)
    findings: list[values.Report] = []
    totals = {"error": 0, "warning": 0}
    for family, severity, runner in FAMILIES:
        for finding in runner(store, schema):
            totals[severity] += int(finding["issues"])
            findings.append({"check": family, "severity": severity, **finding})
    for finding in foreign_key_violations(store):
        totals["error"] += int(finding["issues"])
        findings.append({"check": "foreign_key", "severity": "error", **finding})
    visible = [
        finding
        for finding in findings
        if min_severity == "warning" or finding["severity"] == "error"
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
        "findings": visible,
    }
