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
    call,
    category_kwargs,
    clock_window,
    dicts,
    listed_kwargs,
    parse_weekdays,
    presented,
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
    return lambda a, s: possessions.transition_possession(
        s, a.actor, a.id, target
    ).to_dict()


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
        "show": presented(possessions.get_possession, "id"),
        "conflicts": lambda a, s: possessions.possession_conflicts(
            s, possessions.get_possession(s, a.id)
        ),
        "list": listed_kwargs(
            possessions.list_possessions, possession_date="date", status=None
        ),
        "impact": call(possession_reports.possession_impact, "id"),
        "cost-estimate": lambda a, s: possession_costs.add_estimate(
            s,
            a.actor,
            a.id,
            **_category_amount(a),
        ).to_dict(),
        "cost-approve": presented(possession_costs.approve_estimate, "actor", "id"),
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
        "cost-summary": call(possession_costs.cost_summary, "id"),
        "cost-report": call(possession_costs.cost_report, "from_date", "to_date"),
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
            lambda a, s, target: incidents.transition_incident(
                s, a.actor, a.id, target
            ).to_dict(),
            (("investigate", "investigating"), ("resolve", "resolved")),
        ),
        "show": presented(incidents.get_incident, "id"),
        "propagation": lambda a, s: incidents.delay_propagation(
            s, incidents.get_incident(s, a.id)
        ),
        "action-add": presented(
            incidents.add_action, "actor", "id", title=None, owner=None, due_date="due"
        ),
        "actions": lambda a, s: dicts(incidents.list_actions(s, a.id, status=a.status)),
        **transitions(
            lambda a, s, target: incidents.transition_action(
                s, a.actor, a.id, target
            ).to_dict(),
            (("action-done", "done"), ("action-cancel", "cancelled")),
        ),
        "overdue": call(incidents.overdue_actions, "on_date"),
        "summary": call(incidents.incident_summary, "from_date", "to_date"),
        "review-open": presented(incident_reviews.open_review, "actor", "id"),
        "review-findings": presented(
            incident_reviews.record_findings,
            "actor",
            "id",
            root_cause_category=None,
            root_cause=None,
            contributing_factors=None,
            lessons=None,
        ),
        "review-submit": presented(incident_reviews.submit_review, "actor", "id"),
        "review-show": presented(incident_reviews.get_review, "id"),
        "review-decide": lambda a, s: incident_reviews.decide_review(
            s, a.actor, a.id, decision=a.decision, note=a.note or ""
        ).to_dict(),
        "review-list": lambda a, s: dicts(
            incident_reviews.list_reviews(
                s, status=a.status, root_cause_category=a.root_cause_category
            )
        ),
        "review-queue": call(incident_reviews.review_queue),
        "recurrence": call(incident_reviews.recurrence_report, "from_date", "to_date"),
        "claim-file": presented(compensation.file_claim, "actor", "id", "reference"),
        "claim-list": lambda a, s: dicts(
            compensation.list_claims(s, incident_id=a.incident, status=a.status)
        ),
        **transitions(
            lambda a, s, target: compensation.transition_claim(
                s, a.actor, a.id, target, note=a.note or ""
            ).to_dict(),
            (
                ("claim-approve", "approved"),
                ("claim-reject", "rejected"),
                ("claim-pay", "paid"),
            ),
        ),
        "claim-report": call(compensation.compensation_report, "from_date", "to_date"),
        "list": listed_kwargs(
            incidents.list_incidents, status=None, service_code="service"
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
        "hazard-list": call(
            safety.list_hazards,
            on_date=None,
            status=None,
            scope=None,
            category=None,
            station_code="station",
        ),
        "hazard-show": presented(safety.get_hazard, "reference"),
        "hazard-mitigate": lambda a, s: safety.mitigate_hazard(
            s,
            a.actor,
            a.reference,
            **residual_kwargs(a),
        ).to_dict(),
        "hazard-review": presented(
            safety.review_hazard,
            "actor",
            "reference",
            on_date=None,
            next_review_on="next_review",
        ),
        "hazard-close": presented(safety.close_hazard, "actor", "reference"),
        "hazard-reopen": presented(
            safety.reopen_hazard, "actor", "reference", review_due_on="review_due"
        ),
        "action-add": presented(
            safety_actions.add_action,
            "actor",
            title=None,
            owner=None,
            due_on="due",
            hazard_reference="hazard",
            incident_id="incident",
            review_id="review",
        ),
        "action-list": listed_kwargs(
            safety_actions.list_actions,
            status=None,
            hazard_reference="hazard",
            owner=None,
        ),
        **transitions(
            lambda a, s, target: safety_actions.transition_action(
                s, a.actor, a.reference, target
            ).to_dict(),
            (("action-done", "done"), ("action-cancel", "cancelled")),
        ),
        "overdue": call(safety_actions.overdue_actions, "on_date"),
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
        "assessment-submit": presented(
            safety_assessments.submit_assessment, "actor", "reference"
        ),
        "assessment-show": presented(safety_assessments.get_assessment, "reference"),
        "assessment-decide": lambda a, s: safety_assessments.decide_assessment(
            s, a.actor, a.reference, decision=a.decision, note=a.note or ""
        ).to_dict(),
        "assessment-list": listed_kwargs(
            safety_assessments.list_assessments,
            status=None,
            kind=None,
            possession_id="possession",
        ),
        "report": call(
            safety_assessments.performance_report, "from_date", "to_date", on_date=None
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
