"""Ticket changes after sale: refunds, check-in and class changes.

Split from :mod:`railora.tickets` at the after-sale seam: selling and
pricing stay there, everything that happens to a sold ticket lives
here. Refunds follow the published time-before-departure ladder, large
refunds need a second person (segregation of duties for cash leaving
the till), check-in is confined to its window around the ticket's own
leg, and class changes settle the fare difference through the same
ladder on the way down.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from railora import network, tickets, timetable
from railora.errors import ConflictError, StateError, ValidationError
from railora.store import Store, utc_now_iso
from railora.values import (
    format_money,
    minutes_between,
    moment_or_now,
    percent_of,
    require_choice,
)

# (minimum minutes before departure, percent refunded), checked in order.
REFUND_LADDER: tuple[tuple[int, int], ...] = (
    (48 * 60, 90),
    (24 * 60, 75),
    (2 * 60, 50),
    (0, 0),
)
LARGE_REFUND_CENTS = 5000
# Check-in opens this long before departure from the ticket's origin and
# closes at scheduled arrival at its destination plus a grace period for
# late-running trains and gate queues.
CHECK_IN_OPENS_MIN = 180
CHECK_IN_GRACE_MIN = 30


def second_person(refund_cents: int, who: str, seller: str) -> None:
    """Large refunds must be made by someone other than the seller."""
    if refund_cents > LARGE_REFUND_CENTS and who == seller:
        raise ConflictError(
            "a refund over "
            f"{format_money(LARGE_REFUND_CENTS)} must be made by someone other "
            "than the seller",
            code="segregation_of_duties",
        )


def refund_percent(minutes_before_departure: int) -> int:
    for threshold, percent in REFUND_LADDER:
        if minutes_before_departure >= threshold:
            return percent
    return 0


def require_sold_ticket(store: Store, reference: str, action: str) -> tickets.Ticket:
    ticket = tickets.get_ticket(store, reference)
    if ticket.status != "sold":
        raise StateError(
            f"ticket {ticket.reference} is {ticket.status}, not sold",
            code=f"ticket_not_{action}",
        )
    return ticket


def refund_ticket(
    store: Store,
    actor: str | None,
    reference: str,
    *,
    now: datetime | None = None,
) -> tickets.Ticket:
    refund_moment = moment_or_now(now)
    with store.mutation(actor) as who:
        ticket = require_sold_ticket(store, reference, "refundable")
        fare = tickets.get_fare(store, ticket.fare_code)
        if not fare.refundable:
            raise ConflictError(
                f"fare {fare.code} is non-refundable", code="fare_non_refundable"
            )
        service = timetable.service_of(store, ticket)
        departure_dt = tickets.stop_datetime(service, ticket.origin_code, arrival=False)
        minutes_before = minutes_between(departure_dt, refund_moment)
        percent = refund_percent(minutes_before)
        refund = percent_of(ticket.price_cents, percent)
        second_person(refund, who, ticket.sold_by)
        store.execute(
            "UPDATE tickets SET status = 'refunded', refund_cents = ?, refunded_by = ?, "
            "refunded_at = ? WHERE id = ?",
            (refund, who, utc_now_iso(), ticket.id),
        )
        store.audit(
            who, "ticket.refund", "ticket", ticket.reference, format_money(refund)
        )
    return tickets.get_ticket(store, reference)


def check_in_ticket(
    store: Store, actor: str | None, reference: str, *, at: datetime | None = None
) -> tickets.Ticket:
    """Mark a sold ticket used, inside its check-in window only.

    The window is anchored to the ticket's own leg: it opens
    ``CHECK_IN_OPENS_MIN`` before departure from the origin and closes
    ``CHECK_IN_GRACE_MIN`` after scheduled arrival at the destination.
    Outside it the answer is a typed refusal, never a silent acceptance
    that would let yesterday's ticket travel today.
    """
    check_in_moment = moment_or_now(at)
    with store.mutation(actor) as who:
        ticket = require_sold_ticket(store, reference, "checkable")
        service = timetable.service_of(store, ticket)
        if service.status not in ("published", "completed"):
            raise StateError(
                f"cannot check in on a {service.status} service",
                code="service_not_published",
            )
        opens = tickets.stop_datetime(
            service, ticket.origin_code, arrival=False
        ) - timedelta(minutes=CHECK_IN_OPENS_MIN)
        closes = tickets.stop_datetime(
            service, ticket.destination_code, arrival=True
        ) + timedelta(minutes=CHECK_IN_GRACE_MIN)
        if check_in_moment < opens:
            raise ConflictError(
                f"check-in for {ticket.reference} opens at {opens.isoformat()}",
                code="checkin_not_open",
            )
        if check_in_moment > closes:
            raise ConflictError(
                f"check-in for {ticket.reference} closed at {closes.isoformat()}",
                code="checkin_closed",
            )
        store.execute(
            "UPDATE tickets SET status = 'used', checked_in_by = ?, checked_in_at = ? WHERE id = ?",
            (who, utc_now_iso(), ticket.id),
        )
        store.audit(who, "ticket.check_in", "ticket", ticket.reference, service.ref)
    return tickets.get_ticket(store, reference)


def change_ticket_class(
    store: Store,
    actor: str | None,
    reference: str,
    new_class: str,
    *,
    now: datetime | None = None,
) -> tickets.Ticket:
    """Upgrade or downgrade a sold ticket, settling the fare difference.

    An upgrade charges the full difference between the classes for the
    ticket's own leg. A downgrade refunds the difference through the
    same published ladder as a refund, so changing down at the last
    minute returns less than changing down early; non-refundable fares
    cannot downgrade at all, and a large downgrade refund needs a
    second person. The net adjustment accumulates in
    ``class_change_cents`` so revenue reports can state what was
    actually paid, while ``price_cents`` stays the original sale price.
    """
    chosen = require_choice(new_class, tickets.TRAVEL_CLASSES, field="class")
    change_moment = moment_or_now(now)
    with store.mutation(actor) as who:
        ticket = require_sold_ticket(store, reference, "changeable")
        if chosen == ticket.travel_class:
            raise ValidationError(
                f"ticket {ticket.reference} is already {chosen} class",
                code="same_travel_class",
            )
        service = timetable.service_of(store, ticket)
        if service.status != "published":
            raise StateError(
                f"class changes need a published service; {service.code} is {service.status}",
                code="service_not_published",
            )
        departure_dt = tickets.stop_datetime(service, ticket.origin_code, arrival=False)
        if change_moment >= departure_dt:
            raise ConflictError(
                f"ticket {ticket.reference} departs at {departure_dt.isoformat()}; "
                "class changes close at departure",
                code="class_change_closed",
            )
        fare = tickets.get_fare(store, ticket.fare_code)
        start = network.get_station(store, ticket.origin_code)
        end = network.get_station(store, ticket.destination_code)
        _zones, new_price = tickets.leg_price_cents(fare, start, end, chosen)
        _zones, current_price = tickets.leg_price_cents(
            fare, start, end, ticket.travel_class
        )
        difference = new_price - current_price
        if difference > 0:
            adjustment = difference
        else:
            if not fare.refundable:
                raise ConflictError(
                    f"fare {fare.code} is non-refundable; no downgrade refund",
                    code="fare_non_refundable",
                )
            minutes_before = minutes_between(departure_dt, change_moment)
            adjustment = -percent_of(-difference, refund_percent(minutes_before))
            second_person(-adjustment, who, ticket.sold_by)
        store.execute(
            "UPDATE tickets SET travel_class = ?, "
            "class_change_cents = class_change_cents + ?, "
            "class_changed_by = ?, class_changed_at = ? WHERE id = ?",
            (chosen, adjustment, who, utc_now_iso(), ticket.id),
        )
        store.audit(
            who,
            "ticket.class_change",
            "ticket",
            ticket.reference,
            f"{ticket.travel_class}->{chosen} {format_money(adjustment)}",
        )
    return tickets.get_ticket(store, reference)
