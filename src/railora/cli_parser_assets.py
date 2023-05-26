"""Asset command declaration: register, inspections and restrictions.

Declared apart from the operations parser, like the depot group, so
each declaration file stays readable whole. Leaves are declared
through the shared helpers as a table; dispatch lives in
:mod:`railora.cli_commands_assets`.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from railora.cli_parser_helpers import group as _group
from railora.cli_parser_helpers import int_options as _ints
from railora.cli_parser_helpers import leaf as _leaf
from railora.cli_parser_helpers import named_leaves as _ref_leaves
from railora.cli_parser_helpers import note as _note
from railora.cli_parser_helpers import on as _on
from railora.cli_parser_helpers import optional_options as _optional
from railora.cli_parser_helpers import required_options as _required
from railora.cli_parser_helpers import status as _status

if TYPE_CHECKING:
    from railora.cli_parser_helpers import SubParsers


def _section_pair(parser: object) -> None:
    _optional(parser, "--section-from", "--section-to")  # type: ignore[arg-type]


def add_asset_commands(commands: SubParsers) -> None:
    """Declare the asset group: register, inspect, plan, restrict."""
    asset = _group(commands, "asset", "infrastructure assets and track inspections")
    add = _leaf(asset, "add", "register an infrastructure asset", "code")
    _required(add, "--kind", "--name", "--installed")
    _optional(add, "--station", "--condition", "--renewed-on")
    _section_pair(add)
    _ints(add, optional=("--life-years", "--interval-days"))
    add.add_argument("--renewal-cost", default="0")
    listing = _leaf(asset, "list", "asset register, worst condition first")
    _status(listing)
    _optional(listing, "--kind", "--condition", "--station")
    _section_pair(listing)
    _on(listing)
    show = _leaf(asset, "show", "one asset with inspections and work", "code")
    _on(show)
    renew = _leaf(asset, "renew", "record an asset renewal", "code")
    _on(renew, required=True)
    _optional(renew, "--condition", "--renewal-cost")
    _ref_leaves(asset, ("retire",), "an asset", "code")
    inspect = _leaf(asset, "inspect", "record a track inspection", "code")
    _on(inspect, required=True)
    _required(inspect, "--inspector", "--condition")
    _optional(inspect, "--severity", "--findings", "--owner")
    _section_pair(inspect)
    _ints(inspect, optional=("--restrict-kmh", "--restrict-days"))
    inspections = _leaf(asset, "inspections", "recorded inspections, newest first")
    _optional(inspections, "--asset", "--severity")
    work_add = _leaf(asset, "work-add", "raise a work order on an asset", "code")
    _required(work_add, "--title", "--severity", "--due")
    _optional(work_add, "--hazard")
    work_add.add_argument("--estimate", default="0")
    work_list = _leaf(asset, "work-list", "work orders by due date")
    _status(work_list)
    _optional(work_list, "--asset")
    _ints(work_list, optional=("--possession",))
    work_plan = _leaf(asset, "work-plan", "plan a work order into a possession", "reference")
    _ints(work_plan, required=("--possession",))
    work_done = _leaf(asset, "work-complete", "complete a work order", "reference")
    _on(work_done, required=True)
    _note(work_done)
    _optional(work_done, "--condition")
    work_done.add_argument("--renew", action="store_true")
    work_cancel = _leaf(asset, "work-cancel", "cancel a work order", "reference")
    _note(work_cancel)
    restrict = _leaf(asset, "restrict", "impose a speed restriction", "code")
    _ints(restrict, required=("--limit-kmh",))
    _on(restrict, required=True)
    _required(restrict, "--expires", "--reason")
    _section_pair(restrict)
    restrictions = _leaf(asset, "restrictions", "speed restrictions by expiry")
    _status(restrictions)
    _section_pair(restrictions)
    _on(restrictions)
    lift = _leaf(asset, "restriction-lift", "lift a speed restriction", "reference")
    _on(lift, required=True)
    _note(lift)
    speed = _leaf(asset, "speed", "effective speed limit on a section", "from_code", "to_code")
    _on(speed, required=True)
    for name, help_text in (
        ("inspection-plan", "overdue and upcoming asset inspections"),
        ("renewal-plan", "renewal candidates, risk and estimated cost"),
    ):
        plan = _leaf(asset, name, help_text)
        _on(plan, required=True)
        _ints(plan, optional=("--horizon-days",))
