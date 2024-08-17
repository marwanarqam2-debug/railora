"""Freight command declaration: consignments, customers, invoices, flows.

Split from :mod:`railora.cli_parser_commercial` at the freight seam so
the commercial declaration stays readable whole as flow, terminal and
load commands join the consignment and invoicing ones. The parser
remains a pure declaration; dispatch lives in
:mod:`railora.cli_commands_freight`.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from railora import cli_parser_helpers as helpers

if TYPE_CHECKING:
    import argparse


def _note(parser: argparse.ArgumentParser) -> None:
    helpers.option_flags(parser, "--note")


def _weight_note(parser: argparse.ArgumentParser) -> None:
    helpers.int_flags(parser, "--weight-kg", required=True)
    _note(parser)


def _on_note(parser: argparse.ArgumentParser) -> None:
    helpers.on(parser, required=True)
    _note(parser)


def add_freight_commands(commands: helpers.SubParsers) -> None:
    """Declare the freight command group."""
    freight = helpers.group(commands, "freight", "freight consignments")

    book = helpers.leaf(
        freight,
        "book",
        "book a consignment",
        "service",
        "date",
        "origin",
        "destination",
    )
    helpers.option_flags(book, "--commodity", "--rate-per-kg", required=True)
    helpers.int_flags(book, "--weight-kg", required=True)
    helpers.leaf_table(
        freight,
        (
            ("load", "load a consignment"),
            ("depart", "depart a consignment"),
            ("cancel", "cancel a consignment"),
        ),
        _note,
        "reference",
    )
    deliver = helpers.leaf(
        freight, "deliver", "deliver against proof of receipt", "reference"
    )
    helpers.option_flags(deliver, "--received-by", "--proof", required=True)
    helpers.on(deliver)
    _note(deliver)
    helpers.leaf_table(
        freight,
        (("show", "show a consignment"), ("events", "events of a consignment")),
        None,
        "reference",
    )
    helpers.leaf_table(
        freight,
        (
            ("amend", "amend booked weight before loading"),
            ("split", "split a booked consignment in two"),
        ),
        _weight_note,
        "reference",
    )
    merge = helpers.leaf(
        freight,
        "merge",
        "merge two identical booked consignments",
        "reference",
        "other_reference",
    )
    _note(merge)
    report = helpers.leaf(freight, "report", "freight by commodity and status")
    helpers.range_args(report)
    listing = helpers.leaf(
        freight, "list", "list consignments for a service", "service", "date"
    )
    helpers.status(listing)

    customer_add = helpers.leaf(
        freight, "customer-add", "add a freight customer", "code", "name"
    )
    helpers.option_flags(customer_add, "--credit-limit", required=True)
    customer_add.add_argument("--terms-days", type=int, default=30)
    customer_list = helpers.leaf(freight, "customer-list", "list freight customers")
    helpers.status(customer_list)
    helpers.leaf_table(
        freight,
        (
            ("customer-suspend", "suspend a freight customer"),
            ("customer-reactivate", "reactivate a freight customer"),
        ),
        None,
        "code",
    )

    invoice_create = helpers.leaf(
        freight, "invoice-create", "draft an invoice", "customer"
    )
    invoice_create.add_argument(
        "references", nargs="+", help="delivered consignment references"
    )
    invoice_issue = helpers.leaf(
        freight, "invoice-issue", "issue a draft invoice", "reference"
    )
    helpers.on(invoice_issue)
    helpers.leaf(freight, "invoice-show", "show an invoice in full", "reference")
    invoice_list = helpers.leaf(freight, "invoice-list", "list freight invoices")
    helpers.status(invoice_list)
    helpers.option_flags(invoice_list, "--customer")
    invoice_void = helpers.leaf(
        freight, "invoice-void", "void an unpaid invoice", "reference"
    )
    helpers.option_flags(invoice_void, "--reason", required=True)
    invoice_pay = helpers.leaf(
        freight, "invoice-pay", "record an invoice payment", "reference"
    )
    helpers.option_flags(invoice_pay, "--amount", required=True)
    invoice_pay.add_argument("--method", default="bank_transfer")
    helpers.on(invoice_pay)
    invoice_credit = helpers.leaf(
        freight, "invoice-credit", "credit an open invoice", "reference"
    )
    helpers.option_flags(invoice_credit, "--amount", "--reason", required=True)
    helpers.on(invoice_credit)
    overdue = helpers.leaf(freight, "invoice-overdue", "open invoices past due")
    helpers.on(overdue, required=True)
    statement = helpers.leaf(
        freight, "customer-statement", "customer statement", "customer"
    )
    helpers.range_args(statement)
    invoice_report = helpers.leaf(
        freight, "invoice-report", "invoices by customer/status"
    )
    helpers.range_args(invoice_report)
    aging = helpers.leaf(freight, "invoice-aging", "open balances by age")
    helpers.on(aging, required=True)

    terminal_add = helpers.leaf(
        freight, "terminal-add", "open a freight terminal", "code", "station", "name"
    )
    helpers.int_flags(terminal_add, "--capacity-kg", required=True)
    helpers.option_flags(terminal_add, "--handling-fee", "--dwell-fee")
    terminal_list = helpers.leaf(freight, "terminal-list", "list freight terminals")
    helpers.status(terminal_list)
    helpers.leaf_table(
        freight,
        (
            ("terminal-close", "close a freight terminal"),
            ("terminal-reopen", "reopen a freight terminal"),
        ),
        None,
        "code",
    )
    section_capacity = helpers.leaf(
        freight,
        "section-capacity",
        "set daily freight kg on a section",
        "origin",
        "destination",
    )
    helpers.int_flags(section_capacity, "--capacity-kg", required=True)

    flow_plan = helpers.leaf(
        freight, "flow-plan", "plan a multi-leg freight flow", "origin", "destination"
    )
    helpers.option_flags(flow_plan, "--commodity", "--rate-per-tonne-km", required=True)
    helpers.int_flags(flow_plan, "--weight-kg", required=True)
    flow_plan.add_argument("--hazard", default="none", help="dangerous-goods class")
    helpers.option_flags(flow_plan, "--customer")
    helpers.on(flow_plan, required=True)
    flow_list = helpers.leaf(freight, "flow-list", "list freight flows")
    helpers.status(flow_list)
    helpers.on(flow_list)
    helpers.leaf_table(
        freight,
        (
            ("flow-show", "show a freight flow"),
            ("flow-invoice", "invoice a freight flow"),
        ),
        None,
        "reference",
    )
    flow_reroute = helpers.leaf(
        freight, "flow-reroute", "reroute around closures", "reference"
    )
    _note(flow_reroute)
    helpers.leaf_table(
        freight,
        (
            ("flow-depart", "depart a freight flow"),
            ("flow-arrive", "arrive a freight flow"),
            ("flow-deliver", "deliver a freight flow"),
            ("flow-cancel", "cancel a freight flow"),
        ),
        _note,
        "reference",
    )
    helpers.leaf_table(
        freight,
        (
            ("flow-hub-arrive", "flow-hub-arrive at a hub terminal"),
            ("flow-hub-depart", "flow-hub-depart at a hub terminal"),
        ),
        _on_note,
        "reference",
        "terminal",
    )
    flow_report = helpers.leaf(freight, "flow-report", "corridors, hubs, bottlenecks")
    helpers.range_args(flow_report)

    load_create = helpers.leaf(
        freight,
        "load-create",
        "open a wagonload consolidation",
        "origin",
        "destination",
    )
    helpers.int_flags(load_create, "--capacity-kg", required=True)
    helpers.on(load_create, required=True)
    helpers.leaf(
        freight, "load-add", "consolidate a flow into a load", "reference", "flow"
    )
    helpers.leaf_table(
        freight,
        (
            ("load-seal", "seal a wagonload"),
            ("load-depart", "depart a wagonload"),
            ("load-cancel", "cancel a wagonload"),
            ("load-show", "show a wagonload"),
        ),
        None,
        "reference",
    )
    load_list = helpers.leaf(freight, "load-list", "list wagonloads")
    helpers.status(load_list)
