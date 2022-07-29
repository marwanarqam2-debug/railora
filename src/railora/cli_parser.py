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


def _args(parser: argparse.ArgumentParser, *names: str) -> None:
    """Positional arguments in order, e.g. ``_args(sub, "code", "date")``."""
    for name in names:
        parser.add_argument(name)


def _status(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--status", default=None)


def _id(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("id", type=int)


def _on(parser: argparse.ArgumentParser, *, required: bool = False) -> None:
    parser.add_argument("--on", dest="on_date", required=required, default=None)


def _note(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--note", default=None)


def _range_args(
    parser: argparse.ArgumentParser,
    from_dest: str = "from_date",
    to_dest: str = "to_date",
) -> None:
    parser.add_argument("--from", dest=from_dest, required=True)
    parser.add_argument("--to", dest=to_dest, required=True)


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
    _status(ulist)
    ustatus = stock_cmd.add_parser("status", help="change a unit status")
    _args(ustatus, "code", "status")
    for name in ("assign", "unassign"):
        sub = stock_cmd.add_parser(name, help=f"{name} a unit to a service formation")
        _args(sub, "service", "date")
        sub.add_argument("unit")
    mschedule = stock_cmd.add_parser("maintenance-schedule", help="schedule maintenance for a unit")
    mschedule.add_argument("unit")
    mschedule.add_argument("--kind", default="scheduled")
    mschedule.add_argument("--description", required=True)
    mschedule.add_argument("--due", required=True, help="due date YYYY-MM-DD")
    mschedule.add_argument("--estimate", default="0.00", help="estimated cost, e.g. 450.00")
    mlist = stock_cmd.add_parser("maintenance-list", help="list maintenance records")
    mlist.add_argument("--unit", default=None)
    _status(mlist)
    mstart = stock_cmd.add_parser(
        "maintenance-start", help="maintenance-start a maintenance record"
    )
    _id(mstart)
    _on(mstart)
    mcomplete = stock_cmd.add_parser(
        "maintenance-complete", help="maintenance-complete a maintenance record"
    )
    _id(mcomplete)
    _on(mcomplete)
    mcomplete.add_argument("--actual", default=None, help="actual cost, e.g. 512.30")
    mcomplete.add_argument("--parts", default="0.00", help="parts share of actual, e.g. 200.00")
    mcancel = stock_cmd.add_parser("maintenance-cancel", help="cancel a maintenance record")
    _id(mcancel)
    moverdue = stock_cmd.add_parser(
        "maintenance-overdue", help="open maintenance past its due date"
    )
    _on(moverdue, required=True)
    mreport = stock_cmd.add_parser(
        "maintenance-report", help="maintenance by kind and status over a range"
    )
    _range_args(mreport)
    mcosts = stock_cmd.add_parser(
        "maintenance-costs", help="completed maintenance cost by unit over a range"
    )
    _range_args(mcosts)
    ushow = stock_cmd.add_parser("show", help="show one stock unit")
    ushow.add_argument("code")
    mdue = stock_cmd.add_parser(
        "maintenance-due", help="maintenance due soon, grouped by home station"
    )
    mdue.add_argument("--from", dest="from_date", required=True)
    mdue.add_argument("--within-days", type=int, default=30)
    uhistory = stock_cmd.add_parser("history", help="audit history for one unit")
    uhistory.add_argument("code")
    uhistory.add_argument("--limit", type=int, default=100)
    dreport = stock_cmd.add_parser("defect-report", help="report a defect on a unit")
    dreport.add_argument("unit")
    dreport.add_argument("--severity", required=True, help="minor, major or critical")
    dreport.add_argument("--description", required=True)
    dlist = stock_cmd.add_parser("defect-list", help="list unit defects")
    dlist.add_argument("--unit", default=None)
    _status(dlist)
    dlist.add_argument("--severity", default=None)
    dresolve = stock_cmd.add_parser("defect-resolve", help="resolve a unit defect")
    _id(dresolve)
    dresolve.add_argument("--resolution", required=True)
    dsummary = stock_cmd.add_parser(
        "defect-summary", help="defects by severity and status over a range"
    )
    _range_args(dsummary)
    dstale = stock_cmd.add_parser("defect-stale", help="open defects older than a floor")
    _on(dstale, required=True)
    dstale.add_argument("--min-age-days", type=int, default=7)

    crew_cmd = _group(commands, "crew", "crew and rostering")
    cadd = crew_cmd.add_parser("add", help="add a crew member")
    _args(cadd, "code", "name")
    cadd.add_argument("--role", required=True)
    cadd.add_argument("--home", required=True)
    clist = crew_cmd.add_parser("list", help="list crew members")
    clist.add_argument("--role", default=None)
    cqual = crew_cmd.add_parser("qualify", help="qualify a member for a station")
    _args(cqual, "code", "station")
    cassign = crew_cmd.add_parser("assign", help="roster a member on a service")
    _args(cassign, "service", "date")
    cassign.add_argument("crew")
    cready = crew_cmd.add_parser("readiness", help="stock and crew readiness of a service")
    _args(cready, "service", "date")
    cunassign = crew_cmd.add_parser("unassign", help="remove a member from a roster")
    _args(cunassign, "service", "date", "crew")
    creplace = crew_cmd.add_parser("replace", help="swap one rostered member for another")
    _args(creplace, "service", "date", "old_crew", "new_crew")
    cduties = crew_cmd.add_parser("duties", help="duty and rest report for a member")
    cduties.add_argument("code")
    _range_args(cduties)
    cunavail = crew_cmd.add_parser("unavailable-add", help="record crew unavailability")
    cunavail.add_argument("code")
    cunavail.add_argument("--kind", required=True, help="leave, sick, training or other")
    _range_args(cunavail)
    cunavail.add_argument("--reason", required=True)
    cunavail_list = crew_cmd.add_parser("unavailable-list", help="list crew unavailability")
    cunavail_list.add_argument("--crew", default=None)
    _status(cunavail_list)
    cunavail_cancel = crew_cmd.add_parser(
        "unavailable-cancel", help="cancel a crew unavailability record"
    )
    _id(cunavail_cancel)

    fare_cmd = _group(commands, "fare", "fare products")
    fadd = fare_cmd.add_parser("add", help="add a fare product")
    _args(fadd, "code", "name")
    fadd.add_argument("--base", required=True, help="base price, e.g. 5.00")
    fadd.add_argument("--per-zone", required=True, help="per-zone price, e.g. 3.00")
    fadd.add_argument("--first-percent", type=int, default=150)
    fadd.add_argument("--non-refundable", action="store_true")
    fare_cmd.add_parser("list", help="list fare products")
    fquote = fare_cmd.add_parser("quote", help="quote a fare between stations")
    _args(fquote, "fare", "origin")
    fquote.add_argument("destination")
    fquote.add_argument("--class", dest="travel_class", default="standard")

    ticket_cmd = _group(commands, "ticket", "ticket sales")
    tsell = ticket_cmd.add_parser("sell", help="sell a ticket")
    _args(tsell, "service", "date")
    _args(tsell, "fare", "origin")
    tsell.add_argument("destination")
    tsell.add_argument("--class", dest="travel_class", default="standard")
    trefund = ticket_cmd.add_parser("refund", help="refund a ticket")
    _args(trefund, "reference")
    tlist = ticket_cmd.add_parser("list", help="list tickets for a service")
    _args(tlist, "service", "date")
    _status(tlist)
    tshow = ticket_cmd.add_parser("show", help="show one ticket")
    _args(tshow, "reference")
    tcheck = ticket_cmd.add_parser("check-in", help="check in a sold ticket")
    _args(tcheck, "reference")
    tclass = ticket_cmd.add_parser("change-class", help="upgrade or downgrade a ticket")
    _args(tclass, "reference")
    tclass.add_argument("--class", dest="travel_class", required=True)
    texchange = ticket_cmd.add_parser("exchange", help="move a ticket to another service")
    _args(texchange, "reference", "service")
    texchange.add_argument("date")
    pissue = ticket_cmd.add_parser("penalty-issue", help="issue a penalty fare notice")
    _args(pissue, "service", "date", "fare", "origin", "destination")
    pissue.add_argument("--station", required=True, help="where the passenger was caught")
    pissue.add_argument("--reason", required=True)
    pissue.add_argument("--passenger", required=True)
    pissue.add_argument("--class", dest="travel_class", default="standard")
    _on(pissue)
    plist = ticket_cmd.add_parser("penalty-list", help="list penalty notices")
    _status(plist)
    plist.add_argument("--service", default=None)
    pshow = ticket_cmd.add_parser("penalty-show", help="show one penalty notice")
    _args(pshow, "reference")
    pappeal = ticket_cmd.add_parser("penalty-appeal", help="appeal a penalty notice")
    _args(pappeal, "reference")
    pappeal.add_argument("--reason", required=True)
    _on(pappeal, required=True)
    pdecide = ticket_cmd.add_parser("penalty-decide", help="decide a penalty appeal")
    _args(pdecide, "reference")
    pdecide.add_argument("--decision", required=True, help="upheld or cancelled")
    _on(pdecide, required=True)
    _note(pdecide)
    ppay = ticket_cmd.add_parser("penalty-pay", help="pay a penalty notice")
    _args(ppay, "reference")
    _on(ppay, required=True)
    poverdue = ticket_cmd.add_parser("penalty-overdue", help="unpaid notices past due")
    _on(poverdue, required=True)
    preport = ticket_cmd.add_parser("penalty-report", help="penalty notices by reason and status")
    _range_args(preport)

    pass_cmd = _group(commands, "pass", "season passes")
    psell = pass_cmd.add_parser("sell", help="sell a season pass")
    _args(psell, "fare", "origin")
    psell.add_argument("destination")
    psell.add_argument("--from", dest="valid_from", required=True, help="first valid date")
    psell.add_argument("--days", type=int, required=True, help="7, 30 or 90")
    psell.add_argument("--class", dest="travel_class", default="standard")
    pshow = pass_cmd.add_parser("show", help="show one season pass")
    _args(pshow, "reference")
    plist = pass_cmd.add_parser("list", help="list season passes")
    _status(plist)
    plist.add_argument("--valid-on", default=None, help="only passes valid on DATE")
    pvalidate = pass_cmd.add_parser("validate", help="check a pass covers a journey")
    _args(pvalidate, "reference", "origin")
    pvalidate.add_argument("destination")
    pvalidate.add_argument("--on", dest="on_date", required=True, help="travel date")
    prefund = pass_cmd.add_parser("refund", help="refund a season pass")
    _args(prefund, "reference")
    pfreeze = pass_cmd.add_parser("freeze", help="freeze a season pass for some days")
    _args(pfreeze, "reference")
    pfreeze.add_argument("--from", dest="from_date", required=True, help="first frozen date")
    pfreeze.add_argument("--days", type=int, required=True, help="frozen days, 1 to 90")
    pfreeze.add_argument("--reason", required=True)
    pfreezes = pass_cmd.add_parser("freezes", help="list a pass's freezes")
    _args(pfreezes, "reference")
    pextend = pass_cmd.add_parser("extend", help="extend a season pass")
    _args(pextend, "reference")
    pextend.add_argument("--days", type=int, required=True, help="7, 30 or 90")
    preport = pass_cmd.add_parser("report", help="season passes by class over a range")
    _range_args(preport)

    freight_cmd = _group(commands, "freight", "freight consignments")
    gbook = freight_cmd.add_parser("book", help="book a consignment")
    _args(gbook, "service", "date")
    _args(gbook, "origin", "destination")
    gbook.add_argument("--commodity", required=True)
    gbook.add_argument("--weight-kg", type=int, required=True)
    gbook.add_argument("--rate-per-kg", required=True, help="rate per kg, e.g. 0.12")
    for name in ("load", "depart", "cancel"):
        sub = freight_cmd.add_parser(name, help=f"{name} a consignment")
        _args(sub, "reference")
        _note(sub)
    gdeliver = freight_cmd.add_parser("deliver", help="deliver against proof of receipt")
    _args(gdeliver, "reference")
    gdeliver.add_argument("--received-by", required=True, help="who signed for the goods")
    gdeliver.add_argument("--proof", required=True, help="evidence, e.g. POD-1234")
    _on(gdeliver)
    _note(gdeliver)
    for name in ("show", "events"):
        sub = freight_cmd.add_parser(name, help=f"{name} a consignment")
        _args(sub, "reference")
    gamend = freight_cmd.add_parser("amend", help="amend booked weight before loading")
    _args(gamend, "reference")
    gamend.add_argument("--weight-kg", type=int, required=True)
    _note(gamend)
    gsplit = freight_cmd.add_parser("split", help="split a booked consignment in two")
    _args(gsplit, "reference")
    gsplit.add_argument("--weight-kg", type=int, required=True)
    _note(gsplit)
    gmerge = freight_cmd.add_parser("merge", help="merge two identical booked consignments")
    _args(gmerge, "reference", "other_reference")
    _note(gmerge)
    greport = freight_cmd.add_parser("report", help="freight by commodity and status")
    _range_args(greport)
    glist = freight_cmd.add_parser("list", help="list consignments for a service")
    _args(glist, "service", "date")
    _status(glist)

    poss_cmd = _group(commands, "possession", "engineering possessions")
    ppropose = poss_cmd.add_parser("propose", help="propose a section closure")
    _args(ppropose, "from_code", "to_code")
    ppropose.add_argument("date")
    ppropose.add_argument("--start", required=True, help="HH:MM")
    ppropose.add_argument("--end", required=True, help="HH:MM")
    ppropose.add_argument("--reason", required=True)
    for name in ("approve", "activate", "complete", "cancel", "conflicts", "show", "impact"):
        sub = poss_cmd.add_parser(name, help=f"{name} a possession")
        _id(sub)
    pseries = poss_cmd.add_parser("propose-series", help="propose a recurring section closure")
    _args(pseries, "from_code", "to_code")
    _range_args(pseries, "start_date", "end_date")
    pseries.add_argument(
        "--weekdays",
        default="0,1,2,3,4,5,6",
        help="comma-separated weekdays, 0=Monday (default every day)",
    )
    pseries.add_argument("--start", required=True, help="HH:MM")
    pseries.add_argument("--end", required=True, help="HH:MM")
    pseries.add_argument("--reason", required=True)
    plist = poss_cmd.add_parser("list", help="list possessions")
    plist.add_argument("--date", default=None)
    _status(plist)

    inc_cmd = _group(commands, "incident", "incident recording")
    ireport = inc_cmd.add_parser("report", help="report an incident on a service")
    _args(ireport, "service", "date")
    ireport.add_argument("--category", required=True)
    ireport.add_argument("--severity", required=True)
    ireport.add_argument("--delay-min", type=int, required=True)
    ireport.add_argument("--description", required=True)
    ireport.add_argument("--at-station", default=None)
    for name in ("investigate", "resolve", "show", "propagation"):
        sub = inc_cmd.add_parser(name, help=f"{name} an incident")
        _id(sub)
    ilist = inc_cmd.add_parser("list", help="list incidents")
    _status(ilist)
    ilist.add_argument("--service", default=None)
    iaction = inc_cmd.add_parser("action-add", help="add a follow-up action")
    _id(iaction)
    iaction.add_argument("--title", required=True)
    iaction.add_argument("--owner", required=True)
    iaction.add_argument("--due", required=True, help="due date YYYY-MM-DD")
    iactions = inc_cmd.add_parser("actions", help="list follow-up actions")
    _id(iactions)
    _status(iactions)
    for name in ("action-done", "action-cancel"):
        sub = inc_cmd.add_parser(name, help=f"{name} a follow-up action")
        _id(sub)
    ioverdue = inc_cmd.add_parser("overdue", help="open actions past their due date")
    _on(ioverdue, required=True)
    isummary = inc_cmd.add_parser("summary", help="incidents by category and severity")
    _range_args(isummary)
    iclaim = inc_cmd.add_parser("claim-file", help="file a delay-compensation claim")
    _id(iclaim)
    iclaim.add_argument("reference", help="ticket reference")
    iclaims = inc_cmd.add_parser("claim-list", help="list compensation claims")
    iclaims.add_argument("--incident", type=int, default=None)
    _status(iclaims)
    for name in ("claim-approve", "claim-reject", "claim-pay"):
        sub = inc_cmd.add_parser(name, help=f"{name} a compensation claim")
        _id(sub)
        _note(sub)
    iclaim_report = inc_cmd.add_parser(
        "claim-report", help="compensation claims by status over a range"
    )
    _range_args(iclaim_report)

    report_cmd = _group(commands, "report", "operational reports")
    rdaily = report_cmd.add_parser("daily", help="daily operations summary")
    rdaily.add_argument("date")
    rboard = report_cmd.add_parser("board", help="departure board for a station")
    _args(rboard, "station", "date")
    rboard.add_argument("--after", default=None, help="only departures at/after HH:MM")
    rboard.add_argument("--limit", type=int, default=50)
    rrevenue = report_cmd.add_parser("revenue", help="ticket revenue by fare product")
    rrevenue.add_argument("--date", default=None)
    report_cmd.add_parser("overview", help="network overview")
    report_cmd.add_parser("metrics", help="prometheus text metrics")
    rload = report_cmd.add_parser("load", help="seats sold against formation capacity")
    _args(rload, "service", "date")
    for name, help_text in (
        ("punctuality", "incident delay by service over a range"),
        ("possessions", "possession calendar over a range"),
        ("revenue-range", "daily net revenue over a range"),
    ):
        ranged = report_cmd.add_parser(name, help=help_text)
        _range_args(ranged)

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
