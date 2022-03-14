"""Thin command-line layer: parse, call the domain, format the answer.

Handlers never compute domain derivations; they translate arguments, call one
domain function, and render its result as text or JSON. Every handler obeys
the exit-code contract in :mod:`railora.errors`.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable, Sequence
from typing import TextIO

from railora import (__version__, actors, crew, freight, incidents,
                     network,
                     interchange, observability, possessions, reports,
                     stock, tickets,
                     timetable)
from railora.values import parse_clock, parse_money_cents
from railora.errors import RailoraError
from railora.store import Store

Handler = Callable[[argparse.Namespace, Store], object]


def _group(commands: argparse._SubParsersAction, name: str, help_text: str):  # type: ignore[type-arg]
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
        "--log-level", default="warning",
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
    sstop.add_argument("--day-offset", type=int, default=0,
                       help="1 for times after midnight")
    sstop.add_argument("--platform", type=int, default=1)
    slist = service.add_parser("list", help="list services")
    slist.add_argument("--date", default=None)
    slist.add_argument("--status", default=None)
    sshow = service.add_parser("show", help="show one service with stops")
    sshow.add_argument("code")
    sshow.add_argument("date")
    for name in ("publish", "complete", "cancel", "conflicts"):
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
        "--weekdays", default="0,1,2,3,4,5,6",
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


def _dicts(items: list) -> list[dict[str, object]]:  # type: ignore[type-arg]
    return [item.to_dict() for item in items]


def _service_stop(args: argparse.Namespace, store: Store) -> object:
    offset = args.day_offset * 24 * 60
    return timetable.add_stop(
        store, args.actor, args.code, args.date, args.station,
        arrival_min=parse_clock(args.arr, field="arrival") + offset if args.arr else None,
        departure_min=parse_clock(args.dep, field="departure") + offset if args.dep else None,
        platform=args.platform,
    ).to_dict()


# Dispatch table: each leaf command maps to one domain call. Handlers are
# deliberately one expression -- translation only, no derivation -- so the
# table is the whole CLI surface and can be audited against the reference.
_COMMANDS: dict[str, dict[str, Handler]] = {
    "station": {
        "add": lambda a, s: network.add_station(
            s, a.actor, a.code, a.name, platforms=a.platforms, zone=a.zone,
            step_free=a.step_free, opened_on=a.opened_on).to_dict(),
        "list": lambda a, s: _dicts(network.list_stations(s, zone=a.zone)),
        "show": lambda a, s: network.get_station(s, a.code).to_dict(),
    },
    "section": {
        "add": lambda a, s: network.add_section(
            s, a.actor, a.from_code, a.to_code, length_m=a.length_m, tracks=a.tracks,
            max_speed_kmh=a.max_speed_kmh, electrified=a.electrified).to_dict(),
        "list": lambda a, s: _dicts(network.list_sections(s, station=a.station)),
    },
    "service": {
        "create": lambda a, s: timetable.create_service(
            s, a.actor, a.code, a.date, kind=a.kind).to_dict(),
        "stop": _service_stop,
        "list": lambda a, s: [svc.to_dict(with_stops=False) for svc in
                              timetable.list_services(s, service_date=a.date, status=a.status)],
        "show": lambda a, s: timetable.get_service(s, a.code, a.date).to_dict(),
        "publish": lambda a, s: timetable.transition_service(
            s, a.actor, a.code, a.date, "published").to_dict(),
        "complete": lambda a, s: timetable.transition_service(
            s, a.actor, a.code, a.date, "completed").to_dict(),
        "cancel": lambda a, s: timetable.transition_service(
            s, a.actor, a.code, a.date, "cancelled").to_dict(),
        "conflicts": lambda a, s: timetable.find_conflicts(
            s, timetable.get_service(s, a.code, a.date)),
        "copy": lambda a, s: timetable.copy_service(
            s, a.actor, a.code, a.date, a.new_code, a.new_date).to_dict(),
        "repeat": lambda a, s: timetable.repeat_service(
            s, a.actor, a.code, a.date, start_date=a.start_date, end_date=a.end_date,
            weekdays=tuple(int(day) for day in a.weekdays.split(",") if day.strip())),
    },
    "stock": {
        "add": lambda a, s: stock.add_unit(
            s, a.actor, a.code, kind=a.kind, power=a.power, home_station=a.home,
            seats=a.seats, capacity_kg=a.capacity_kg,
            max_speed_kmh=a.max_speed_kmh).to_dict(),
        "list": lambda a, s: _dicts(stock.list_units(s, status=a.status)),
        "status": lambda a, s: stock.set_unit_status(s, a.actor, a.code, a.status).to_dict(),
        "assign": lambda a, s: _dicts(stock.assign_unit(s, a.actor, a.service, a.date, a.unit)),
        "unassign": lambda a, s: _dicts(
            stock.unassign_unit(s, a.actor, a.service, a.date, a.unit)),
    },
    "crew": {
        "add": lambda a, s: crew.add_member(
            s, a.actor, a.code, a.name, role=a.role, home_station=a.home).to_dict(),
        "list": lambda a, s: _dicts(crew.list_members(s, role=a.role)),
        "qualify": lambda a, s: crew.qualify(s, a.actor, a.code, a.station).to_dict(),
        "assign": lambda a, s: _dicts(crew.assign_crew(s, a.actor, a.service, a.date, a.crew)),
        "readiness": lambda a, s: crew.readiness(
            s, timetable.get_service(s, a.service, a.date)),
    },
    "fare": {
        "add": lambda a, s: tickets.add_fare(
            s, a.actor, a.code, a.name,
            base_cents=parse_money_cents(a.base, field="base"),
            per_zone_cents=parse_money_cents(a.per_zone, field="per-zone"),
            first_class_percent=a.first_percent,
            refundable=not a.non_refundable).to_dict(),
        "list": lambda a, s: _dicts(tickets.list_fares(s)),
        "quote": lambda a, s: tickets.quote(
            s, a.fare, a.origin, a.destination, a.travel_class),
    },
    "ticket": {
        "sell": lambda a, s: tickets.sell_ticket(
            s, a.actor, a.service, a.date, a.fare, a.origin, a.destination,
            travel_class=a.travel_class).to_dict(),
        "refund": lambda a, s: tickets.refund_ticket(s, a.actor, a.reference).to_dict(),
        "list": lambda a, s: _dicts(tickets.list_tickets(s, a.service, a.date, status=a.status)),
        "show": lambda a, s: tickets.get_ticket(s, a.reference).to_dict(),
    },
    "freight": {
        "book": lambda a, s: freight.book_consignment(
            s, a.actor, a.service, a.date, a.origin, a.destination,
            commodity=a.commodity, weight_kg=a.weight_kg,
            rate_cents_per_kg=parse_money_cents(a.rate_per_kg, field="rate-per-kg")).to_dict(),
        "list": lambda a, s: _dicts(
            freight.list_consignments(s, a.service, a.date, status=a.status)),
        "load": lambda a, s: freight.transition_consignment(
            s, a.actor, a.reference, "loaded").to_dict(),
        "depart": lambda a, s: freight.transition_consignment(
            s, a.actor, a.reference, "in_transit").to_dict(),
        "deliver": lambda a, s: freight.transition_consignment(
            s, a.actor, a.reference, "delivered").to_dict(),
        "cancel": lambda a, s: freight.transition_consignment(
            s, a.actor, a.reference, "cancelled").to_dict(),
    },
    "possession": {
        "propose": lambda a, s: possessions.propose_possession(
            s, a.actor, a.from_code, a.to_code, a.date,
            start_min=parse_clock(a.start, field="start"),
            end_min=parse_clock(a.end, field="end"), reason=a.reason).to_dict(),
        "approve": lambda a, s: possessions.transition_possession(
            s, a.actor, a.id, "approved").to_dict(),
        "activate": lambda a, s: possessions.transition_possession(
            s, a.actor, a.id, "active").to_dict(),
        "complete": lambda a, s: possessions.transition_possession(
            s, a.actor, a.id, "completed").to_dict(),
        "cancel": lambda a, s: possessions.transition_possession(
            s, a.actor, a.id, "cancelled").to_dict(),
        "show": lambda a, s: possessions.get_possession(s, a.id).to_dict(),
        "conflicts": lambda a, s: possessions.possession_conflicts(
            s, possessions.get_possession(s, a.id)),
        "list": lambda a, s: _dicts(possessions.list_possessions(
            s, possession_date=a.date, status=a.status)),
    },
    "incident": {
        "report": lambda a, s: incidents.report_incident(
            s, a.actor, a.service, a.date, category=a.category, severity=a.severity,
            delay_min=a.delay_min, description=a.description,
            at_station=a.at_station).to_dict(),
        "investigate": lambda a, s: incidents.transition_incident(
            s, a.actor, a.id, "investigating").to_dict(),
        "resolve": lambda a, s: incidents.transition_incident(
            s, a.actor, a.id, "resolved").to_dict(),
        "show": lambda a, s: incidents.get_incident(s, a.id).to_dict(),
        "propagation": lambda a, s: incidents.delay_propagation(
            s, incidents.get_incident(s, a.id)),
        "list": lambda a, s: _dicts(incidents.list_incidents(
            s, status=a.status, service_code=a.service)),
    },
    "report": {
        "daily": lambda a, s: reports.daily_summary(s, a.date),
        "board": lambda a, s: reports.departure_board(
            s, a.station, a.date,
            after_min=parse_clock(a.after, field="after") if a.after else 0,
            limit=a.limit),
        "revenue": lambda a, s: reports.revenue_by_fare(s, service_date=a.date),
        "overview": lambda a, s: reports.network_overview(s),
        "metrics": lambda a, s: observability.metrics_text(s),
        "load": lambda a, s: reports.service_load(s, a.service, a.date),
    },
    "actor": {
        "register": lambda a, s: actors.register_actor(
            s, a.actor, a.name, role=a.role).to_dict(),
        "list": lambda a, s: _dicts(actors.list_actors(s)),
        "strict": lambda a, s: actors.set_strict_actors(s, a.actor, a.state == "on"),
    },
    "audit": {
        "list": lambda a, s: s.audit_entries(entity=a.entity, limit=a.limit),
    },
}

def _dispatch(args: argparse.Namespace) -> Handler:
    if args.command == "health":
        return lambda a, s: observability.health(s)
    if args.command == "init":
        return lambda a, s: {
            "database": str(s.path), "schema_version": s.schema_version, "status": "ready",
        }
    if args.command == "route":
        return lambda a, s: network.find_route(s, a.origin, a.destination).to_dict()
    if args.command == "export":
        return lambda a, s: interchange.write_export(s, a.path, csv_stations=a.csv)
    if args.command == "import":
        return lambda a, s: interchange.import_network(
            s, a.actor, interchange.read_import(a.path))
    if args.command == "backup":
        return lambda a, s: interchange.backup(s, a.path)
    if args.command == "restore":
        return lambda a, s: interchange.restore(a.path, a.db, force=a.force)
    leaf = getattr(args, f"{args.command}_command")
    return _COMMANDS[args.command][leaf]


def render(result: object, *, as_json: bool, out: TextIO) -> None:
    if as_json:
        print(json.dumps(result, indent=2, sort_keys=True), file=out)
        return
    if isinstance(result, list):
        if not result:
            print("(none)", file=out)
            return
        for item in result:
            print(_render_row(item), file=out)
        return
    print(_render_row(result), file=out)


def _render_row(item: object) -> str:
    if isinstance(item, dict):
        return "  ".join(f"{key}={value}" for key, value in item.items())
    return str(item)


def main(argv: Sequence[str] | None = None, out: TextIO | None = None, err: TextIO | None = None) -> int:
    """Entry point. Returns the exit status instead of raising SystemExit,
    except for argparse's own usage errors and --help/--version."""
    stdout = out if out is not None else sys.stdout
    stderr = err if err is not None else sys.stderr
    args = build_parser().parse_args(argv)
    logger = observability.configure_logging(args.log_level)
    with observability.log_command(logger, args.command) as outcome:
        try:
            if args.command == "restore":
                # Restore replaces the database file itself, so it must not
                # open (and thereby create) the target first.
                result = _dispatch(args)(args, None)  # type: ignore[arg-type]
            else:
                with Store(args.db) as store:
                    result = _dispatch(args)(args, store)
        except RailoraError as exc:
            outcome["exit_status"] = exc.exit_status
            outcome["error_code"] = exc.code
            if args.json:
                print(json.dumps(exc.to_dict(), sort_keys=True), file=stderr)
            else:
                print(f"error[{exc.code}]: {exc.message}", file=stderr)
            return exc.exit_status
        render(result, as_json=args.json, out=stdout)
        exit_status = 1 if isinstance(result, dict) and result.get("partial") else 0
        outcome["exit_status"] = exit_status
        return exit_status


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
