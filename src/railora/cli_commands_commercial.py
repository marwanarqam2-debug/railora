"""Commercial dispatch: fares, tickets, passes and freight handlers.

Split from :mod:`railora.cli_commands` at the same commercial seam as
the parser declaration, so each dispatch file stays readable whole.
Handlers remain one expression each -- translation only.
"""

from __future__ import annotations

from railora import (
    bicycles,
    catering,
    exchanges,
    freight,
    freight_changes,
    freight_reports,
    groups,
    inventory,
    invoicing,
    invoicing_customers,
    invoicing_reports,
    loyalty,
    pass_changes,
    passes,
    penalties,
    ticket_changes,
    tickets,
    timetable,
    waitlist,
)
from railora.cli_handlers import Handler, dicts, listed
from railora.values import parse_money_cents


def _leg_args(args: object) -> tuple[str, str, str, str, str]:
    return (args.service, args.date, args.fare, args.origin, args.destination)  # type: ignore[attr-defined]


def _bike_transition(status: str) -> Handler:
    return lambda a, s: bicycles.transition_reservation(
        s, a.actor, a.reference, status=status
    ).to_dict()


def _amount_cents(args: object) -> dict[str, int]:
    return {"amount_cents": parse_money_cents(args.amount, field="amount")}  # type: ignore[attr-defined]


def _travel_class(args: object) -> dict[str, str]:
    return {"travel_class": args.travel_class}  # type: ignore[attr-defined]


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


COMMERCIAL_COMMANDS: dict[str, dict[str, Handler]] = {
    "fare": {
        "add": lambda a, s: tickets.add_fare(
            s,
            a.actor,
            a.code,
            a.name,
            base_cents=parse_money_cents(a.base, field="base"),
            per_zone_cents=parse_money_cents(a.per_zone, field="per-zone"),
            first_class_percent=a.first_percent,
            refundable=not a.non_refundable,
        ).to_dict(),
        "list": lambda _a, s: dicts(tickets.list_fares(s)),
        "quote": lambda a, s: tickets.quote(s, a.fare, a.origin, a.destination, a.travel_class),
    },
    "ticket": {
        "sell": lambda a, s: tickets.sell_ticket(
            s, a.actor, *_leg_args(a), bucket_code=a.bucket, **_travel_class(a)
        ).to_dict(),
        "refund": lambda a, s: ticket_changes.refund_ticket(s, a.actor, a.reference).to_dict(),
        "list": listed(
            lambda a, s: tickets.list_tickets(
                s, timetable.get_service(s, a.service, a.date), status=a.status
            )
        ),
        "show": lambda a, s: tickets.get_ticket(s, a.reference).to_dict(),
        "check-in": lambda a, s: ticket_changes.check_in_ticket(s, a.actor, a.reference).to_dict(),
        "change-class": lambda a, s: ticket_changes.change_ticket_class(
            s, a.actor, a.reference, a.travel_class
        ).to_dict(),
        "exchange": lambda a, s: exchanges.exchange_ticket(
            s, a.actor, a.reference, a.service, a.date
        ).to_dict(),
        "penalty-issue": lambda a, s: penalties.issue_notice(
            s,
            a.actor,
            a.service,
            a.date,
            a.station,
            a.fare,
            a.origin,
            a.destination,
            reason=a.reason,
            passenger_name=a.passenger,
            **_travel_class(a),
            on_date=a.on_date,
        ).to_dict(),
        "penalty-list": lambda a, s: dicts(
            penalties.list_notices(s, status=a.status, service_code=a.service)
        ),
        "penalty-show": lambda a, s: penalties.get_notice(s, a.reference).to_dict(),
        "penalty-appeal": lambda a, s: penalties.appeal_notice(
            s, a.actor, a.reference, reason=a.reason, on_date=a.on_date
        ).to_dict(),
        "penalty-decide": lambda a, s: penalties.decide_appeal(
            s,
            a.actor,
            a.reference,
            decision=a.decision,
            on_date=a.on_date,
            note=a.note or "",
        ).to_dict(),
        "penalty-pay": lambda a, s: penalties.pay_notice(
            s, a.actor, a.reference, on_date=a.on_date
        ).to_dict(),
        "penalty-overdue": lambda a, s: penalties.overdue_notices(s, a.on_date),
        "penalty-report": lambda a, s: penalties.penalty_report(s, a.from_date, a.to_date),
        "waitlist-join": lambda a, s: waitlist.join_waitlist(
            s,
            a.actor,
            a.service,
            a.date,
            a.passenger,
            a.fare,
            a.origin,
            a.destination,
            **_travel_class(a),
            joined_on=a.on_date,
            expires_on=a.expires,
        ).to_dict(),
        "waitlist-list": lambda a, s: dicts(
            waitlist.list_entries(s, service_code=a.service, service_date=a.date, status=a.status)
        ),
        "waitlist-show": lambda a, s: waitlist.get_entry(s, a.reference).to_dict(),
        "waitlist-cancel": lambda a, s: waitlist.cancel_entry(s, a.actor, a.reference).to_dict(),
        "waitlist-promote": lambda a, s: waitlist.promote_available(
            s, a.actor, a.service, a.date, on_date=a.on_date
        ),
        "waitlist-expire": lambda a, s: waitlist.expire_entries(s, a.actor, on_date=a.on_date),
        "waitlist-report": lambda a, s: waitlist.waitlist_report(s, a.from_date, a.to_date),
        "group-create": lambda a, s: groups.create_group(
            s,
            a.actor,
            a.service,
            a.organiser,
            a.date,
            a.fare,
            a.origin,
            a.destination,
            group_name=a.name,
            seats=a.seats,
            travel_class=a.travel_class,
            hold_expires_on=a.hold_expires,
        ).to_dict(),
        "group-member-add": lambda a, s: groups.add_member(s, a.actor, a.reference, a.passenger),
        "group-member-remove": lambda a, s: groups.remove_member(
            s, a.actor, a.reference, a.passenger
        ),
        "group-confirm": lambda a, s: groups.confirm_group(
            s, a.actor, a.reference, on_date=a.on_date
        ).to_dict(),
        "group-pay": lambda a, s: groups.pay_group(s, a.actor, a.reference).to_dict(),
        "group-cancel": lambda a, s: groups.cancel_group(s, a.actor, a.reference).to_dict(),
        "group-show": lambda a, s: groups.group_detail(s, a.reference),
        "group-check-in": lambda a, s: groups.check_in_group(s, a.actor, a.reference),
        "group-list": lambda a, s: dicts(
            groups.list_groups(s, status=a.status, service_code=a.service)
        ),
        "group-report": lambda a, s: groups.group_report(s, a.from_date, a.to_date),
        "group-occupancy": lambda a, s: groups.group_occupancy(s, a.service, a.date),
        "bike-capacity": lambda a, s: bicycles.set_capacity(
            s, a.actor, a.service, a.date, spaces=a.spaces
        ),
        "bike-spaces": lambda a, s: bicycles.capacity_view(s, a.service, a.date),
        "bike-reserve": lambda a, s: bicycles.reserve_bike(
            s,
            a.actor,
            a.reference,
            booked_on=a.booked_on,
            fee_cents=(
                parse_money_cents(a.fee, field="fee") if a.fee else bicycles.DEFAULT_FEE_CENTS
            ),
        ).to_dict(),
        "bike-check-in": _bike_transition("checked_in"),
        "bike-cancel": _bike_transition("cancelled"),
        "bike-no-show": _bike_transition("no_show"),
        "bike-show": lambda a, s: bicycles.get_reservation(s, a.reference).to_dict(),
        "bike-summary": lambda a, s: bicycles.service_bike_summary(s, a.service, a.date),
        "bike-leg": lambda a, s: bicycles.leg_availability(
            s, a.service, a.date, a.origin, a.destination
        ),
        "bike-list": lambda a, s: dicts(
            bicycles.list_reservations(
                s, service_code=a.service, service_date=a.date, status=a.status
            )
        ),
        "bike-report": lambda a, s: bicycles.bike_report(s, a.from_date, a.to_date),
        "bike-full": lambda a, s: bicycles.full_services(
            s, on_date=a.on_date, within_days=a.within_days
        ),
    },
    "loyalty": {
        "enrol": lambda a, s: loyalty.enrol_member(
            s, a.actor, a.code, a.name, email=a.email, joined_on=a.joined_on
        ).to_dict(),
        "suspend": lambda a, s: loyalty.set_member_status(
            s, a.actor, a.code, status="suspended"
        ).to_dict(),
        "reactivate": lambda a, s: loyalty.set_member_status(
            s, a.actor, a.code, status="active"
        ).to_dict(),
        "balance": lambda a, s: loyalty.points_balance(s, a.code, on_date=a.on_date),
        "earn": lambda a, s: loyalty.earn_points(
            s, a.actor, a.code, a.reference, earned_on=a.earned_on
        ),
        "redeem": lambda a, s: loyalty.redeem_points(
            s, a.actor, a.code, points=a.points, redeemed_on=a.redeemed_on
        ).to_dict(),
        "voucher-apply": lambda a, s: loyalty.apply_voucher(
            s, a.actor, a.reference, a.ticket, applied_on=a.applied_on
        ),
        "voucher-show": lambda a, s: loyalty.get_voucher(s, a.reference).to_dict(),
        "list": lambda a, s: loyalty.list_members(s, status=a.status, on_date=a.on_date),
        "report": lambda a, s: loyalty.loyalty_report(s, on_date=a.on_date),
    },
    "catering": {
        "item-add": lambda a, s: catering.add_item(
            s,
            a.actor,
            a.code,
            a.name,
            category=a.category,
            price_cents=parse_money_cents(a.price, field="price"),
        ).to_dict(),
        "item-list": lambda a, s: dicts(
            catering.list_items(s, category=a.category, active_only=a.active_only)
        ),
        "item-deactivate": lambda a, s: catering.set_item_active(
            s, a.actor, a.code, active=False
        ).to_dict(),
        "item-activate": lambda a, s: catering.set_item_active(
            s, a.actor, a.code, active=True
        ).to_dict(),
        "item-reprice": lambda a, s: catering.reprice_item(
            s,
            a.actor,
            a.code,
            price_cents=parse_money_cents(a.price, field="price"),
        ).to_dict(),
        "order-place": lambda a, s: catering.place_order(
            s, a.actor, a.reference, placed_on=a.placed_on
        ).to_dict(),
        "line-add": lambda a, s: catering.add_line(s, a.actor, a.reference, a.code, qty=a.qty),
        "line-remove": lambda a, s: catering.remove_line(s, a.actor, a.reference, a.code),
        "order-prepare": lambda a, s: catering.transition_order(
            s, a.actor, a.reference, status="prepared"
        ).to_dict(),
        "order-deliver": lambda a, s: catering.transition_order(
            s, a.actor, a.reference, status="delivered"
        ).to_dict(),
        "order-cancel": lambda a, s: catering.transition_order(
            s, a.actor, a.reference, status="cancelled"
        ).to_dict(),
        "order-show": lambda a, s: catering.order_detail(s, a.reference),
        "order-list": lambda a, s: catering.list_orders(
            s, service_code=a.service, service_date=a.date, status=a.status
        ),
        "manifest": lambda a, s: catering.service_manifest(s, a.service, a.date),
        "report": lambda a, s: catering.catering_report(s, a.from_date, a.to_date),
        "popular": lambda a, s: catering.popular_items(s, limit=a.limit, on_date=a.on_date),
    },
    "pass": {
        "sell": lambda a, s: passes.sell_pass(
            s,
            a.actor,
            a.fare,
            a.origin,
            a.destination,
            valid_from=a.valid_from,
            duration_days=a.days,
            **_travel_class(a),
        ).to_dict(),
        "show": lambda a, s: passes.get_pass(s, a.reference).to_dict(),
        "list": lambda a, s: dicts(passes.list_passes(s, status=a.status, valid_on=a.valid_on)),
        "validate": lambda a, s: passes.validate_pass(
            s, a.reference, on_date=a.on_date, origin=a.origin, destination=a.destination
        ),
        "refund": lambda a, s: passes.refund_pass(s, a.actor, a.reference).to_dict(),
        "freeze": lambda a, s: pass_changes.freeze_pass(
            s, a.actor, a.reference, from_date=a.from_date, days=a.days, reason=a.reason
        ).to_dict(),
        "freezes": lambda a, s: dicts(pass_changes.list_freezes(s, a.reference)),
        "extend": lambda a, s: pass_changes.extend_pass(
            s, a.actor, a.reference, duration_days=a.days
        ).to_dict(),
        "report": lambda a, s: passes.pass_report(s, a.from_date, a.to_date),
    },
    "freight": {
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
            **_amount_cents(a),
            paid_on=a.on_date,
            method=a.method,
        ).to_dict(),
        "invoice-credit": lambda a, s: invoicing.credit_note(
            s,
            a.actor,
            a.reference,
            **_amount_cents(a),
            reason=a.reason,
            issued_on=a.on_date,
        ).to_dict(),
        "invoice-overdue": lambda a, s: invoicing_reports.overdue_invoices(s, a.on_date),
        "customer-statement": lambda a, s: invoicing_reports.customer_statement(
            s, a.customer, a.from_date, a.to_date
        ),
        "invoice-report": lambda a, s: invoicing_reports.invoicing_report(
            s, a.from_date, a.to_date
        ),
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
    },
    "inventory": {
        "set": lambda a, s: inventory.set_inventory(
            s,
            a.actor,
            a.service,
            a.date,
            capacity=a.capacity,
            overbook_allowance=a.overbook,
            **_travel_class(a),
        ),
        "show": lambda a, s: inventory.inventory_view(s, a.service, a.date, **_travel_class(a)),
        "list": lambda a, s: inventory.list_inventory(
            s, service_code=a.service, service_date=a.date, status=a.status
        ),
        "bucket-set": lambda a, s: inventory.set_bucket(
            s,
            a.actor,
            a.service,
            a.date,
            a.bucket,
            rank=a.rank,
            booking_limit=a.limit,
            **_travel_class(a),
        ),
        **{
            name: (
                lambda target, bucket: (
                    lambda a, s: inventory.set_status(
                        s,
                        a.actor,
                        a.service,
                        a.date,
                        status=target,
                        bucket_code=a.bucket if bucket else None,
                        **_travel_class(a),
                    )
                )
            )(status, name.startswith("bucket-"))
            for name, status in (
                ("open", "open"),
                ("close", "closed"),
                ("bucket-open", "open"),
                ("bucket-close", "closed"),
            )
        },
        "yield-report": lambda a, s: inventory.yield_report(s, a.from_date, a.to_date),
        "denied-board": lambda a, s: inventory.record_denied_boarding(
            s,
            a.actor,
            a.reference,
            compensation_cents=parse_money_cents(a.compensation, field="compensation"),
        ),
    },
}
