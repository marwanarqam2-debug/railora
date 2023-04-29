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
    inspection_checks,
    inspection_faults,
    inspection_reports,
    inspections,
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
from railora.cli_handlers import Handler, dicts, listed
from railora.values import parse_clock, parse_money_cents


def _leg_args(args: object) -> tuple[str, str, str, str, str]:
    return (args.service, args.date, args.fare, args.origin, args.destination)  # type: ignore[attr-defined]


def _bike_transition(status: str) -> Handler:
    return lambda a, s: bicycles.transition_reservation(
        s, a.actor, a.reference, status=status
    ).to_dict()


def _shift_transition(target: str) -> Handler:
    return lambda a, s: inspections.transition_shift(s, a.actor, a.reference, target).to_dict()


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
        "group-pay": lambda a, s: group_lifecycle.pay_group(s, a.actor, a.reference).to_dict(),
        "group-cancel": lambda a, s: group_lifecycle.cancel_group(
            s, a.actor, a.reference
        ).to_dict(),
        "group-show": lambda a, s: groups.group_detail(s, a.reference),
        "group-check-in": lambda a, s: group_lifecycle.check_in_group(s, a.actor, a.reference),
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
        "voucher-apply": lambda a, s: loyalty_vouchers.apply_voucher(
            s, a.actor, a.reference, a.ticket, applied_on=a.applied_on
        ),
        "voucher-show": lambda a, s: loyalty_vouchers.get_voucher(s, a.reference).to_dict(),
        "list": lambda a, s: loyalty.list_members(s, status=a.status, on_date=a.on_date),
        "report": lambda a, s: loyalty.loyalty_report(s, on_date=a.on_date),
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
    "inspection": {
        "shift-plan": lambda a, s: inspections.plan_shift(
            s,
            a.actor,
            a.inspector,
            starts_min=parse_clock(a.start, field="start"),
            ends_min=parse_clock(a.end, field="end"),
            service_code=a.service,
            service_date=a.date,
            station_code=a.station,
            shift_date=a.on_date,
            kind=a.kind,
            note=a.note or "",
        ).to_dict(),
        "shift-list": listed(
            lambda a, s: inspections.list_shifts(
                s,
                status=a.status,
                inspector_code=a.inspector,
                on_date=a.on_date,
                station_code=a.station,
                service_code=a.service,
            )
        ),
        "shift-show": lambda a, s: inspection_checks.shift_detail(s, a.reference),
        "shift-start": _shift_transition("active"),
        "shift-complete": _shift_transition("completed"),
        "shift-cancel": _shift_transition("cancelled"),
        "check-record": lambda a, s: inspection_checks.record_check(
            s,
            a.actor,
            a.shift,
            passenger_name=a.passenger,
            result=a.result,
            outcome=a.outcome,
            reason=a.reason,
            ticket_reference=a.ticket,
            pass_reference=a.pass_reference,
            station_code=a.station,
            fare_code=a.fare,
            origin=a.origin,
            destination=a.destination,
            travel_class=a.travel_class,
            service_code=a.service,
            service_date=a.date,
            detail=a.detail or "",
        ).to_dict(),
        "check-list": listed(
            lambda a, s: inspection_checks.list_checks(
                s,
                shift_reference=a.shift,
                passenger_name=a.passenger,
                result=a.result,
                outcome=a.outcome,
            )
        ),
        "check-show": lambda a, s: inspection_checks.get_check(s, a.reference).to_dict(),
        "repeat": lambda a, s: inspection_reports.repeat_offenders(
            s, a.from_date, a.to_date, min_offences=a.min_offences
        ),
        "fault-report": lambda a, s: inspection_faults.report_fault(
            s,
            a.actor,
            a.station,
            a.device,
            kind=a.kind,
            fault=a.fault,
            reported_on=a.on_date,
            shift_reference=a.shift,
        ).to_dict(),
        "fault-list": listed(
            lambda a, s: inspection_faults.list_faults(s, status=a.status, station_code=a.station)
        ),
        "fault-repair": lambda a, s: inspection_faults.repair_fault(
            s, a.actor, a.reference, on_date=a.on_date, note=a.note or ""
        ).to_dict(),
        "report": lambda a, s: inspection_reports.coverage_report(s, a.from_date, a.to_date),
        "board": lambda a, s: inspection_reports.daily_board(s, a.on_date),
    },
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
        "show": lambda a, s: inventory.inventory_view(s, a.service, a.date, **_travel_class(a)),
        "list": lambda a, s: inventory_reports.list_inventory(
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
        "yield-report": lambda a, s: inventory_reports.yield_report(s, a.from_date, a.to_date),
        "denied-board": lambda a, s: inventory.record_denied_boarding(
            s,
            a.actor,
            a.reference,
            compensation_cents=parse_money_cents(a.compensation, field="compensation"),
        ),
    },
}
