"""Performance command declaration: measures to regulatory packs."""

from __future__ import annotations

from typing import TYPE_CHECKING

from railora import cli_parser_helpers as helpers

if TYPE_CHECKING:
    import argparse


def _scope_options(parser: argparse.ArgumentParser) -> None:
    """The scope pair measure, regime, plan and pack leaves share."""
    helpers.option_flags(parser, "--scope-kind", "--scope-code")


def _range_scope(parser: argparse.ArgumentParser) -> None:
    helpers.range_args(parser)
    _scope_options(parser)


def add_performance_commands(commands: helpers.SubParsers) -> None:
    """Declare the performance group: punctuality management."""
    performance = helpers.group(
        commands, "performance", "performance and punctuality management"
    )

    measure = helpers.leaf(performance, "measure", "punctuality over a range and scope")
    _range_scope(measure)
    helpers.int_flags(measure, "--ppm-threshold")

    attribute = helpers.leaf(
        performance, "attribute", "attribute delay minutes to a cause", "reference"
    )
    helpers.option_flags(attribute, "--cause", "--responsibility", required=True)
    helpers.int_flags(attribute, "--minutes", required=True)
    helpers.int_flags(attribute, "--incident")
    helpers.option_flags(attribute, "--note")
    attributions = helpers.leaf(performance, "attributions", "list delay attributions")
    helpers.on(attributions)
    helpers.option_flags(attributions, "--service", "--cause", "--responsibility")
    helpers.status(attributions)
    helpers.leaf(performance, "attribution-show", "show one attribution", "reference")

    def _attribution_transition(parser: argparse.ArgumentParser) -> None:
        helpers.option_flags(parser, "--note")

    helpers.leaf_table(
        performance,
        (
            ("attribution-agree", "agree a proposed attribution"),
            ("attribution-dispute", "dispute a proposed attribution"),
            ("attribution-final", "finalise an agreed attribution"),
            ("attribution-withdraw", "withdraw an attribution"),
        ),
        _attribution_transition,
        "reference",
    )
    coverage = helpers.leaf(
        performance, "attribution-coverage", "delay minutes explained, by whom"
    )
    helpers.range_args(coverage)
    unattributed = helpers.leaf(
        performance, "unattributed", "late records not fully explained"
    )
    helpers.range_args(unattributed)
    helpers.int_flags(unattributed, "--minimum")

    regime_create = helpers.leaf(
        performance, "regime-create", "draft a performance regime"
    )
    helpers.option_flags(regime_create, "--name", required=True)
    _range_scope(regime_create)
    helpers.option_flags(
        regime_create,
        "--right-time",
        "--ppm",
        "--max-cancellations",
        "--max-mean-delay",
        required=True,
    )
    helpers.int_flags(regime_create, "--ppm-threshold")
    helpers.option_flags(regime_create, "--bonus-per-point", "--penalty-per-point")
    regimes = helpers.leaf(performance, "regimes", "list performance regimes")
    helpers.option_flags(regimes, "--scope-kind")
    helpers.status(regimes)
    helpers.leaf(performance, "regime-show", "show one regime", "reference")
    helpers.leaf_table(
        performance,
        (
            ("regime-activate", "activate a drafted regime"),
            ("regime-close", "close a regime"),
            ("regime-evaluate", "judge a regime against the facts"),
        ),
        None,
        "reference",
    )
    board = helpers.leaf(performance, "regime-board", "regimes covering one day")
    helpers.on(board, required=True)

    plan_create = helpers.leaf(performance, "plan-create", "open an improvement plan")
    helpers.option_flags(
        plan_create, "--title", "--owner", "--measure", "--target", required=True
    )
    _range_scope(plan_create)
    helpers.option_flags(plan_create, "--regime")
    plans = helpers.leaf(performance, "plans", "list improvement plans")
    helpers.option_flags(plans, "--measure")
    helpers.status(plans)
    helpers.leaf(
        performance, "plan-show", "plan progress against its target", "reference"
    )
    helpers.leaf_table(
        performance,
        (
            ("plan-activate", "activate a drafted plan"),
            ("plan-complete", "complete a plan that reached its target"),
        ),
        None,
        "reference",
    )
    abandon = helpers.leaf(
        performance, "plan-abandon", "abandon a plan, with reason", "reference"
    )
    helpers.option_flags(abandon, "--note")
    action_add = helpers.leaf(
        performance, "action-add", "add a plan action", "reference"
    )
    helpers.option_flags(action_add, "--title", "--owner", "--due", required=True)
    actions = helpers.leaf(
        performance, "actions", "list one plan's actions", "reference"
    )
    helpers.status(actions)
    helpers.leaf(performance, "action-start", "start one action", "reference")
    action_done = helpers.leaf(
        performance, "action-done", "close one action with evidence", "reference"
    )
    helpers.option_flags(action_done, "--evidence")
    helpers.leaf(performance, "action-cancel", "cancel one action", "reference")
    overdue = helpers.leaf(performance, "overdue", "overdue plans and actions")
    helpers.on(overdue, required=True)

    compensation = helpers.leaf(
        performance, "compensation", "claims against measured delay, plus exposure"
    )
    helpers.range_args(compensation)

    pack_create = helpers.leaf(performance, "pack-create", "freeze a regulatory pack")
    helpers.option_flags(pack_create, "--title", required=True)
    _range_scope(pack_create)
    packs = helpers.leaf(performance, "packs", "list regulatory packs")
    helpers.status(packs)
    helpers.leaf(performance, "pack-show", "show one pack", "reference")
    helpers.leaf(
        performance, "pack-drift", "frozen pack against live facts", "reference"
    )

    def _pack_transition(parser: argparse.ArgumentParser) -> None:
        helpers.option_flags(parser, "--note")

    helpers.leaf_table(
        performance,
        (
            ("pack-ready", "mark a pack ready"),
            ("pack-submit", "submit a ready pack"),
            ("pack-accept", "accept a submitted pack"),
            ("pack-return", "return a submitted pack"),
        ),
        _pack_transition,
        "reference",
    )

    digest = helpers.leaf(performance, "digest", "one period's whole performance story")
    _range_scope(digest)
    trend = helpers.leaf(performance, "trend", "daily measure with trailing mean")
    _range_scope(trend)
    helpers.option_flags(trend, "--measure")
    helpers.int_flags(trend, "--window")
    forecast = helpers.leaf(performance, "forecast", "project a daily measure")
    _range_scope(forecast)
    helpers.option_flags(forecast, "--measure")
    helpers.int_flags(forecast, "--horizon")

    helpers.reference_leaves(
        performance, "performance terms as enforced", "enforced limits and thresholds"
    )
