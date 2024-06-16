"""Performance command dispatch: measures to regulatory packs."""

from __future__ import annotations

import argparse

import railora.delay_attribution as attribution
import railora.performance_compensation as compensation_linkage
import railora.performance_digest as digest
import railora.performance_plans as plans
import railora.performance_reference as reference
import railora.performance_regimes as regimes
import railora.performance_reports as reports
import railora.punctuality as punctuality
from railora import cli_handlers as handlers
from railora.errors import ValidationError
from railora.store import Store
from railora.values import parse_milli, parse_money_cents


def _scope(args: argparse.Namespace, store: Store) -> punctuality.Scope:
    """The scope options as a validated scope value."""
    return punctuality.checked_scope(store, args.scope_kind or "network", args.scope_code)


def _tenths(text: str, field: str) -> int:
    """A one-decimal percent or minute figure as exact tenths."""
    milli = parse_milli(text, field=field)
    if milli % 100:
        raise ValidationError(f"{field} takes one decimal place, got {text!r}")
    return milli // 100


def _attribution_transition(target: str) -> handlers.Handler:
    return lambda args, store: attribution.transition_attribution(
        store, args.actor, args.reference, target, note=args.note or ""
    ).to_dict()


def _regime_transition(target: str) -> handlers.Handler:
    return lambda args, store: regimes.transition_regime(
        store, args.actor, args.reference, target
    ).to_dict()


def _plan_transition(target: str) -> handlers.Handler:
    return lambda args, store: plans.transition_plan(
        store, args.actor, args.reference, target
    ).to_dict()


def _pack_transition(target: str) -> handlers.Handler:
    return lambda args, store: reports.transition_pack(
        store, args.actor, args.reference, target, note=args.note or ""
    ).to_dict()


def _action_transition(target: str) -> handlers.Handler:
    return lambda args, store: plans.transition_action(
        store, args.actor, args.reference, target
    ).to_dict()


PERFORMANCE_COMMANDS: dict[str, handlers.Handler] = {
    "measure": lambda args, store: punctuality.measure(
        store,
        args.from_date,
        args.to_date,
        _scope(args, store),
        ppm_threshold_min=args.ppm_threshold or punctuality.DEFAULT_PPM_THRESHOLD_MIN,
    ),
    "attribute": lambda args, store: attribution.propose_attribution(
        store,
        args.actor,
        args.reference,
        attribution.AttributionProposal(
            args.cause,
            args.responsibility,
            args.minutes,
            incident_id=args.incident,
            note=args.note or "",
        ),
    ).to_dict(),
    "attributions": handlers.listed_kwargs(
        attribution.list_attributions,
        on_date=None,
        service_code="service",
        status=None,
        cause=None,
        responsibility=None,
    ),
    "attribution-show": handlers.presented(attribution.get_attribution, "reference"),
    "attribution-agree": _attribution_transition("agreed"),
    "attribution-dispute": _attribution_transition("disputed"),
    "attribution-final": _attribution_transition("final"),
    "attribution-withdraw": _attribution_transition("withdrawn"),
    "attribution-coverage": handlers.range_report(attribution.attribution_coverage),
    "unattributed": lambda args, store: attribution.unattributed_delays(
        store, args.from_date, args.to_date, minimum_min=args.minimum or 5
    ),
    "regime-create": lambda args, store: regimes.create_regime(
        store,
        args.actor,
        regimes.RegimeDraft(
            name=args.name,
            scope=_scope(args, store),
            period_from=args.from_date,
            period_to=args.to_date,
            target_right_time_tenths=_tenths(args.right_time, "right-time"),
            target_ppm_tenths=_tenths(args.ppm, "ppm"),
            max_cancellation_tenths=_tenths(args.max_cancellations, "max-cancellations"),
            max_mean_delay_tenths=_tenths(args.max_mean_delay, "max-mean-delay"),
            ppm_threshold_min=args.ppm_threshold or punctuality.DEFAULT_PPM_THRESHOLD_MIN,
            bonus_cents_per_point=(
                parse_money_cents(args.bonus_per_point, field="bonus-per-point")
                if args.bonus_per_point
                else 0
            ),
            penalty_cents_per_point=(
                parse_money_cents(args.penalty_per_point, field="penalty-per-point")
                if args.penalty_per_point
                else 0
            ),
        ),
    ).to_dict(),
    "regimes": handlers.listed_kwargs(regimes.list_regimes, status=None, scope_kind=None),
    "regime-show": handlers.presented(regimes.get_regime, "reference"),
    "regime-activate": _regime_transition("active"),
    "regime-close": _regime_transition("closed"),
    "regime-evaluate": handlers.call(regimes.evaluate_regime, "reference"),
    "regime-board": lambda args, store: regimes.regime_board(store, args.on_date),
    "plan-create": lambda args, store: plans.create_plan(
        store,
        args.actor,
        plans.PlanDraft(
            title=args.title,
            scope=_scope(args, store),
            owner=args.owner,
            starts_on=args.from_date,
            due_on=args.to_date,
            target_measure=args.measure,
            target_tenths=_tenths(args.target, "target"),
            regime_reference=args.regime,
        ),
    ).to_dict(),
    "plans": handlers.listed_kwargs(plans.list_plans, status=None, target_measure="measure"),
    "plan-show": handlers.call(plans.plan_progress, "reference"),
    "plan-activate": _plan_transition("active"),
    "plan-complete": _plan_transition("completed"),
    "plan-abandon": lambda args, store: plans.transition_plan(
        store, args.actor, args.reference, "abandoned", outcome_note=args.note or ""
    ).to_dict(),
    "action-add": lambda args, store: plans.add_action(
        store,
        args.actor,
        args.reference,
        title=args.title,
        owner=args.owner,
        due_on=args.due,
    ).to_dict(),
    "actions": lambda args, store: handlers.dicts(
        plans.list_actions(store, args.reference, status=args.status)
    ),
    "action-start": _action_transition("in_progress"),
    "action-done": lambda args, store: plans.transition_action(
        store, args.actor, args.reference, "done", evidence=args.evidence or ""
    ).to_dict(),
    "action-cancel": _action_transition("cancelled"),
    "overdue": lambda args, store: plans.overdue_plans(store, args.on_date),
    "compensation": handlers.range_report(compensation_linkage.compensation_linkage),
    "pack-create": lambda args, store: reports.prepare_pack(
        store,
        args.actor,
        title=args.title,
        scope=_scope(args, store),
        period_from=args.from_date,
        period_to=args.to_date,
    ).to_dict(),
    "packs": handlers.listed_kwargs(reports.list_packs, status=None),
    "pack-show": handlers.presented(reports.get_pack, "reference"),
    "pack-drift": handlers.call(reports.pack_drift, "reference"),
    "pack-ready": _pack_transition("ready"),
    "pack-submit": _pack_transition("submitted"),
    "pack-accept": _pack_transition("accepted"),
    "pack-return": _pack_transition("returned"),
    "digest": lambda args, store: digest.period_digest(
        store, args.from_date, args.to_date, _scope(args, store)
    ),
    "trend": lambda args, store: reports.trend(
        store,
        args.from_date,
        args.to_date,
        _scope(args, store),
        measure=args.measure or "ppm",
        window_days=args.window or 7,
    ),
    "forecast": lambda args, store: reports.forecast(
        store,
        args.from_date,
        args.to_date,
        args.horizon or 7,
        scope=_scope(args, store),
        measure=args.measure or "ppm",
    ),
    **handlers.reference_commands(reference.serving),
}
