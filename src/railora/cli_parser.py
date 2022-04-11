"""Argument-parser construction for the Railora CLI.

The parser is a pure declaration of the command surface; dispatch and
rendering live in :mod:`railora.cli`. Keeping the declaration separate
means the documented reference can be audited against one file.
"""

from __future__ import annotations

import argparse

from railora import __version__


def _group(
    commands: argparse._SubParsersAction[argparse.ArgumentParser],
    name: str,
    help_text: str,
) -> argparse._SubParsersAction[argparse.ArgumentParser]:
    """One command group whose leaf dest is ``<name>_command``."""
    return commands.add_parser(name, help=help_text).add_subparsers(
        dest=f"{name}_command", required=True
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
    commands.add_parser("health", help="database integrity and headline counts")

    station = _group(commands, "station", "stations")
    add = station.add_parser("add", help="add a station")
    add.add_argument("code")
    add.add_argument("name")
    add.add_argument("--platforms", type=int, required=True)
    add.add_argument("--zone", type=int, default=1)
    add.add_argument("--step-free", action="store_true")
    add.add_argument("--opened-on", default=None)
    listing = station.add_parser("list", help="list stations")
    listing.add_argument("--zone", type=int, default=None)
    show = station.add_parser("show", help="show one station")
    show.add_argument("code")

    section = _group(commands, "section", "track sections")
    sadd = section.add_parser("add", help="add a track section")
    sadd.add_argument("from_code")
    sadd.add_argument("to_code")
    sadd.add_argument("--length-m", type=int, required=True)
    sadd.add_argument("--tracks", type=int, default=2)
    sadd.add_argument("--max-speed-kmh", type=int, default=100)
    sadd.add_argument("--electrified", action="store_true")
    slist = section.add_parser("list", help="list sections")
    slist.add_argument("--station", default=None)

    route = commands.add_parser("route", help="shortest route between two stations")
    route.add_argument("origin")
    route.add_argument("destination")

    service = _group(commands, "service", "timetabled services")
    screate = service.add_parser("create", help="create a draft service")
    screate.add_argument("code")
    screate.add_argument("date")
    screate.add_argument("--kind", default="passenger")
    sstop = service.add_parser("stop", help="append a stop to a draft service")
    sstop.add_argument("code")
    sstop.add_argument("date")
    sstop.add_argument("station")
    sstop.add_argument("--arr", default=None, help="arrival HH:MM")
    sstop.add_argument("--dep", default=None, help="departure HH:MM")
    sstop.add_argument("--day-offset", type=int, default=0, help="1 for times after midnight")
    sstop.add_argument("--platform", type=int, default=1)
    slist = service.add_parser("list", help="list services")
    slist.add_argument("--date", default=None)
    slist.add_argument("--status", default=None)
    sshow = service.add_parser("show", help="show one service with stops")
    sshow.add_argument("code")
    sshow.add_argument("date")
    for name in ("publish", "complete", "cancel", "conflicts", "validate"):
        sub = service.add_parser(name, help=f"{name} a service")
        sub.add_argument("code")
        sub.add_argument("date")
    scopy = service.add_parser("copy", help="copy a service to another date as a draft")
    scopy.add_argument("code")
    scopy.add_argument("date")
    scopy.add_argument("new_code")
    scopy.add_argument("new_date")
    srepeat = service.add_parser("repeat", help="copy a service across a date range")
    srepeat.add_argument("code")
    srepeat.add_argument("date")
    srepeat.add_argument("--from", dest="start_date", required=True)
    srepeat.add_argument("--to", dest="end_date", required=True)
    srepeat.add_argument(
        "--weekdays",
        default="0,1,2,3,4,5,6",
        help="comma-separated weekdays, 0=Monday (default every day)",
    )

    stock_cmd = _group(commands, "stock", "rolling stock")
    uadd = stock_cmd.add_parser("add", help="add a stock unit")
    uadd.add_argument("code")
    uadd.add_argument("--kind", required=True)
    uadd.add_argument("--power", required=True)
    uadd.add_argument("--home", required=True)
    uadd.add_argument("--seats", type=int, default=0)
    uadd.add_argument("--capacity-kg", type=int, default=0)
    uadd.add_argument("--max-speed-kmh", type=int, default=100)
    ulist = stock_cmd.add_parser("list", help="list stock units")
    ulist.add_argument("--status", default=None)
    ustatus = stock_cmd.add_parser("status", help="change a unit status")
    ustatus.add_argument("code")
    ustatus.add_argument("status")
    for name in ("assign", "unassign"):
        sub = stock_cmd.add_parser(name, help=f"{name} a unit to a service formation")
        sub.add_argument("service")
        sub.add_argument("date")
        sub.add_argument("unit")

    crew_cmd = _group(commands, "crew", "crew and rostering")
    cadd = crew_cmd.add_parser("add", help="add a crew member")
    cadd.add_argument("code")
    cadd.add_argument("name")
    cadd.add_argument("--role", required=True)
    cadd.add_argument("--home", required=True)
    clist = crew_cmd.add_parser("list", help="list crew members")
    clist.add_argument("--role", default=None)
    cqual = crew_cmd.add_parser("qualify", help="qualify a member for a station")
    cqual.add_argument("code")
    cqual.add_argument("station")
    cassign = crew_cmd.add_parser("assign", help="roster a member on a service")
    cassign.add_argument("service")
    cassign.add_argument("date")
    cassign.add_argument("crew")
    cready = crew_cmd.add_parser("readiness", help="stock and crew readiness of a service")
    cready.add_argument("service")
    cready.add_argument("date")

    fare_cmd = _group(commands, "fare", "fare products")
    fadd = fare_cmd.add_parser("add", help="add a fare product")
    fadd.add_argument("code")
    fadd.add_argument("name")
    fadd.add_argument("--base", required=True, help="base price, e.g. 5.00")
    fadd.add_argument("--per-zone", required=True, help="per-zone price, e.g. 3.00")
    fadd.add_argument("--first-percent", type=int, default=150)
    fadd.add_argument("--non-refundable", action="store_true")
    fare_cmd.add_parser("list", help="list fare products")
    fquote = fare_cmd.add_parser("quote", help="quote a fare between stations")
    fquote.add_argument("fare")
    fquote.add_argument("origin")
    fquote.add_argument("destination")
    fquote.add_argument("--class", dest="travel_class", default="standard")

    ticket_cmd = _group(commands, "ticket", "ticket sales")
    tsell = ticket_cmd.add_parser("sell", help="sell a ticket")
    tsell.add_argument("service")
    tsell.add_argument("date")
    tsell.add_argument("fare")
    tsell.add_argument("origin")
    tsell.add_argument("destination")
    tsell.add_argument("--class", dest="travel_class", default="standard")
    trefund = ticket_cmd.add_parser("refund", help="refund a ticket")
    trefund.add_argument("reference")
    tlist = ticket_cmd.add_parser("list", help="list tickets for a service")
    tlist.add_argument("service")
    tlist.add_argument("date")
    tlist.add_argument("--status", default=None)
    tshow = ticket_cmd.add_parser("show", help="show one ticket")
    tshow.add_argument("reference")
    tcheck = ticket_cmd.add_parser("check-in", help="check in a sold ticket")
    tcheck.add_argument("reference")

    pass_cmd = _group(commands, "pass", "season passes")
    psell = pass_cmd.add_parser("sell", help="sell a season pass")
    psell.add_argument("fare")
    psell.add_argument("origin")
    psell.add_argument("destination")
    psell.add_argument("--from", dest="valid_from", required=True, help="first valid date")
    psell.add_argument("--days", type=int, required=True, help="7, 30 or 90")
    psell.add_argument("--class", dest="travel_class", default="standard")
    pshow = pass_cmd.add_parser("show", help="show one season pass")
    pshow.add_argument("reference")
    plist = pass_cmd.add_parser("list", help="list season passes")
    plist.add_argument("--status", default=None)
    plist.add_argument("--valid-on", default=None, help="only passes valid on DATE")
    pvalidate = pass_cmd.add_parser("validate", help="check a pass covers a journey")
    pvalidate.add_argument("reference")
    pvalidate.add_argument("origin")
    pvalidate.add_argument("destination")
    pvalidate.add_argument("--on", dest="on_date", required=True, help="travel date")
    prefund = pass_cmd.add_parser("refund", help="refund a season pass")
    prefund.add_argument("reference")

    freight_cmd = _group(commands, "freight", "freight consignments")
    gbook = freight_cmd.add_parser("book", help="book a consignment")
    gbook.add_argument("service")
    gbook.add_argument("date")
    gbook.add_argument("origin")
    gbook.add_argument("destination")
    gbook.add_argument("--commodity", required=True)
    gbook.add_argument("--weight-kg", type=int, required=True)
    gbook.add_argument("--rate-per-kg", required=True, help="rate per kg, e.g. 0.12")
    for name in ("load", "depart", "deliver", "cancel"):
        sub = freight_cmd.add_parser(name, help=f"{name} a consignment")
        sub.add_argument("reference")
    glist = freight_cmd.add_parser("list", help="list consignments for a service")
    glist.add_argument("service")
    glist.add_argument("date")
    glist.add_argument("--status", default=None)

    poss_cmd = _group(commands, "possession", "engineering possessions")
    ppropose = poss_cmd.add_parser("propose", help="propose a section closure")
    ppropose.add_argument("from_code")
    ppropose.add_argument("to_code")
    ppropose.add_argument("date")
    ppropose.add_argument("--start", required=True, help="HH:MM")
    ppropose.add_argument("--end", required=True, help="HH:MM")
    ppropose.add_argument("--reason", required=True)
    for name in ("approve", "activate", "complete", "cancel", "conflicts", "show"):
        sub = poss_cmd.add_parser(name, help=f"{name} a possession")
        sub.add_argument("id", type=int)
    plist = poss_cmd.add_parser("list", help="list possessions")
    plist.add_argument("--date", default=None)
    plist.add_argument("--status", default=None)

    inc_cmd = _group(commands, "incident", "incident recording")
    ireport = inc_cmd.add_parser("report", help="report an incident on a service")
    ireport.add_argument("service")
    ireport.add_argument("date")
    ireport.add_argument("--category", required=True)
    ireport.add_argument("--severity", required=True)
    ireport.add_argument("--delay-min", type=int, required=True)
    ireport.add_argument("--description", required=True)
    ireport.add_argument("--at-station", default=None)
    for name in ("investigate", "resolve", "show", "propagation"):
        sub = inc_cmd.add_parser(name, help=f"{name} an incident")
        sub.add_argument("id", type=int)
    ilist = inc_cmd.add_parser("list", help="list incidents")
    ilist.add_argument("--status", default=None)
    ilist.add_argument("--service", default=None)

    report_cmd = _group(commands, "report", "operational reports")
    rdaily = report_cmd.add_parser("daily", help="daily operations summary")
    rdaily.add_argument("date")
    rboard = report_cmd.add_parser("board", help="departure board for a station")
    rboard.add_argument("station")
    rboard.add_argument("date")
    rboard.add_argument("--after", default=None, help="only departures at/after HH:MM")
    rboard.add_argument("--limit", type=int, default=50)
    rrevenue = report_cmd.add_parser("revenue", help="ticket revenue by fare product")
    rrevenue.add_argument("--date", default=None)
    report_cmd.add_parser("overview", help="network overview")
    report_cmd.add_parser("metrics", help="prometheus text metrics")
    rload = report_cmd.add_parser("load", help="seats sold against formation capacity")
    rload.add_argument("service")
    rload.add_argument("date")

    export_cmd = commands.add_parser("export", help="export network as JSON or CSV")
    export_cmd.add_argument("path")
    export_cmd.add_argument("--csv", action="store_true", help="stations as CSV")
    import_cmd = commands.add_parser("import", help="import a network JSON export")
    import_cmd.add_argument("path")
    backup_cmd = commands.add_parser("backup", help="back up the database to a new file")
    backup_cmd.add_argument("path")
    restore_cmd = commands.add_parser("restore", help="restore a backup over the database")
    restore_cmd.add_argument("path")
    restore_cmd.add_argument("--force", action="store_true")

    actor_cmd = _group(commands, "actor", "actor registry and strict mode")
    aregister = actor_cmd.add_parser("register", help="register an actor")
    aregister.add_argument("name")
    aregister.add_argument("--role", default="operator")
    actor_cmd.add_parser("list", help="list registered actors")
    astrict = actor_cmd.add_parser("strict", help="enable or disable strict actors")
    astrict.add_argument("state", choices=("on", "off"))

    audit = _group(commands, "audit", "audit trail")
    alist = audit.add_parser("list", help="recent audit entries")
    alist.add_argument("--entity", default=None)
    alist.add_argument("--limit", type=int, default=100)
    return parser
