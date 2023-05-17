"""Operations dispatch: possession and incident handlers.

Split from :mod:`railora.cli_commands` at the operations seam -- the
groups that close track and record what went wrong on it -- so each
dispatch file stays readable whole. Handlers remain one expression
each -- translation only.
"""

from __future__ import annotations

import argparse

from railora import (
    compensation,
    complaint_notes,
    complaint_recovery,
    complaint_reports,
    complaints,
    depot_reports,
    depots,
    incident_reviews,
    incidents,
    possession_costs,
    possession_reports,
    possessions,
    safety,
    safety_actions,
    safety_assessments,
    shunt_moves,
    stabling,
)
from railora.cli_commands_energy import ENERGY_COMMANDS
from railora.cli_handlers import Handler, dicts, listed, parse_weekdays, transitions
from railora.values import parse_clock, parse_milli, parse_money_cents


def _possession_window(args: argparse.Namespace) -> dict[str, int]:
    """Start/end clock options as minutes, shared by propose and series."""
    return {
        "start_min": parse_clock(args.start, field="start"),
        "end_min": parse_clock(args.end, field="end"),
    }


def _milli(args: argparse.Namespace, attr: str, field: str) -> int:
    """One decimal quantity option as integer milli-units."""
    return parse_milli(getattr(args, attr), field=field)


def _category_amount(args: argparse.Namespace) -> dict[str, object]:
    return {
        "category": args.category,
        "amount_cents": parse_money_cents(args.amount, field="amount"),
    }


def _dated_reference(fn: object) -> Handler:
    """Handler for complaint leaves taking a reference and an --on date."""
    return lambda a, s: fn(s, a.actor, a.reference, on_date=a.on_date).to_dict()  # type: ignore[operator]


def _possession_transition(target: str) -> Handler:
    return lambda a, s: possessions.transition_possession(s, a.actor, a.id, target).to_dict()


def _planned_out(args: argparse.Namespace) -> dict[str, object]:
    return {
        "planned_out_on": args.planned_out_on,
        "planned_out_min": (
            parse_clock(args.planned_out_at, field="planned-out-at")
            if args.planned_out_at
            else None
        ),
    }


def _shunt_transition(target: str) -> Handler:
    return lambda a, s: shunt_moves.transition_move(s, a.actor, a.reference, target).to_dict()


OPERATIONS_COMMANDS: dict[str, dict[str, Handler]] = {
    "possession": {
        "propose": lambda a, s: possessions.propose_possession(
            s,
            a.actor,
            a.from_code,
            a.to_code,
            a.date,
            **_possession_window(a),
            reason=a.reason,
        ).to_dict(),
        "approve": _possession_transition("approved"),
        "activate": _possession_transition("active"),
        "complete": _possession_transition("completed"),
        "cancel": _possession_transition("cancelled"),
        "show": lambda a, s: possessions.get_possession(s, a.id).to_dict(),
        "conflicts": lambda a, s: possessions.possession_conflicts(
            s, possessions.get_possession(s, a.id)
        ),
        "list": listed(
            lambda a, s: possessions.list_possessions(s, possession_date=a.date, status=a.status)
        ),
        "impact": lambda a, s: possession_reports.possession_impact(s, a.id),
        "cost-estimate": lambda a, s: possession_costs.add_estimate(
            s,
            a.actor,
            a.id,
            **_category_amount(a),  # type: ignore[arg-type]
        ).to_dict(),
        "cost-approve": lambda a, s: possession_costs.approve_estimate(s, a.actor, a.id).to_dict(),
        "cost-record": lambda a, s: possession_costs.record_cost(
            s,
            a.actor,
            a.id,
            **_category_amount(a),  # type: ignore[arg-type]
            description=a.description,
            on_date=a.on_date,
        ).to_dict(),
        "cost-list": lambda a, s: {
            "estimates": dicts(possession_costs.list_estimates(s, a.id)),
            "entries": dicts(possession_costs.list_entries(s, a.id)),
        },
        "cost-summary": lambda a, s: possession_costs.cost_summary(s, a.id),
        "cost-report": lambda a, s: possession_costs.cost_report(s, a.from_date, a.to_date),
        "propose-series": lambda a, s: possessions.propose_series(
            s,
            a.actor,
            a.from_code,
            a.to_code,
            start_date=a.start_date,
            end_date=a.end_date,
            weekdays=parse_weekdays(a.weekdays),
            **_possession_window(a),
            reason=a.reason,
        ),
    },
    "incident": {
        "report": lambda a, s: incidents.report_incident(
            s,
            a.actor,
            a.service,
            a.date,
            category=a.category,
            severity=a.severity,
            delay_min=a.delay_min,
            description=a.description,
            at_station=a.at_station,
        ).to_dict(),
        **transitions(
            lambda a, s, target: incidents.transition_incident(s, a.actor, a.id, target).to_dict(),
            (("investigate", "investigating"), ("resolve", "resolved")),
        ),
        "show": lambda a, s: incidents.get_incident(s, a.id).to_dict(),
        "propagation": lambda a, s: incidents.delay_propagation(s, incidents.get_incident(s, a.id)),
        "action-add": lambda a, s: incidents.add_action(
            s, a.actor, a.id, title=a.title, owner=a.owner, due_date=a.due
        ).to_dict(),
        "actions": lambda a, s: dicts(incidents.list_actions(s, a.id, status=a.status)),
        **transitions(
            lambda a, s, target: incidents.transition_action(s, a.actor, a.id, target).to_dict(),
            (("action-done", "done"), ("action-cancel", "cancelled")),
        ),
        "overdue": lambda a, s: incidents.overdue_actions(s, a.on_date),
        "summary": lambda a, s: incidents.incident_summary(s, a.from_date, a.to_date),
        "review-open": lambda a, s: incident_reviews.open_review(s, a.actor, a.id).to_dict(),
        "review-findings": lambda a, s: incident_reviews.record_findings(
            s,
            a.actor,
            a.id,
            root_cause_category=a.root_cause_category,
            root_cause=a.root_cause,
            contributing_factors=a.contributing_factors,
            lessons=a.lessons,
        ).to_dict(),
        "review-submit": lambda a, s: incident_reviews.submit_review(s, a.actor, a.id).to_dict(),
        "review-show": lambda a, s: incident_reviews.get_review(s, a.id).to_dict(),
        "review-decide": lambda a, s: incident_reviews.decide_review(
            s, a.actor, a.id, decision=a.decision, note=a.note or ""
        ).to_dict(),
        "review-list": lambda a, s: dicts(
            incident_reviews.list_reviews(
                s, status=a.status, root_cause_category=a.root_cause_category
            )
        ),
        "review-queue": lambda _a, s: incident_reviews.review_queue(s),
        "recurrence": lambda a, s: incident_reviews.recurrence_report(s, a.from_date, a.to_date),
        "claim-file": lambda a, s: compensation.file_claim(s, a.actor, a.id, a.reference).to_dict(),
        "claim-list": lambda a, s: dicts(
            compensation.list_claims(s, incident_id=a.incident, status=a.status)
        ),
        **transitions(
            lambda a, s, target: compensation.transition_claim(
                s, a.actor, a.id, target, note=a.note or ""
            ).to_dict(),
            (("claim-approve", "approved"), ("claim-reject", "rejected"), ("claim-pay", "paid")),
        ),
        "claim-report": lambda a, s: compensation.compensation_report(s, a.from_date, a.to_date),
        "list": listed(
            lambda a, s: incidents.list_incidents(s, status=a.status, service_code=a.service)
        ),
    },
    "safety": {
        "hazard-add": lambda a, s: safety.register_hazard(
            s,
            a.actor,
            title=a.title,
            category=a.category,
            scope=a.scope,
            station_code=a.station,
            section_from=a.section_from,
            section_to=a.section_to,
            likelihood=a.likelihood,
            severity=a.severity,
            controls=a.controls,
            residual_likelihood=a.residual_likelihood,
            residual_severity=a.residual_severity,
            owner=a.owner,
            review_due_on=a.review_due,
        ).to_dict(),
        "hazard-list": lambda a, s: safety.list_hazards(
            s,
            on_date=a.on_date,
            status=a.status,
            scope=a.scope,
            category=a.category,
            station_code=a.station,
        ),
        "hazard-show": lambda a, s: safety.get_hazard(s, a.reference).to_dict(),
        "hazard-mitigate": lambda a, s: safety.mitigate_hazard(
            s,
            a.actor,
            a.reference,
            controls=a.controls,
            residual_likelihood=a.residual_likelihood,
            residual_severity=a.residual_severity,
        ).to_dict(),
        "hazard-review": lambda a, s: safety.review_hazard(
            s, a.actor, a.reference, on_date=a.on_date, next_review_on=a.next_review
        ).to_dict(),
        "hazard-close": lambda a, s: safety.close_hazard(s, a.actor, a.reference).to_dict(),
        "hazard-reopen": lambda a, s: safety.reopen_hazard(
            s, a.actor, a.reference, review_due_on=a.review_due
        ).to_dict(),
        "action-add": lambda a, s: safety_actions.add_action(
            s,
            a.actor,
            title=a.title,
            owner=a.owner,
            due_on=a.due,
            hazard_reference=a.hazard,
            incident_id=a.incident,
            review_id=a.review,
        ).to_dict(),
        "action-list": listed(
            lambda a, s: safety_actions.list_actions(
                s, status=a.status, hazard_reference=a.hazard, owner=a.owner
            )
        ),
        **transitions(
            lambda a, s, target: safety_actions.transition_action(
                s, a.actor, a.reference, target
            ).to_dict(),
            (("action-done", "done"), ("action-cancel", "cancelled")),
        ),
        "overdue": lambda a, s: safety_actions.overdue_actions(s, a.on_date),
        "assessment-create": lambda a, s: safety_assessments.create_assessment(
            s,
            a.actor,
            kind=a.kind,
            title=a.title,
            hazard_references=tuple(a.hazard),
            residual_likelihood=a.residual_likelihood,
            residual_severity=a.residual_severity,
            possession_id=a.possession,
            description=a.description,
            controls=a.controls,
        ).to_dict(),
        "assessment-submit": lambda a, s: safety_assessments.submit_assessment(
            s, a.actor, a.reference
        ).to_dict(),
        "assessment-show": lambda a, s: safety_assessments.get_assessment(s, a.reference).to_dict(),
        "assessment-decide": lambda a, s: safety_assessments.decide_assessment(
            s, a.actor, a.reference, decision=a.decision, note=a.note or ""
        ).to_dict(),
        "assessment-list": listed(
            lambda a, s: safety_assessments.list_assessments(
                s, status=a.status, kind=a.kind, possession_id=a.possession
            )
        ),
        "report": lambda a, s: safety_assessments.performance_report(
            s, a.from_date, a.to_date, on_date=a.on_date
        ),
    },
    "complaint": {
        "file": lambda a, s: complaints.file_complaint(
            s,
            a.actor,
            channel=a.channel,
            category=a.category,
            severity=a.severity,
            complainant_name=a.name,
            complainant_contact=a.contact,
            summary=a.summary,
            filed_on=a.on_date,
            detail=a.detail or "",
            ticket_reference=a.ticket,
            service_code=a.service,
            service_date=a.date,
            station_code=a.station,
            incident_id=a.incident,
            loyalty_member_code=a.member,
        ).to_dict(),
        "show": lambda a, s: complaint_notes.complaint_detail(s, a.reference),
        "notes": lambda a, s: dicts(complaint_notes.list_notes(s, a.reference)),
        "list": listed(
            lambda a, s: complaints.list_complaints(
                s,
                status=a.status,
                category=a.category,
                station_code=a.station,
                assigned_to=a.assignee,
                severity=a.severity,
            )
        ),
        "triage": lambda a, s: complaints.triage_complaint(
            s, a.actor, a.reference, assigned_to=a.assign, on_date=a.on_date, severity=a.severity
        ).to_dict(),
        "investigate": _dated_reference(complaints.investigate_complaint),
        "note": lambda a, s: complaint_notes.add_note(
            s, a.actor, a.reference, note=a.note, on_date=a.on_date, kind=a.kind
        ).to_dict(),
        "resolve": lambda a, s: complaint_recovery.resolve_complaint(
            s,
            a.actor,
            a.reference,
            outcome=a.outcome,
            on_date=a.on_date,
            amount_cents=parse_money_cents(a.amount, field="amount"),
            note=a.note or "",
            root_cause_category=a.root_cause_category,
            root_cause=a.root_cause or "",
        ).to_dict(),
        "close": _dated_reference(complaint_recovery.close_complaint),
        "reopen": lambda a, s: complaint_recovery.reopen_complaint(
            s, a.actor, a.reference, on_date=a.on_date, reason=a.reason
        ).to_dict(),
        "escalate": lambda a, s: complaint_recovery.escalate_overdue(s, a.actor, on_date=a.on_date),
        "sla": lambda a, s: complaint_recovery.sla_board(s, on_date=a.on_date),
        "report": lambda a, s: complaint_reports.complaints_report(s, a.from_date, a.to_date),
    },
    "energy": ENERGY_COMMANDS,
    "depot": {
        "add": lambda a, s: depots.add_depot(
            s, a.actor, a.code, station_code=a.station, name=a.name
        ).to_dict(),
        "list": listed(lambda a, s: depots.list_depots(s, status=a.status, station_code=a.station)),
        "show": lambda a, s: {
            **depots.get_depot(s, a.code).to_dict(),
            "roads": dicts(depots.list_roads(s, a.code)),
        },
        "close": lambda a, s: depots.close_depot(s, a.actor, a.code).to_dict(),
        "road-add": lambda a, s: depots.add_road(
            s,
            a.actor,
            a.depot,
            a.code,
            kind=a.kind,
            length_m=a.length_m,
            road_electrified=a.electrified,
        ).to_dict(),
        "road-list": listed(lambda a, s: depots.list_roads(s, a.depot, status=a.status)),
        "road-close": lambda a, s: depots.set_road_status(
            s, a.actor, a.depot, a.code, "closed"
        ).to_dict(),
        "road-open": lambda a, s: depots.set_road_status(
            s, a.actor, a.depot, a.code, "open"
        ).to_dict(),
        "stable": lambda a, s: stabling.stable_unit(
            s,
            a.actor,
            a.depot,
            a.road,
            a.unit,
            starts_on=a.on_date,
            starts_min=parse_clock(a.at, field="at"),
            arrival_code=a.service,
            arrival_date=a.date,
            **_planned_out(a),  # type: ignore[arg-type]
        ).to_dict(),
        "stable-formation": listed(
            lambda a, s: stabling.stable_formation(
                s,
                a.actor,
                a.depot,
                a.road,
                a.service,
                a.date,
                starts_min=parse_clock(a.at, field="at"),
                formation_out_on=a.planned_out_on,
                formation_out_min=(
                    parse_clock(a.planned_out_at, field="planned-out-at")
                    if a.planned_out_at
                    else None
                ),
            )
        ),
        "depart": lambda a, s: stabling.depart_unit(
            s,
            a.actor,
            a.reference,
            departed_on=a.on_date,
            departed_min=parse_clock(a.at, field="at"),
            departure_code=a.service,
            departure_date=a.date,
        ).to_dict(),
        "depart-formation": listed(
            lambda a, s: stabling.depart_formation(
                s,
                a.actor,
                a.depot,
                a.service,
                a.date,
                departed_min=parse_clock(a.at, field="at"),
            )
        ),
        "stabling-list": listed(
            lambda a, s: stabling.list_stabling(
                s, depot=a.depot, road=a.road, unit=a.unit, stabling_status=a.status
            )
        ),
        "shunt-plan": lambda a, s: shunt_moves.plan_move(
            s,
            a.actor,
            a.depot,
            a.unit,
            from_road=a.from_road,
            to_road=a.to_road,
            move_date=a.on_date,
            starts_min=parse_clock(a.start, field="start"),
            ends_min=parse_clock(a.end, field="end"),
            driver_code=a.driver,
            shunter_code=a.shunter,
            reason=a.reason or "",
        ).to_dict(),
        "shunt-list": listed(
            lambda a, s: shunt_moves.list_moves(
                s, depot=a.depot, move_status=a.status, move_on=a.on_date, unit=a.unit
            )
        ),
        "shunt-authorise": _shunt_transition("authorised"),
        "shunt-complete": _shunt_transition("completed"),
        "shunt-cancel": _shunt_transition("cancelled"),
        "report": lambda a, s: depot_reports.stabling_report(s, depot=a.depot, on=a.on_date),
    },
}
