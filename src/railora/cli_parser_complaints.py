"""Complaint command declaration: filing, SLA clocks and recovery.

Declared apart from the operations parser, like the asset and signal
groups, so each declaration file stays readable whole. Dispatch
lives in :mod:`railora.cli_commands_complaints`.
"""

from __future__ import annotations

from railora import cli_parser_helpers as helpers
from railora.cli_parser_helpers import SubParsers


def add_complaint_commands(commands: SubParsers) -> None:
    """Declare the complaint group."""
    comp = helpers.group(
        commands, "complaint", "customer complaints and service recovery"
    )
    cfile = helpers.leaf(comp, "file", "take a customer complaint in")
    helpers.required_options(
        cfile,
        "--channel",
        "--category",
        "--severity",
        "--name",
        "--contact",
        "--summary",
    )
    helpers.on(cfile, required=True)
    helpers.optional_options(
        cfile, "--detail", "--ticket", "--service", "--date", "--station", "--member"
    )
    helpers.int_options(cfile, optional=("--incident",))
    helpers.named_leaves(comp, ("show", "notes"), "a complaint")
    clist = helpers.leaf(comp, "list", "list complaints, soonest resolution due first")
    helpers.status(clist)
    helpers.optional_options(
        clist, "--category", "--station", "--assignee", "--severity"
    )
    ctriage = helpers.leaf(comp, "triage", "assign a complaint owner", "reference")
    helpers.required_options(ctriage, "--assign")
    helpers.on(ctriage, required=True)
    helpers.optional_options(ctriage, "--severity")
    cinvestigate = helpers.leaf(
        comp, "investigate", "start investigating a complaint", "reference"
    )
    helpers.on(cinvestigate, required=True)
    cnote = helpers.leaf(
        comp, "note", "add an investigation or response note", "reference"
    )
    helpers.required_options(cnote, "--note")
    helpers.on(cnote, required=True)
    cnote.add_argument("--kind", default="investigation")
    cresolve = helpers.leaf(
        comp, "resolve", "resolve a complaint with one outcome", "reference"
    )
    helpers.required_options(cresolve, "--outcome")
    helpers.on(cresolve, required=True)
    cresolve.add_argument("--amount", default="0")
    helpers.note(cresolve)
    helpers.optional_options(cresolve, "--root-cause-category", "--root-cause")
    cclose = helpers.leaf(comp, "close", "close a resolved complaint", "reference")
    helpers.on(cclose, required=True)
    creopen = helpers.leaf(comp, "reopen", "reopen a resolved complaint", "reference")
    helpers.required_options(creopen, "--reason")
    helpers.on(creopen, required=True)
    helpers.on(
        helpers.leaf(comp, "escalate", "escalate complaints past their SLA clocks"),
        required=True,
    )
    helpers.on(
        helpers.leaf(comp, "sla", "open complaints against their SLA clocks"),
        required=True,
    )
    helpers.range_args(
        helpers.leaf(comp, "report", "complaint volume, SLA and recovery money")
    )
