"""Station lost-property command declaration."""

from __future__ import annotations

from typing import TYPE_CHECKING

from railora.cli_parser_helpers import args, on, range_args, status

if TYPE_CHECKING:
    from railora.cli_parser_helpers import SubParsers


def add_lost_property_commands(station: SubParsers) -> None:
    """Declare the station lost-* commands."""
    lost_reg = station.add_parser("lost-register", help="register a found item")
    lost_reg.add_argument("category")
    lost_reg.add_argument("--description", required=True)
    lost_reg.add_argument("--station", required=True)
    lost_reg.add_argument("--found-on", required=True)
    lost_reg.add_argument("--service", default=None)
    lost_reg.add_argument("--value", default=None, help="estimated value, e.g. 40.00")
    lost_list = station.add_parser("lost-list", help="list lost property")
    status(lost_list)
    lost_list.add_argument("--category", default=None)
    lost_list.add_argument("--station", default=None)
    lost_show = station.add_parser("lost-show", help="show one found item")
    args(lost_show, "reference")
    lost_claim = station.add_parser("lost-claim", help="lodge a claim for an item")
    args(lost_claim, "reference")
    lost_claim.add_argument("--claimant", required=True)
    lost_claim.add_argument("--proof", required=True)
    lost_claim.add_argument("--claimed-on", required=True)
    lost_decide = station.add_parser("lost-decide", help="approve or reject a claim")
    args(lost_decide, "reference")
    lost_decide.add_argument("--approve", action="store_true")
    lost_decide.add_argument("--decided-on", required=True)
    lost_decide.add_argument("--identification", default=None)
    lost_decide.add_argument("--reason", default=None)
    lost_dispose = station.add_parser("lost-dispose", help="dispose of an expired item")
    args(lost_dispose, "reference")
    lost_dispose.add_argument("--disposed-on", required=True)
    lost_dispose.add_argument("--method", required=True)
    lost_dispose.add_argument("--witness", default=None)
    lost_due = station.add_parser("lost-due", help="items past retention")
    on(lost_due, required=True)
    lost_search = station.add_parser("lost-search", help="public lost property search")
    lost_search.add_argument("category")
    lost_search.add_argument("--station", default=None)
    lost_report = station.add_parser("lost-report", help="lost property by category")
    range_args(lost_report)
