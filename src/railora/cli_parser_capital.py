"""Capital command declaration: programme to whole-life cost."""

from __future__ import annotations

from typing import TYPE_CHECKING

from railora import cli_parser_helpers as helpers

if TYPE_CHECKING:
    import argparse


def _dated(parser: argparse.ArgumentParser) -> None:
    helpers.on(parser, required=True)


def add_capital_commands(commands: helpers.SubParsers) -> None:
    """Declare the capital group: programmes, candidates, delivery."""
    capital = helpers.group(commands, "capital", "asset renewal and capital planning")

    create = helpers.leaf(
        capital, "programme-create", "open a capital programme", "code"
    )
    helpers.option_flags(create, "--name", required=True)
    helpers.int_flags(create, "--from-year", "--to-year", required=True)
    helpers.int_flags(create, "--discount-bp")
    helpers.leaf_table(
        capital,
        (
            ("programme-approve", "approve a programme (second person)"),
            ("programme-close", "close a programme (second person)"),
        ),
        lambda parser: helpers.on(parser),
        "code",
    )
    programmes = helpers.leaf(capital, "programmes", "list capital programmes")
    helpers.status(programmes)
    helpers.leaf(capital, "programme", "one programme whole", "code")

    budget = helpers.leaf(
        capital, "year-budget", "state a programme year budget", "code"
    )
    helpers.int_flags(budget, "--year", required=True)
    helpers.option_flags(budget, "--budget", required=True)
    helpers.int_flags(budget, "--contingency-bp")
    helpers.leaf_table(
        capital,
        (
            ("year-freeze", "freeze a programme year"),
            ("year-reopen", "reopen a frozen programme year"),
            ("year-close", "close a programme year"),
        ),
        None,
        "code",
        "year",
    )
    reprofile = helpers.leaf(capital, "reprofile", "move budget between years", "code")
    helpers.int_flags(reprofile, "--from-year", "--to-year", required=True)
    helpers.option_flags(reprofile, "--amount", required=True)
    helpers.note(reprofile)
    years = helpers.leaf(capital, "years", "list programme years")
    helpers.option_flags(years, "--programme")
    helpers.status(years)
    helpers.int_flags(years, "--year")

    pledge = helpers.leaf(capital, "tranche-pledge", "pledge funding to a year", "code")
    helpers.int_flags(pledge, "--year", required=True)
    helpers.option_flags(pledge, "--source", "--amount", required=True)
    helpers.option_flags(pledge, "--expires", "--note")
    tranches = helpers.leaf(capital, "tranches", "list funding tranches")
    helpers.option_flags(tranches, "--programme", "--source")
    helpers.status(tranches)
    helpers.int_flags(tranches, "--year")
    helpers.leaf_table(
        capital,
        (
            ("tranche-confirm", "confirm a tranche (second person)"),
            ("tranche-draw", "mark a tranche drawn"),
            ("tranche-expire", "expire an unallocated tranche"),
            ("tranche-cancel", "cancel an unallocated tranche"),
        ),
        None,
        "reference",
    )

    propose = helpers.leaf(capital, "candidate-propose", "propose a renewal", "asset")
    helpers.option_flags(propose, "--title", "--reason", required=True)
    helpers.option_flags(propose, "--programme", "--estimate", "--benefit")
    helpers.int_flags(
        propose,
        "--safety-points",
        "--reliability-points",
        "--capacity-points",
        "--target-year",
    )
    candidates = helpers.leaf(capital, "candidates", "list renewal candidates")
    helpers.option_flags(candidates, "--asset", "--programme", "--reason")
    helpers.status(candidates)
    helpers.int_flags(candidates, "--target-year")
    detail = helpers.leaf(capital, "candidate", "one candidate whole", "reference")
    _dated(detail)
    score = helpers.leaf(
        capital, "candidate-score", "live score, unstored", "reference"
    )
    _dated(score)
    assess = helpers.leaf(capital, "candidate-assess", "freeze a score", "reference")
    _dated(assess)
    helpers.note(assess)
    assessments = helpers.leaf(capital, "assessments", "list candidate assessments")
    helpers.option_flags(assessments, "--candidate", "--verdict")
    helpers.leaf_table(
        capital,
        (
            ("candidate-approve", "approve a candidate (second person)"),
            ("candidate-reject", "reject a candidate"),
            ("candidate-cancel", "cancel a candidate"),
        ),
        helpers.note,
        "reference",
    )
    complete = helpers.leaf(
        capital,
        "candidate-complete",
        "complete a renewal, renewing the asset",
        "reference",
    )
    helpers.on(complete)
    defer = helpers.leaf(capital, "candidate-defer", "defer a renewal", "reference")
    helpers.int_flags(defer, "--to-year", "--risk-points", required=True)
    helpers.option_flags(defer, "--reason", required=True)
    _dated(defer)
    deferrals = helpers.leaf(capital, "deferrals", "list renewal deferrals")
    helpers.option_flags(deferrals, "--candidate")

    allocate = helpers.leaf(
        capital,
        "allocate",
        "allocate tranche money to a candidate",
        "candidate",
        "tranche",
    )
    helpers.option_flags(allocate, "--amount", required=True)
    allocations = helpers.leaf(capital, "allocations", "list capital allocations")
    helpers.option_flags(allocations, "--candidate", "--tranche", "--programme")
    helpers.status(allocations)
    helpers.int_flags(allocations, "--year")
    helpers.leaf_table(
        capital,
        (
            ("allocation-release", "release an allocation"),
            ("allocation-spent", "mark an allocation spent"),
        ),
        None,
        "reference",
    )

    link = helpers.leaf(
        capital,
        "link-possession",
        "give a renewal its possession",
        "candidate",
        "possession",
    )
    helpers.note(link)
    links = helpers.leaf(capital, "links", "list renewal possession links")
    helpers.option_flags(links, "--candidate")
    helpers.status(links)
    helpers.int_flags(links, "--possession")
    helpers.leaf_table(
        capital,
        (
            ("link-confirm", "confirm a possession link"),
            ("link-complete", "complete a possession link"),
            ("link-cancel", "cancel a possession link"),
        ),
        None,
        "reference",
    )

    spend = helpers.leaf(
        capital, "spend-record", "charge spend to a candidate", "candidate"
    )
    helpers.option_flags(spend, "--kind", "--amount", required=True)
    _dated(spend)
    helpers.option_flags(spend, "--invoice")
    spend_list = helpers.leaf(capital, "spend", "list capital spend")
    helpers.option_flags(spend_list, "--candidate", "--kind")
    helpers.status(spend_list)
    helpers.leaf_table(
        capital,
        (
            ("spend-approve", "approve spend (second person)"),
            ("spend-reverse", "reverse spend, row kept"),
        ),
        helpers.note,
        "reference",
    )

    profile = helpers.leaf(
        capital, "profile-set", "state a whole-life profile", "asset"
    )
    helpers.option_flags(
        profile,
        "--maintenance",
        "--inspection",
        "--failure",
        "--residual",
        "--disposal",
    )
    profiles = helpers.leaf(capital, "profiles", "list whole-life profiles")
    helpers.option_flags(profiles, "--asset")
    whole_life = helpers.leaf(capital, "whole-life", "renew or stand still", "asset")
    helpers.int_flags(whole_life, "--years", "--discount-bp")
    helpers.leaf(capital, "sensitivity", "verdict across discount rates", "asset")
    board = helpers.leaf(
        capital, "whole-life-board", "profiled assets ranked by saving"
    )
    helpers.int_flags(board, "--discount-bp")

    helpers.leaf_table(
        capital,
        (
            ("age-profile", "estate age and condition by register"),
            ("deferred-risk", "risk accepted by slipped renewals"),
            ("funding-board", "budgets against funding and allocations"),
        ),
        _dated,
    )
    derived = helpers.leaf(capital, "derived", "renewals the evidence asks for")
    _dated(derived)
    helpers.int_flags(derived, "--horizon-years")
    ranking = helpers.leaf(capital, "ranking", "live candidates ranked by score")
    _dated(ranking)
    helpers.option_flags(ranking, "--programme")
    readiness = helpers.leaf(capital, "readiness", "delivery readiness by candidate")
    _dated(readiness)
    plan = helpers.leaf(
        capital, "funding-plan", "approved candidates against year money", "code"
    )
    _dated(plan)
    wave = helpers.leaf(capital, "wave", "renewal wave by expiry year")
    _dated(wave)
    helpers.int_flags(wave, "--horizon-years")
    bundles = helpers.leaf(capital, "bundles", "renewals sharing one possession")
    _dated(bundles)
    concentration = helpers.leaf(capital, "concentration", "live money concentration")
    _dated(concentration)
    access = helpers.leaf(capital, "access", "possession access by target year")
    _dated(access)
    scenario = helpers.leaf(
        capital, "scenario", "funding plan at scaled budgets", "code"
    )
    _dated(scenario)
    helpers.int_flags(scenario, "--scale-bp")
    spend_report = helpers.leaf(capital, "spend-report", "spend in a window")
    helpers.range_args(spend_report)
    helpers.leaf(capital, "contract", "snapshot data contract as JSON Schema")
    helpers.leaf(capital, "contract-check", "live snapshot against its contract")

    forecast = helpers.leaf(capital, "forecast", "year-end spend forecast", "code")
    _dated(forecast)
    digest = helpers.leaf(capital, "digest", "the period's whole capital story")
    helpers.range_args(digest)
    _dated(digest)
    trend = helpers.leaf(capital, "trend", "monthly assessments, deferrals, spend")
    helpers.range_args(trend)
    helpers.leaf(capital, "export", "one capital register as CSV", "kind")
    helpers.leaf(capital, "snapshot", "every capital register, contract-validated")
    helpers.reference_leaves(
        capital, "capital planning terms as enforced", "enforced capital limits"
    )
