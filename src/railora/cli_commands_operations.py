"""Operations dispatch: possession and incident handlers.

Split from :mod:`railora.cli_commands` at the operations seam -- the
groups that close track and record what went wrong on it -- so each
dispatch file stays readable whole. Handlers remain one expression
each -- translation only.
"""

from __future__ import annotations

import argparse
from typing import TypedDict

from railora import (
    compensation,
    incident_reviews,
    incidents,
    possession_costs,
    possession_reports,
    possessions,
    safety,
    safety_actions,
    safety_assessments,
)
from railora.cli_commands_assets import ASSET_COMMANDS
from railora.cli_commands_complaints import COMPLAINT_COMMANDS
from railora.cli_commands_crossings import (
    CROSSING_ANALYTICS_COMMANDS,
    CROSSING_COMMANDS,
    CROSSING_CONTEXT_COMMANDS,
    CROSSING_FINANCE_COMMANDS,
    CROSSING_REFERENCE_COMMANDS,
    CROSSING_SIGNAL_COMMANDS,
)
from railora.cli_commands_depot import DEPOT_COMMANDS
from railora.cli_commands_energy import ENERGY_COMMANDS
from railora.cli_commands_signalling import SIGNAL_COMMANDS
from railora.cli_commands_weather import WEATHER_COMMANDS
from railora.cli_handlers import (
    Handler,
    category_kwargs,
    clock_window,
    dicts,
    listed,
    parse_weekdays,
    residual_kwargs,
    transitions,
)
from railora.values import parse_milli, parse_money_cents


def _milli(args: argparse.Namespace, attr: str, field: str) -> int:
    """One decimal quantity option as integer milli-units."""
    return parse_milli(getattr(args, attr), field=field)


class CategoryAmount(TypedDict):
    """The category/amount pair possession cost commands share."""

    category: str
    amount_cents: int


def _category_amount(args: argparse.Namespace) -> CategoryAmount:
    return {
        "category": args.category,
        "amount_cents": parse_money_cents(args.amount, field="amount"),
    }


def _possession_transition(target: str) -> Handler:
    return lambda a, s: possessions.transition_possession(s, a.actor, a.id, target).to_dict()


OPERATIONS_COMMANDS: dict[str, dict[str, Handler]] = {
    "possession": {
        "propose": lambda a, s: possessions.propose_possession(
            s,
            a.actor,
            a.from_code,
            a.to_code,
            a.date,
            **clock_window(a),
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
            **_category_amount(a),
        ).to_dict(),
        "cost-approve": lambda a, s: possession_costs.approve_estimate(s, a.actor, a.id).to_dict(),
        "cost-record": lambda a, s: possession_costs.record_cost(
            s,
            a.actor,
            a.id,
            **_category_amount(a),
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
            **clock_window(a),
            reason=a.reason,
        ),
    },
    "incident": {
        "report": lambda a, s: incidents.report_incident(
            s,
            a.actor,
            a.service,
            a.date,
            delay_min=a.delay_min,
            **category_kwargs(a),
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
            owner=a.owner,
            **residual_kwargs(a),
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
            **residual_kwargs(a),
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
            possession_id=a.possession,
            description=a.description,
            **residual_kwargs(a),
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
    "complaint": COMPLAINT_COMMANDS,
    "energy": ENERGY_COMMANDS,
    "depot": DEPOT_COMMANDS,
    "asset": ASSET_COMMANDS,
    "signal": SIGNAL_COMMANDS,
    "weather": WEATHER_COMMANDS,
    "crossing": CROSSING_COMMANDS,
    "crossing-analytics": CROSSING_ANALYTICS_COMMANDS,
    "crossing-context": CROSSING_CONTEXT_COMMANDS,
    "crossing-reference": CROSSING_REFERENCE_COMMANDS,
    "crossing-signals": CROSSING_SIGNAL_COMMANDS,
    "crossing-finance": CROSSING_FINANCE_COMMANDS,
}
