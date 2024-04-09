"""Diagram command declaration: diagrams to handbook."""

from __future__ import annotations

from typing import TYPE_CHECKING

from railora import cli_parser_helpers as helpers

if TYPE_CHECKING:
    import argparse


def _notice(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--notice", action="store_true", help="passengers were told")


def add_diagram_commands(commands: helpers.SubParsers) -> None:
    """Declare the diagram group: train planning and unit diagramming."""
    diagram = helpers.group(commands, "diagram", "train planning and unit diagramming")

    create = helpers.leaf(diagram, "create", "open a unit diagram", "unit", "date")
    helpers.option_flags(create, "--start", required=True)
    helpers.option_flags(create, "--kind", "--disruption", "--depot", "--notes")
    create.add_argument("--end", dest="end_station", default=None)
    helpers.int_flags(create, "--min-turnaround", "--required-seats")
    listing = helpers.leaf(diagram, "list", "list unit diagrams")
    helpers.on(listing)
    helpers.option_flags(listing, "--unit", "--kind")
    helpers.status(listing)
    helpers.leaf(diagram, "show", "show one diagram with legs", "reference")
    helpers.leaf_table(
        diagram,
        (
            ("publish", "publish a chained diagram"),
            ("complete", "complete a published diagram"),
            ("cancel", "cancel a diagram"),
            ("feasibility", "judge a diagram whole"),
            ("efficiency", "one diagram's utilisation"),
            ("crew-links", "crew linked to a diagram"),
            ("crew-linkage", "judge crew links against the roster"),
        ),
        None,
        "reference",
    )
    leg = helpers.leaf(diagram, "leg", "append a leg to a draft diagram", "reference", "kind")
    helpers.option_flags(leg, "--service", "--starts", "--ends", "--depot", "--road", "--notes")
    leg.add_argument("--from", dest="from_station", default=None)
    leg.add_argument("--to", dest="to_station", default=None)
    helpers.int_flags(
        leg,
        "--planned-seats",
        "--planned-units",
        "--distance-m",
        "--starts-day-offset",
        "--ends-day-offset",
    )
    unleg = helpers.leaf(diagram, "unleg", "remove a leg from a draft diagram", "reference")
    helpers.int_flags(unleg, "--seq", required=True)
    copy = helpers.leaf(diagram, "copy", "copy a diagram to another date", "reference", "date")
    helpers.option_flags(copy, "--unit", "--kind", "--disruption")
    board = helpers.leaf(diagram, "board", "feasibility board for a date")
    helpers.on(board, required=True)

    window = helpers.leaf(diagram, "window", "book a maintenance window", "unit", "depot", "kind")
    helpers.option_flags(
        window,
        "--starts-on",
        "--starts-at",
        "--ends-on",
        "--ends-at",
        required=True,
    )
    helpers.int_flags(window, "--record")
    helpers.option_flags(window, "--notes")
    windows = helpers.leaf(diagram, "windows", "list maintenance windows")
    helpers.option_flags(windows, "--unit", "--depot")
    helpers.status(windows)
    helpers.on(windows)
    helpers.leaf(diagram, "window-show", "show one maintenance window", "reference")
    helpers.leaf_table(
        diagram,
        (
            ("window-book", "book a planned window"),
            ("window-start", "start a booked window"),
            ("window-complete", "complete a window"),
            ("window-cancel", "cancel a window"),
        ),
        None,
        "reference",
    )

    swap = helpers.leaf(
        diagram, "swap", "plan a set swap", "service", "date", "out_unit", "in_unit"
    )
    helpers.option_flags(swap, "--reason", required=True)
    helpers.option_flags(swap, "--diagram")
    _notice(swap)
    swaps = helpers.leaf(diagram, "swaps", "list set swaps")
    helpers.status(swaps)
    helpers.on(swaps)
    helpers.leaf(diagram, "swap-show", "show one set swap", "reference")
    helpers.leaf_table(
        diagram,
        (("swap-apply", "apply a planned swap"), ("swap-cancel", "cancel a planned swap")),
        None,
        "reference",
    )

    short = helpers.leaf(diagram, "short", "record a short formation", "service", "date")
    helpers.option_flags(short, "--cause", required=True)
    helpers.int_flags(short, "--planned-seats", "--actual-seats")
    helpers.option_flags(short, "--mitigation", "--diagram")
    _notice(short)
    shorts = helpers.leaf(diagram, "shorts", "list short formations")
    helpers.status(shorts)
    helpers.on(shorts)
    helpers.leaf(diagram, "short-show", "show one short formation", "reference")

    def _short_transition_options(parser: argparse.ArgumentParser) -> None:
        helpers.option_flags(parser, "--mitigation")
        _notice(parser)

    helpers.leaf_table(
        diagram,
        (
            ("short-mitigate", "mitigate a short formation"),
            ("short-close", "close a short formation"),
        ),
        _short_transition_options,
        "reference",
    )
    detect = helpers.leaf(diagram, "short-detect", "detect short-formation candidates")
    helpers.on(detect, required=True)

    link = helpers.leaf(diagram, "crew-link", "link crew to diagram legs", "reference", "crew")
    helpers.option_flags(link, "--role", required=True)
    helpers.int_flags(link, "--from-seq", "--to-seq", required=True)

    helpers.leaf_table(
        diagram,
        (
            ("efficiency-day", "diagrams ranked by utilisation"),
            ("contingency", "contingency diagrams and verdicts"),
            ("snapshot", "planning counts and open risk"),
        ),
        lambda parser: helpers.on(parser, required=True),
    )
    plan = helpers.leaf(diagram, "plan", "forward planning board")
    helpers.dated_horizon(plan)
    report = helpers.leaf(diagram, "report", "planning activity over a range")
    helpers.range_args(report)
    handbook = helpers.leaf(diagram, "handbook", "operator handbook by topic")
    helpers.option_flags(handbook, "--topic", "--search")
    glossary = helpers.leaf(diagram, "glossary", "diagram terms as enforced")
    helpers.option_flags(glossary, "--term", "--search")
    standards = helpers.leaf(diagram, "standards", "enforced limits and intervals")
    helpers.option_flags(standards, "--standard", "--search")
