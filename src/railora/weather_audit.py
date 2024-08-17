"""Weather audit: cross-register joins the single registers cannot see.

Each weather register answers for itself; audit asks how they line
up against the rest of the railway. Restrictions imposed with no
treatment following, closures whose inspection possession never
ran, critical readings no restriction answered, treatment laid on
sections with no reading to justify it, seasonal activations whose
trigger reading was withdrawn afterwards, sand issued against runs
on sections the store does not touch -- the joins where practice
drifts from policy, named with references so each can be chased.
"""

from __future__ import annotations

from railora import records, values, weather
from railora import weather_activations as activations
from railora import weather_sand as sand
from railora import weather_treatment as treatment
from railora.store import Store


def _audit_answer(
    audit_from: str,
    audit_to: str,
    key: str,
    total_key: str,
    rows: list[values.Report],
    **extra: object,
) -> values.Report:
    """One audit join answered: range, findings, total, partial."""
    return {
        **values.range_fields(audit_from, audit_to),
        key: rows,
        total_key: len(rows),
        **extra,
        "partial": bool(rows),
    }


def unanswered_critical(store: Store, from_date: str, to_date: str) -> values.Report:
    """Critical readings no restriction or closure ever answered."""
    audit_from, audit_to = values.year_range_text(from_date, to_date)
    audit_rows = records.dict_rows(
        store,
        "SELECT r.reference AS reference, r.phenomenon AS phenomenon, "
        "r.valid_on AS valid_on, r.station_code AS station_code, "
        "s.from_code || '-' || s.to_code AS section "
        "FROM weather_readings r "
        "LEFT JOIN sections s ON s.id = r.section_id "
        "WHERE r.severity = 'critical' AND r.status = 'active' "
        "AND r.valid_on BETWEEN ? AND ? "
        "AND NOT EXISTS (SELECT 1 FROM weather_restrictions w "
        "WHERE w.reading_id = r.id) "
        "ORDER BY r.valid_on, r.reference",
        (audit_from, audit_to),
    )
    return _audit_answer(
        audit_from, audit_to, "unanswered", "unanswered_total", audit_rows
    )


def restrictions_without_treatment(
    store: Store, from_date: str, to_date: str
) -> values.Report:
    """Adhesion restrictions with no completed treatment that day."""
    audit_from, audit_to = values.year_range_text(from_date, to_date)
    audit_rows = records.dict_rows(
        store,
        "SELECT w.reference AS reference, r.phenomenon AS phenomenon, "
        "w.imposed_on AS imposed_on, w.limit_kmh AS limit_kmh, "
        "s.from_code || '-' || s.to_code AS section "
        "FROM weather_restrictions w "
        "JOIN weather_readings r ON r.id = w.reading_id "
        "JOIN sections s ON s.id = w.section_id "
        "WHERE r.phenomenon IN ('leaf_fall', 'ice') AND w.kind = 'restriction' "
        "AND w.imposed_on BETWEEN ? AND ? "
        "AND NOT EXISTS (SELECT 1 FROM treatment_runs t "
        "WHERE t.section_id = w.section_id AND t.run_on = w.imposed_on "
        "AND t.status = 'completed') "
        "ORDER BY w.imposed_on, w.reference",
        (audit_from, audit_to),
    )
    return _audit_answer(
        audit_from, audit_to, "untreated_restrictions", "untreated_total", audit_rows
    )


def closures_without_inspection(
    store: Store, from_date: str, to_date: str
) -> values.Report:
    """Weather closures whose inspection possession is missing or open."""
    audit_from, audit_to = values.year_range_text(from_date, to_date)
    audit_rows = records.dict_rows(
        store,
        "SELECT w.reference AS reference, r.phenomenon AS phenomenon, "
        "w.imposed_on AS imposed_on, w.status AS status, "
        "s.from_code || '-' || s.to_code AS section, "
        "p.id AS possession_id, p.status AS possession_status "
        "FROM weather_restrictions w "
        "JOIN weather_readings r ON r.id = w.reading_id "
        "JOIN sections s ON s.id = w.section_id "
        "LEFT JOIN possessions p ON p.id = w.possession_id "
        "WHERE w.kind = 'closure' AND w.imposed_on BETWEEN ? AND ? "
        "AND (w.possession_id IS NULL OR p.status NOT IN ('completed', 'cancelled')) "
        "ORDER BY w.imposed_on, w.reference",
        (audit_from, audit_to),
    )
    return _audit_answer(
        audit_from,
        audit_to,
        "closures",
        "closures_total",
        audit_rows,
        without_possession=sum(
            1 for audit_row in audit_rows if audit_row["possession_id"] is None
        ),
    )


def unjustified_treatment(store: Store, from_date: str, to_date: str) -> values.Report:
    """Completed treatment with no reading linked or standing nearby."""
    audit_from, audit_to = values.year_range_text(from_date, to_date)
    audit_rows = records.dict_rows(
        store,
        "SELECT t.reference AS reference, t.kind AS kind, t.run_on AS run_on, "
        "t.sand_kg AS sand_kg, s.from_code || '-' || s.to_code AS section "
        "FROM treatment_runs t "
        "JOIN sections s ON s.id = t.section_id "
        "WHERE t.status = 'completed' AND t.reading_id IS NULL "
        "AND t.run_on BETWEEN ? AND ? "
        "AND NOT EXISTS (SELECT 1 FROM weather_readings r "
        "WHERE r.section_id = t.section_id AND r.valid_on = t.run_on "
        "AND r.status = 'active' "
        "AND r.phenomenon IN ('leaf_fall', 'ice', 'snow')) "
        "ORDER BY t.run_on, t.reference",
        (audit_from, audit_to),
    )
    return _audit_answer(
        audit_from,
        audit_to,
        "unjustified",
        "unjustified_total",
        audit_rows,
        sand_kg_unjustified=sum(
            records.as_int(audit_row["sand_kg"]) for audit_row in audit_rows
        ),
    )


def withdrawn_triggers(store: Store) -> values.Report:
    """Activations whose trigger reading was later withdrawn."""
    audit_rows: list[values.Report] = []
    for activation in activations.list_activations(store):
        if activation.reading_reference is None:
            continue
        audit_reading = weather.get_reading(store, activation.reading_reference)
        if audit_reading.status == "withdrawn":
            audit_rows.append(
                {
                    "activation": activation.reference,
                    "plan": activation.plan_code,
                    "reading": audit_reading.reference,
                    "phenomenon": audit_reading.phenomenon,
                    "withdrawn_by": audit_reading.withdrawn_by,
                }
            )
    return {
        "withdrawn_triggers": audit_rows,
        "withdrawn_total": len(audit_rows),
        "partial": bool(audit_rows),
    }


def sand_reconciliation(store: Store, from_date: str, to_date: str) -> values.Report:
    """Sand laid by completed runs against sand issued from stores."""
    audit_from, audit_to = values.year_range_text(from_date, to_date)
    laid = sum(
        audit_run.sand_kg
        for audit_run in treatment.list_runs(store, status="completed")
        if audit_from <= audit_run.run_on <= audit_to
    )
    issued = sum(
        -movement.quantity_kg
        for movement in sand.list_movements(store, kind="issue")
        if audit_from <= movement.moved_on <= audit_to
    )
    unissued_runs = [
        audit_run.reference
        for audit_run in treatment.list_runs(store, status="completed")
        if audit_run.sand_kg > 0
        and audit_from <= audit_run.run_on <= audit_to
        and not any(
            movement.run_reference == audit_run.reference
            for movement in sand.list_movements(store, kind="issue")
        )
    ]
    return {
        **values.range_fields(audit_from, audit_to),
        "sand_laid_kg": laid,
        "sand_issued_kg": issued,
        "difference_kg": laid - issued,
        "runs_without_issue": unissued_runs,
        "partial": laid != issued,
    }


def audit_digest(store: Store, from_date: str, to_date: str) -> values.Report:
    """Every audit join in one answer, findings counted."""
    critical = unanswered_critical(store, from_date, to_date)
    untreated = restrictions_without_treatment(store, from_date, to_date)
    closures = closures_without_inspection(store, from_date, to_date)
    unjustified = unjustified_treatment(store, from_date, to_date)
    withdrawn = withdrawn_triggers(store)
    reconciliation = sand_reconciliation(store, from_date, to_date)
    findings = (
        records.as_int(critical["unanswered_total"])
        + records.as_int(untreated["untreated_total"])
        + records.as_int(closures["closures_total"])
        + records.as_int(unjustified["unjustified_total"])
        + records.as_int(withdrawn["withdrawn_total"])
        + len(reconciliation["runs_without_issue"])  # type: ignore[arg-type]
    )
    return {
        "from": from_date,
        "to": to_date,
        "unanswered_critical": critical["unanswered_total"],
        "untreated_restrictions": untreated["untreated_total"],
        "closures_without_inspection": closures["closures_total"],
        "unjustified_treatment": unjustified["unjustified_total"],
        "withdrawn_triggers": withdrawn["withdrawn_total"],
        "sand_difference_kg": reconciliation["difference_kg"],
        "findings_total": findings,
        "partial": findings > 0,
    }
