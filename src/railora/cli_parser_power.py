"""Power command declaration: feeders to handbook."""

from __future__ import annotations

from typing import TYPE_CHECKING

from railora.cli_parser_helpers import (
    group,
    int_flags,
    leaf,
    leaf_table,
    on,
    range_args,
    section_pair,
    status,
)
from railora.cli_parser_helpers import option_flags as _options

if TYPE_CHECKING:
    import argparse

    from railora.cli_parser_helpers import SubParsers


def _electrical_option(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--electrical", default=None)


def _moment_options(parser: argparse.ArgumentParser) -> None:
    on(parser)
    _options(parser, "--at")


def add_power_commands(commands: SubParsers) -> None:
    """Declare the power group: electrification and traction power."""
    power = group(commands, "power", "electrification and traction power")

    feeder_add = leaf(power, "feeder-add", "register a feeder station", "code")
    _options(feeder_add, "--name", "--station", required=True)
    int_flags(feeder_add, "--voltage-v", "--capacity-kw", "--firm-kw", required=True)
    _options(feeder_add, "--condition", "--commissioned")
    feeders = leaf(power, "feeders", "list feeder stations")
    status(feeders)
    _options(feeders, "--condition", "--station")
    leaf(power, "feeder-show", "show one feeder station", "code")
    feeder_status = leaf(power, "feeder-status", "degrade, offline or retire", "code", "status")
    _options(feeder_status, "--reason")

    section_add = leaf(power, "section-add", "register an electrical section", "code")
    _options(section_add, "--kind", "--name", required=True)
    section_pair(section_add)
    int_flags(section_add, "--start-m", "--end-m", required=True)
    _options(section_add, "--feeder", "--condition", "--asset")
    int_flags(section_add, "--voltage-v", "--max-current-a", "--contact-height-mm")
    sections = leaf(power, "sections", "list electrical sections")
    _options(sections, "--kind", "--feeder")
    status(sections)
    section_pair(sections)
    on(sections)
    section_show = leaf(power, "section-show", "show one electrical section", "code")
    on(section_show)
    section_status = leaf(power, "section-status", "degrade, isolate or retire", "code", "status")
    _options(section_status, "--reason")
    leaf(power, "check-unit", "judge a unit against an electrical section", "code", "unit")
    leaf(power, "clearance", "electrical clearance against structures", "code")

    permit = leaf(power, "permit-request", "request an isolation permit", "code", "possession")
    _options(permit, "--reason", required=True)
    permits = leaf(power, "permits", "list isolation permits")
    _electrical_option(permits)
    status(permits)
    leaf(power, "permit-show", "show one isolation permit", "reference")
    leaf_table(
        power,
        (
            ("permit-approve", "approve a permit (second person)"),
            ("permit-cancel", "cancel a permit"),
        ),
        None,
        "reference",
    )
    activate = leaf(power, "permit-activate", "activate a permit earthed", "reference")
    int_flags(activate, "--earth-points", required=True)
    _moment_options(activate)
    surrender = leaf(power, "permit-surrender", "surrender a permit (second person)", "reference")
    _moment_options(surrender)

    event = leaf(power, "event", "record a power event", "code")
    _options(event, "--kind", "--date", "--at", "--severity", required=True)
    int_flags(event, "--delay-min", "--incident")
    _options(event, "--disruption", "--description")
    events = leaf(power, "events", "list power events")
    _electrical_option(events)
    status(events)
    _options(events, "--kind", "--severity")
    leaf(power, "event-show", "show one power event", "reference")
    leaf(power, "event-investigate", "investigate a power event", "reference")
    restore = leaf(power, "event-restore", "restore power after an event", "reference")
    _moment_options(restore)
    leaf(power, "event-close", "close a restored power event", "reference")
    degraded = leaf(power, "degraded", "degraded-working board")
    on(degraded)

    feeder_demand = leaf(power, "feeder-demand", "peak demand on a feeder", "code")
    on(feeder_demand, required=True)
    section_demand = leaf(power, "section-demand", "peak demand on a section", "code")
    on(section_demand, required=True)
    board = leaf(power, "capacity-board", "every feeder's peak demand")
    on(board, required=True)
    regen = leaf(power, "regen", "regenerative-braking credit account")
    range_args(regen)

    pantograph = leaf(power, "pantograph", "record a pantograph inspection", "unit")
    _options(
        pantograph,
        "--date",
        "--inspector",
        "--condition",
        "--result",
        required=True,
    )
    int_flags(pantograph, "--carbon-tenths-mm", "--uplift-n", required=True)
    _options(pantograph, "--findings")
    pantographs = leaf(power, "pantographs", "list pantograph inspections")
    _options(pantographs, "--unit", "--result")
    leaf(power, "pantograph-show", "show one pantograph inspection", "reference")
    due = leaf(power, "pantograph-due", "pantograph inspections due")
    on(due, required=True)

    health = leaf(power, "health-index", "one section's health index", "code")
    on(health, required=True)
    plan = leaf(power, "plan", "forward power plan")
    on(plan, required=True)
    int_flags(plan, "--horizon-days")
    leaf_table(
        power,
        (
            ("health-register", "electrical sections ranked by health"),
            ("snapshot", "power estate counts and open risk"),
            ("condition-profile", "estate by condition and kind"),
        ),
        lambda parser: on(parser, required=True),
    )
    leaf_table(
        power,
        (
            ("report", "power activity over a range"),
            ("event-profile", "events by section over a range"),
        ),
        range_args,
    )
    handbook = leaf(power, "handbook", "operator handbook by topic")
    _options(handbook, "--topic", "--search")
    glossary = leaf(power, "glossary", "power terms as enforced")
    _options(glossary, "--term", "--search")
    standards = leaf(power, "standards", "enforced limits and intervals")
    _options(standards, "--standard", "--search")
