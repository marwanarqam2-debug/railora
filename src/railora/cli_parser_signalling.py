"""Signal command declaration: register, routes, degraded, protection.

Declared apart from the operations parser, like the asset group, so
each declaration file stays readable whole. Leaves are declared
through the shared helpers as a table; dispatch lives in
:mod:`railora.cli_commands_signalling`.
"""

from __future__ import annotations

from railora.cli_parser_helpers import (
    SubParsers,
    dated_horizon,
    group,
    int_options,
    leaf,
    leaf_table,
    named_leaves,
    note,
    on,
    optional_options,
    range_args,
    required_options,
    section_pair,
    status,
)


def _window(parser: object) -> None:
    on(parser, required=True)  # type: ignore[arg-type]
    required_options(parser, "--start", "--end")  # type: ignore[arg-type]


def _filtered_list(signal: SubParsers, name: str, help_text: str) -> object:
    """A status/date/section filtered list leaf, as routes/degraded share."""
    parser = leaf(signal, name, help_text)
    status(parser)
    on(parser)
    section_pair(parser)
    return parser


def _horizon_plan(signal: SubParsers, name: str, help_text: str) -> None:
    """A dated plan leaf: required --on plus optional --horizon-days."""
    dated_horizon(leaf(signal, name, help_text))


def add_signal_commands(commands: SubParsers) -> None:
    """Declare the signal group: register to report in one table."""
    signal = group(commands, "signal", "signalling and train protection")
    add = leaf(signal, "add", "register a signal", "code")
    required_options(add, "--kind", "--name", "--installed")
    optional_options(add, "--station", "--asset", "--direction")
    section_pair(add)
    int_options(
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
    listing = _filtered_list(signal, "list", "signal register, open failures first")
    optional_options(listing, "--kind", "--station")  # type: ignore[arg-type]
    show = leaf(signal, "show", "one signal with failures and routes", "code")
    on(show)
    inspect = leaf(signal, "inspect", "inspect a signal", "code")
    on(inspect, required=True)
    required_options(inspect, "--inspector")
    optional_options(inspect, "--condition", "--severity", "--findings")
    named_leaves(signal, ("retire",), "a signal", "code")
    failure = leaf(signal, "failure-report", "report a signal failure", "code")
    required_options(failure, "--mode", "--severity", "--description", "--at")
    on(failure, required=True)
    restore = leaf(signal, "failure-restore", "restore a failed signal", "reference")
    required_options(restore, "--at")
    on(restore, required=True)
    note(restore)
    failures = leaf(signal, "failures", "signal failures, open first")
    status(failures)
    optional_options(failures, "--signal", "--mode")
    route = leaf(
        signal, "route-set", "set an interlocking route", "from_signal", "to_signal"
    )
    _window(route)
    optional_options(route, "--service", "--service-date")
    named_leaves(signal, ("route-release", "route-cancel"), "a route", "reference")
    _filtered_list(signal, "routes", "interlocking routes, set first")
    degraded = leaf(
        signal,
        "degraded-authorise",
        "authorise pilotman or single-line working",
        "from_code",
        "to_code",
    )
    _window(degraded)
    required_options(degraded, "--kind", "--pilotman", "--requested-by", "--reason")
    optional_options(degraded, "--failure")
    complete = leaf(
        signal, "degraded-complete", "complete degraded working", "reference"
    )
    optional_options(complete, "--end")
    named_leaves(signal, ("degraded-cancel",), "degraded working", "reference")
    _filtered_list(signal, "degraded-list", "degraded authorisations")
    fit = leaf(signal, "protection-fit", "fit train protection to a unit", "unit")
    required_options(fit, "--system", "--fitted")
    optional_options(fit, "--expires")
    protection = leaf(signal, "protection-list", "protection fitment by unit")
    optional_options(protection, "--system")
    named_leaves(signal, ("protection-show",), "protection fitment", "unit")
    check = leaf(
        signal, "protection-check", "check a unit against a route", "service", "date"
    )
    required_options(check, "--unit")
    spad = leaf(
        signal,
        "spad-record",
        "record a signal passed at danger",
        "code",
        "service",
        "date",
    )
    required_options(spad, "--at", "--description")
    optional_options(spad, "--driver")
    int_options(spad, optional=("--overshoot-m", "--incident"))
    spads = leaf(signal, "spad-list", "SPAD events, newest first")
    optional_options(spads, "--signal")
    spads.add_argument("--from", dest="from_date", default=None)
    spads.add_argument("--to", dest="to_date", default=None)
    range_args(leaf(signal, "report", "signalling report over a range"))
    _horizon_plan(signal, "inspection-plan", "overdue and upcoming signal inspections")
    preview = leaf(
        signal,
        "route-conflicts",
        "preview whether a route could be set",
        "from_signal",
        "to_signal",
    )
    _window(preview)
    _horizon_plan(signal, "protection-expiry", "protection certifications expiring")
    named_leaves(signal, ("failure-history",), "failure history", "code")
    leaf_table(
        signal,
        (
            ("reliability", "per-signal reliability over a range"),
            ("mode-pareto", "failure modes as a Pareto over a range"),
            ("place-reliability", "failures, degraded minutes and SPADs by place"),
            ("degraded-summary", "degraded working planned against actual"),
            ("spad-summary", "SPADs by signal, driver and overshoot band"),
            ("monthly-trend", "month-by-month signalling trend"),
            ("route-utilisation", "interlocking route minutes by section"),
            ("severity-summary", "failures by severity, weighted"),
            ("restoration-summary", "how quickly failures were restored"),
        ),
        range_args,
    )
    leaf_table(
        signal,
        (
            ("inventory", "signal register counted by kind, place and level"),
            ("protection-coverage", "fleet protection coverage on a day"),
            ("expiry-forecast", "protection certifications bucketed by time left"),
            ("service-coverage", "one day's services against protection demand"),
            ("coverage-report", "inventory, protection and service coverage"),
            ("demand-map", "highest protection level by section and station"),
            ("level-matrix", "signals and fleet at every protection level"),
        ),
        lambda dated: on(dated, required=True),
    )
    _horizon_plan(
        signal, "inspection-forecast", "signal inspections bucketed by due date"
    )
