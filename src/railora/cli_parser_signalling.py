"""Signal command declaration: register, routes, degraded, protection.

Declared apart from the operations parser, like the asset group, so
each declaration file stays readable whole. Leaves are declared
through the shared helpers as a table; dispatch lives in
:mod:`railora.cli_commands_signalling`.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from railora import cli_parser_helpers as helpers

if TYPE_CHECKING:
    from railora.cli_parser_helpers import SubParsers


def _section_pair(parser: object) -> None:
    helpers.optional_options(parser, "--section-from", "--section-to")  # type: ignore[arg-type]


def _window(parser: object) -> None:
    helpers.on(parser, required=True)  # type: ignore[arg-type]
    helpers.required_options(parser, "--start", "--end")  # type: ignore[arg-type]


def add_signal_commands(commands: SubParsers) -> None:
    """Declare the signal group: register to report in one table."""
    signal = helpers.group(commands, "signal", "signalling and train protection")
    add = helpers.leaf(signal, "add", "register a signal", "code")
    helpers.required_options(add, "--kind", "--name", "--installed")
    helpers.optional_options(add, "--station", "--asset", "--direction")
    _section_pair(add)
    helpers.int_options(
        add,
        optional=(
            "--position-m",
            "--aspects",
            "--sighting-m",
            "--overlap-m",
            "--protection-level",
            "--interval-days",
        ),
    )
    listing = helpers.leaf(signal, "list", "signal register, open failures first")
    helpers.status(listing)
    helpers.optional_options(listing, "--kind", "--station")
    _section_pair(listing)
    helpers.on(listing)
    show = helpers.leaf(signal, "show", "one signal with failures and routes", "code")
    helpers.on(show)
    inspect = helpers.leaf(signal, "inspect", "inspect a signal", "code")
    helpers.on(inspect, required=True)
    helpers.required_options(inspect, "--inspector")
    helpers.optional_options(inspect, "--condition", "--severity", "--findings")
    helpers.named_leaves(signal, ("retire",), "a signal", "code")
    failure = helpers.leaf(signal, "failure-report", "report a signal failure", "code")
    helpers.required_options(failure, "--mode", "--severity", "--description", "--at")
    helpers.on(failure, required=True)
    restore = helpers.leaf(signal, "failure-restore", "restore a failed signal", "reference")
    helpers.required_options(restore, "--at")
    helpers.on(restore, required=True)
    helpers.note(restore)
    failures = helpers.leaf(signal, "failures", "signal failures, open first")
    helpers.status(failures)
    helpers.optional_options(failures, "--signal", "--mode")
    route = helpers.leaf(
        signal, "route-set", "set an interlocking route", "from_signal", "to_signal"
    )
    _window(route)
    helpers.optional_options(route, "--service", "--service-date")
    helpers.named_leaves(signal, ("route-release", "route-cancel"), "a route", "reference")
    routes = helpers.leaf(signal, "routes", "interlocking routes, set first")
    helpers.status(routes)
    helpers.on(routes)
    _section_pair(routes)
    degraded = helpers.leaf(
        signal,
        "degraded-authorise",
        "authorise pilotman or single-line working",
        "from_code",
        "to_code",
    )
    _window(degraded)
    helpers.required_options(degraded, "--kind", "--pilotman", "--requested-by", "--reason")
    helpers.optional_options(degraded, "--failure")
    complete = helpers.leaf(signal, "degraded-complete", "complete degraded working", "reference")
    helpers.optional_options(complete, "--end")
    helpers.named_leaves(signal, ("degraded-cancel",), "degraded working", "reference")
    degraded_list = helpers.leaf(signal, "degraded-list", "degraded authorisations")
    helpers.status(degraded_list)
    helpers.on(degraded_list)
    _section_pair(degraded_list)
    fit = helpers.leaf(signal, "protection-fit", "fit train protection to a unit", "unit")
    helpers.required_options(fit, "--system", "--fitted")
    helpers.optional_options(fit, "--expires")
    protection = helpers.leaf(signal, "protection-list", "protection fitment by unit")
    helpers.optional_options(protection, "--system")
    helpers.named_leaves(signal, ("protection-show",), "protection fitment", "unit")
    check = helpers.leaf(
        signal, "protection-check", "check a unit against a route", "service", "date"
    )
    helpers.required_options(check, "--unit")
    spad = helpers.leaf(
        signal, "spad-record", "record a signal passed at danger", "code", "service", "date"
    )
    helpers.required_options(spad, "--at", "--description")
    helpers.optional_options(spad, "--driver")
    helpers.int_options(spad, optional=("--overshoot-m", "--incident"))
    spads = helpers.leaf(signal, "spad-list", "SPAD events, newest first")
    helpers.optional_options(spads, "--signal")
    spads.add_argument("--from", dest="from_date", default=None)
    spads.add_argument("--to", dest="to_date", default=None)
    helpers.range_args(helpers.leaf(signal, "report", "signalling report over a range"))
