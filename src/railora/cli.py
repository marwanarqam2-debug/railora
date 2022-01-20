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

from railora import __version__, network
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
