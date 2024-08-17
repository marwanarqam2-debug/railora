"""Depot command declaration: roads, stabling and shunting.

Split from :mod:`railora.cli_parser_operations` with the depot
dispatch, so each operations declaration file stays readable whole.
Leaves are declared through the shared helpers as a table.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from railora.cli_parser_helpers import group as _group
from railora.cli_parser_helpers import leaf as _leaf
from railora.cli_parser_helpers import named_leaves as _ref_leaves
from railora.cli_parser_helpers import on as _on
from railora.cli_parser_helpers import optional_options as _optional
from railora.cli_parser_helpers import required_options as _required
from railora.cli_parser_helpers import status as _status

if TYPE_CHECKING:
    from railora.cli_parser_helpers import SubParsers


def add_depot_commands(commands: SubParsers) -> None:
    """Declare the depot group: depots, roads, stabling, shunts."""
    depot = _group(commands, "depot", "depots, stabling and shunting")
    dadd = _leaf(depot, "add", "add a depot at a station", "code")
    _required(dadd, "--station", "--name")
    dlist = _leaf(depot, "list", "list depots")
    _status(dlist)
    _optional(dlist, "--station")
    _ref_leaves(depot, ("show", "close"), "a depot", "code")
    radd = _leaf(depot, "road-add", "add a road to a depot", "depot", "code")
    _required(radd, "--kind")
    radd.add_argument("--length-m", type=int, required=True)
    radd.add_argument("--electrified", action="store_true")
    rlist = _leaf(depot, "road-list", "list depot roads", "depot")
    _status(rlist)
    for name in ("road-close", "road-open"):
        _leaf(depot, name, f"{name} a depot road", "depot", "code")
    stable = _leaf(depot, "stable", "stable a unit on a road", "depot", "road", "unit")
    _on(stable, required=True)
    _required(stable, "--at")
    _optional(stable, "--planned-out-on", "--planned-out-at", "--service", "--date")
    sform = _leaf(
        depot,
        "stable-formation",
        "stable a service formation together",
        "depot",
        "road",
        "service",
        "date",
    )
    _required(sform, "--at")
    _optional(sform, "--planned-out-on", "--planned-out-at")
    depart = _leaf(depot, "depart", "depart a stabled unit", "reference")
    _on(depart, required=True)
    _required(depart, "--at")
    _optional(depart, "--service", "--date")
    dform = _leaf(
        depot,
        "depart-formation",
        "depart a formation together",
        "depot",
        "service",
        "date",
    )
    _required(dform, "--at")
    slist = _leaf(depot, "stabling-list", "list stabling allocations")
    _optional(slist, "--depot", "--road", "--unit")
    _status(slist)
    shunt = _leaf(depot, "shunt-plan", "plan a shunt move", "depot", "unit")
    _required(
        shunt, "--from-road", "--to-road", "--start", "--end", "--driver", "--shunter"
    )
    _on(shunt, required=True)
    _optional(shunt, "--reason")
    mlist = _leaf(depot, "shunt-list", "list shunt moves")
    _optional(mlist, "--depot", "--unit")
    _status(mlist)
    _on(mlist)
    _ref_leaves(
        depot, ("shunt-authorise", "shunt-complete", "shunt-cancel"), "a shunt move"
    )
    dreport = _leaf(depot, "report", "stabling occupancy and forecast")
    _optional(dreport, "--depot")
    _on(dreport)
