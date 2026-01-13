"""Diagnostics bundle: one answer for "what state is this install in".

Health reports integrity and warnings, metrics expose gauges, the
export fingerprint identifies the data, and the structured log
contract says how failures are tracked -- but an operator handing
a problem to someone else had to assemble those four answers by
hand and hope they described the same database at the same
moment. The diagnostics report states them together, read from
one store in one call: version and schema, integrity, a row
count for every table, the export payload's lineage fingerprint
with its per-array counts, and the logging and error contracts
the running build actually implements. It writes nothing and
contains no row contents, so it is safe to paste into a bug
report: counts and fingerprints, never passenger or money data.
"""

from __future__ import annotations

from railora import (
    __version__,
    data_quality,
    diagnostics_storage,
    interchange,
    interchange_contract,
    observability,
    values,
)
from railora.store import Store

# The exit-status contract from railora.errors, as data: a
# diagnostics reader should not need the source open to know
# what the exit status they just saw means.
EXIT_CONTRACT = (
    {"exit_status": 0, "meaning": "answered"},
    {"exit_status": 1, "meaning": "negative or partial answer"},
    {"exit_status": 2, "meaning": "unusable input, environment, or internal_error"},
)


def table_counts(store: Store) -> dict[str, int]:
    """Row count for every table, in one UNION ALL query.

    Table names come from the live schema (``sqlite_master``),
    never from caller input, and each is quoted as an identifier;
    the counts are judged in SQL, not by loading rows. Internal
    SQLite tables are excluded: they are storage, not registers.
    """
    names = store.table_names()
    if not names:
        return {}
    query = " UNION ALL ".join(
        f'SELECT ? AS name, COUNT(*) AS rows FROM "{name}"'  # noqa: S608
        for name in names
    )
    return {str(row["name"]): int(row["rows"]) for row in store.fetchall(query, tuple(names))}


def export_summary(store: Store) -> values.Report:
    """The export contract identity of the current data.

    The fingerprint is the same lineage id the dry validator and
    the importer report, computed over the payload an export
    would write right now, with the per-array row counts beside
    it. Two installs with the same fingerprint hold the same
    exportable data; different fingerprints with equal counts
    differ in content, not size.
    """
    payload = interchange.export_network(store)
    counts = {key: len(value) for key, value in payload.items() if isinstance(value, list)}
    return {
        "format": payload["format"],
        "version": payload["version"],
        "payload_sha256": interchange_contract.payload_fingerprint(payload),
        "counts": counts,
        "rows": sum(counts.values()),
    }


def audit_summary(store: Store) -> values.Report:
    """Audit-trail shape without audit contents.

    How many mutations, by how many distinct actors, across which
    action families, and when the last one landed. A bundle whose
    table counts grew while its audit total stood still was not
    written through the mutation choke point; a bundle whose last
    audit time predates the reported problem was not the database
    the problem happened on. Actor names and details stay out:
    counts are enough to judge both.
    """
    totals = store.fetchone(
        "SELECT COUNT(*) AS rows, COUNT(DISTINCT actor) AS actors, "
        "COUNT(DISTINCT entity) AS entities, COUNT(DISTINCT action) AS actions, "
        "MIN(at) AS first_at, MAX(at) AS last_at FROM audit_log"
    )
    families = {
        str(row["family"]): int(row["rows"])
        for row in store.fetchall(
            "SELECT CASE WHEN instr(action, '.') > 0 "
            "THEN substr(action, 1, instr(action, '.') - 1) ELSE action END AS family, "
            "COUNT(*) AS rows FROM audit_log GROUP BY family ORDER BY family"
        )
    }
    return {
        "rows": int(totals["rows"]) if totals is not None else 0,
        "actors": int(totals["actors"]) if totals is not None else 0,
        "entities": int(totals["entities"]) if totals is not None else 0,
        "actions": int(totals["actions"]) if totals is not None else 0,
        "first_at": totals["first_at"] if totals is not None else None,
        "last_at": totals["last_at"] if totals is not None else None,
        "families": families,
    }


def checks(
    health: values.Report,
    tables: dict[str, int],
    export: values.Report,
    quality: values.Report | None = None,
    storage: values.Report | None = None,
    audit: values.Report | None = None,
) -> list[values.Report]:
    """The bundle's verdicts as a checklist a probe can branch on.

    Each check names what was judged and whether it held, in the
    order an operator reads them: storage first, then shape,
    then identity, then coherence. Warnings are reported, not
    failed: open work is operations, and a checklist that fails
    on open work trains operators to ignore it. Coherence is
    the opposite: a data-quality error fails its check, because
    stored incoherence is exactly what a probe must not wave
    through, while quality warnings alone still pass. The
    wiring verdict fails only when no foreign key is declared
    at all -- a schema rebuilt without its references, however
    healthy its rows look. The storage verdict fails only when
    the file is mostly freelist -- a VACUUM is overdue, not an emergency -- and the audit
    verdict passes on an empty trail, which is a fresh install
    stating itself honestly. The wiring verdict sits after the
    storage verdict because the two answer different questions
    about the same file: storage asks whether the bytes are
    healthy, wiring asks whether the schema still declares the
    references the registers were written against. A bundle can
    pass either one while failing the other, and a probe that
    branches on the checklist should see both failures named
    separately rather than folded into one storage answer.
    Neither verdict inspects row contents: the counts come
    from the schema declarations and the page statistics, so
    the checklist stays safe to paste beside the bundle it
    summarises, exactly like the sections it judges.
    """
    warnings = health["warnings"]
    warning_total = sum(warnings.values()) if isinstance(warnings, dict) else 0
    verdicts = [
        {"check": "integrity", "ok": health["integrity"] == "ok", "detail": health["integrity"]},
        {
            "check": "schema",
            "ok": True,
            "detail": f"schema v{health['schema_version']} readable by this build",
        },
        {
            "check": "tables",
            "ok": bool(tables),
            "detail": f"{len(tables)} tables, {sum(tables.values())} rows",
        },
        {
            "check": "export_identity",
            "ok": bool(export["payload_sha256"]),
            "detail": f"{export['rows']} exportable rows fingerprinted",
        },
        {
            "check": "warnings",
            "ok": True,
            "detail": f"{warning_total} open operational warnings",
        },
    ]
    if quality is not None:
        verdicts.append(
            {
                "check": "data_quality",
                "ok": not quality["partial"],
                "detail": (
                    f"{quality['errors']} coherence errors, "
                    f"{quality['warnings']} warnings over "
                    f"{quality['tables_scanned']} tables"
                ),
            }
        )
    if storage is not None:
        free_percent = storage["free_percent"]
        verdicts.append(
            {
                "check": "storage",
                "ok": not (isinstance(free_percent, (int, float)) and free_percent > 50.0),
                "detail": (
                    f"{storage['database_bytes']} bytes, {free_percent}% freelist, "
                    f"{storage['empty_table_count']} empty tables"
                ),
            }
        )
    estate = storage.get("foreign_keys") if storage is not None else None
    if isinstance(estate, dict):
        verdicts.append(
            {
                "check": "foreign_key_wiring",
                "ok": int(estate["declarations"]) > 0,
                "detail": (
                    f"{estate['declarations']} declared references from "
                    f"{estate['child_tables']} registers to "
                    f"{estate['parent_tables']} parents"
                ),
            }
        )
    if audit is not None:
        verdicts.append(
            {
                "check": "audit_trail",
                "ok": True,
                "detail": (
                    f"{audit['rows']} mutations by {audit['actors']} actors, "
                    f"last at {audit['last_at']}"
                ),
            }
        )
    return verdicts


def coherence_summary(quality: values.Report) -> values.Report:
    """How the coherence findings spread across the catalogue.

    Totals say how much incoherence exists; this says whether it
    is one family's corruption or every family's. A bundle whose
    worst family carries all the issues points at one damaged
    register shape, while findings spread over most families
    point at the restore itself -- different repairs, same
    total. Clean families are stated, not inferred from absence,
    for the same reason the per-check catalogue states zeros.
    """
    by_check = quality["by_check"]
    entries = by_check if isinstance(by_check, list) else []
    dirty = [entry for entry in entries if int(entry["issues"]) > 0]
    worst = max(dirty, key=lambda entry: int(entry["issues"]), default=None)
    # The severity split answers the triage question the totals
    # cannot: findings spread over warning families alone are a
    # register confirming signed corrections, while even one
    # dirty error family makes the bundle partial. Stating both
    # counts, and the worst error family by name, lets a probe
    # branch on hard incoherence without re-reading by_check.
    dirty_errors = [entry for entry in dirty if entry["severity"] == "error"]
    dirty_warnings = [entry for entry in dirty if entry["severity"] == "warning"]
    worst_warning = max(dirty_warnings, key=lambda entry: int(entry["issues"]), default=None)
    # The clean split is the dirty split read from the other
    # side: how many error families judged clean is the
    # strength of a clean verdict, and a bundle where every
    # warning family is dirty but every error family is clean
    # is a register asking for confirmations, not repairs.
    clean_errors = [
        entry for entry in entries if entry["severity"] == "error" and int(entry["issues"]) == 0
    ]
    clean_warnings = [
        entry for entry in entries if entry["severity"] == "warning" and int(entry["issues"]) == 0
    ]
    worst_error = max(dirty_errors, key=lambda entry: int(entry["issues"]), default=None)
    # The issue share states the same split as a proportion a
    # probe can threshold: a bundle whose issues are mostly
    # warnings is a register confirming corrections, while one
    # whose issues are mostly errors is stored incoherence,
    # however the family counts beside it happen to fall. A
    # clean bundle states zero, not a division by nothing.
    error_issues = sum(int(entry["issues"]) for entry in dirty_errors)
    warning_issues = sum(int(entry["issues"]) for entry in dirty_warnings)
    total_issues = error_issues + warning_issues
    return {
        "families": len(entries),
        "families_with_findings": len(dirty),
        "clean_families": len(entries) - len(dirty),
        "error_families_with_findings": len(dirty_errors),
        "warning_families_with_findings": len(dirty_warnings),
        "clean_error_families": len(clean_errors),
        "clean_warning_families": len(clean_warnings),
        "worst_family": worst["check"] if worst is not None else None,
        "worst_family_issues": int(worst["issues"]) if worst is not None else 0,
        "worst_warning_family": worst_warning["check"] if worst_warning is not None else None,
        "worst_warning_family_issues": (
            int(worst_warning["issues"]) if worst_warning is not None else 0
        ),
        "worst_error_family": worst_error["check"] if worst_error is not None else None,
        "worst_error_family_issues": (int(worst_error["issues"]) if worst_error is not None else 0),
        "error_issues": error_issues,
        "warning_issues": warning_issues,
        "error_issue_share_percent": (
            round(error_issues * 100 / total_issues, 1) if total_issues else 0.0
        ),
        # The warning share is stated beside the error share
        # rather than left as its complement: a probe that
        # thresholds on confirmations outstanding should read
        # the number it branches on, not derive it, and a clean
        # bundle states zero for both shares alike.
        "warning_issue_share_percent": (
            round(warning_issues * 100 / total_issues, 1) if total_issues else 0.0
        ),
    }


def report(store: Store, *, on_date: str | None = None) -> values.Report:
    """The whole bundle: health, tables, export identity, contracts.

    The coherence catalogue counts ride beside the findings:
    a bundle whose family count differs from the reader's build
    was judged by different questions, and its clean verdict
    does not transfer. ``partial`` is true when health is
    degraded or the cross-register data-quality checks find
    errors, so the CLI exit status follows the same partial-answer rule as every
    other report and a probe can branch on it without parsing
    the bundle. Warning counts alone do not degrade it: open
    work is operations, not ill health.
    """
    catalogue = data_quality.catalogue()
    health = observability.health(store, on_date=on_date)
    tables = table_counts(store)
    export = export_summary(store)
    quality = data_quality.report(store)
    audit = audit_summary(store)
    storage = diagnostics_storage.summary(store, tables)
    return {
        "service": "railora",
        "version": __version__,
        "status": health["status"],
        "partial": health["status"] != "ok" or bool(quality["partial"]),
        "as_of": health["as_of"],
        "integrity": health["integrity"],
        "schema_version": health["schema_version"],
        "health": health,
        "tables": tables,
        "table_count": len(tables),
        "row_total": sum(tables.values()),
        "export": export,
        "audit": audit,
        "storage": storage,
        "data_quality": quality,
        "coherence_summary": coherence_summary(quality),
        "coherence_catalogue": {
            "families": catalogue["count"],
            "error_families": catalogue["errors"],
            "warning_families": catalogue["warnings"],
        },
        "checks": checks(health, tables, export, quality, storage, audit),
        "logging": {
            "format": "json-lines",
            "stream": "stderr",
            "fields": list(observability.LOG_FIELDS),
            "correlation": "command_id joins command and event lines",
            "error_tracking": "internal_error with error_type and command_id",
        },
        "exit_contract": [dict(entry) for entry in EXIT_CONTRACT],
    }
