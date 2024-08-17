"""Shared argument-parser building blocks for the CLI declaration.

Every command group is declared with the same small vocabulary -- a
group whose leaf dest is ``<name>_command``, positional runs, status and
date-range options -- so the declaration files read as tables of
commands rather than argparse plumbing repeated per group.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable
from typing import TypeAlias

SubParsers: TypeAlias = "argparse._SubParsersAction[argparse.ArgumentParser]"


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
    parser.add_argument("--note", default="")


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


def leaf(
    commands: SubParsers, name: str, help_text: str, *positionals: str
) -> argparse.ArgumentParser:
    """One leaf command with its positionals; ``id`` is typed integer."""
    parser = commands.add_parser(name, help=help_text)
    for positional in positionals:
        if positional == "id":
            id_arg(parser)
        else:
            parser.add_argument(positional)
    return parser


def id_leaves(
    commands: SubParsers, names: tuple[str, ...], noun: str, *, with_note: bool = False
) -> None:
    """Id-only leaves sharing one help shape, e.g. approve/activate."""
    for name in names:
        sub = leaf(commands, name, f"{name} {noun}", "id")
        if with_note:
            note(sub)


def named_leaves(
    commands: SubParsers,
    names: tuple[str, ...],
    noun: str,
    positional: str = "reference",
    *,
    with_note: bool = False,
) -> list[argparse.ArgumentParser]:
    """Single-positional leaves sharing one help shape."""
    parsers = []
    for name in names:
        sub = leaf(commands, name, f"{name} {noun}", positional)
        if with_note:
            note(sub)
        parsers.append(sub)
    return parsers


def required_options(parser: argparse.ArgumentParser, *flags: str) -> None:
    for flag in flags:
        parser.add_argument(flag, required=True)


def optional_options(parser: argparse.ArgumentParser, *flags: str) -> None:
    for flag in flags:
        parser.add_argument(flag, default=None)


def option_flags(
    parser: argparse.ArgumentParser, *flags: str, required: bool = False
) -> None:
    """Text options sharing one required-ness, declared as a flag run.

    Command groups state runs like ``--kind --date --reason`` as data;
    one helper keeps the required/optional spelling identical instead
    of each group restating its own two-line loop.
    """
    for flag in flags:
        parser.add_argument(
            flag, required=required, default="" if flag == "--note" else None
        )


def int_flags(
    parser: argparse.ArgumentParser, *flags: str, required: bool = False
) -> None:
    """Integer options sharing one required-ness; see option_flags."""
    for flag in flags:
        parser.add_argument(flag, type=int, required=required, default=None)


def int_options(
    parser: argparse.ArgumentParser,
    *,
    required: tuple[str, ...] = (),
    optional: tuple[str, ...] = (),
) -> None:
    for flag in required:
        parser.add_argument(flag, type=int, required=True)
    for flag in optional:
        parser.add_argument(flag, type=int, default=None)


def risk_options(parser: argparse.ArgumentParser, *, required_residual: bool) -> None:
    """Residual likelihood/severity pair the safety commands share."""
    flags = ("--residual-likelihood", "--residual-severity")
    if required_residual:
        int_options(parser, required=flags)
    else:
        int_options(parser, optional=flags)


def section_pair(parser: argparse.ArgumentParser) -> None:
    """The --section-from/--section-to option pair, declared once."""
    optional_options(parser, "--section-from", "--section-to")


def leaf_table(
    group: SubParsers,
    leaves: tuple[tuple[str, str], ...],
    decorate: Callable[[argparse.ArgumentParser], object] | None = None,
    *positionals: str,
) -> None:
    """A table of leaves sharing one decoration: (name, help) pairs.

    Range reports, dated plans and reference leaves recur in every
    command group; declaring the pairs as data and the shared
    options once keeps each group a table instead of a loop restated
    per file.
    """
    for name, help_text in leaves:
        parser = leaf(group, name, help_text, *positionals)
        if decorate is not None:
            decorate(parser)


def horizon_days(parser: argparse.ArgumentParser) -> None:
    """The optional --horizon-days look-ahead plan leaves share."""
    int_options(parser, optional=("--horizon-days",))


def dated_horizon(parser: argparse.ArgumentParser) -> None:
    """A dated plan leaf: required --on plus optional --horizon-days."""
    on(parser, required=True)
    horizon_days(parser)


def reference_leaves(
    group: SubParsers, glossary_help: str, standards_help: str
) -> None:
    """The handbook/glossary/standards trio every reference group ends with.

    Each domain states only its glossary and standards help text;
    the leaf names and search options are one declaration here,
    matching the dispatch trio in cli_handlers.reference_commands.
    """
    handbook = leaf(group, "handbook", "operator handbook by topic")
    option_flags(handbook, "--topic", "--search")
    glossary = leaf(group, "glossary", glossary_help)
    option_flags(glossary, "--term", "--search")
    standards = leaf(group, "standards", standards_help)
    option_flags(standards, "--standard", "--search")
