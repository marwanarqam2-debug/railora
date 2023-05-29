"""Asset command declaration: register, inspections and restrictions.

Declared apart from the operations parser, like the depot group, so
each declaration file stays readable whole. Leaves are declared
through the shared helpers as a table; dispatch lives in
:mod:`railora.cli_commands_assets`.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from railora import cli_parser_helpers as helpers

if TYPE_CHECKING:
    from railora.cli_parser_helpers import SubParsers


def _section_pair(parser: object) -> None:
    helpers.optional_options(parser, "--section-from", "--section-to")  # type: ignore[arg-type]


def add_asset_commands(commands: SubParsers) -> None:
    """Declare the asset group: register, inspect, plan, restrict."""
    asset = helpers.group(commands, "asset", "infrastructure assets and track inspections")
    add = helpers.leaf(asset, "add", "register an infrastructure asset", "code")
    helpers.required_options(add, "--kind", "--name", "--installed")
    helpers.optional_options(add, "--station", "--condition", "--renewed-on")
    _section_pair(add)
    helpers.int_options(add, optional=("--life-years", "--interval-days"))
    add.add_argument("--renewal-cost", default="0")
    listing = helpers.leaf(asset, "list", "asset register, worst condition first")
    helpers.status(listing)
    helpers.optional_options(listing, "--kind", "--condition", "--station")
    _section_pair(listing)
    helpers.on(listing)
    show = helpers.leaf(asset, "show", "one asset with inspections and work", "code")
    helpers.on(show)
    renew = helpers.leaf(asset, "renew", "record an asset renewal", "code")
    helpers.on(renew, required=True)
    helpers.optional_options(renew, "--condition", "--renewal-cost")
    helpers.named_leaves(asset, ("retire",), "an asset", "code")
    inspect = helpers.leaf(asset, "inspect", "record a track inspection", "code")
    helpers.on(inspect, required=True)
    helpers.required_options(inspect, "--inspector", "--condition")
    helpers.optional_options(inspect, "--severity", "--findings", "--owner")
    _section_pair(inspect)
    helpers.int_options(inspect, optional=("--restrict-kmh", "--restrict-days"))
    inspections = helpers.leaf(asset, "inspections", "recorded inspections, newest first")
    helpers.optional_options(inspections, "--asset", "--severity")
    work_add = helpers.leaf(asset, "work-add", "raise a work order on an asset", "code")
    helpers.required_options(work_add, "--title", "--severity", "--due")
    helpers.optional_options(work_add, "--hazard")
    work_add.add_argument("--estimate", default="0")
    work_list = helpers.leaf(asset, "work-list", "work orders by due date")
    helpers.status(work_list)
    helpers.optional_options(work_list, "--asset")
    helpers.int_options(work_list, optional=("--possession",))
    work_plan = helpers.leaf(asset, "work-plan", "plan a work order into a possession", "reference")
    helpers.int_options(work_plan, required=("--possession",))
    work_done = helpers.leaf(asset, "work-complete", "complete a work order", "reference")
    helpers.on(work_done, required=True)
    helpers.note(work_done)
    helpers.optional_options(work_done, "--condition")
    work_done.add_argument("--renew", action="store_true")
    work_cancel = helpers.leaf(asset, "work-cancel", "cancel a work order", "reference")
    helpers.note(work_cancel)
    restrict = helpers.leaf(asset, "restrict", "impose a speed restriction", "code")
    helpers.int_options(restrict, required=("--limit-kmh",))
    helpers.on(restrict, required=True)
    helpers.required_options(restrict, "--expires", "--reason")
    _section_pair(restrict)
    restrictions = helpers.leaf(asset, "restrictions", "speed restrictions by expiry")
    helpers.status(restrictions)
    _section_pair(restrictions)
    helpers.on(restrictions)
    lift = helpers.leaf(asset, "restriction-lift", "lift a speed restriction", "reference")
    helpers.on(lift, required=True)
    helpers.note(lift)
    speed = helpers.leaf(
        asset, "speed", "effective speed limit on a section", "from_code", "to_code"
    )
    helpers.on(speed, required=True)
    for name, help_text in (
        ("inspection-plan", "overdue and upcoming asset inspections"),
        ("renewal-plan", "renewal candidates, risk and estimated cost"),
    ):
        plan = helpers.leaf(asset, name, help_text)
        helpers.on(plan, required=True)
        helpers.int_options(plan, optional=("--horizon-days",))
