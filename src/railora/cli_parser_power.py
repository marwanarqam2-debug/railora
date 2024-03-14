"""Power command declaration: feeders to handbook."""

from __future__ import annotations

from typing import TYPE_CHECKING

from railora import cli_parser_helpers as helpers

if TYPE_CHECKING:
    import argparse


def _electrical_option(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--electrical", default=None)


def _moment_options(parser: argparse.ArgumentParser) -> None:
    helpers.on(parser)
    helpers.option_flags(parser, "--at")


def add_power_commands(commands: helpers.SubParsers) -> None:
    """Declare the power group: electrification and traction power."""
    power = helpers.group(commands, "power", "electrification and traction power")

    feeder_add = helpers.leaf(power, "feeder-add", "register a feeder station", "code")
    helpers.option_flags(feeder_add, "--name", "--station", required=True)
    helpers.int_flags(feeder_add, "--voltage-v", "--capacity-kw", "--firm-kw", required=True)
    helpers.option_flags(feeder_add, "--condition", "--commissioned")
    feeders = helpers.leaf(power, "feeders", "list feeder stations")
    helpers.status(feeders)
    helpers.option_flags(feeders, "--condition", "--station")
    helpers.leaf(power, "feeder-show", "show one feeder station", "code")
    feeder_status = helpers.leaf(
        power, "feeder-status", "degrade, offline or retire", "code", "status"
    )
    helpers.option_flags(feeder_status, "--reason")

    section_add = helpers.leaf(power, "section-add", "register an electrical section", "code")
    helpers.option_flags(section_add, "--kind", "--name", required=True)
    helpers.section_pair(section_add)
    helpers.int_flags(section_add, "--start-m", "--end-m", required=True)
    helpers.option_flags(section_add, "--feeder", "--condition", "--asset")
    helpers.int_flags(section_add, "--voltage-v", "--max-current-a", "--contact-height-mm")
    sections = helpers.leaf(power, "sections", "list electrical sections")
    helpers.option_flags(sections, "--kind", "--feeder")
    helpers.status(sections)
    helpers.section_pair(sections)
    helpers.on(sections)
    section_show = helpers.leaf(power, "section-show", "show one electrical section", "code")
    helpers.on(section_show)
    section_status = helpers.leaf(
        power, "section-status", "degrade, isolate or retire", "code", "status"
    )
    helpers.option_flags(section_status, "--reason")
    helpers.leaf(power, "check-unit", "judge a unit against an electrical section", "code", "unit")
    helpers.leaf(power, "clearance", "electrical clearance against structures", "code")

    permit = helpers.leaf(
        power, "permit-request", "request an isolation permit", "code", "possession"
    )
    helpers.option_flags(permit, "--reason", required=True)
    permits = helpers.leaf(power, "permits", "list isolation permits")
    _electrical_option(permits)
    helpers.status(permits)
    helpers.leaf(power, "permit-show", "show one isolation permit", "reference")
    helpers.leaf_table(
        power,
        (
            ("permit-approve", "approve a permit (second person)"),
            ("permit-cancel", "cancel a permit"),
        ),
        None,
        "reference",
    )
    activate = helpers.leaf(power, "permit-activate", "activate a permit earthed", "reference")
    helpers.int_flags(activate, "--earth-points", required=True)
    _moment_options(activate)
    surrender = helpers.leaf(
        power, "permit-surrender", "surrender a permit (second person)", "reference"
    )
    _moment_options(surrender)

    event = helpers.leaf(power, "event", "record a power event", "code")
    helpers.option_flags(event, "--kind", "--date", "--at", "--severity", required=True)
    helpers.int_flags(event, "--delay-min", "--incident")
    helpers.option_flags(event, "--disruption", "--description")
    events = helpers.leaf(power, "events", "list power events")
    _electrical_option(events)
    helpers.status(events)
    helpers.option_flags(events, "--kind", "--severity")
    helpers.leaf(power, "event-show", "show one power event", "reference")
    helpers.leaf(power, "event-investigate", "investigate a power event", "reference")
    restore = helpers.leaf(power, "event-restore", "restore power after an event", "reference")
    _moment_options(restore)
    helpers.leaf(power, "event-close", "close a restored power event", "reference")
    degraded = helpers.leaf(power, "degraded", "degraded-working board")
    helpers.on(degraded)

    feeder_demand = helpers.leaf(power, "feeder-demand", "peak demand on a feeder", "code")
    helpers.on(feeder_demand, required=True)
    section_demand = helpers.leaf(power, "section-demand", "peak demand on a section", "code")
    helpers.on(section_demand, required=True)
    board = helpers.leaf(power, "capacity-board", "every feeder's peak demand")
    helpers.on(board, required=True)
    regen = helpers.leaf(power, "regen", "regenerative-braking credit account")
    helpers.range_args(regen)

    pantograph = helpers.leaf(power, "pantograph", "record a pantograph inspection", "unit")
    helpers.option_flags(
        pantograph,
        "--date",
        "--inspector",
        "--condition",
        "--result",
        required=True,
    )
    helpers.int_flags(pantograph, "--carbon-tenths-mm", "--uplift-n", required=True)
    helpers.option_flags(pantograph, "--findings")
    pantographs = helpers.leaf(power, "pantographs", "list pantograph inspections")
    helpers.option_flags(pantographs, "--unit", "--result")
    helpers.leaf(power, "pantograph-show", "show one pantograph inspection", "reference")
    due = helpers.leaf(power, "pantograph-due", "pantograph inspections due")
    helpers.on(due, required=True)

    health = helpers.leaf(power, "health-index", "one section's health index", "code")
    helpers.on(health, required=True)
    plan = helpers.leaf(power, "plan", "forward power plan")
    helpers.on(plan, required=True)
    helpers.int_flags(plan, "--horizon-days")
    helpers.leaf_table(
        power,
        (
            ("health-register", "electrical sections ranked by health"),
            ("snapshot", "power estate counts and open risk"),
            ("condition-profile", "estate by condition and kind"),
        ),
        lambda parser: helpers.on(parser, required=True),
    )
    helpers.leaf_table(
        power,
        (
            ("report", "power activity over a range"),
            ("event-profile", "events by section over a range"),
        ),
        helpers.range_args,
    )
    handbook = helpers.leaf(power, "handbook", "operator handbook by topic")
    helpers.option_flags(handbook, "--topic", "--search")
    glossary = helpers.leaf(power, "glossary", "power terms as enforced")
    helpers.option_flags(glossary, "--term", "--search")
    standards = helpers.leaf(power, "standards", "enforced limits and intervals")
    helpers.option_flags(standards, "--standard", "--search")
