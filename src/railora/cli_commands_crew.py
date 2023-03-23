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
from railora.cli_handlers import Handler, dicts
from railora.values import parse_money_cents

CREW_COMMANDS: dict[str, Handler] = {
    "add": lambda a, s: crew.add_member(
        s, a.actor, a.code, a.name, role=a.role, home_station=a.home
    ).to_dict(),
    "list": lambda a, s: dicts(crew.list_members(s, role=a.role)),
    "qualify": lambda a, s: crew.qualify(s, a.actor, a.code, a.station).to_dict(),
    "assign": lambda a, s: dicts(crew_roster.assign_crew(s, a.actor, a.service, a.date, a.crew)),
    "readiness": lambda a, s: crew_reports.readiness(
        s, timetable.get_service(s, a.service, a.date)
    ),
    "unassign": lambda a, s: dicts(
        crew_roster.unassign_crew(s, a.actor, a.service, a.date, a.crew)
    ),
    "replace": lambda a, s: dicts(
        crew_roster.replace_crew(s, a.actor, a.service, a.date, a.old_crew, a.new_crew)
    ),
    "duties": lambda a, s: crew_reports.duty_report(s, a.code, a.from_date, a.to_date),
    "unavailable-add": lambda a, s: crew.add_unavailability(
        s,
        a.actor,
        a.code,
        kind=a.kind,
        from_date=a.from_date,
        to_date=a.to_date,
        reason=a.reason,
    ).to_dict(),
    "unavailable-list": lambda a, s: dicts(
        crew.list_unavailability(s, crew_code=a.crew, status=a.status)
    ),
    "unavailable-cancel": lambda a, s: crew.cancel_unavailability(s, a.actor, a.id).to_dict(),
    "coverage-gaps": lambda a, s: crew_coverage.coverage_gaps(s, a.from_date, a.to_date),
    "coverage-candidates": lambda a, s: crew_coverage.candidates(s, a.service, a.date, a.role),
    "coverage-fill": lambda a, s: crew_coverage.fill_gap(
        s, a.actor, a.service, a.date, a.role, crew_code=a.crew
    ),
    "coverage-auto": lambda a, s: crew_coverage.auto_fill(s, a.actor, a.from_date, a.to_date),
    "pay-rate-add": lambda a, s: payroll.add_rate(
        s,
        a.actor,
        a.role,
        hourly_cents=parse_money_cents(a.hourly, field="hourly"),
        overtime_percent=a.overtime_percent,
        effective_from=a.effective_from,
    ).to_dict(),
    "pay-rate-list": lambda a, s: dicts(payroll.list_rates(s, role=a.role)),
    "payslip-generate": lambda a, s: payroll.generate_payslip(
        s, a.actor, a.code, a.from_date, a.to_date
    ).to_dict(),
    "payslip-show": lambda a, s: payroll.payslip_detail(s, a.id),
    "payslip-list": lambda a, s: dicts(payroll.list_payslips(s, crew_code=a.crew, status=a.status)),
    "payslip-approve": lambda a, s: payroll.approve_payslip(s, a.actor, a.id).to_dict(),
    "payslip-pay": lambda a, s: payroll.pay_payslip(s, a.actor, a.id).to_dict(),
    "payslip-void": lambda a, s: payroll.void_payslip(s, a.actor, a.id).to_dict(),
    "payroll-report": lambda a, s: payroll.payroll_report(s, a.from_date, a.to_date),
    "cert-grant": lambda a, s: certifications.grant_certification(
        s,
        a.actor,
        a.code,
        a.kind,
        issued_on=a.issued_on,
        valid_days=a.valid_days,
        issuer=a.issuer,
    ).to_dict(),
    "cert-renew": lambda a, s: certifications.renew_certification(
        s, a.actor, a.id, renewed_on=a.renewed_on, valid_days=a.valid_days
    ).to_dict(),
    "cert-revoke": lambda a, s: certifications.revoke_certification(
        s, a.actor, a.id, reason=a.reason
    ).to_dict(),
    "cert-list": lambda a, s: certifications.list_certifications(
        s, crew_code=a.crew, kind=a.kind, on_date=a.on_date
    ),
    "cert-compliance": lambda a, s: certifications.member_compliance(s, a.code, on_date=a.on_date),
    "cert-gaps": lambda a, s: certifications.compliance_gaps(s, on_date=a.on_date),
    "cert-horizon": lambda a, s: certifications.expiry_horizon(
        s, on_date=a.on_date, within_days=a.within_days
    ),
    "cert-report": lambda a, s: certifications.certification_report(s, on_date=a.on_date),
    "cert-matrix": lambda a, s: certifications.requirement_matrix(s, on_date=a.on_date),
    "roster-period-create": lambda a, s: rostering.create_period(
        s,
        a.actor,
        a.code,
        a.name,
        starts_on=a.starts_on,
        ends_on=a.ends_on,
        require_certificates=a.require_certificates,
        max_duty_min=a.max_duty_min,
        min_rest_min=a.min_rest_min,
        weekly_cap_min=a.weekly_cap_min,
        max_consecutive_days=a.max_consecutive_days,
        max_night_duties=a.max_night_duties,
    ).to_dict(),
    "roster-period-list": lambda a, s: dicts(rostering.list_periods(s, status=a.status)),
    "roster-period-show": lambda a, s: rostering.period_detail(s, a.code),
    "roster-period-publish": lambda a, s: rostering.publish_period(s, a.actor, a.code).to_dict(),
    "roster-period-lock": lambda a, s: rostering.lock_period(s, a.actor, a.code).to_dict(),
    "roster-template-create": lambda a, s: rostering.create_template(
        s, a.actor, a.code, a.name, role=a.role, pattern=a.pattern
    ).to_dict(),
    "roster-template-list": lambda a, s: dicts(rostering.list_templates(s, role=a.role)),
    "roster-template-assign": lambda a, s: rostering.assign_template(
        s, a.actor, a.period, a.template, a.crew
    ),
    "roster-template-adherence": lambda a, s: rostering.template_adherence(s, a.code),
    "roster-check": lambda a, s: roster_swaps.roster_check(s, a.service, a.date, a.crew),
    "swap-request": lambda a, s: roster_swaps.request_swap(
        s, a.actor, a.service, a.date, a.from_crew, a.to_crew, reason=a.reason
    ),
    "swap-list": lambda a, s: roster_swaps.list_swaps(s, status=a.status, crew_code=a.crew),
    "swap-approve": lambda a, s: roster_swaps.approve_swap(s, a.actor, a.reference, note=a.note),
    "swap-reject": lambda a, s: roster_swaps.reject_swap(s, a.actor, a.reference, note=a.note),
    "swap-cancel": lambda a, s: roster_swaps.cancel_swap(s, a.actor, a.reference),
    "fatigue-report": lambda a, s: roster_swaps.fatigue_report(s, a.from_date, a.to_date),
    "escalation-report": lambda a, s: roster_swaps.escalation_report(
        s, a.from_date, a.to_date, on_date=a.on_date
    ),
}
