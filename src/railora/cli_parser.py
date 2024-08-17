"""Argument-parser construction for the Railora CLI.

The parser is a pure declaration of the command surface; dispatch and
rendering live in :mod:`railora.cli`. Keeping the declaration separate
means the documented reference can be audited against one file.
"""

from __future__ import annotations

import argparse

from railora import __version__
from railora.cli_parser_capacity import add_capacity_commands
from railora.cli_parser_capital import add_capital_commands
from railora.cli_parser_commercial import add_commercial_commands
from railora.cli_parser_diagrams import add_diagram_commands
from railora.cli_parser_disruption import add_disruption_commands
from railora.cli_parser_helpers import args as _args
from railora.cli_parser_helpers import group as _group
from railora.cli_parser_helpers import on as _on
from railora.cli_parser_helpers import range_args as _range_args
from railora.cli_parser_helpers import status as _status
from railora.cli_parser_helpers import weekdays as _weekdays
from railora.cli_parser_operations import add_operations_commands
from railora.cli_parser_passenger import add_passenger_commands
from railora.cli_parser_performance import add_performance_commands
from railora.cli_parser_power import add_power_commands
from railora.cli_parser_revenue import add_revenue_commands
from railora.cli_parser_station import add_station_commands
from railora.cli_parser_stock_crew import add_stock_crew_commands
from railora.cli_parser_structures import add_structure_commands
from railora.cli_parser_wagon import add_wagon_commands
from railora.cli_parser_welfare import add_welfare_commands


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="railora",
        description="Rail network operations: stations, timetables, stock, crew, "
        "tickets, freight, possessions and incidents.",
    )
    parser.add_argument("--version", action="version", version=f"railora {__version__}")
    parser.add_argument(
        "--db", default="railora.db", help="database file (default railora.db)"
    )
    parser.add_argument("--actor", default=None, help="who is making changes (audited)")
    parser.add_argument(
        "--json", action="store_true", help="machine-readable JSON output"
    )
    parser.add_argument(
        "--log-level",
        default="warning",
        choices=("debug", "info", "warning", "error"),
        help="structured JSON logging level (stderr)",
    )
    commands = parser.add_subparsers(dest="command", required=True)

    commands.add_parser("init", help="create or migrate the database")
    health_cmd = commands.add_parser(
        "health", help="database integrity, counts and operational warnings"
    )
    _on(health_cmd)
    healthcheck_cmd = commands.add_parser(
        "healthcheck", help="probe verdict: exit non-zero when degraded"
    )
    _on(healthcheck_cmd)
    diagnostics_cmd = commands.add_parser(
        "diagnostics", help="health, table counts, export fingerprint and contracts"
    )
    _on(diagnostics_cmd)
    quality_cmd = commands.add_parser(
        "data-quality", help="cross-register coherence checks over stored data"
    )
    quality_cmd.add_argument(
        "--min-severity",
        default="warning",
        choices=("warning", "error"),
        help="drop warnings from findings (totals still count them)",
    )
    quality_cmd.add_argument(
        "--check",
        default=None,
        help="narrow findings to one check family (totals still count every family)",
    )
    quality_cmd.add_argument(
        "--table",
        default=None,
        help="narrow findings to one register (totals still count every register)",
    )
    quality_cmd.add_argument(
        "--catalogue",
        action="store_true",
        help="list every check family with its severity and meaning, without scanning",
    )

    add_station_commands(commands)

    section = _group(commands, "section", "track sections")
    sadd = section.add_parser("add", help="add a track section")
    _args(sadd, "from_code", "to_code")
    sadd.add_argument("--length-m", type=int, required=True)
    sadd.add_argument("--tracks", type=int, default=2)
    sadd.add_argument("--max-speed-kmh", type=int, default=100)
    sadd.add_argument("--electrified", action="store_true")
    slist = section.add_parser("list", help="list sections")
    slist.add_argument("--station", default=None)

    route = commands.add_parser("route", help="shortest route between two stations")
    _args(route, "origin", "destination")
    journey = commands.add_parser("journey", help="plan direct and one-change journeys")
    _args(journey, "origin", "destination")
    journey.add_argument("date")
    journey.add_argument("--after", default=None, help="earliest departure HH:MM")
    journey.add_argument("--max-changes", type=int, default=1, help="0 or 1")
    journey.add_argument("--min-connection", type=int, default=10, help="minutes")
    journey.add_argument("--limit", type=int, default=10)

    service = _group(commands, "service", "timetabled services")
    screate = service.add_parser("create", help="create a draft service")
    _args(screate, "code", "date")
    screate.add_argument("--kind", default="passenger")
    sstop = service.add_parser("stop", help="append a stop to a draft service")
    _args(sstop, "code", "date")
    sstop.add_argument("station")
    sstop.add_argument("--arr", default=None, help="arrival HH:MM")
    sstop.add_argument("--dep", default=None, help="departure HH:MM")
    sstop.add_argument(
        "--day-offset", type=int, default=0, help="1 for times after midnight"
    )
    sstop.add_argument("--platform", type=int, default=1)
    slist = service.add_parser("list", help="list services")
    slist.add_argument("--date", default=None)
    _status(slist)
    sshow = service.add_parser("show", help="show one service with stops")
    _args(sshow, "code", "date")
    for name in ("publish", "complete", "cancel", "conflicts", "validate"):
        sub = service.add_parser(name, help=f"{name} a service")
        _args(sub, "code", "date")
    scopy = service.add_parser("copy", help="copy a service to another date as a draft")
    _args(scopy, "code", "date")
    _args(scopy, "new_code", "new_date")
    srepeat = service.add_parser("repeat", help="copy a service across a date range")
    _args(srepeat, "code", "date")
    srepeat.add_argument("--from", dest="start_date", required=True)
    srepeat.add_argument("--to", dest="end_date", required=True)
    _weekdays(srepeat)
    spattern = service.add_parser(
        "pattern-create", help="create a weekday service pattern"
    )
    spattern.add_argument("code")
    spattern.add_argument("--kind", default="passenger")
    _weekdays(spattern)
    spattern.add_argument("--valid-from", required=True)
    spattern.add_argument("--valid-to", required=True)
    spstop = service.add_parser("pattern-stop", help="append a stop to a pattern")
    spstop.add_argument("code")
    spstop.add_argument("station")
    spstop.add_argument("--arr", default=None, help="arrival HH:MM")
    spstop.add_argument("--dep", default=None, help="departure HH:MM")
    spstop.add_argument("--day-offset", type=int, default=0)
    spstop.add_argument("--platform", type=int, default=1)
    spshow = service.add_parser("pattern-show", help="show a pattern with stops")
    spshow.add_argument("code")
    splist = service.add_parser("pattern-list", help="list service patterns")
    _status(splist)
    for name in ("pattern-activate", "pattern-deactivate", "pattern-coverage"):
        sub = service.add_parser(name, help=f"{name} a service pattern")
        sub.add_argument("code")
    spclone = service.add_parser(
        "pattern-clone", help="clone a pattern under a new code"
    )
    _args(spclone, "code", "new_code")
    spclone.add_argument("--valid-from", required=True)
    spclone.add_argument("--valid-to", required=True)
    spgen = service.add_parser("pattern-generate", help="generate draft services")
    spgen.add_argument("code")
    _range_args(spgen)
    for name, help_text in (
        ("conflict-diagnose", "measured conflict diagnosis for a service"),
        ("conflict-proposals", "scored conflict resolution proposals"),
        ("publish-check", "conflict-free publication gate verdict"),
    ):
        sub = service.add_parser(name, help=help_text)
        _args(sub, "code", "date")
        if name == "publish-check":
            sub.add_argument(
                "--strict", action="store_true", help="count draft services too"
            )
        else:
            sub.add_argument(
                "--include-drafts", action="store_true", help="count draft services too"
            )
    capply = service.add_parser("conflict-apply", help="apply a feasible proposal")
    _args(capply, "code", "date", "proposal")
    capply.add_argument(
        "--include-drafts", action="store_true", help="count draft services too"
    )
    cday = service.add_parser("conflict-day", help="whole-day conflict diagnosis")
    cday.add_argument("date")
    cday.add_argument(
        "--published-only", action="store_true", help="ignore draft services"
    )
    crecur = service.add_parser(
        "conflict-recurring", help="recurring conflicts by code"
    )
    crecur.add_argument("code")
    _range_args(crecur)

    add_stock_crew_commands(commands)

    add_commercial_commands(commands)
    add_disruption_commands(commands)

    add_operations_commands(commands)
    add_structure_commands(commands)
    add_power_commands(commands)
    add_diagram_commands(commands)
    add_passenger_commands(commands)
    add_performance_commands(commands)
    add_welfare_commands(commands)
    add_wagon_commands(commands)
    add_capital_commands(commands)
    add_revenue_commands(commands)
    add_capacity_commands(commands)
    return parser
