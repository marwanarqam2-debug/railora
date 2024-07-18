"""Welfare command dispatch: fatigue risk to competence currency."""

from __future__ import annotations

import railora.competence as competence
import railora.crew_welfare as crew_welfare
import railora.fatigue_patterns as patterns
import railora.fatigue_reports as reports
import railora.fatigue_risk as risk
import railora.welfare_reference as reference
import railora.welfare_reports as analytics
from railora import cli_handlers as handlers


def _report_transition(target: str) -> handlers.Handler:
    return lambda args, store: reports.transition_report(
        store, args.actor, args.reference, target, note=args.note or ""
    ).to_dict()


def _mitigation_transition(target: str) -> handlers.Handler:
    return lambda args, store: reports.transition_mitigation(
        store, args.actor, args.reference, target, evidence=args.evidence or ""
    ).to_dict()


def _check_transition(target: str) -> handlers.Handler:
    return lambda args, store: crew_welfare.transition_check(
        store,
        args.actor,
        args.reference,
        target,
        outcome=getattr(args, "outcome", None),
        on_date=args.on_date,
        note=args.note or "",
    ).to_dict()


WELFARE_COMMANDS: dict[str, handlers.Handler] = {
    "risk": lambda args, store: risk.member_risk(store, args.crew, args.from_date, args.to_date),
    "risk-board": lambda args, store: risk.risk_board(
        store,
        args.from_date,
        args.to_date,
        role=args.role,
        minimum_band=args.minimum_band,
    ),
    "rest": lambda args, store: patterns.rest_compliance(
        store, args.crew, args.from_date, args.to_date
    ),
    "rest-board": lambda args, store: patterns.rest_board(store, args.from_date, args.to_date),
    "pattern": lambda args, store: patterns.shift_pattern(
        store, args.crew, args.from_date, args.to_date
    ),
    "report-file": lambda args, store: reports.file_report(
        store,
        args.actor,
        reports.ReportDraft(
            crew_code=args.crew,
            source=args.source,
            severity=args.severity,
            reported_on=args.on_date,
            description=args.description,
            service_code=args.service,
            service_date=args.date,
            incident_id=args.incident,
        ),
    ).to_dict(),
    "reports": handlers.listed_kwargs(
        reports.list_reports,
        crew_code="crew",
        status=None,
        severity=None,
        source=None,
    ),
    "report-show": lambda args, store: reports.report_detail(store, args.reference),
    "report-triage": _report_transition("triaged"),
    "report-mitigating": _report_transition("mitigating"),
    "report-close": _report_transition("closed"),
    "report-withdraw": _report_transition("withdrawn"),
    "mitigation-add": lambda args, store: reports.add_mitigation(
        store,
        args.actor,
        args.reference,
        reports.MitigationDraft(
            kind=args.kind, title=args.title, owner=args.owner, due_on=args.due
        ),
    ).to_dict(),
    "mitigations": handlers.listed_kwargs(
        reports.list_mitigations, report_reference="report", status=None, kind=None
    ),
    "mitigation-start": _mitigation_transition("in_progress"),
    "mitigation-done": _mitigation_transition("done"),
    "mitigation-cancel": _mitigation_transition("cancelled"),
    "overdue": lambda args, store: reports.overdue_mitigations(store, args.on_date),
    "case-open": lambda args, store: crew_welfare.open_case(
        store,
        args.actor,
        crew_welfare.CaseDraft(
            crew_code=args.crew,
            trigger_kind=args.trigger,
            opened_on=args.on_date,
            coordinator=args.coordinator,
            incident_id=args.incident,
            spad_reference=args.spad,
        ),
    ).to_dict(),
    "cases": handlers.listed_kwargs(
        crew_welfare.list_cases, crew_code="crew", status=None, trigger_kind="trigger"
    ),
    "case-show": lambda args, store: crew_welfare.case_detail(store, args.reference),
    "case-support": lambda args, store: crew_welfare.transition_case(
        store, args.actor, args.reference, "supporting"
    ).to_dict(),
    "case-return": lambda args, store: crew_welfare.transition_case(
        store,
        args.actor,
        args.reference,
        "returned",
        return_to_work_on=args.date,
        phased_return_days=args.phased_days or 0,
    ).to_dict(),
    "case-close": lambda args, store: crew_welfare.transition_case(
        store, args.actor, args.reference, "closed", note=args.note or ""
    ).to_dict(),
    "check-schedule": lambda args, store: crew_welfare.schedule_check(
        store,
        args.actor,
        crew_welfare.CheckDraft(
            crew_code=args.crew,
            kind=args.kind,
            due_on=args.due,
            support_case_reference=args.case,
            incident_id=args.incident,
            spad_reference=args.spad,
        ),
    ).to_dict(),
    "checks": handlers.listed_kwargs(
        crew_welfare.list_checks, crew_code="crew", status=None, kind=None
    ),
    "check-complete": _check_transition("completed"),
    "check-missed": _check_transition("missed"),
    "check-cancel": _check_transition("cancelled"),
    "board": lambda args, store: crew_welfare.welfare_board(store, args.on_date),
    "assess": lambda args, store: competence.record_assessment(
        store,
        args.actor,
        competence.AssessmentDraft(
            crew_code=args.crew,
            kind=args.kind,
            assessed_on=args.on_date,
            valid_days=args.valid_days,
            assessor=args.assessor,
            result=args.result,
            subject=args.subject or "",
            score_percent=args.score,
            certification_id=args.certificate,
            note=args.note or "",
        ),
    ).to_dict(),
    "assessments": handlers.listed_kwargs(
        competence.list_assessments,
        crew_code="crew",
        kind=None,
        status=None,
        result=None,
    ),
    "assessment-revoke": lambda args, store: competence.revoke_assessment(
        store, args.actor, args.reference, reason=args.reason
    ).to_dict(),
    "currency": lambda args, store: competence.member_currency(
        store, args.crew, on_date=args.on_date
    ),
    "knowledge": lambda args, store: competence.knowledge_currency(
        store, args.crew, on_date=args.on_date
    ),
    "medical": lambda args, store: competence.medical_board(store, on_date=args.on_date),
    "reassessment": lambda args, store: competence.reassessment_due(
        store, on_date=args.on_date, within_days=args.within_days or 90
    ),
    "digest": lambda args, store: analytics.digest(
        store, args.from_date, args.to_date, on_date=args.on_date
    ),
    "trend": lambda args, store: analytics.trend(store, args.from_date, args.to_date),
    "export": lambda args, store: analytics.export_csv(store, args.kind),
    "snapshot": lambda _args, store: analytics.snapshot(store),
    **handlers.reference_commands(reference.serving),
}
