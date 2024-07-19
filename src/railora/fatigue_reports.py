"""Fatigue reports and the mitigations owned against them.

A score can flag a pattern; only a person can say "I am not fit to
work this duty safely". The report register is that statement, from
the member, a supervisor, a colleague or the system, with severity
and the duty or incident it concerns where there is one. Triage is
a second pair of eyes -- the reporter does not grade their own
report -- and mitigation steps are owned, dated and closed with
evidence. A report closes only when no mitigation still stands
open and the outcome is stated, so "dealt with" always says how.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from railora import crew, incidents, records, timetable, values
from railora.errors import ConflictError, StateError, Transitions, require_transition
from railora.store import Store, utc_now_iso

REPORT_SOURCES = ("self", "supervisor", "colleague", "system")
REPORT_SEVERITIES = ("low", "moderate", "high", "critical")
REPORT_STATUSES = ("reported", "triaged", "mitigating", "closed", "withdrawn")
_REPORT_TRANSITIONS: Transitions = {
    "reported": ("triaged", "withdrawn"),
    "triaged": ("mitigating", "closed", "withdrawn"),
    "mitigating": ("closed",),
    "closed": (),
    "withdrawn": (),
}
MITIGATION_KINDS = (
    "rest_day",
    "duty_swap",
    "shortened_duty",
    "roster_change",
    "counselling",
    "medical_referral",
    "monitoring",
    "other",
)
MITIGATION_STATUSES = ("open", "in_progress", "done", "cancelled")
_MITIGATION_TRANSITIONS: Transitions = {
    "open": ("in_progress", "done", "cancelled"),
    "in_progress": ("done", "cancelled"),
    "done": (),
    "cancelled": (),
}
OPEN_REPORT_STATUSES = ("reported", "triaged", "mitigating")


@dataclass(frozen=True)
class _Closable(records.ReferencedRecord):
    """Identity and closure fields reports and mitigations share."""

    id: int
    reference: str
    status: str
    closed_by: str | None


@dataclass(frozen=True)
class FatigueReport(_Closable):
    crew_code: str
    service: str | None
    incident_id: int | None
    source: str
    severity: str
    reported_on: str
    description: str
    reported_by: str
    triaged_by: str | None
    triage_note: str
    outcome_note: str


@dataclass(frozen=True)
class FatigueMitigation(_Closable):
    report_reference: str
    kind: str
    title: str
    evidence: str
    owner: str
    due_on: str
    created_by: str


_REPORT_SELECT = (
    "SELECT f.id, f.reference, m.code AS crew_code, "
    "CASE WHEN s.id IS NULL THEN NULL ELSE s.code || ' ' || s.service_date END AS service, "
    "f.incident_id, f.source, f.severity, f.reported_on, f.description, "
    "f.status, f.reported_by, f.triaged_by, f.triage_note, f.closed_by, "
    "f.outcome_note FROM fatigue_reports f "
    "JOIN crew_members m ON m.id = f.crew_id "
    "LEFT JOIN services s ON s.id = f.service_id "
)
_report_from_row = records.row_factory(FatigueReport)
get_report = records.reference_getter(
    _REPORT_SELECT + "WHERE f.reference = ?", _report_from_row, "fatigue report"
)
list_reports = records.crew_register_list(
    _REPORT_SELECT,
    _report_from_row,
    "f.reported_on DESC, f.reference",
    "f.crew_id",
    (
        ("status", "f.status", REPORT_STATUSES),
        ("severity", "f.severity", REPORT_SEVERITIES),
        ("source", "f.source", REPORT_SOURCES),
    ),
)

_MITIGATION_SELECT = (
    "SELECT g.id, g.reference, f.reference AS report_reference, g.kind, "
    "g.title, g.owner, g.due_on, g.status, g.evidence, g.created_by, "
    "g.closed_by FROM fatigue_mitigations g "
    "JOIN fatigue_reports f ON f.id = g.report_id "
)
_mitigation_from_row = records.row_factory(FatigueMitigation)
get_mitigation = records.reference_getter(
    _MITIGATION_SELECT + "WHERE g.reference = ?", _mitigation_from_row, "fatigue mitigation"
)
list_mitigations = records.list_factory(
    _MITIGATION_SELECT,
    _mitigation_from_row,
    "g.due_on, g.reference",
    (
        records.store_filter(
            "report_reference",
            "g.report_id",
            lambda store, ref: get_report(store, ref).id if ref else None,
        ),
        records.choice_filter("status", "g.status", MITIGATION_STATUSES, field="status"),
        records.choice_filter("kind", "g.kind", MITIGATION_KINDS, field="kind"),
    ),
)


@dataclass(frozen=True)
class ReportDraft:
    """A fatigue report as its reporter states it."""

    crew_code: str
    source: str
    severity: str
    reported_on: str
    description: str
    service_code: str | None = None
    service_date: str | None = None
    incident_id: int | None = None


def file_report(store: Store, actor: str | None, draft: ReportDraft) -> FatigueReport:
    """File one report; duty and incident links are checked, not trusted."""
    source = values.require_choice(draft.source, REPORT_SOURCES, field="source")
    severity = values.require_choice(draft.severity, REPORT_SEVERITIES, field="severity")
    reported = values.parse_date(draft.reported_on, field="reported date")
    text = values.require_text(draft.description, field="description", max_length=500)
    if bool(draft.service_code) != bool(draft.service_date):
        raise ConflictError(
            "a duty link needs both service code and date", code="fatigue_duty_link"
        )
    with store.mutation(actor) as who:
        member = crew.get_member(store, draft.crew_code)
        service_id = None
        if draft.service_code and draft.service_date:
            service_id = timetable.get_service(store, draft.service_code, draft.service_date).id
        if draft.incident_id is not None:
            incidents.get_incident(store, draft.incident_id)
        reference = records.new_reference(store, "fatigue_reports", "FTR")
        report_insert_sql = (
            "INSERT INTO fatigue_reports(reference, crew_id, service_id, "
            "incident_id, source, severity, reported_on, description, "
            "reported_by, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
        )
        report_insert_params = (
            reference,
            member.id,
            service_id,
            draft.incident_id,
            source,
            severity,
            reported.isoformat(),
            text,
        )
        report_insert_audit = (
            "fatigue.report",
            "fatigue_report",
            reference,
            f"{member.code} {severity}",
        )
        store.insert_audited(who, report_insert_sql, report_insert_params, report_insert_audit)
    return get_report(store, reference)


def _open_mitigation_count(store: Store, report_id: int) -> int:
    return store.scalar_int(
        "SELECT COUNT(*) AS n FROM fatigue_mitigations WHERE report_id = ? "
        "AND status IN ('open', 'in_progress')",
        (report_id,),
        "n",
    )


def report_detail(store: Store, reference: str) -> values.Report:
    """One report with its mitigations and what still stands open."""
    report = get_report(store, reference)
    steps = list_mitigations(store, report_reference=report.reference)
    return {
        **report.to_dict(),
        "mitigations": [step.to_dict() for step in steps],
        "open_mitigations": _open_mitigation_count(store, report.id),
        "attention": report.status == "reported" and report.severity in ("high", "critical"),
    }


def transition_report(
    store: Store, actor: str | None, reference: str, target: str, *, note: str = ""
) -> FatigueReport:
    """Move a report through triage, mitigation and judged closure."""
    wanted = values.require_choice(target, REPORT_STATUSES, field="status")
    outcome_text = values.optional_text(note, field="note", max_length=500)
    with store.mutation(actor) as who:
        subject_report = get_report(store, reference)
        require_transition(
            f"fatigue report {subject_report.reference}",
            subject_report.status,
            wanted,
            _REPORT_TRANSITIONS,
        )
        if wanted == "triaged" and who == subject_report.reported_by:
            raise ConflictError(
                "a fatigue report is triaged by someone other than its reporter",
                code="segregation_of_duties",
            )
        if wanted == "closed":
            if not outcome_text:
                raise ConflictError(
                    "closing a fatigue report states the outcome", code="fatigue_outcome"
                )
            standing = _open_mitigation_count(store, subject_report.id)
            if standing:
                raise StateError(
                    f"{standing} mitigation(s) still open on {subject_report.reference}",
                    code="fatigue_mitigations_open",
                )
        if wanted == "triaged":
            store.execute(
                "UPDATE fatigue_reports SET status = 'triaged', triaged_by = ?, "
                "triaged_at = ?, triage_note = ? WHERE id = ?",
                (who, utc_now_iso(), outcome_text, subject_report.id),
            )
        elif wanted in ("closed", "withdrawn"):
            store.execute(
                "UPDATE fatigue_reports SET status = ?, closed_by = ?, "
                "closed_at = ?, outcome_note = ? WHERE id = ?",
                (wanted, who, utc_now_iso(), outcome_text, subject_report.id),
            )
        else:
            store.execute(
                "UPDATE fatigue_reports SET status = ? WHERE id = ?", (wanted, subject_report.id)
            )
        store.audit(
            who, f"fatigue.{wanted}", "fatigue_report", subject_report.reference, outcome_text
        )
    return get_report(store, reference)


@dataclass(frozen=True)
class MitigationDraft:
    """One owned mitigation step as its planner states it."""

    kind: str
    title: str
    owner: str
    due_on: str


def add_mitigation(
    store: Store, actor: str | None, reference: str, draft: MitigationDraft
) -> FatigueMitigation:
    """Add a mitigation; the first one moves the report to mitigating."""
    kind = values.require_choice(draft.kind, MITIGATION_KINDS, field="kind")
    step_title = values.require_text(draft.title, field="title", max_length=160)
    step_owner = values.require_text(draft.owner, field="owner", max_length=80)
    step_due = values.parse_date(draft.due_on, field="due date")
    with store.mutation(actor) as who:
        parent_report = get_report(store, reference)
        if parent_report.status not in ("triaged", "mitigating"):
            raise StateError(
                f"fatigue report {parent_report.reference} is {parent_report.status}; "
                "triage it before planning mitigations",
                code="fatigue_not_triaged",
            )
        if step_due.isoformat() < parent_report.reported_on:
            raise ConflictError(
                "a mitigation cannot fall due before the report it answers",
                code="fatigue_mitigation_due",
            )
        step_reference = records.new_reference(store, "fatigue_mitigations", "MIT")
        mitigation_insert_sql = (
            "INSERT INTO fatigue_mitigations(reference, report_id, kind, "
            "title, owner, due_on, created_by, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)"
        )
        mitigation_insert_params = (
            step_reference,
            parent_report.id,
            kind,
            step_title,
            step_owner,
            step_due.isoformat(),
        )
        mitigation_insert_audit = (
            "fatigue.mitigation_add",
            "fatigue_report",
            parent_report.reference,
            kind,
        )
        store.insert_audited(
            who, mitigation_insert_sql, mitigation_insert_params, mitigation_insert_audit
        )
        if parent_report.status == "triaged":
            store.execute(
                "UPDATE fatigue_reports SET status = 'mitigating' WHERE id = ?", (parent_report.id,)
            )
    return get_mitigation(store, step_reference)


def transition_mitigation(
    store: Store, actor: str | None, reference: str, target: str, *, evidence: str = ""
) -> FatigueMitigation:
    """Start, complete with evidence, or cancel one mitigation."""
    wanted = values.require_choice(target, MITIGATION_STATUSES, field="status")
    evidence_text = values.optional_text(evidence, field="evidence", max_length=500)
    with store.mutation(actor) as who:
        step = get_mitigation(store, reference)
        require_transition(
            f"mitigation {step.reference}", step.status, wanted, _MITIGATION_TRANSITIONS
        )
        if wanted == "done" and not evidence_text:
            raise ConflictError(
                "a mitigation closes done only with evidence of what changed",
                code="fatigue_evidence",
            )
        if wanted in ("done", "cancelled"):
            store.execute(
                "UPDATE fatigue_mitigations SET status = ?, evidence = ?, "
                "closed_by = ?, closed_at = ? WHERE id = ?",
                (wanted, evidence_text or step.evidence, who, utc_now_iso(), step.id),
            )
        else:
            store.execute(
                "UPDATE fatigue_mitigations SET status = ? WHERE id = ?", (wanted, step.id)
            )
        store.audit(
            who,
            f"fatigue.mitigation_{wanted}",
            "fatigue_report",
            step.report_reference,
            step.reference,
        )
    return get_mitigation(store, reference)


def overdue_mitigations(store: Store, on_date: str) -> values.Report:
    """Open mitigations past due and untriaged severe reports, oldest first."""
    board_day = values.parse_date(on_date, field="on date")
    steps = [
        step
        for step in list_mitigations(store)
        if step.status in ("open", "in_progress") and step.due_on < board_day.isoformat()
    ]
    waiting = [
        report
        for report in list_reports(store, status="reported")
        if report.severity in ("high", "critical")
    ]
    return {
        "on_date": board_day.isoformat(),
        "overdue_mitigations": [
            {**step.to_dict(), "days_overdue": (board_day - date.fromisoformat(step.due_on)).days}
            for step in steps
        ],
        "untriaged_severe_reports": [
            {
                **report.to_dict(),
                "days_waiting": (board_day - date.fromisoformat(report.reported_on)).days,
            }
            for report in waiting
        ],
        "partial": bool(steps or waiting),
    }
