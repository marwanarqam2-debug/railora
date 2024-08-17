"""Disruption command declaration.

Split from :mod:`railora.cli_parser` at the disruption seam -- the
group control reaches for when the timetable breaks -- so the main
declaration file stays under the module-size guard. Dispatch lives in
:mod:`railora.cli_commands_disruption`.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from railora.cli_parser_helpers import args, group, note, on, range_args, status

if TYPE_CHECKING:
    from railora.cli_parser_helpers import SubParsers


def add_disruption_commands(commands: SubParsers) -> None:
    """Declare the disruption management command group."""
    disruption_cmd = group(commands, "disruption", "disruption management")
    declare = disruption_cmd.add_parser("declare", help="declare a disruption")
    declare.add_argument("--cause", required=True)
    declare.add_argument("--severity", required=True)
    declare.add_argument("--title", required=True)
    on(declare, required=True)
    declare.add_argument(
        "--at", dest="at_time", required=True, help="declared time HH:MM"
    )
    declare.add_argument("--station", default=None)
    declare.add_argument("--section-from", default=None)
    declare.add_argument("--section-to", default=None)
    declare.add_argument("--expected-end", default=None, help="expected end HH:MM")
    for name in ("activate", "cancel", "show", "summary", "eligibility"):
        disruption_cmd.add_parser(name, help=f"{name} a disruption").add_argument(
            "reference"
        )
    resolve = disruption_cmd.add_parser("resolve", help="resolve a disruption")
    args(resolve, "reference")
    on(resolve, required=True)
    resolve.add_argument(
        "--at", dest="at_time", required=True, help="resolved time HH:MM"
    )
    listing = disruption_cmd.add_parser("list", help="list disruptions")
    status(listing)
    listing.add_argument("--cause", default=None)
    listing.add_argument("--severity", default=None)
    listing.add_argument("--date", default=None)
    affected = disruption_cmd.add_parser(
        "affected", help="published services touching it"
    )
    args(affected, "reference")
    affected.add_argument("--date", default=None)
    alter = disruption_cmd.add_parser("alter", help="plan a service alteration")
    args(alter, "reference", "service", "date")
    alter.add_argument(
        "--kind", required=True, help="cancel, short_turn, divert or retime"
    )
    alter.add_argument("--at-station", default=None, help="short-turn station")
    alter.add_argument("--via", default=None, help="diversion station")
    alter.add_argument("--delay-min", type=int, default=0, help="retime delay minutes")
    note(alter)
    alterations = disruption_cmd.add_parser(
        "alterations", help="list service alterations"
    )
    alterations.add_argument("--disruption", default=None)
    alterations.add_argument("--service", default=None)
    status(alterations)
    for name in ("alteration-apply", "alteration-withdraw", "alteration-show"):
        disruption_cmd.add_parser(name, help=f"{name} an alteration").add_argument(
            "reference"
        )
    notice = disruption_cmd.add_parser("notice", help="publish a passenger notice")
    args(notice, "reference")
    notice.add_argument("--channel", required=True, help="station, onboard or online")
    notice.add_argument("--message", required=True)
    on(notice, required=True)
    notice.add_argument("--at", dest="at_time", required=True, help="issued time HH:MM")
    notice.add_argument("--station", default=None)
    notices = disruption_cmd.add_parser("notices", help="list notices for a disruption")
    args(notices, "reference")
    status(notices)
    withdraw = disruption_cmd.add_parser("notice-withdraw", help="withdraw a notice")
    args(withdraw, "reference")
    board = disruption_cmd.add_parser("board", help="live notices for a station")
    args(board, "station")
    on(board, required=True)
    report = disruption_cmd.add_parser(
        "report", help="disruptions by cause and severity"
    )
    range_args(report)
