"""Thin command-line layer: parse, call the domain, format the answer.

Handlers never compute domain derivations; they translate arguments, call one
domain function, and render its result as text or JSON. Every handler obeys
the exit-code contract in :mod:`railora.errors`.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from typing import TextIO

from railora import (
    data_quality,
    diagnostics,
    interchange,
    journeys,
    network,
    observability,
)
from railora.cli_commands import COMMANDS
from railora.cli_handlers import Handler
from railora.cli_parser import build_parser
from railora.errors import RailoraError
from railora.store import Store
from railora.values import parse_clock


def _dispatch(args: argparse.Namespace) -> Handler:
    if args.command == "health":
        return lambda a, s: observability.health(s, on_date=a.on_date)
    if args.command == "healthcheck":
        return lambda a, s: observability.healthcheck(s, on_date=a.on_date)
    if args.command == "diagnostics":
        return lambda a, s: diagnostics.report(s, on_date=a.on_date)
    if args.command == "data-quality":
        if args.catalogue:
            return lambda _a, _s: data_quality.catalogue()
        return lambda a, s: data_quality.report(
            s, min_severity=a.min_severity, check=a.check, table=a.table
        )
    if args.command == "init":
        return lambda _a, s: {
            "database": str(s.path),
            "schema_version": s.schema_version,
            "status": "ready",
        }
    if args.command == "journey":
        return lambda a, s: journeys.plan_journey(
            s,
            a.origin,
            a.destination,
            a.date,
            earliest_min=parse_clock(a.after, field="after") if a.after else 0,
            max_changes=a.max_changes,
            min_connection_min=a.min_connection,
            limit=a.limit,
        )
    if args.command == "route":
        return lambda a, s: network.find_route(s, a.origin, a.destination).to_dict()
    if args.command == "export":
        return lambda a, s: interchange.write_export(s, a.path, csv_stations=a.csv)
    if args.command == "import":
        return lambda a, s: interchange.import_network(
            s, a.actor, interchange.read_import(a.path)
        )
    if args.command == "import-schema":
        return lambda _a, _s: interchange.import_schema()
    if args.command == "validate-import":
        return lambda a, _s: interchange.validate_import(
            interchange.read_import(a.path)
        )
    if args.command == "backup":
        return lambda a, s: interchange.backup(s, a.path)
    if args.command == "restore":
        return lambda a, _s: interchange.restore(a.path, a.db, force=a.force)
    leaf = getattr(args, f"{args.command}_command")
    return COMMANDS[args.command][leaf]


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


def main(
    argv: Sequence[str] | None = None,
    out: TextIO | None = None,
    err: TextIO | None = None,
) -> int:
    """Entry point. Returns the exit status instead of raising SystemExit,
    except for argparse's own usage errors and --help/--version."""
    stdout = out if out is not None else sys.stdout
    stderr = err if err is not None else sys.stderr
    args = build_parser().parse_args(argv)
    logger = observability.configure_logging(args.log_level)
    with observability.log_command(logger, args.command, actor=args.actor) as outcome:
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
            outcome["error_type"] = type(exc).__name__
            if args.json:
                print(json.dumps(exc.to_dict(), sort_keys=True), file=stderr)
            else:
                print(f"error[{exc.code}]: {exc.message}", file=stderr)
            return exc.exit_status
        except BrokenPipeError:
            # The reader closed the pipe (``| head``); the answer
            # was produced, so this is not a failure to report.
            outcome["exit_status"] = 0
            return 0
        except Exception as exc:
            # Anything that is not a typed RailoraError is a defect,
            # not an answer: it still leaves through the documented
            # contract (exit 2, stable code) and the structured log
            # line carries error_code/error_type plus the command_id
            # printed here, so the failure can be tracked and joined
            # to its command instead of surfacing as a bare traceback
            # with a Python exit status automation cannot branch on.
            outcome["exit_status"] = 2
            outcome["error_code"] = "internal_error"
            outcome["error_type"] = type(exc).__name__
            command_id = outcome.get("command_id", "")
            if args.json:
                print(
                    json.dumps(
                        {
                            "error": "internal_error",
                            "message": f"unexpected {type(exc).__name__}: {exc}",
                            "exit_status": 2,
                            "command_id": command_id,
                        },
                        sort_keys=True,
                    ),
                    file=stderr,
                )
            else:
                print(
                    f"error[internal_error]: unexpected {type(exc).__name__}: {exc} "
                    f"(command_id={command_id})",
                    file=stderr,
                )
            return 2
        render(result, as_json=args.json, out=stdout)
        exit_status = 1 if isinstance(result, dict) and result.get("partial") else 0
        outcome["exit_status"] = exit_status
        return exit_status


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
