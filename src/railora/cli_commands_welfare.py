"""Welfare command dispatch: fatigue risk to competence currency."""

from __future__ import annotations

import argparse

import railora.competence as competence
import railora.crew_welfare as crew_welfare
import railora.fatigue_patterns as patterns
import railora.fatigue_reports as reports
import railora.fatigue_risk as risk
import railora.welfare_reference as reference
import railora.welfare_reports as analytics
from railora import cli_handlers as handlers
from railora.store import Store


def _check_transition(target: str) -> handlers.Handler:
    return lambda args, store: crew_welfare.transition_check(
        store,
        args.actor,
        args.reference,
        target,
        outcome=getattr(args, "outcome", None),
        on_date=args.on_date,
        note=args.note,
    ).to_dict()


def _file_report(args: argparse.Namespace, store: Store) -> object:
    draft = reports.ReportDraft(
        args.crew,
        args.source,
        args.severity,
        args.on_date,
        args.description,
        service_code=args.service,
        service_date=args.date,
        incident_id=args.incident,
    )
    return reports.file_report(store, args.actor, draft).to_dict()


def _open_case(args: argparse.Namespace, store: Store) -> object:
    draft = crew_welfare.CaseDraft(
        args.crew,
        args.trigger,
        args.on_date,
        args.coordinator,
        incident_id=args.incident,
        spad_reference=args.spad,
    )
    return crew_welfare.open_case(store, args.actor, draft).to_dict()


def _schedule_check(args: argparse.Namespace, store: Store) -> object:
    draft = crew_welfare.CheckDraft(
        args.crew,
        args.kind,
        args.due,
        support_case_reference=args.case,
        incident_id=args.incident,
        spad_reference=args.spad,
    )
    return crew_welfare.schedule_check(store, args.actor, draft).to_dict()


def _assess(args: argparse.Namespace, store: Store) -> object:
    draft = competence.AssessmentDraft(
        args.crew,
        args.kind,
        args.on_date,
        args.valid_days,
        args.assessor,
        args.result,
        subject=args.subject or "",
        score_percent=args.score,
        certification_id=args.certificate,
        note=args.note,
    )
    return competence.record_assessment(store, args.actor, draft).to_dict()


WELFARE_COMMANDS: dict[str, handlers.Handler] = {
    "risk": handlers.call(risk.member_risk, "crew", "from_date", "to_date"),
    "risk-board": handlers.call(
        risk.risk_board, "from_date", "to_date", role=None, minimum_band="minimum_band"
    ),
    "rest": handlers.call(patterns.rest_compliance, "crew", "from_date", "to_date"),
    "rest-board": handlers.call(patterns.rest_board, "from_date", "to_date"),
    "pattern": handlers.call(patterns.shift_pattern, "crew", "from_date", "to_date"),
    "report-file": _file_report,
    "reports": handlers.listed_kwargs(
        reports.list_reports, crew_code="crew", status=None, severity=None, source=None
    ),
    "report-show": handlers.by_reference(reports.report_detail),
    "report-triage": handlers.transition_handler(
        reports.transition_report, "triaged", note=True
    ),
    "report-mitigating": handlers.transition_handler(
        reports.transition_report, "mitigating", note=True
    ),
    "report-close": handlers.transition_handler(
        reports.transition_report, "closed", note=True
    ),
    "report-withdraw": handlers.transition_handler(
        reports.transition_report, "withdrawn", note=True
    ),
    "mitigation-add": lambda args, store: reports.add_mitigation(
        store,
        args.actor,
        args.reference,
        reports.MitigationDraft(args.kind, args.title, args.owner, args.due),
    ).to_dict(),
    "mitigations": handlers.listed_kwargs(
        reports.list_mitigations, report_reference="report", status=None, kind=None
    ),
    "mitigation-start": handlers.transition_handler(
        reports.transition_mitigation, "in_progress", evidence=True
    ),
    "mitigation-done": handlers.transition_handler(
        reports.transition_mitigation, "done", evidence=True
    ),
    "mitigation-cancel": handlers.transition_handler(
        reports.transition_mitigation, "cancelled", evidence=True
    ),
    "overdue": handlers.call(reports.overdue_mitigations, "on_date"),
    "case-open": _open_case,
    "cases": handlers.listed_kwargs(
        crew_welfare.list_cases, crew_code="crew", status=None, trigger_kind="trigger"
    ),
    "case-show": handlers.by_reference(crew_welfare.case_detail),
    "case-support": lambda args, store: crew_welfare.transition_support_case(
        store, args.actor, args.reference, "supporting"
    ).to_dict(),
    "case-return": lambda args, store: crew_welfare.transition_support_case(
        store,
        args.actor,
        args.reference,
        "returned",
        return_to_work_on=args.date,
        phased_return_days=args.phased_days or 0,
    ).to_dict(),
    "case-close": lambda args, store: crew_welfare.transition_support_case(
        store, args.actor, args.reference, "closed", note=args.note
    ).to_dict(),
    "check-schedule": _schedule_check,
    "checks": handlers.listed_kwargs(
        crew_welfare.list_checks, crew_code="crew", status=None, kind=None
    ),
    "check-complete": _check_transition("completed"),
    "check-missed": _check_transition("missed"),
    "check-cancel": _check_transition("cancelled"),
    "board": handlers.call(crew_welfare.welfare_board, "on_date"),
    "assess": _assess,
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
    "currency": handlers.call(competence.member_currency, "crew", on_date=None),
    "knowledge": handlers.call(competence.knowledge_currency, "crew", on_date=None),
    "medical": handlers.dated_board(competence.medical_board),
    "reassessment": lambda args, store: competence.reassessment_due(
        store, on_date=args.on_date, within_days=args.within_days or 90
    ),
    **handlers.analytics_commands(analytics, reference.serving),
}
