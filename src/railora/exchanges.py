"""Ticket exchange onto another service for the same leg.

An exchange keeps the passenger's fare, class and leg and moves the
ticket to a different published passenger service that calls at both
ends of the leg, while seats remain. Exchanging well ahead of the
original departure is free; inside the free window a flat fee applies,
accumulated on the ticket so revenue states it. The original service
is remembered on the ticket and in the audit trail, because a ticket
that silently changed trains is how platform disputes start.

Exchange closes at the original departure and the new service must
itself depart in the future: nobody exchanges onto a train that has
already left. A non-refundable fare may still exchange -- the money
stays with the railway -- but pays the fee at any notice.
"""

from __future__ import annotations

from datetime import datetime

from railora import ticket_changes, tickets, timetable
from railora.errors import ConflictError, ValidationError
from railora.store import Store, utc_now_iso
from railora.values import format_money, minutes_between, moment_or_now

EXCHANGE_FEE_CENTS = 500
FREE_EXCHANGE_MINUTES = 48 * 60


def exchange_fee_cents(minutes_before_departure: int, *, refundable: bool) -> int:
    """Free well ahead on refundable fares; the flat fee otherwise."""
    if refundable and minutes_before_departure >= FREE_EXCHANGE_MINUTES:
        return 0
    return EXCHANGE_FEE_CENTS


def exchange_ticket(
    store: Store,
    actor: str | None,
    reference: str,
    new_service_code: str,
    new_service_date: str,
    *,
    now: datetime | None = None,
) -> tickets.Ticket:
    """Move a sold ticket to another service for the same leg and fare."""
    exchange_moment = moment_or_now(now)
    with store.mutation(actor) as who:
        ticket = ticket_changes.require_sold_ticket(store, reference, "exchangeable")
        original = timetable.service_of(store, ticket)
        target = timetable.get_service(store, new_service_code, new_service_date)
        if target.id == original.id:
            raise ValidationError(
                f"ticket {ticket.reference} is already on {target.ref}",
                code="same_service",
            )
        tickets.require_published_passenger(target, "exchanges")
        timetable.require_served_leg(
            store, target, ticket.origin_code, ticket.destination_code
        )
        original_departure = tickets.stop_datetime(
            original, ticket.origin_code, arrival=False
        )
        if exchange_moment >= original_departure:
            raise ConflictError(
                f"ticket {ticket.reference} departed at "
                f"{original_departure.isoformat()}; exchanges close at departure",
                code="exchange_closed",
            )
        target_departure = tickets.stop_datetime(
            target, ticket.origin_code, arrival=False
        )
        if exchange_moment >= target_departure:
            raise ConflictError(
                f"service {target.ref} departed at {target_departure.isoformat()}; "
                "cannot exchange onto a departed service",
                code="exchange_target_departed",
            )
        tickets.ensure_seat_available(store, target)
        fare = tickets.get_fare(store, ticket.fare_code)
        minutes_before = minutes_between(original_departure, exchange_moment)
        fee = exchange_fee_cents(minutes_before, refundable=fare.refundable)
        store.execute(
            "UPDATE tickets SET service_id = ?, "
            "exchange_fee_cents = exchange_fee_cents + ?, "
            "exchanged_from = ?, exchanged_by = ?, exchanged_at = ? WHERE id = ?",
            (target.id, fee, original.ref, who, utc_now_iso(), ticket.id),
        )
        store.audit(
            who,
            "ticket.exchange",
            "ticket",
            ticket.reference,
            f"{original.ref}->{target.ref} fee {format_money(fee)}",
        )
    return tickets.get_ticket(store, reference)
