"""Commercial dispatch: fares, tickets and passes handlers.

Split from :mod:`railora.cli_commands` at the same commercial seam as
the parser declaration, so each dispatch file stays readable whole.
Handlers remain one expression each -- translation only.
"""

from __future__ import annotations

from railora import (
    bicycles,
    catering,
    catering_menu,
    exchanges,
    group_lifecycle,
    groups,
    inventory,
    inventory_reports,
    loyalty,
    loyalty_vouchers,
    pass_changes,
    passes,
    penalties,
    ticket_changes,
    tickets,
    timetable,
    waitlist,
)
from railora.cli_commands_freight import FREIGHT_COMMANDS
from railora.cli_commands_inspection import INSPECTION_COMMANDS
from railora.cli_handlers import Handler, call, dicts, listed, presented
from railora.values import parse_money_cents


def _leg_args(args: object) -> tuple[str, str, str, str, str]:
    return (args.service, args.date, args.fare, args.origin, args.destination)  # type: ignore[attr-defined]


def _bike_transition(status: str) -> Handler:
    return lambda a, s: bicycles.transition_reservation(
        s, a.actor, a.reference, status=status
    ).to_dict()


def _travel_class(args: object) -> dict[str, str]:
    return {"travel_class": args.travel_class}  # type: ignore[attr-defined]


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
        "quote": call(tickets.quote, "fare", "origin", "destination", "travel_class"),
    },
    "ticket": {
        "sell": lambda a, s: tickets.sell_ticket(
            s, a.actor, *_leg_args(a), bucket_code=a.bucket, **_travel_class(a)
        ).to_dict(),
        "refund": presented(ticket_changes.refund_ticket, "actor", "reference"),
        "list": listed(
            lambda a, s: tickets.list_tickets(
                s, timetable.get_service(s, a.service, a.date), status=a.status
            )
        ),
        "show": presented(tickets.get_ticket, "reference"),
        "check-in": presented(ticket_changes.check_in_ticket, "actor", "reference"),
        "change-class": presented(
            ticket_changes.change_ticket_class, "actor", "reference", "travel_class"
        ),
        "exchange": presented(
            exchanges.exchange_ticket, "actor", "reference", "service", "date"
        ),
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
        "penalty-show": presented(penalties.get_notice, "reference"),
        "penalty-appeal": presented(
            penalties.appeal_notice, "actor", "reference", reason=None, on_date=None
        ),
        "penalty-decide": lambda a, s: penalties.decide_appeal(
            s,
            a.actor,
            a.reference,
            decision=a.decision,
            on_date=a.on_date,
            note=a.note or "",
        ).to_dict(),
        "penalty-pay": presented(
            penalties.pay_notice, "actor", "reference", on_date=None
        ),
        "penalty-overdue": call(penalties.overdue_notices, "on_date"),
        "penalty-report": call(penalties.penalty_report, "from_date", "to_date"),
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
            waitlist.list_entries(
                s, service_code=a.service, service_date=a.date, status=a.status
            )
        ),
        "waitlist-show": presented(waitlist.get_entry, "reference"),
        "waitlist-cancel": presented(waitlist.cancel_entry, "actor", "reference"),
        "waitlist-promote": call(
            waitlist.promote_available, "actor", "service", "date", on_date=None
        ),
        "waitlist-expire": call(waitlist.expire_entries, "actor", on_date=None),
        "waitlist-report": call(waitlist.waitlist_report, "from_date", "to_date"),
        "group-create": presented(
            groups.create_group,
            "actor",
            "service",
            "organiser",
            "date",
            "fare",
            "origin",
            "destination",
            group_name="name",
            seats=None,
            travel_class=None,
            hold_expires_on="hold_expires",
        ),
        "group-member-add": call(groups.add_member, "actor", "reference", "passenger"),
        "group-member-remove": call(
            groups.remove_member, "actor", "reference", "passenger"
        ),
        "group-confirm": presented(
            groups.confirm_group, "actor", "reference", on_date=None
        ),
        "group-pay": presented(group_lifecycle.pay_group, "actor", "reference"),
        "group-cancel": presented(group_lifecycle.cancel_group, "actor", "reference"),
        "group-show": call(groups.group_detail, "reference"),
        "group-check-in": call(group_lifecycle.check_in_group, "actor", "reference"),
        "group-list": lambda a, s: dicts(
            groups.list_groups(s, status=a.status, service_code=a.service)
        ),
        "group-report": call(groups.group_report, "from_date", "to_date"),
        "group-occupancy": call(groups.group_occupancy, "service", "date"),
        "bike-capacity": call(
            bicycles.set_capacity, "actor", "service", "date", spaces=None
        ),
        "bike-spaces": call(bicycles.capacity_view, "service", "date"),
        "bike-reserve": lambda a, s: bicycles.reserve_bike(
            s,
            a.actor,
            a.reference,
            booked_on=a.booked_on,
            fee_cents=(
                parse_money_cents(a.fee, field="fee")
                if a.fee
                else bicycles.DEFAULT_FEE_CENTS
            ),
        ).to_dict(),
        "bike-check-in": _bike_transition("checked_in"),
        "bike-cancel": _bike_transition("cancelled"),
        "bike-no-show": _bike_transition("no_show"),
        "bike-show": presented(bicycles.get_reservation, "reference"),
        "bike-summary": call(bicycles.service_bike_summary, "service", "date"),
        "bike-leg": call(
            bicycles.leg_availability, "service", "date", "origin", "destination"
        ),
        "bike-list": lambda a, s: dicts(
            bicycles.list_reservations(
                s, service_code=a.service, service_date=a.date, status=a.status
            )
        ),
        "bike-report": call(bicycles.bike_report, "from_date", "to_date"),
        "bike-full": call(bicycles.full_services, on_date=None, within_days=None),
    },
    "loyalty": {
        "enrol": presented(
            loyalty.enrol_member, "actor", "code", "name", email=None, joined_on=None
        ),
        "suspend": lambda a, s: loyalty.set_member_status(
            s, a.actor, a.code, status="suspended"
        ).to_dict(),
        "reactivate": lambda a, s: loyalty.set_member_status(
            s, a.actor, a.code, status="active"
        ).to_dict(),
        "balance": call(loyalty.points_balance, "code", on_date=None),
        "earn": call(loyalty.earn_points, "actor", "code", "reference", earned_on=None),
        "redeem": presented(
            loyalty.redeem_points, "actor", "code", points=None, redeemed_on=None
        ),
        "voucher-apply": call(
            loyalty_vouchers.apply_voucher,
            "actor",
            "reference",
            "ticket",
            applied_on=None,
        ),
        "voucher-show": presented(loyalty_vouchers.get_voucher, "reference"),
        "list": call(loyalty.list_members, status=None, on_date=None),
        "report": call(loyalty.loyalty_report, on_date=None),
    },
    "catering": {
        "item-add": lambda a, s: catering_menu.add_item(
            s,
            a.actor,
            a.code,
            a.name,
            category=a.category,
            price_cents=parse_money_cents(a.price, field="price"),
        ).to_dict(),
        "item-list": lambda a, s: dicts(
            catering_menu.list_items(s, category=a.category, active_only=a.active_only)
        ),
        "item-deactivate": lambda a, s: catering_menu.set_item_active(
            s, a.actor, a.code, active=False
        ).to_dict(),
        "item-activate": lambda a, s: catering_menu.set_item_active(
            s, a.actor, a.code, active=True
        ).to_dict(),
        "item-reprice": lambda a, s: catering_menu.reprice_item(
            s,
            a.actor,
            a.code,
            price_cents=parse_money_cents(a.price, field="price"),
        ).to_dict(),
        "order-place": presented(
            catering.place_order, "actor", "reference", placed_on=None
        ),
        "line-add": call(catering.add_line, "actor", "reference", "code", qty=None),
        "line-remove": call(catering.remove_line, "actor", "reference", "code"),
        "order-prepare": lambda a, s: catering.transition_order(
            s, a.actor, a.reference, status="prepared"
        ).to_dict(),
        "order-deliver": lambda a, s: catering.transition_order(
            s, a.actor, a.reference, status="delivered"
        ).to_dict(),
        "order-cancel": lambda a, s: catering.transition_order(
            s, a.actor, a.reference, status="cancelled"
        ).to_dict(),
        "order-show": call(catering.order_detail, "reference"),
        "order-list": call(
            catering.list_orders,
            service_code="service",
            service_date="date",
            status=None,
        ),
        "manifest": call(catering.service_manifest, "service", "date"),
        "report": call(catering.catering_report, "from_date", "to_date"),
        "popular": call(catering.popular_items, limit=None, on_date=None),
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
        "show": presented(passes.get_pass, "reference"),
        "list": lambda a, s: dicts(
            passes.list_passes(s, status=a.status, valid_on=a.valid_on)
        ),
        "validate": call(
            passes.validate_pass,
            "reference",
            on_date=None,
            origin=None,
            destination=None,
        ),
        "refund": presented(passes.refund_pass, "actor", "reference"),
        "freeze": presented(
            pass_changes.freeze_pass,
            "actor",
            "reference",
            from_date=None,
            days=None,
            reason=None,
        ),
        "freezes": lambda a, s: dicts(pass_changes.list_freezes(s, a.reference)),
        "extend": presented(
            pass_changes.extend_pass, "actor", "reference", duration_days="days"
        ),
        "report": call(passes.pass_report, "from_date", "to_date"),
    },
    "inspection": INSPECTION_COMMANDS,
    "freight": FREIGHT_COMMANDS,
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
        "show": lambda a, s: inventory.inventory_view(
            s, a.service, a.date, **_travel_class(a)
        ),
        "list": call(
            inventory_reports.list_inventory,
            service_code="service",
            service_date="date",
            status=None,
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
        "yield-report": call(inventory_reports.yield_report, "from_date", "to_date"),
        "denied-board": lambda a, s: inventory.record_denied_boarding(
            s,
            a.actor,
            a.reference,
            compensation_cents=parse_money_cents(a.compensation, field="compensation"),
        ),
    },
}
