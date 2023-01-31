"""Freight command declaration: consignments, customers, invoices, flows.

Split from :mod:`railora.cli_parser_commercial` at the freight seam so
the commercial declaration stays readable whole as flow, terminal and
load commands join the consignment and invoicing ones. The parser
remains a pure declaration; dispatch lives in
:mod:`railora.cli_commands_freight`.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from railora.cli_parser_helpers import args, group, note, on, range_args, status
from railora.freight_flows import FLOW_STATUSES

if TYPE_CHECKING:
    from railora.cli_parser_helpers import SubParsers


def add_freight_commands(commands: SubParsers) -> None:
    """Declare the freight command group."""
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
    gcust_add = freight_cmd.add_parser("customer-add", help="add a freight customer")
    args(gcust_add, "code", "name")
    gcust_add.add_argument("--credit-limit", required=True, help="credit limit, e.g. 5000.00")
    gcust_add.add_argument("--terms-days", type=int, default=30)
    gcust_list = freight_cmd.add_parser("customer-list", help="list freight customers")
    status(gcust_list)
    for name in ("customer-suspend", "customer-reactivate"):
        sub = freight_cmd.add_parser(name, help=f"{name} a freight customer")
        args(sub, "code")
    ginv_create = freight_cmd.add_parser("invoice-create", help="draft an invoice")
    ginv_create.add_argument("customer")
    ginv_create.add_argument("references", nargs="+", help="delivered consignment references")
    ginv_issue = freight_cmd.add_parser("invoice-issue", help="issue a draft invoice")
    args(ginv_issue, "reference")
    on(ginv_issue)
    ginv_show = freight_cmd.add_parser("invoice-show", help="show an invoice in full")
    args(ginv_show, "reference")
    ginv_list = freight_cmd.add_parser("invoice-list", help="list freight invoices")
    status(ginv_list)
    ginv_list.add_argument("--customer", default=None)
    ginv_void = freight_cmd.add_parser("invoice-void", help="void an unpaid invoice")
    args(ginv_void, "reference")
    ginv_void.add_argument("--reason", required=True)
    ginv_pay = freight_cmd.add_parser("invoice-pay", help="record an invoice payment")
    args(ginv_pay, "reference")
    ginv_pay.add_argument("--amount", required=True, help="payment amount, e.g. 120.00")
    ginv_pay.add_argument("--method", default="bank_transfer")
    on(ginv_pay)
    ginv_credit = freight_cmd.add_parser("invoice-credit", help="credit an open invoice")
    args(ginv_credit, "reference")
    ginv_credit.add_argument("--amount", required=True, help="credit amount, e.g. 20.00")
    ginv_credit.add_argument("--reason", required=True)
    on(ginv_credit)
    ginv_overdue = freight_cmd.add_parser("invoice-overdue", help="open invoices past due")
    on(ginv_overdue, required=True)
    gstatement = freight_cmd.add_parser("customer-statement", help="customer statement")
    gstatement.add_argument("customer")
    range_args(gstatement)
    ginv_report = freight_cmd.add_parser("invoice-report", help="invoices by customer/status")
    range_args(ginv_report)
    ginv_aging = freight_cmd.add_parser("invoice-aging", help="open balances by age")
    on(ginv_aging, required=True)
    glist = freight_cmd.add_parser("list", help="list consignments for a service")
    args(glist, "service", "date")
    status(glist)

    tadd = freight_cmd.add_parser("terminal-add", help="open a freight terminal")
    args(tadd, "code", "station", "name")
    tadd.add_argument("--capacity-kg", type=int, required=True, help="handling kg per day")
    tadd.add_argument("--handling-fee", default=None, help="per tonne, e.g. 2.50")
    tadd.add_argument("--dwell-fee", default=None, help="per tonne-day, e.g. 1.00")
    tlist = freight_cmd.add_parser("terminal-list", help="list freight terminals")
    status(tlist)
    for name in ("terminal-close", "terminal-reopen"):
        sub = freight_cmd.add_parser(name, help=f"{name} a freight terminal")
        args(sub, "code")
    scap = freight_cmd.add_parser("section-capacity", help="set daily freight kg on a section")
    args(scap, "origin", "destination")
    scap.add_argument("--capacity-kg", type=int, required=True)
    fplan = freight_cmd.add_parser("flow-plan", help="plan a multi-leg freight flow")
    args(fplan, "origin", "destination")
    fplan.add_argument("--commodity", required=True)
    fplan.add_argument("--weight-kg", type=int, required=True)
    fplan.add_argument("--rate-per-tonne-km", required=True, help="rate, e.g. 0.05")
    fplan.add_argument("--hazard", default="none", help="dangerous-goods class")
    fplan.add_argument("--customer", default=None)
    on(fplan, required=True)
    flist = freight_cmd.add_parser("flow-list", help="list freight flows")
    flist.add_argument("--status", default=None, help=f"one of {', '.join(FLOW_STATUSES)}")
    on(flist)
    for name in ("flow-show", "flow-invoice"):
        sub = freight_cmd.add_parser(name, help=f"{name} a freight flow")
        args(sub, "reference")
    freroute = freight_cmd.add_parser("flow-reroute", help="reroute around closures")
    args(freroute, "reference")
    note(freroute)
    for name in ("flow-depart", "flow-arrive", "flow-deliver", "flow-cancel"):
        sub = freight_cmd.add_parser(name, help=f"{name} a freight flow")
        args(sub, "reference")
        note(sub)
    for name in ("flow-hub-arrive", "flow-hub-depart"):
        sub = freight_cmd.add_parser(name, help=f"{name} at a hub terminal")
        args(sub, "reference", "terminal")
        on(sub, required=True)
        note(sub)
    freport = freight_cmd.add_parser("flow-report", help="corridors, hubs, bottlenecks")
    range_args(freport)
    lcreate = freight_cmd.add_parser("load-create", help="open a wagonload consolidation")
    args(lcreate, "origin", "destination")
    lcreate.add_argument("--capacity-kg", type=int, required=True)
    on(lcreate, required=True)
    ladd = freight_cmd.add_parser("load-add", help="consolidate a flow into a load")
    args(ladd, "reference", "flow")
    for name in ("load-seal", "load-depart", "load-cancel", "load-show"):
        sub = freight_cmd.add_parser(name, help=f"{name} a wagonload")
        args(sub, "reference")
    llist = freight_cmd.add_parser("load-list", help="list wagonloads")
    status(llist)
