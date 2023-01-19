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
