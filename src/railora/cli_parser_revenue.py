"""Revenue command declaration: catalogue to evasion board."""

from __future__ import annotations

from typing import TYPE_CHECKING

from railora import cli_parser_helpers as helpers

if TYPE_CHECKING:
    import argparse


def _dated(parser: argparse.ArgumentParser) -> None:
    helpers.on(parser, required=True)


def add_revenue_commands(commands: helpers.SubParsers) -> None:
    """Declare the revenue group: products, pricing, allocation."""
    revenue = helpers.group(commands, "revenue", "revenue management and fare products")

    policy = helpers.leaf(revenue, "policy-create", "open a refund policy", "code")
    helpers.option_flags(policy, "--name", required=True)
    helpers.leaf_table(
        revenue,
        (
            ("policy-activate", "activate a refund policy (second person)"),
            ("policy-retire", "retire a refund policy"),
        ),
        None,
        "code",
    )
    policies = helpers.leaf(revenue, "policies", "list refund policies")
    helpers.status(policies)
    tier = helpers.leaf(revenue, "tier-add", "state one policy rung", "code")
    helpers.int_flags(tier, "--min-hours", "--refund-bp", required=True)
    helpers.option_flags(tier, "--exchange-fee")
    tiers = helpers.leaf(revenue, "tiers", "list policy tiers")
    helpers.option_flags(tiers, "--policy")
    quote_refund = helpers.leaf(revenue, "refund-quote", "quote a policy refund", "code")
    helpers.option_flags(quote_refund, "--amount", required=True)
    helpers.int_flags(quote_refund, "--hours", required=True)

    create = helpers.leaf(revenue, "catalogue-create", "draft a catalogue entry", "code")
    helpers.option_flags(create, "--fare", "--title", "--valid-from", "--valid-to", required=True)
    helpers.option_flags(create, "--channel", "--policy")
    create.add_argument("--class", dest="travel_class", default=None)
    helpers.int_flags(create, "--advance-min", "--advance-max", "--discount-bp")
    helpers.leaf_table(
        revenue,
        (
            ("catalogue-activate", "activate an entry (second person)"),
            ("catalogue-retire", "retire a catalogue entry"),
        ),
        lambda parser: helpers.on(parser),
        "code",
    )
    catalogue = helpers.leaf(revenue, "catalogue", "list catalogue entries")
    helpers.status(catalogue)
    helpers.option_flags(catalogue, "--channel", "--fare")
    catalogue.add_argument("--class", dest="travel_class", default=None)
    helpers.leaf(revenue, "entry", "one catalogue entry whole", "code")

    quote = helpers.leaf(
        revenue, "quote", "managed quote through rules", "code", "origin", "destination"
    )
    helpers.option_flags(quote, "--travel", "--purchase", required=True)
    helpers.option_flags(quote, "--channel", "--service")
    quote.add_argument("--class", dest="travel_class", default=None)
    helpers.int_flags(quote, "--party", "--load-bp", "--departure-hour")
    quote.add_argument("--loyalty", action="store_true")
    ladder = helpers.leaf(
        revenue, "ladder", "price as the train fills", "code", "origin", "destination"
    )
    helpers.option_flags(ladder, "--travel", required=True)

    rule = helpers.leaf(revenue, "rule-create", "draft a pricing rule", "code")
    helpers.option_flags(rule, "--name", "--kind", required=True)
    helpers.int_flags(rule, "--adjustment-bp", "--priority", required=True)
    helpers.int_flags(rule, "--threshold-bp")
    helpers.leaf_table(
        revenue,
        (
            ("rule-activate", "activate a rule (second person)"),
            ("rule-retire", "retire a pricing rule"),
        ),
        None,
        "reference",
    )
    rules = helpers.leaf(revenue, "rules", "list pricing rules")
    helpers.option_flags(rules, "--catalogue", "--kind")
    helpers.status(rules)

    quota = helpers.leaf(revenue, "quota-create", "cap advance seats", "code", "service", "date")
    helpers.int_flags(quota, "--seats", required=True)
    quota.add_argument("--class", dest="travel_class", default=None)
    helpers.leaf_table(
        revenue,
        (
            ("quota-close", "close an advance quota"),
            ("quota-reopen", "reopen an advance quota"),
        ),
        None,
        "reference",
    )
    quotas = helpers.leaf(revenue, "quotas", "list advance quotas")
    helpers.option_flags(quotas, "--catalogue", "--service", "--date")
    quotas.add_argument("--class", dest="travel_class", default=None)
    helpers.status(quotas)
    check = helpers.leaf(
        revenue, "quota-check", "judge a sale against its quota", "code", "service", "date"
    )
    check.add_argument("--class", dest="travel_class", default=None)
    helpers.int_flags(check, "--seats")

    account = helpers.leaf(revenue, "account-create", "open a corporate account", "code")
    helpers.option_flags(account, "--name", "--limit", required=True)
    helpers.option_flags(account, "--customer")
    helpers.int_flags(account, "--discount-bp", "--terms")
    helpers.leaf_table(
        revenue,
        (
            ("account-activate", "reactivate a corporate account"),
            ("account-suspend", "suspend a corporate account"),
            ("account-close", "close a settled corporate account"),
        ),
        None,
        "code",
    )
    accounts = helpers.leaf(revenue, "accounts", "list corporate accounts")
    helpers.status(accounts)
    statement = helpers.leaf(revenue, "statement", "one account whole", "code")
    helpers.on(statement)

    charge = helpers.leaf(revenue, "charge-raise", "charge a corporate account", "code")
    helpers.option_flags(charge, "--amount", "--ticket")
    helpers.on(charge)
    helpers.note(charge)
    invoice = helpers.leaf(revenue, "charge-invoice", "invoice a charge", "reference")
    helpers.option_flags(invoice, "--invoice", required=True)
    helpers.leaf_table(
        revenue,
        (
            ("charge-pay", "mark a charge paid with its invoice"),
            ("charge-void", "void a corporate charge"),
        ),
        helpers.note,
        "reference",
    )
    charges = helpers.leaf(revenue, "charges", "list corporate charges")
    helpers.option_flags(charges, "--account")
    helpers.status(charges)

    operator = helpers.leaf(revenue, "operator-create", "register an operator", "code")
    helpers.option_flags(operator, "--name", required=True)
    helpers.leaf_table(
        revenue,
        (
            ("operator-activate", "reactivate an operator"),
            ("operator-deactivate", "deactivate an operator"),
        ),
        None,
        "code",
    )
    operators = helpers.leaf(revenue, "operators", "list revenue operators")
    helpers.status(operators)

    agreement = helpers.leaf(revenue, "agreement-create", "draft a share agreement", "operator")
    helpers.int_flags(agreement, "--share-bp", required=True)
    helpers.option_flags(agreement, "--valid-from", "--valid-to", required=True)
    helpers.option_flags(agreement, "--origin", "--destination")
    helpers.leaf_table(
        revenue,
        (
            ("agreement-activate", "activate an agreement (second person)"),
            ("agreement-expire", "expire an agreement"),
            ("agreement-cancel", "cancel an agreement"),
        ),
        None,
        "reference",
    )
    agreements = helpers.leaf(revenue, "agreements", "list allocation agreements")
    helpers.option_flags(agreements, "--operator")
    helpers.status(agreements)

    run = helpers.leaf(revenue, "run-build", "freeze a period revenue split")
    helpers.range_args(run)
    helpers.leaf_table(
        revenue,
        (
            ("run-approve", "approve a run (second person)"),
            ("run-settle", "settle an approved run"),
            ("run-void", "void an allocation run"),
        ),
        lambda parser: helpers.on(parser),
        "reference",
    )
    runs = helpers.leaf(revenue, "runs", "list allocation runs")
    helpers.status(runs)
    helpers.leaf(revenue, "run", "one allocation run whole", "reference")

    forecast = helpers.leaf(revenue, "forecast-create", "draft a revenue forecast")
    helpers.range_args(forecast)
    helpers.option_flags(forecast, "--basis", "--amount", required=True)
    helpers.int_flags(forecast, "--tickets", required=True)
    helpers.int_flags(forecast, "--confidence-bp")
    helpers.note(forecast)
    helpers.leaf_table(
        revenue,
        (
            ("forecast-publish", "publish a forecast"),
            ("forecast-supersede", "supersede a forecast"),
        ),
        None,
        "reference",
    )
    forecasts = helpers.leaf(revenue, "forecasts", "list revenue forecasts")
    helpers.option_flags(forecasts, "--basis")
    helpers.status(forecasts)
    helpers.leaf(revenue, "forecast", "one forecast judged", "reference")

    survey = helpers.leaf(revenue, "survey-record", "record an evasion survey")
    _dated(survey)
    helpers.int_flags(survey, "--checked", "--invalid", required=True)
    helpers.option_flags(survey, "--average-fare", required=True)
    helpers.option_flags(survey, "--station")
    helpers.note(survey)
    helpers.leaf_table(
        revenue,
        (
            ("survey-accept", "accept a survey as quoted"),
            ("survey-void", "void an evasion survey"),
        ),
        None,
        "reference",
    )
    surveys = helpers.leaf(revenue, "surveys", "list evasion surveys")
    helpers.option_flags(surveys, "--station")
    helpers.status(surveys)

    helpers.leaf_table(
        revenue,
        (
            ("catalogue-board", "live offers, expiry and gaps"),
            ("refund-exposure", "money that could walk back out"),
            ("quota-board", "advance quotas by fullness"),
            ("corporate-board", "exposure, headroom and ageing"),
            ("allocation-board", "shares covering today, runs settled"),
            ("forecast-board", "published forecasts against actuals"),
        ),
        _dated,
    )
    helpers.leaf_table(
        revenue,
        (
            ("yield", "retained revenue and mix in a period"),
            ("evasion", "leakage beside checks and recovery"),
            ("mix", "the period's money by stream"),
        ),
        helpers.range_args,
    )
    helpers.leaf(revenue, "contract", "snapshot data contract as JSON Schema")
    helpers.leaf(revenue, "contract-check", "live snapshot against its contract")

    digest = helpers.leaf(revenue, "digest", "the period's whole revenue story")
    helpers.range_args(digest)
    _dated(digest)
    trend = helpers.leaf(revenue, "trend", "monthly retained revenue and charges")
    helpers.range_args(trend)
    helpers.leaf(revenue, "export", "one revenue register as CSV", "kind")
    helpers.leaf(revenue, "snapshot", "every revenue register, contract-validated")
    helpers.reference_leaves(revenue, "revenue terms as enforced", "enforced revenue limits")
