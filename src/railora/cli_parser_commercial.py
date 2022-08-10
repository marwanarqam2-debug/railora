"""Commercial command declaration: fares, tickets, passes, freight.

Split from :mod:`railora.cli_parser` at the commercial seam -- the
groups that sell things -- so each declaration file stays readable
whole. The parser remains a pure declaration; dispatch lives in
:mod:`railora.cli_commands` and its commercial sibling.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from railora.cli_parser_helpers import (
    args,
    group,
    note,
    on,
    range_args,
    status,
)

if TYPE_CHECKING:
    from railora.cli_parser_helpers import SubParsers


def add_commercial_commands(commands: SubParsers) -> None:
    """Declare the fare, ticket, pass and freight command groups."""
    fare_cmd = group(commands, "fare", "fare products")
    fadd = fare_cmd.add_parser("add", help="add a fare product")
    args(fadd, "code", "name")
    fadd.add_argument("--base", required=True, help="base price, e.g. 5.00")
    fadd.add_argument("--per-zone", required=True, help="per-zone price, e.g. 3.00")
    fadd.add_argument("--first-percent", type=int, default=150)
    fadd.add_argument("--non-refundable", action="store_true")
    fare_cmd.add_parser("list", help="list fare products")
    fquote = fare_cmd.add_parser("quote", help="quote a fare between stations")
    args(fquote, "fare", "origin")
    fquote.add_argument("destination")
    fquote.add_argument("--class", dest="travel_class", default="standard")

    ticket_cmd = group(commands, "ticket", "ticket sales")
    tsell = ticket_cmd.add_parser("sell", help="sell a ticket")
    args(tsell, "service", "date")
    args(tsell, "fare", "origin")
    tsell.add_argument("destination")
    tsell.add_argument("--class", dest="travel_class", default="standard")
    trefund = ticket_cmd.add_parser("refund", help="refund a ticket")
    args(trefund, "reference")
    tlist = ticket_cmd.add_parser("list", help="list tickets for a service")
    args(tlist, "service", "date")
    status(tlist)
    tshow = ticket_cmd.add_parser("show", help="show one ticket")
    args(tshow, "reference")
    tcheck = ticket_cmd.add_parser("check-in", help="check in a sold ticket")
    args(tcheck, "reference")
    tclass = ticket_cmd.add_parser("change-class", help="upgrade or downgrade a ticket")
    args(tclass, "reference")
    tclass.add_argument("--class", dest="travel_class", required=True)
    texchange = ticket_cmd.add_parser("exchange", help="move a ticket to another service")
    args(texchange, "reference", "service")
    texchange.add_argument("date")
    pissue = ticket_cmd.add_parser("penalty-issue", help="issue a penalty fare notice")
    args(pissue, "service", "date", "fare", "origin", "destination")
    pissue.add_argument("--station", required=True, help="where the passenger was caught")
    pissue.add_argument("--reason", required=True)
    pissue.add_argument("--passenger", required=True)
    pissue.add_argument("--class", dest="travel_class", default="standard")
    on(pissue)
    plist = ticket_cmd.add_parser("penalty-list", help="list penalty notices")
    status(plist)
    plist.add_argument("--service", default=None)
    nshow = ticket_cmd.add_parser("penalty-show", help="show one penalty notice")
    args(nshow, "reference")
    pappeal = ticket_cmd.add_parser("penalty-appeal", help="appeal a penalty notice")
    args(pappeal, "reference")
    pappeal.add_argument("--reason", required=True)
    on(pappeal, required=True)
    pdecide = ticket_cmd.add_parser("penalty-decide", help="decide a penalty appeal")
    args(pdecide, "reference")
    pdecide.add_argument("--decision", required=True, help="upheld or cancelled")
    on(pdecide, required=True)
    note(pdecide)
    ppay = ticket_cmd.add_parser("penalty-pay", help="pay a penalty notice")
    args(ppay, "reference")
    on(ppay, required=True)
    poverdue = ticket_cmd.add_parser("penalty-overdue", help="unpaid notices past due")
    on(poverdue, required=True)
    preport = ticket_cmd.add_parser("penalty-report", help="penalty notices by reason and status")
    range_args(preport)

    pass_cmd = group(commands, "pass", "season passes")
    psell = pass_cmd.add_parser("sell", help="sell a season pass")
    args(psell, "fare", "origin")
    psell.add_argument("destination")
    psell.add_argument("--from", dest="valid_from", required=True, help="first valid date")
    psell.add_argument("--days", type=int, required=True, help="7, 30 or 90")
    psell.add_argument("--class", dest="travel_class", default="standard")
    pshow = pass_cmd.add_parser("show", help="show one season pass")
    args(pshow, "reference")
    plist = pass_cmd.add_parser("list", help="list season passes")
    status(plist)
    plist.add_argument("--valid-on", default=None, help="only passes valid on DATE")
    pvalidate = pass_cmd.add_parser("validate", help="check a pass covers a journey")
    args(pvalidate, "reference", "origin")
    pvalidate.add_argument("destination")
    pvalidate.add_argument("--on", dest="on_date", required=True, help="travel date")
    prefund = pass_cmd.add_parser("refund", help="refund a season pass")
    args(prefund, "reference")
    pfreeze = pass_cmd.add_parser("freeze", help="freeze a season pass for some days")
    args(pfreeze, "reference")
    pfreeze.add_argument("--from", dest="from_date", required=True, help="first frozen date")
    pfreeze.add_argument("--days", type=int, required=True, help="frozen days, 1 to 90")
    pfreeze.add_argument("--reason", required=True)
    pfreezes = pass_cmd.add_parser("freezes", help="list a pass's freezes")
    args(pfreezes, "reference")
    pextend = pass_cmd.add_parser("extend", help="extend a season pass")
    args(pextend, "reference")
    pextend.add_argument("--days", type=int, required=True, help="7, 30 or 90")
    preport = pass_cmd.add_parser("report", help="season passes by class over a range")
    range_args(preport)

    freight_cmd = group(commands, "freight", "freight consignments")
    gbook = freight_cmd.add_parser("book", help="book a consignment")
    args(gbook, "service", "date")
    args(gbook, "origin", "destination")
    gbook.add_argument("--commodity", required=True)
    gbook.add_argument("--weight-kg", type=int, required=True)
    gbook.add_argument("--rate-per-kg", required=True, help="rate per kg, e.g. 0.12")
    for name in ("load", "depart", "cancel"):
        sub = freight_cmd.add_parser(name, help=f"{name} a consignment")
        args(sub, "reference")
        note(sub)
    gdeliver = freight_cmd.add_parser("deliver", help="deliver against proof of receipt")
    args(gdeliver, "reference")
    gdeliver.add_argument("--received-by", required=True, help="who signed for the goods")
    gdeliver.add_argument("--proof", required=True, help="evidence, e.g. POD-1234")
    on(gdeliver)
    note(gdeliver)
    for name in ("show", "events"):
        sub = freight_cmd.add_parser(name, help=f"{name} a consignment")
        args(sub, "reference")
    gamend = freight_cmd.add_parser("amend", help="amend booked weight before loading")
    args(gamend, "reference")
    gamend.add_argument("--weight-kg", type=int, required=True)
    note(gamend)
    gsplit = freight_cmd.add_parser("split", help="split a booked consignment in two")
    args(gsplit, "reference")
    gsplit.add_argument("--weight-kg", type=int, required=True)
    note(gsplit)
    gmerge = freight_cmd.add_parser("merge", help="merge two identical booked consignments")
    args(gmerge, "reference", "other_reference")
    note(gmerge)
    greport = freight_cmd.add_parser("report", help="freight by commodity and status")
    range_args(greport)
    glist = freight_cmd.add_parser("list", help="list consignments for a service")
    args(glist, "service", "date")
    status(glist)
