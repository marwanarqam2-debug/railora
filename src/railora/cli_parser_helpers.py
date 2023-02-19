"""Shared argument-parser building blocks for the CLI declaration.

Every command group is declared with the same small vocabulary -- a
group whose leaf dest is ``<name>_command``, positional runs, status and
date-range options -- so the declaration files read as tables of
commands rather than argparse plumbing repeated per group.
"""

from __future__ import annotations

import argparse
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    SubParsers = argparse._SubParsersAction[argparse.ArgumentParser]


def group(commands: SubParsers, name: str, help_text: str) -> SubParsers:
    """One command group whose leaf dest is ``<name>_command``."""
    return commands.add_parser(name, help=help_text).add_subparsers(
        dest=f"{name}_command", required=True
    )


def args(parser: argparse.ArgumentParser, *names: str) -> None:
    """Positional arguments in order, e.g. ``args(sub, "code", "date")``."""
    for name in names:
        parser.add_argument(name)


def status(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--status", default=None)


def station_option(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--station", default=None)


def id_arg(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("id", type=int)


def on(parser: argparse.ArgumentParser, *, required: bool = False) -> None:
    parser.add_argument("--on", dest="on_date", required=required, default=None)


def note(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--note", default=None)


def range_args(
    parser: argparse.ArgumentParser,
    from_dest: str = "from_date",
    to_dest: str = "to_date",
) -> None:
    parser.add_argument("--from", dest=from_dest, required=True)
    parser.add_argument("--to", dest=to_dest, required=True)


def weekdays(parser: argparse.ArgumentParser) -> None:
    """Weekday-set option shared by service repeat and possession series."""
    parser.add_argument(
        "--weekdays",
        default="0,1,2,3,4,5,6",
        help="comma-separated weekdays, 0=Monday (default every day)",
    )


def life_args(parser: argparse.ArgumentParser) -> None:
    """Component life-limit options shared by install and replace."""
    parser.add_argument("--life-km", type=int, default=None)
    parser.add_argument("--life-days", type=int, default=None)


def station_status(parser: argparse.ArgumentParser) -> None:
    """The --station/--status filter pair list commands share."""
    station_option(parser)
    status(parser)
