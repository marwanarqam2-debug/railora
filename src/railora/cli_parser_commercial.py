"""Commercial command declaration: fares, tickets, passes, inspections.

Split from :mod:`railora.cli_parser` at the commercial seam -- the
groups that sell things -- so each declaration file stays readable
whole. The parser remains a pure declaration; dispatch lives in
:mod:`railora.cli_commands` and its commercial sibling.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from railora.cli_parser_freight import add_freight_commands
from railora.cli_parser_helpers import (
    args,
    group,
    named_leaves,
    note,
    on,
    range_args,
    status,
)

if TYPE_CHECKING:
    from railora.cli_parser_helpers import SubParsers


def add_commercial_commands(commands: SubParsers) -> None:
    """Declare the fare, ticket and pass command groups."""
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
    tsell.add_argument("--bucket", default=None, help="fare bucket code")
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
    texchange = ticket_cmd.add_parser(
        "exchange", help="move a ticket to another service"
    )
    args(texchange, "reference", "service")
    texchange.add_argument("date")
    pissue = ticket_cmd.add_parser("penalty-issue", help="issue a penalty fare notice")
    args(pissue, "service", "date", "fare", "origin", "destination")
    pissue.add_argument(
        "--station", required=True, help="where the passenger was caught"
    )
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
    preport = ticket_cmd.add_parser(
        "penalty-report", help="penalty notices by reason and status"
    )
    range_args(preport)
    wjoin = ticket_cmd.add_parser("waitlist-join", help="queue for a full service")
    args(wjoin, "service", "date", "fare", "origin", "destination")
    wjoin.add_argument("--passenger", required=True)
    wjoin.add_argument("--class", dest="travel_class", default="standard")
    wjoin.add_argument(
        "--expires", default=None, help="expiry date, default service date"
    )
    on(wjoin)
    wlist = ticket_cmd.add_parser("waitlist-list", help="list waitlist entries")
    status(wlist)
    wlist.add_argument("--service", default=None)
    wlist.add_argument("--date", default=None)
    wshow = ticket_cmd.add_parser("waitlist-show", help="show one waitlist entry")
    args(wshow, "reference")
    wcancel = ticket_cmd.add_parser("waitlist-cancel", help="cancel a waiting entry")
    args(wcancel, "reference")
    wpromote = ticket_cmd.add_parser("waitlist-promote", help="promote into free seats")
    args(wpromote, "service", "date")
    on(wpromote, required=True)
    wexpire = ticket_cmd.add_parser("waitlist-expire", help="expire stale entries")
    on(wexpire, required=True)
    wreport = ticket_cmd.add_parser(
        "waitlist-report", help="waitlist by status and class"
    )
    range_args(wreport)
    gcreate = ticket_cmd.add_parser("group-create", help="open a group booking enquiry")
    args(gcreate, "service", "date", "fare", "origin", "destination")
    gcreate.add_argument("--organiser", required=True)
    gcreate.add_argument("--name", required=True, help="group name")
    gcreate.add_argument("--seats", type=int, required=True)
    gcreate.add_argument("--class", dest="travel_class", default="standard")
    gcreate.add_argument("--hold-expires", default=None, help="hold expiry date")
    for member_leaf in named_leaves(
        ticket_cmd, ("group-member-add", "group-member-remove"), "a group traveller"
    ):
        member_leaf.add_argument("--passenger", required=True)
    gconfirm = ticket_cmd.add_parser(
        "group-confirm", help="reserve the group seat block"
    )
    args(gconfirm, "reference")
    on(gconfirm)
    named_leaves(
        ticket_cmd,
        ("group-pay", "group-cancel", "group-show", "group-check-in"),
        "a group booking",
    )
    glist = ticket_cmd.add_parser("group-list", help="list group bookings")
    status(glist)
    glist.add_argument("--service", default=None)
    greport = ticket_cmd.add_parser("group-report", help="groups by status in a range")
    range_args(greport)
    goccupancy = ticket_cmd.add_parser("group-occupancy", help="group seat occupancy")
    args(goccupancy, "service", "date")

    bike_cap = ticket_cmd.add_parser("bike-capacity", help="set bicycle spaces")
    args(bike_cap, "service", "date")
    bike_cap.add_argument("--spaces", type=int, required=True)
    bike_view = ticket_cmd.add_parser(
        "bike-spaces", help="bicycle capacity and bookings"
    )
    args(bike_view, "service", "date")
    bike_book = ticket_cmd.add_parser("bike-reserve", help="reserve a bicycle space")
    args(bike_book, "reference")
    bike_book.add_argument("--booked-on", required=True)
    bike_book.add_argument("--fee", default=None, help="fee, e.g. 3.00")
    named_leaves(
        ticket_cmd,
        ("bike-check-in", "bike-cancel", "bike-no-show", "bike-show"),
        "a bicycle reservation",
    )
    bike_summary = ticket_cmd.add_parser(
        "bike-summary", help="bike picture for a service"
    )
    args(bike_summary, "service", "date")
    bike_leg = ticket_cmd.add_parser("bike-leg", help="free bike spaces for a leg")
    args(bike_leg, "service", "date")
    bike_leg.add_argument("origin")
    bike_leg.add_argument("destination")
    bike_list = ticket_cmd.add_parser("bike-list", help="list bicycle reservations")
    bike_list.add_argument("--service", default=None)
    bike_list.add_argument("--date", default=None)
    status(bike_list)
    bike_report = ticket_cmd.add_parser("bike-report", help="bicycle fees by status")
    range_args(bike_report)
    bike_full = ticket_cmd.add_parser("bike-full", help="services with no bike space")
    on(bike_full, required=True)
    bike_full.add_argument("--within-days", type=int, default=7)

    loyalty_cmd = group(commands, "loyalty", "passenger loyalty points")
    lenrol = loyalty_cmd.add_parser("enrol", help="enrol a loyalty member")
    args(lenrol, "code", "name")
    lenrol.add_argument("--email", required=True)
    lenrol.add_argument("--joined-on", required=True)
    named_leaves(loyalty_cmd, ("suspend", "reactivate"), "a loyalty member", "code")
    balance = loyalty_cmd.add_parser("balance", help="balance a loyalty member")
    args(balance, "code")
    on(balance)
    learn = loyalty_cmd.add_parser("earn", help="credit points for a ticket")
    args(learn, "code", "reference")
    learn.add_argument("--earned-on", required=True)
    lredeem = loyalty_cmd.add_parser("redeem", help="redeem points for a voucher")
    args(lredeem, "code")
    lredeem.add_argument("--points", type=int, required=True)
    lredeem.add_argument("--redeemed-on", required=True)
    lapply = loyalty_cmd.add_parser("voucher-apply", help="spend a voucher on a ticket")
    args(lapply, "reference")
    lapply.add_argument("ticket")
    lapply.add_argument("--applied-on", required=True)
    lshow = loyalty_cmd.add_parser("voucher-show", help="show one voucher")
    args(lshow, "reference")
    llist = loyalty_cmd.add_parser("list", help="list loyalty members")
    status(llist)
    on(llist)
    lreport = loyalty_cmd.add_parser("report", help="loyalty liability and tiers")
    on(lreport)

    catering_cmd = group(commands, "catering", "onboard catering")
    citem = catering_cmd.add_parser("item-add", help="add a menu item")
    args(citem, "code", "name")
    citem.add_argument("--category", required=True)
    citem.add_argument("--price", required=True, help="price, e.g. 3.50")
    citems = catering_cmd.add_parser("item-list", help="list menu items")
    citems.add_argument("--category", default=None)
    citems.add_argument("--active-only", action="store_true")
    named_leaves(
        catering_cmd, ("item-deactivate", "item-activate"), "a menu item", "code"
    )
    creprice = catering_cmd.add_parser("item-reprice", help="change a menu price")
    args(creprice, "code")
    creprice.add_argument("--price", required=True)
    corder = catering_cmd.add_parser("order-place", help="place an order for a ticket")
    args(corder, "reference")
    corder.add_argument("--placed-on", required=True)
    cline = catering_cmd.add_parser("line-add", help="add an item to an order")
    args(cline, "reference", "code")
    cline.add_argument("--qty", type=int, default=1)
    cunline = catering_cmd.add_parser("line-remove", help="remove an order line")
    args(cunline, "reference", "code")
    named_leaves(
        catering_cmd,
        ("order-prepare", "order-deliver", "order-cancel", "order-show"),
        "a catering order",
    )
    colist = catering_cmd.add_parser("order-list", help="list catering orders")
    colist.add_argument("--service", default=None)
    colist.add_argument("--date", default=None)
    status(colist)
    cmanifest = catering_cmd.add_parser("manifest", help="trolley load for a service")
    args(cmanifest, "service", "date")
    creport = catering_cmd.add_parser("report", help="catering by status and category")
    range_args(creport)
    cpopular = catering_cmd.add_parser("popular", help="best-selling delivered items")
    cpopular.add_argument("--limit", type=int, default=10)
    on(cpopular)

    pass_cmd = group(commands, "pass", "season passes")
    psell = pass_cmd.add_parser("sell", help="sell a season pass")
    args(psell, "fare", "origin")
    psell.add_argument("destination")
    psell.add_argument(
        "--from", dest="valid_from", required=True, help="first valid date"
    )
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
    pfreeze.add_argument(
        "--from", dest="from_date", required=True, help="first frozen date"
    )
    pfreeze.add_argument("--days", type=int, required=True, help="frozen days, 1 to 90")
    pfreeze.add_argument("--reason", required=True)
    pfreezes = pass_cmd.add_parser("freezes", help="list a pass's freezes")
    args(pfreezes, "reference")
    pextend = pass_cmd.add_parser("extend", help="extend a season pass")
    args(pextend, "reference")
    pextend.add_argument("--days", type=int, required=True, help="7, 30 or 90")
    preport = pass_cmd.add_parser("report", help="season passes by class over a range")
    range_args(preport)

    insp = group(commands, "inspection", "revenue protection and ticket inspection")
    plan = insp.add_parser("shift-plan", help="plan an inspection shift")
    args(plan, "inspector")
    plan.add_argument("--start", required=True, help="start clock, e.g. 09:00")
    plan.add_argument("--end", required=True, help="end clock, e.g. 11:00")
    for flag in ("--service", "--date", "--station", "--kind"):
        plan.add_argument(flag, default=None)
    on(plan)
    note(plan)
    slist = insp.add_parser("shift-list", help="list inspection shifts")
    status(slist)
    for flag in ("--inspector", "--station", "--service"):
        slist.add_argument(flag, default=None)
    on(slist)
    named_leaves(
        insp, ("shift-show", "shift-start", "shift-complete", "shift-cancel"), "a shift"
    )
    check = insp.add_parser("check-record", help="record a ticket check on a shift")
    args(check, "shift")
    check.add_argument("--passenger", required=True)
    check.add_argument("--result", required=True, help="valid, invalid or no_ticket")
    check.add_argument(
        "--outcome", default="none", help="warning, penalty or prosecution"
    )
    for flag in (
        "--reason",
        "--ticket",
        "--pass",
        "--station",
        "--fare",
        "--origin",
        "--destination",
        "--service",
        "--date",
        "--detail",
    ):
        check.add_argument(
            flag, default=None, dest="pass_reference" if flag == "--pass" else None
        )
    check.add_argument("--class", dest="travel_class", default="standard")
    clist = insp.add_parser("check-list", help="list ticket checks")
    for flag in ("--shift", "--passenger", "--result", "--outcome"):
        clist.add_argument(flag, default=None)
    named_leaves(insp, ("check-show",), "a check")
    repeat = insp.add_parser("repeat", help="repeat offenders in a range")
    range_args(repeat)
    repeat.add_argument("--min-offences", type=int, default=2)
    fault = insp.add_parser("fault-report", help="report a validator or gate fault")
    args(fault, "station", "device")
    fault.add_argument("--kind", required=True, help="validator, gate or handheld")
    fault.add_argument("--fault", required=True)
    on(fault, required=True)
    fault.add_argument("--shift", default=None)
    flist = insp.add_parser("fault-list", help="list device faults")
    status(flist)
    flist.add_argument("--station", default=None)
    repair = insp.add_parser("fault-repair", help="mark a device fault repaired")
    args(repair, "reference")
    on(repair, required=True)
    note(repair)
    range_args(insp.add_parser("report", help="inspection coverage and recovery"))
    on(
        insp.add_parser("board", help="one day's inspection shifts and open faults"),
        required=True,
    )

    add_freight_commands(commands)

    inventory_cmd = group(commands, "inventory", "seat inventory and yield")
    inv_set = inventory_cmd.add_parser(
        "set", help="set class capacity and overbook allowance"
    )
    args(inv_set, "service", "date")
    inv_set.add_argument("--class", dest="travel_class", default="standard")
    inv_set.add_argument(
        "--capacity", type=int, default=None, help="default: formation seats"
    )
    inv_set.add_argument("--overbook", type=int, default=0)
    inv_show = inventory_cmd.add_parser(
        "show", help="inventory, buckets and sell-through"
    )
    args(inv_show, "service", "date")
    inv_show.add_argument("--class", dest="travel_class", default="standard")
    inv_list = inventory_cmd.add_parser("list", help="list seat inventories")
    inv_list.add_argument("--service", default=None)
    inv_list.add_argument("--date", default=None)
    status(inv_list)
    inv_bucket = inventory_cmd.add_parser(
        "bucket-set", help="set a nested fare bucket limit"
    )
    args(inv_bucket, "service", "date", "bucket")
    inv_bucket.add_argument(
        "--rank", type=int, required=True, help="1 is the highest fare"
    )
    inv_bucket.add_argument(
        "--limit", type=int, required=True, help="nested booking limit"
    )
    inv_bucket.add_argument("--class", dest="travel_class", default="standard")
    for name in ("open", "close"):
        sub = inventory_cmd.add_parser(name, help=f"{name} a class inventory")
        args(sub, "service", "date")
        sub.add_argument("--class", dest="travel_class", default="standard")
        bsub = inventory_cmd.add_parser(
            f"bucket-{name}", help=f"{name} one fare bucket"
        )
        args(bsub, "service", "date", "bucket")
        bsub.add_argument("--class", dest="travel_class", default="standard")
    inv_yield = inventory_cmd.add_parser(
        "yield-report", help="load factor and yield by inventory"
    )
    range_args(inv_yield)
    inv_denied = inventory_cmd.add_parser(
        "denied-board", help="compensate denied boarding"
    )
    args(inv_denied, "reference")
    inv_denied.add_argument("--compensation", required=True, help="amount, e.g. 75.00")
