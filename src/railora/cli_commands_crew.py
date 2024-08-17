"""Crew command dispatch: roster, coverage, payroll, certifications, rostering."""

from __future__ import annotations

from railora import (
    certifications,
    crew,
    crew_coverage,
    crew_reports,
    crew_roster,
    payroll,
    roster_swaps,
    rostering,
    timetable,
)
from railora.cli_handlers import Handler, call, dicts, presented
from railora.values import parse_money_cents

CREW_COMMANDS: dict[str, Handler] = {
    "add": presented(
        crew.add_member, "actor", "code", "name", role=None, home_station="home"
    ),
    "list": lambda a, s: dicts(crew.list_members(s, role=a.role)),
    "qualify": presented(crew.qualify, "actor", "code", "station"),
    "assign": lambda a, s: dicts(
        crew_roster.assign_crew(s, a.actor, a.service, a.date, a.crew)
    ),
    "readiness": lambda a, s: crew_reports.readiness(
        s, timetable.get_service(s, a.service, a.date)
    ),
    "unassign": lambda a, s: dicts(
        crew_roster.unassign_crew(s, a.actor, a.service, a.date, a.crew)
    ),
    "replace": lambda a, s: dicts(
        crew_roster.replace_crew(s, a.actor, a.service, a.date, a.old_crew, a.new_crew)
    ),
    "duties": call(crew_reports.duty_report, "code", "from_date", "to_date"),
    "unavailable-add": presented(
        crew.add_unavailability,
        "actor",
        "code",
        kind=None,
        from_date=None,
        to_date=None,
        reason=None,
    ),
    "unavailable-list": lambda a, s: dicts(
        crew.list_unavailability(s, crew_code=a.crew, status=a.status)
    ),
    "unavailable-cancel": presented(crew.cancel_unavailability, "actor", "id"),
    "coverage-gaps": call(crew_coverage.coverage_gaps, "from_date", "to_date"),
    "coverage-candidates": call(crew_coverage.candidates, "service", "date", "role"),
    "coverage-fill": call(
        crew_coverage.fill_gap, "actor", "service", "date", "role", crew_code="crew"
    ),
    "coverage-auto": call(crew_coverage.auto_fill, "actor", "from_date", "to_date"),
    "pay-rate-add": lambda a, s: payroll.add_rate(
        s,
        a.actor,
        a.role,
        hourly_cents=parse_money_cents(a.hourly, field="hourly"),
        overtime_percent=a.overtime_percent,
        effective_from=a.effective_from,
    ).to_dict(),
    "pay-rate-list": lambda a, s: dicts(payroll.list_rates(s, role=a.role)),
    "payslip-generate": presented(
        payroll.generate_payslip, "actor", "code", "from_date", "to_date"
    ),
    "payslip-show": call(payroll.payslip_detail, "id"),
    "payslip-list": lambda a, s: dicts(
        payroll.list_payslips(s, crew_code=a.crew, status=a.status)
    ),
    "payslip-approve": presented(payroll.approve_payslip, "actor", "id"),
    "payslip-pay": presented(payroll.pay_payslip, "actor", "id"),
    "payslip-void": presented(payroll.void_payslip, "actor", "id"),
    "payroll-report": call(payroll.payroll_report, "from_date", "to_date"),
    "cert-grant": presented(
        certifications.grant_certification,
        "actor",
        "code",
        "kind",
        issued_on=None,
        valid_days=None,
        issuer=None,
    ),
    "cert-renew": presented(
        certifications.renew_certification,
        "actor",
        "id",
        renewed_on=None,
        valid_days=None,
    ),
    "cert-revoke": presented(
        certifications.revoke_certification, "actor", "id", reason=None
    ),
    "cert-list": call(
        certifications.list_certifications, crew_code="crew", kind=None, on_date=None
    ),
    "cert-compliance": call(certifications.member_compliance, "code", on_date=None),
    "cert-gaps": call(certifications.compliance_gaps, on_date=None),
    "cert-horizon": call(certifications.expiry_horizon, on_date=None, within_days=None),
    "cert-report": call(certifications.certification_report, on_date=None),
    "cert-matrix": call(certifications.requirement_matrix, on_date=None),
    "roster-period-create": presented(
        rostering.create_period,
        "actor",
        "code",
        "name",
        starts_on=None,
        ends_on=None,
        require_certificates=None,
        max_duty_min=None,
        min_rest_min=None,
        weekly_cap_min=None,
        max_consecutive_days=None,
        max_night_duties=None,
    ),
    "roster-period-list": lambda a, s: dicts(
        rostering.list_periods(s, status=a.status)
    ),
    "roster-period-show": call(rostering.period_detail, "code"),
    "roster-period-publish": presented(rostering.publish_period, "actor", "code"),
    "roster-period-lock": presented(rostering.lock_period, "actor", "code"),
    "roster-template-create": presented(
        rostering.create_template, "actor", "code", "name", role=None, pattern=None
    ),
    "roster-template-list": lambda a, s: dicts(
        rostering.list_templates(s, role=a.role)
    ),
    "roster-template-assign": call(
        rostering.assign_template, "actor", "period", "template", "crew"
    ),
    "roster-template-adherence": call(rostering.template_adherence, "code"),
    "roster-check": call(roster_swaps.roster_check, "service", "date", "crew"),
    "swap-request": call(
        roster_swaps.request_swap,
        "actor",
        "service",
        "date",
        "from_crew",
        "to_crew",
        reason=None,
    ),
    "swap-list": call(roster_swaps.list_swaps, status=None, crew_code="crew"),
    "swap-approve": call(roster_swaps.approve_swap, "actor", "reference", note=None),
    "swap-reject": call(roster_swaps.reject_swap, "actor", "reference", note=None),
    "swap-cancel": call(roster_swaps.cancel_swap, "actor", "reference"),
    "fatigue-report": call(roster_swaps.fatigue_report, "from_date", "to_date"),
    "escalation-report": call(
        roster_swaps.escalation_report, "from_date", "to_date", on_date=None
    ),
}
