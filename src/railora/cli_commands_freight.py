"""Freight dispatch: consignment, customer, invoice and flow handlers.

Split from :mod:`railora.cli_commands_commercial` at the same freight
seam as the parser declaration, so each dispatch file stays readable
whole. Handlers remain one expression each -- translation only.
"""

from __future__ import annotations

from railora import (
    freight,
    freight_changes,
    freight_flow_reports,
    freight_flows,
    freight_loads,
    freight_reports,
    freight_terminals,
    invoicing,
    invoicing_customers,
    invoicing_payments,
    invoicing_reports,
    timetable,
)
from railora.cli_handlers import (
    Handler,
    amount_cents,
    call,
    dicts,
    listed_kwargs,
    presented,
)
from railora.cli_handlers import transitions as transition_table
from railora.values import parse_money_cents


def _fee_cents(text: str | None, field: str) -> int:
    return parse_money_cents(text, field=field) if text else 0


def _status(fn: object, target: str, key: str = "reference") -> Handler:
    """One status leaf: same shape, different target status."""
    return lambda a, s: fn(s, a.actor, getattr(a, key), target).to_dict()  # type: ignore[operator]


def _note_status(fn: object, target: str) -> Handler:
    return lambda a, s: fn(  # type: ignore[operator]
        s, a.actor, a.reference, target, note=a.note or ""
    ).to_dict()


FREIGHT_COMMANDS: dict[str, Handler] = {
    "book": lambda a, s: freight.book_consignment(
        s,
        a.actor,
        a.service,
        a.date,
        a.origin,
        a.destination,
        commodity=a.commodity,
        weight_kg=a.weight_kg,
        rate_cents_per_kg=parse_money_cents(a.rate_per_kg, field="rate-per-kg"),
    ).to_dict(),
    "list": lambda a, s: dicts(
        freight_reports.list_consignments(
            s, timetable.get_service(s, a.service, a.date), status=a.status
        )
    ),
    "show": presented(freight.get_consignment, "reference"),
    "events": lambda a, s: dicts(freight_reports.consignment_events(s, a.reference)),
    "amend": lambda a, s: freight_changes.amend_weight(
        s, a.actor, a.reference, a.weight_kg, note=a.note or ""
    ).to_dict(),
    "split": lambda a, s: freight_changes.split_consignment(
        s, a.actor, a.reference, a.weight_kg, note=a.note or ""
    ),
    "merge": lambda a, s: freight_changes.merge_consignments(
        s, a.actor, a.reference, a.other_reference, note=a.note or ""
    ).to_dict(),
    "report": call(freight_reports.freight_report, "from_date", "to_date"),
    "deliver": lambda a, s: freight_changes.deliver_consignment(
        s,
        a.actor,
        a.reference,
        received_by=a.received_by,
        proof=a.proof,
        on_date=a.on_date,
        note=a.note or "",
    ).to_dict(),
    **transition_table(
        lambda a, s, target: freight.transition_consignment(
            s, a.actor, a.reference, target, note=a.note or ""
        ).to_dict(),
        (("load", "loaded"), ("depart", "in_transit"), ("cancel", "cancelled")),
    ),
    "customer-add": lambda a, s: invoicing_customers.add_customer(
        s,
        a.actor,
        a.code,
        a.name,
        credit_limit_cents=parse_money_cents(a.credit_limit, field="credit-limit"),
        terms_days=a.terms_days,
    ).to_dict(),
    "customer-list": listed_kwargs(invoicing_customers.list_customers, status=None),
    "customer-suspend": _status(
        invoicing_customers.set_customer_status, "suspended", "code"
    ),
    "customer-reactivate": _status(
        invoicing_customers.set_customer_status, "active", "code"
    ),
    "invoice-create": presented(
        invoicing.create_invoice, "actor", "customer", "references"
    ),
    "invoice-issue": presented(
        invoicing.issue_invoice, "actor", "reference", issued_on="on_date"
    ),
    "invoice-show": call(invoicing.invoice_detail, "reference"),
    "invoice-list": listed_kwargs(
        invoicing.list_invoices, customer_code="customer", status=None
    ),
    "invoice-void": presented(
        invoicing_payments.void_invoice, "actor", "reference", reason=None
    ),
    "invoice-pay": lambda a, s: invoicing_payments.record_payment(
        s, a.actor, a.reference, **amount_cents(a), paid_on=a.on_date, method=a.method
    ).to_dict(),
    "invoice-credit": lambda a, s: invoicing_payments.credit_note(
        s, a.actor, a.reference, **amount_cents(a), reason=a.reason, issued_on=a.on_date
    ).to_dict(),
    "invoice-overdue": call(invoicing_reports.overdue_invoices, "on_date"),
    "customer-statement": call(
        invoicing_reports.customer_statement, "customer", "from_date", "to_date"
    ),
    "invoice-report": call(invoicing_reports.invoicing_report, "from_date", "to_date"),
    "invoice-aging": call(invoicing_reports.invoice_aging, "on_date"),
    "terminal-add": lambda a, s: freight_terminals.add_terminal(
        s,
        a.actor,
        a.code,
        a.station,
        a.name,
        handling_capacity_kg=a.capacity_kg,
        handling_fee_cents_per_tonne=_fee_cents(a.handling_fee, "handling-fee"),
        dwell_fee_cents_per_tonne_day=_fee_cents(a.dwell_fee, "dwell-fee"),
    ).to_dict(),
    "terminal-list": listed_kwargs(freight_terminals.list_terminals, status=None),
    "terminal-close": _status(freight_terminals.set_terminal_status, "closed", "code"),
    "terminal-reopen": _status(freight_terminals.set_terminal_status, "active", "code"),
    "section-capacity": call(
        freight_terminals.set_section_capacity,
        "actor",
        "origin",
        "destination",
        capacity_kg=None,
    ),
    "flow-plan": lambda a, s: freight_flows.plan_flow(
        s,
        a.actor,
        a.origin,
        a.destination,
        commodity=a.commodity,
        weight_kg=a.weight_kg,
        rate_cents_per_tonne_km=parse_money_cents(
            a.rate_per_tonne_km, field="rate-per-tonne-km"
        ),
        planned_on=a.on_date,
        hazard_class=a.hazard,
        customer_code=a.customer,
    ).to_dict(),
    "flow-list": listed_kwargs(
        freight_flows.list_flows, status=None, planned_on="on_date"
    ),
    "flow-show": call(freight_flows.flow_detail, "reference"),
    "flow-reroute": lambda a, s: freight_flows.reroute_flow(
        s, a.actor, a.reference, reason=a.note or ""
    ).to_dict(),
    **transition_table(
        lambda a, s, target: _note_status(freight_flows.transition_flow, target)(a, s),
        (
            ("flow-depart", "in_transit"),
            ("flow-arrive", "arrived"),
            ("flow-deliver", "delivered"),
            ("flow-cancel", "cancelled"),
        ),
    ),
    **transition_table(
        lambda a, s, kind: freight_flows.record_hub_event(
            s,
            a.actor,
            a.reference,
            a.terminal,
            kind,
            event_on=a.on_date,
            note=a.note or "",
        ),
        (("flow-hub-arrive", "hub_arrived"), ("flow-hub-depart", "hub_departed")),
    ),
    "flow-invoice": presented(freight_loads.invoice_flow, "actor", "reference"),
    "flow-report": call(freight_flow_reports.flow_report, "from_date", "to_date"),
    "load-create": presented(
        freight_loads.create_load,
        "actor",
        "origin",
        "destination",
        planned_on="on_date",
        capacity_kg=None,
    ),
    "load-add": presented(freight_loads.add_flow_to_load, "actor", "reference", "flow"),
    **transition_table(
        lambda a, s, target: _status(freight_loads.transition_load, target)(a, s),
        (
            ("load-seal", "sealed"),
            ("load-depart", "departed"),
            ("load-cancel", "cancelled"),
        ),
    ),
    "load-show": call(freight_loads.load_detail, "reference"),
    "load-list": listed_kwargs(freight_loads.list_loads, status=None),
}
