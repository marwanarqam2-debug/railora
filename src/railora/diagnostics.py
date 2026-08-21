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


def _entry_issues(entry: values.Report) -> int:
    """A catalogue entry's issue count, typed where it is read."""
    issues = entry["issues"]
    return issues if isinstance(issues, int) else 0


def _ranked(
    entries: list[values.Report],
) -> tuple[values.Report | None, values.Report | None, values.Report | None, int, int, int]:
    """Worst, runner-up and third entries with counts, stated once.

    The whole catalogue and each severity queue state the
    same concentration -- worst, runner-up, third, the
    margins, the three together -- so the ranking is
    judged here and each caller states only its field
    names. A tie states margin zero rather than hiding
    the second or third damaged shape behind the first
    family's name.
    """
    ranked = sorted(entries, key=_entry_issues, reverse=True)
    places = [ranked[index] if len(ranked) > index else None for index in range(3)]
    return (
        places[0],
        places[1],
        places[2],
        *(_entry_issues(place) if place is not None else 0 for place in places),
    )


def _share_percent(part: int, whole: int) -> float:
    """A share a probe can threshold; a clean bundle states zero."""
    return round(part * 100 / whole, 1) if whole else 0.0


def coherence_summary(quality: values.Report) -> values.Report:
    """How the coherence findings spread across the catalogue.

    Totals say how much incoherence exists; this says whether it
    is one family's corruption or every family's. A bundle whose
    worst family carries all the issues points at one damaged
    register shape, while findings spread over most families
    point at the restore itself -- different repairs, same
    total. Clean families are stated, not inferred from absence,
    for the same reason the per-check catalogue states zeros.
    The severity split answers the triage question the totals
    cannot: findings spread over warning families alone are a
    register confirming signed corrections, while even one
    dirty error family makes the bundle partial. The clean
    split is the dirty split read from the other side: how
    many error families judged clean is the strength of a
    clean verdict. The within-severity shares state the
    same split against each severity's own catalogue: a
    probe gating on how much of the error catalogue is
    dirty thresholds on that share, not on the share of
    a catalogue mostly warnings. The issue shares state
    the same split as
    proportions a probe can threshold, the warning share
    beside the error share rather than left as its complement,
    and the clean-family share beside the dirty-family share
    for the same reason. The worst family's share of all
    issues states the concentration itself: a worst family
    carrying the whole total is one damaged shape, however
    many families the catalogue holds. The worst family's
    share within its own severity states the same
    concentration per triage queue: one error family
    carrying every error is one damaged shape, however
    many warnings beside it dilute the whole-total share.
    The severity family shares state the dirty and clean
    splits as catalogue proportions per queue: a probe
    gating on how much of the error catalogue judged
    clean thresholds on that share, not on the count
    beside a catalogue that grows every round. The worst
    family's share of the whole total, stated per
    severity beside its within-queue share, says whether
    one queue's worst shape dominates the bundle or only
    its own queue. The issue total and the worst
    family's severity are stated beside its name, so a
    probe reading the concentration needs neither the
    per-severity counts summed nor the catalogue opened
    to learn whether the dominant shape can make the
    bundle partial. The runner-up family and the worst
    family's margin over it state whether that dominance
    is a tie or a rout: a margin of zero is two damaged
    shapes sharing the lead, a wide margin is one shape
    carrying the bundle alone. The same runner-up,
    margin and worst-two shares stated per severity say
    whether one queue's lead is a tie or a rout inside
    that queue, however the other queue dilutes it. The
    third family and the worst-three share, whole and
    per severity, say whether the concentration is a
    podium or a tail: three families carrying the whole
    total is three damaged shapes, however the worst
    two alone might suggest a pair.
    """
    by_check = quality["by_check"]
    entries = by_check if isinstance(by_check, list) else []
    dirty = [entry for entry in entries if _entry_issues(entry) > 0]
    clean = [entry for entry in entries if _entry_issues(entry) == 0]
    split = {
        severity: (
            [entry for entry in dirty if entry["severity"] == severity],
            [entry for entry in clean if entry["severity"] == severity],
        )
        for severity in ("error", "warning")
    }
    worst, runner_up, third, worst_issues, runner_up_issues, third_issues = _ranked(dirty)
    issues_by_severity = {
        severity: sum(_entry_issues(entry) for entry in dirty_entries)
        for severity, (dirty_entries, _clean_entries) in split.items()
    }
    total_issues = sum(issues_by_severity.values())
    summary: values.Report = {
        "families": len(entries),
        "families_with_findings": len(dirty),
        "clean_families": len(clean),
    }
    for severity in ("error", "warning"):
        dirty_entries, clean_entries = split[severity]
        summary[f"{severity}_families_with_findings"] = len(dirty_entries)
        summary[f"clean_{severity}_families"] = len(clean_entries)
        for kind, queue in (("dirty", dirty_entries), ("clean", clean_entries)):
            summary[f"{kind}_{severity}_family_share_percent"] = _share_percent(
                len(queue), len(entries)
            )
            summary[f"{kind}_{severity}_catalogue_share_percent"] = _share_percent(
                len(queue), len(dirty_entries) + len(clean_entries)
            )
    # The dirty-family share states the spread itself as a
    # proportion: findings in a twentieth of the catalogue
    # point at one damaged shape, findings in half of it at
    # the restore, whatever the issue counts beside it say.
    summary["dirty_family_share_percent"] = _share_percent(len(dirty), len(entries))
    # The clean share beside it, rather than left as the
    # complement: a probe gating on how much of the
    # catalogue judged clean thresholds on the number it
    # branches on, the same reason the warning issue share
    # is stated beside the error share.
    summary["clean_family_share_percent"] = _share_percent(len(clean), len(entries))
    summary["total_issues"] = total_issues
    summary["worst_family"] = worst["check"] if worst is not None else None
    summary["worst_family_severity"] = worst["severity"] if worst is not None else None
    summary["worst_family_issues"] = worst_issues
    # The concentration as a proportion: the dirty-family
    # share says how widely findings spread, this says how
    # much of the total the single worst family carries, so
    # a probe can tell one damaged shape from a restore
    # without dividing the counts itself.
    summary["worst_family_share_percent"] = _share_percent(worst_issues, total_issues)
    summary["second_worst_family"] = runner_up["check"] if runner_up is not None else None
    summary["second_worst_family_issues"] = runner_up_issues
    summary["worst_family_margin_issues"] = worst_issues - runner_up_issues
    summary["second_worst_family_share_percent"] = _share_percent(runner_up_issues, total_issues)
    summary["worst_family_margin_share_percent"] = _share_percent(
        worst_issues - runner_up_issues, total_issues
    )
    summary["worst_two_families_share_percent"] = _share_percent(
        worst_issues + runner_up_issues, total_issues
    )
    summary["third_worst_family"] = third["check"] if third is not None else None
    summary["third_worst_family_issues"] = third_issues
    summary["third_worst_family_share_percent"] = _share_percent(third_issues, total_issues)
    summary["worst_three_families_share_percent"] = _share_percent(
        worst_issues + runner_up_issues + third_issues, total_issues
    )
    # Per severity, stated in one walk: the worst family
    # named with its count, the queue's issues and their
    # share of the whole, the worst family's concentration
    # within its own queue -- a probe triaging the error
    # queue thresholds on how much of that queue one
    # family carries, not on a share diluted by warnings
    # -- that same worst family against the whole total,
    # and the queue's runner-up, margin and worst-two
    # shares, so a tie inside one queue is told apart
    # from a rout without dividing the counts itself.
    for severity in ("error", "warning"):
        named, second, third, worst_issues, second_issues, third_issues = _ranked(
            split[severity][0]
        )
        queue_issues = issues_by_severity[severity]
        summary[f"worst_{severity}_family"] = named["check"] if named is not None else None
        summary[f"worst_{severity}_family_issues"] = worst_issues
        summary[f"{severity}_issues"] = queue_issues
        summary[f"{severity}_issue_share_percent"] = _share_percent(queue_issues, total_issues)
        summary[f"worst_{severity}_family_share_percent"] = _share_percent(
            worst_issues, queue_issues
        )
        summary[f"worst_{severity}_family_total_share_percent"] = _share_percent(
            worst_issues, total_issues
        )
        summary[f"second_worst_{severity}_family"] = second["check"] if second is not None else None
        summary[f"second_worst_{severity}_family_issues"] = second_issues
        summary[f"worst_{severity}_margin_issues"] = worst_issues - second_issues
        summary[f"second_worst_{severity}_family_share_percent"] = _share_percent(
            second_issues, queue_issues
        )
        summary[f"worst_{severity}_margin_share_percent"] = _share_percent(
            worst_issues - second_issues, queue_issues
        )
        summary[f"worst_two_{severity}_families_share_percent"] = _share_percent(
            worst_issues + second_issues, queue_issues
        )
        summary[f"third_worst_{severity}_family"] = third["check"] if third is not None else None
        summary[f"third_worst_{severity}_family_issues"] = third_issues
        summary[f"third_worst_{severity}_family_share_percent"] = _share_percent(
            third_issues, queue_issues
        )
        summary[f"worst_three_{severity}_families_share_percent"] = _share_percent(
            worst_issues + second_issues + third_issues, queue_issues
        )
    return summary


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
