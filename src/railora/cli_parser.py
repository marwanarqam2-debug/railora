"""Argument-parser construction for the Railora CLI.

The parser is a pure declaration of the command surface; dispatch and
rendering live in :mod:`railora.cli`. Keeping the declaration separate
means the documented reference can be audited against one file.
"""

from __future__ import annotations

import argparse

from railora import __version__
from railora.cli_parser_commercial import add_commercial_commands
from railora.cli_parser_disruption import add_disruption_commands
from railora.cli_parser_helpers import args as _args
from railora.cli_parser_helpers import group as _group
from railora.cli_parser_helpers import on as _on
from railora.cli_parser_helpers import range_args as _range_args
from railora.cli_parser_helpers import status as _status
from railora.cli_parser_helpers import weekdays as _weekdays
from railora.cli_parser_operations import (
    add_operations_commands,
    add_stock_crew_commands,
)
from railora.cli_parser_station import (
    add_assistance_commands,
    add_lost_property_commands,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="railora",
        description="Rail network operations: stations, timetables, stock, crew, "
        "tickets, freight, possessions and incidents.",
    )
    parser.add_argument("--version", action="version", version=f"railora {__version__}")
    parser.add_argument("--db", default="railora.db", help="database file (default railora.db)")
    parser.add_argument("--actor", default=None, help="who is making changes (audited)")
    parser.add_argument("--json", action="store_true", help="machine-readable JSON output")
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

    station = _group(commands, "station", "stations")
    add = station.add_parser("add", help="add a station")
    _args(add, "code", "name")
    add.add_argument("--platforms", type=int, required=True)
    add.add_argument("--zone", type=int, default=1)
    add.add_argument("--step-free", action="store_true")
    add.add_argument("--opened-on", default=None)
    listing = station.add_parser("list", help="list stations")
    listing.add_argument("--zone", type=int, default=None)
    show = station.add_parser("show", help="show one station")
    show.add_argument("code")
    fadd = station.add_parser("facility-add", help="add a station facility")
    _args(fadd, "station", "code")
    fadd.add_argument("--kind", required=True)
    fadd.add_argument("--name", required=True)
    fadd.add_argument("--capacity", type=int, default=0)
    fadd.add_argument("--step-free", action="store_true")
    fadd.add_argument("--opens", default=None, help="opening time HH:MM")
    fadd.add_argument("--closes", default=None, help="closing time HH:MM")
    fadd.add_argument("--inspection-days", type=int, default=90)
    fadd.add_argument("--inspected-on", default=None, help="last inspection YYYY-MM-DD")
    flist = station.add_parser("facility-list", help="list station facilities")
    flist.add_argument("--station", default=None)
    _status(flist)
    flist.add_argument("--kind", default=None)
    for name in ("facility-show", "facility-reopen", "facility-access"):
        sub = station.add_parser(name, help=f"{name} for a station facility")
        _args(sub, "station", "code") if name != "facility-access" else sub.add_argument("station")
    fclose = station.add_parser("facility-close", help="close a facility or send it to maintenance")
    _args(fclose, "station", "code")
    fclose.add_argument("--reason", required=True)
    fclose.add_argument("--status", default="closed", help="closed or maintenance")
    finspect = station.add_parser("facility-inspect", help="record a facility inspection")
    _args(finspect, "station", "code")
    _on(finspect, required=True)
    finspect.add_argument("--outcome", default="pass", help="pass or fail")
    finspect.add_argument("--interval-days", type=int, default=None)
    foverdue = station.add_parser("facility-overdue", help="facilities past inspection due date")
    _on(foverdue, required=True)
    station.add_parser("facility-report", help="facilities by kind and status, with access gaps")
    add_lost_property_commands(station)
    add_assistance_commands(station)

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
    sstop.add_argument("--day-offset", type=int, default=0, help="1 for times after midnight")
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
    spattern = service.add_parser("pattern-create", help="create a weekday service pattern")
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
    spclone = service.add_parser("pattern-clone", help="clone a pattern under a new code")
    _args(spclone, "code", "new_code")
    spclone.add_argument("--valid-from", required=True)
    spclone.add_argument("--valid-to", required=True)
    spgen = service.add_parser("pattern-generate", help="generate draft services")
    spgen.add_argument("code")
    _range_args(spgen)

    add_stock_crew_commands(commands)

    add_commercial_commands(commands)
    add_disruption_commands(commands)

    add_operations_commands(commands)
    return parser
