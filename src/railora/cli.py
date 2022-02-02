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

from railora import __version__, crew, network, stock, timetable
from railora.values import parse_clock
from railora.errors import RailoraError
from railora.store import Store

Handler = Callable[[argparse.Namespace, Store], object]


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
    commands = parser.add_subparsers(dest="command", required=True)

    commands.add_parser("init", help="create or migrate the database")

    station = commands.add_parser("station", help="stations").add_subparsers(
        dest="station_command", required=True
    )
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

    section = commands.add_parser("section", help="track sections").add_subparsers(
        dest="section_command", required=True
    )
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

    service = commands.add_parser("service", help="timetabled services").add_subparsers(
        dest="service_command", required=True
    )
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

    stock_cmd = commands.add_parser("stock", help="rolling stock").add_subparsers(
        dest="stock_command", required=True
    )
    uadd = stock_cmd.add_parser("add", help="add a stock unit")
    uadd.add_argument("code")
    uadd.add_argument("--kind", required=True)
    uadd.add_argument("--power", required=True)
    uadd.add_argument("--home", required=True)
    uadd.add_argument("--seats", type=int, default=0)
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

    crew_cmd = commands.add_parser("crew", help="crew and rostering").add_subparsers(
        dest="crew_command", required=True
    )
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

    audit = commands.add_parser("audit", help="audit trail").add_subparsers(
        dest="audit_command", required=True
    )
    alist = audit.add_parser("list", help="recent audit entries")
    alist.add_argument("--entity", default=None)
    alist.add_argument("--limit", type=int, default=100)
    return parser


def _init(args: argparse.Namespace, store: Store) -> object:
    return {"database": str(store.path), "schema_version": store.schema_version, "status": "ready"}


def _station_add(args: argparse.Namespace, store: Store) -> object:
    return network.add_station(
        store,
        args.actor,
        args.code,
        args.name,
        platforms=args.platforms,
        zone=args.zone,
        step_free=args.step_free,
        opened_on=args.opened_on,
    ).to_dict()


def _station_list(args: argparse.Namespace, store: Store) -> object:
    return [station.to_dict() for station in network.list_stations(store, zone=args.zone)]


def _station_show(args: argparse.Namespace, store: Store) -> object:
    return network.get_station(store, args.code).to_dict()


def _section_add(args: argparse.Namespace, store: Store) -> object:
    return network.add_section(
        store,
        args.actor,
        args.from_code,
        args.to_code,
        length_m=args.length_m,
        tracks=args.tracks,
        max_speed_kmh=args.max_speed_kmh,
        electrified=args.electrified,
    ).to_dict()


def _section_list(args: argparse.Namespace, store: Store) -> object:
    return [s.to_dict() for s in network.list_sections(store, station=args.station)]


def _route(args: argparse.Namespace, store: Store) -> object:
    return network.find_route(store, args.origin, args.destination).to_dict()


def _service_create(args: argparse.Namespace, store: Store) -> object:
    return timetable.create_service(
        store, args.actor, args.code, args.date, kind=args.kind
    ).to_dict()


def _service_stop(args: argparse.Namespace, store: Store) -> object:
    offset = args.day_offset * 24 * 60
    return timetable.add_stop(
        store,
        args.actor,
        args.code,
        args.date,
        args.station,
        arrival_min=parse_clock(args.arr, field="arrival") + offset if args.arr else None,
        departure_min=parse_clock(args.dep, field="departure") + offset if args.dep else None,
        platform=args.platform,
    ).to_dict()


def _service_list(args: argparse.Namespace, store: Store) -> object:
    return [
        service.to_dict(with_stops=False)
        for service in timetable.list_services(store, service_date=args.date, status=args.status)
    ]


def _service_show(args: argparse.Namespace, store: Store) -> object:
    return timetable.get_service(store, args.code, args.date).to_dict()


def _service_transition(target: str) -> Handler:
    def handler(args: argparse.Namespace, store: Store) -> object:
        return timetable.transition_service(
            store, args.actor, args.code, args.date, target
        ).to_dict()

    return handler


def _service_conflicts(args: argparse.Namespace, store: Store) -> object:
    service = timetable.get_service(store, args.code, args.date)
    return timetable.find_conflicts(store, service)


def _stock_add(args: argparse.Namespace, store: Store) -> object:
    return stock.add_unit(
        store, args.actor, args.code, kind=args.kind, power=args.power,
        home_station=args.home, seats=args.seats, max_speed_kmh=args.max_speed_kmh,
    ).to_dict()


def _stock_list(args: argparse.Namespace, store: Store) -> object:
    return [unit.to_dict() for unit in stock.list_units(store, status=args.status)]


def _stock_status(args: argparse.Namespace, store: Store) -> object:
    return stock.set_unit_status(store, args.actor, args.code, args.status).to_dict()


def _stock_assign(args: argparse.Namespace, store: Store) -> object:
    return [u.to_dict() for u in stock.assign_unit(
        store, args.actor, args.service, args.date, args.unit)]


def _stock_unassign(args: argparse.Namespace, store: Store) -> object:
    return [u.to_dict() for u in stock.unassign_unit(
        store, args.actor, args.service, args.date, args.unit)]


def _crew_add(args: argparse.Namespace, store: Store) -> object:
    return crew.add_member(
        store, args.actor, args.code, args.name, role=args.role, home_station=args.home
    ).to_dict()


def _crew_list(args: argparse.Namespace, store: Store) -> object:
    return [member.to_dict() for member in crew.list_members(store, role=args.role)]


def _crew_qualify(args: argparse.Namespace, store: Store) -> object:
    return crew.qualify(store, args.actor, args.code, args.station).to_dict()


def _crew_assign(args: argparse.Namespace, store: Store) -> object:
    return [m.to_dict() for m in crew.assign_crew(
        store, args.actor, args.service, args.date, args.crew)]


def _crew_readiness(args: argparse.Namespace, store: Store) -> object:
    service = timetable.get_service(store, args.service, args.date)
    return crew.readiness(store, service)


def _audit_list(args: argparse.Namespace, store: Store) -> object:
    return store.audit_entries(entity=args.entity, limit=args.limit)


def _dispatch(args: argparse.Namespace) -> Handler:
    if args.command == "init":
        return _init
    if args.command == "station":
        return {"add": _station_add, "list": _station_list, "show": _station_show}[
            args.station_command
        ]
    if args.command == "section":
        return {"add": _section_add, "list": _section_list}[args.section_command]
    if args.command == "route":
        return _route
    if args.command == "service":
        return {
            "create": _service_create,
            "stop": _service_stop,
            "list": _service_list,
            "show": _service_show,
            "publish": _service_transition("published"),
            "complete": _service_transition("completed"),
            "cancel": _service_transition("cancelled"),
            "conflicts": _service_conflicts,
        }[args.service_command]
    if args.command == "stock":
        return {
            "add": _stock_add, "list": _stock_list, "status": _stock_status,
            "assign": _stock_assign, "unassign": _stock_unassign,
        }[args.stock_command]
    if args.command == "crew":
        return {
            "add": _crew_add, "list": _crew_list, "qualify": _crew_qualify,
            "assign": _crew_assign, "readiness": _crew_readiness,
        }[args.crew_command]
    return _audit_list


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
    try:
        with Store(args.db) as store:
            result = _dispatch(args)(args, store)
    except RailoraError as exc:
        if args.json:
            print(json.dumps(exc.to_dict(), sort_keys=True), file=stderr)
        else:
            print(f"error[{exc.code}]: {exc.message}", file=stderr)
        return exc.exit_status
    render(result, as_json=args.json, out=stdout)
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
