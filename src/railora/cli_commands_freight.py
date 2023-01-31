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
    invoicing_reports,
    timetable,
)
from railora.cli_handlers import Handler, amount_cents, dicts, listed
from railora.values import parse_money_cents


def _freight_weight(fn: object) -> Handler:
    """Amend/split handlers: same weight-and-note shape, different rule."""
    return lambda a, s: fn(  # type: ignore[operator]
        s, a.actor, a.reference, a.weight_kg, note=a.note or ""
    )


def _customer_status(status: str) -> Handler:
    """Suspend/reactivate handlers: same shape, different target status."""
    return lambda a, s: invoicing_customers.set_customer_status(
        s, a.actor, a.code, status
    ).to_dict()


def _fee_cents(text: str | None, field: str) -> int:
    return parse_money_cents(text, field=field) if text else 0


def _terminal_status(status: str) -> Handler:
    return lambda a, s: freight_terminals.set_terminal_status(s, a.actor, a.code, status).to_dict()


def _flow_transition(status: str) -> Handler:
    return lambda a, s: freight_flows.transition_flow(
        s, a.actor, a.reference, status, note=a.note or ""
    ).to_dict()


def _hub_event(kind: str) -> Handler:
    return lambda a, s: freight_flows.record_hub_event(
        s, a.actor, a.reference, a.terminal, kind, event_on=a.on_date, note=a.note or ""
    )


def _load_transition(status: str) -> Handler:
    return lambda a, s: freight_loads.transition_load(s, a.actor, a.reference, status).to_dict()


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
    "list": listed(
        lambda a, s: freight_reports.list_consignments(
            s, timetable.get_service(s, a.service, a.date), status=a.status
        )
    ),
    "show": lambda a, s: freight.get_consignment(s, a.reference).to_dict(),
    "events": lambda a, s: dicts(freight_reports.consignment_events(s, a.reference)),
    "amend": lambda a, s: _freight_weight(freight_changes.amend_weight)(a, s).to_dict(),  # type: ignore[attr-defined]
    "split": _freight_weight(freight_changes.split_consignment),
    "merge": lambda a, s: freight_changes.merge_consignments(
        s, a.actor, a.reference, a.other_reference, note=a.note or ""
    ).to_dict(),
    "report": lambda a, s: freight_reports.freight_report(s, a.from_date, a.to_date),
    "customer-add": lambda a, s: invoicing_customers.add_customer(
        s,
        a.actor,
        a.code,
        a.name,
        credit_limit_cents=parse_money_cents(a.credit_limit, field="credit-limit"),
        terms_days=a.terms_days,
    ).to_dict(),
    "customer-list": lambda a, s: dicts(invoicing_customers.list_customers(s, status=a.status)),
    "customer-suspend": _customer_status("suspended"),
    "customer-reactivate": _customer_status("active"),
    "invoice-create": lambda a, s: invoicing.create_invoice(
        s, a.actor, a.customer, a.references
    ).to_dict(),
    "invoice-issue": lambda a, s: invoicing.issue_invoice(
        s, a.actor, a.reference, issued_on=a.on_date
    ).to_dict(),
    "invoice-show": lambda a, s: invoicing.invoice_detail(s, a.reference),
    "invoice-list": lambda a, s: dicts(
        invoicing.list_invoices(s, customer_code=a.customer, status=a.status)
    ),
    "invoice-void": lambda a, s: invoicing.void_invoice(
        s, a.actor, a.reference, reason=a.reason
    ).to_dict(),
    "invoice-pay": lambda a, s: invoicing.record_payment(
        s,
        a.actor,
        a.reference,
        **amount_cents(a),
        paid_on=a.on_date,
        method=a.method,
    ).to_dict(),
    "invoice-credit": lambda a, s: invoicing.credit_note(
        s,
        a.actor,
        a.reference,
        **amount_cents(a),
        reason=a.reason,
        issued_on=a.on_date,
    ).to_dict(),
    "invoice-overdue": lambda a, s: invoicing_reports.overdue_invoices(s, a.on_date),
    "customer-statement": lambda a, s: invoicing_reports.customer_statement(
        s, a.customer, a.from_date, a.to_date
    ),
    "invoice-report": lambda a, s: invoicing_reports.invoicing_report(s, a.from_date, a.to_date),
    "invoice-aging": lambda a, s: invoicing_reports.invoice_aging(s, a.on_date),
    "deliver": lambda a, s: freight_changes.deliver_consignment(
        s,
        a.actor,
        a.reference,
        received_by=a.received_by,
        proof=a.proof,
        on_date=a.on_date,
        note=a.note or "",
    ).to_dict(),
    **{
        name: (
            lambda target: (
                lambda a, s: freight.transition_consignment(
                    s, a.actor, a.reference, target, note=a.note or ""
                ).to_dict()
            )
        )(status)
        for name, status in (
            ("load", "loaded"),
            ("depart", "in_transit"),
            ("cancel", "cancelled"),
        )
    },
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
    "terminal-list": lambda a, s: dicts(freight_terminals.list_terminals(s, status=a.status)),
    "terminal-close": _terminal_status("closed"),
    "terminal-reopen": _terminal_status("active"),
    "section-capacity": lambda a, s: freight_terminals.set_section_capacity(
        s, a.actor, a.origin, a.destination, capacity_kg=a.capacity_kg
    ),
    "flow-plan": lambda a, s: freight_flows.plan_flow(
        s,
        a.actor,
        a.origin,
        a.destination,
        commodity=a.commodity,
        weight_kg=a.weight_kg,
        rate_cents_per_tonne_km=parse_money_cents(a.rate_per_tonne_km, field="rate-per-tonne-km"),
        planned_on=a.on_date,
        hazard_class=a.hazard,
        customer_code=a.customer,
    ).to_dict(),
    "flow-list": lambda a, s: dicts(
        freight_flows.list_flows(s, status=a.status, planned_on=a.on_date)
    ),
    "flow-show": lambda a, s: freight_flows.flow_detail(s, a.reference),
    "flow-reroute": lambda a, s: freight_flows.reroute_flow(
        s, a.actor, a.reference, reason=a.note or ""
    ).to_dict(),
    "flow-depart": _flow_transition("in_transit"),
    "flow-arrive": _flow_transition("arrived"),
    "flow-deliver": _flow_transition("delivered"),
    "flow-cancel": _flow_transition("cancelled"),
    "flow-hub-arrive": _hub_event("hub_arrived"),
    "flow-hub-depart": _hub_event("hub_departed"),
    "flow-invoice": lambda a, s: freight_loads.invoice_flow(s, a.actor, a.reference).to_dict(),
    "flow-report": lambda a, s: freight_flow_reports.flow_report(s, a.from_date, a.to_date),
    "load-create": lambda a, s: freight_loads.create_load(
        s, a.actor, a.origin, a.destination, planned_on=a.on_date, capacity_kg=a.capacity_kg
    ).to_dict(),
    "load-add": lambda a, s: freight_loads.add_flow_to_load(
        s, a.actor, a.reference, a.flow
    ).to_dict(),
    "load-seal": _load_transition("sealed"),
    "load-depart": _load_transition("departed"),
    "load-cancel": _load_transition("cancelled"),
    "load-show": lambda a, s: freight_loads.load_detail(s, a.reference),
    "load-list": lambda a, s: dicts(freight_loads.list_loads(s, status=a.status)),
}
