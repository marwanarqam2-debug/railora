"""Operations dispatch: possession and incident handlers.

Split from :mod:`railora.cli_commands` at the operations seam -- the
groups that close track and record what went wrong on it -- so each
dispatch file stays readable whole. Handlers remain one expression
each -- translation only.
"""

from __future__ import annotations

import argparse

from railora import compensation, incident_reviews, incidents, possession_costs, possessions
from railora.cli_handlers import Handler, dicts, listed, parse_weekdays
from railora.values import parse_clock, parse_money_cents


def _possession_window(args: argparse.Namespace) -> dict[str, int]:
    """Start/end clock options as minutes, shared by propose and series."""
    return {
        "start_min": parse_clock(args.start, field="start"),
        "end_min": parse_clock(args.end, field="end"),
    }


def _category_amount(args: argparse.Namespace) -> dict[str, object]:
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
        "impact": lambda a, s: possessions.possession_impact(s, a.id),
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
        **{
            name: (
                lambda target: (
                    lambda a, s: incidents.transition_incident(s, a.actor, a.id, target).to_dict()
                )
            )(status)
            for name, status in (("investigate", "investigating"), ("resolve", "resolved"))
        },
        "show": lambda a, s: incidents.get_incident(s, a.id).to_dict(),
        "propagation": lambda a, s: incidents.delay_propagation(s, incidents.get_incident(s, a.id)),
        "action-add": lambda a, s: incidents.add_action(
            s, a.actor, a.id, title=a.title, owner=a.owner, due_date=a.due
        ).to_dict(),
        "actions": lambda a, s: dicts(incidents.list_actions(s, a.id, status=a.status)),
        **{
            name: (
                lambda target: (
                    lambda a, s: incidents.transition_action(s, a.actor, a.id, target).to_dict()
                )
            )(status)
            for name, status in (("action-done", "done"), ("action-cancel", "cancelled"))
        },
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
        **{
            name: (
                lambda target: (
                    lambda a, s: compensation.transition_claim(
                        s, a.actor, a.id, target, note=a.note or ""
                    ).to_dict()
                )
            )(status)
            for name, status in (
                ("claim-approve", "approved"),
                ("claim-reject", "rejected"),
                ("claim-pay", "paid"),
            )
        },
        "claim-report": lambda a, s: compensation.compensation_report(s, a.from_date, a.to_date),
        "list": listed(
            lambda a, s: incidents.list_incidents(s, status=a.status, service_code=a.service)
        ),
    },
}
