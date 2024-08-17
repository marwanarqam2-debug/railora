"""Group booking lifecycle endings: payment, cancellation, check-in.

Split from :mod:`railora.groups` at the lifecycle seam: enquiry,
membership and confirmation stay there, while the transitions that
issue, refund and check in the member tickets live here and reuse
the ordinary ticket rules, so a group ticket can never behave
differently from one sold individually.
"""

from __future__ import annotations

from datetime import datetime

from railora import groups, ticket_changes, tickets, values
from railora.errors import ConflictError, StateError
from railora.store import Store, utc_now_iso


def pay_group(store: Store, actor: str | None, reference: str) -> groups.GroupBooking:
    """Pay the discounted total and issue one ticket per named member.

    Every seat in the block must be named first, so issued tickets and
    the reservation always cover exactly the same travellers.
    """
    with store.mutation(actor) as who:
        paying = groups.get_group(store, reference)
        if paying.status != "confirmed":
            raise StateError(
                f"only a confirmed group can be paid; this group is {paying.status}",
                code="group_not_confirmed",
            )
        if paying.member_count != paying.seats_requested:
            raise ConflictError(
                f"group {paying.reference} names {paying.member_count} of "
                f"{paying.seats_requested} travellers; name every seat before payment",
                code="group_members_incomplete",
            )
        ticket_changes.second_person(paying.total_cents, who, paying.created_by)
        store.execute(
            "UPDATE group_bookings SET status = 'paid', paid_cents = ?, paid_by = ?, "
            "paid_at = ? WHERE id = ?",
            (paying.total_cents, who, utc_now_iso(), paying.id),
        )
        for member in groups.members(store, paying.id):
            ticket = tickets.sell_ticket(
                store,
                who,
                paying.service_code,
                paying.service_date,
                paying.fare_code,
                paying.origin_code,
                paying.destination_code,
                travel_class=paying.travel_class,
            )
            store.execute(
                "UPDATE group_members SET ticket_reference = ? WHERE id = ?",
                (ticket.reference, member["id"]),
            )
        store.audit(
            who,
            "ticket.group_pay",
            "group_booking",
            paying.reference,
            values.format_money(paying.total_cents),
        )
    return groups.get_group(store, reference)


def cancel_group(
    store: Store, actor: str | None, reference: str
) -> groups.GroupBooking:
    """Cancel a group, refunding member tickets when it was paid."""
    with store.mutation(actor) as who:
        cancelling = groups.get_group(store, reference)
        if cancelling.status == "cancelled":
            raise StateError(
                f"group {cancelling.reference} is already cancelled",
                code="group_cancelled",
            )
        if cancelling.status == "paid":
            for member in groups.members(store, cancelling.id):
                ticket_reference = member["ticket_reference"]
                if ticket_reference:
                    ticket_changes.refund_ticket(store, who, str(ticket_reference))
        store.execute(
            "UPDATE group_bookings SET status = 'cancelled', cancelled_by = ?, "
            "cancelled_at = ? WHERE id = ?",
            (who, utc_now_iso(), cancelling.id),
        )
        store.audit(
            who,
            "ticket.group_cancel",
            "group_booking",
            cancelling.reference,
            cancelling.status,
        )
    return groups.get_group(store, reference)


def check_in_group(
    store: Store, actor: str | None, reference: str, *, at: datetime | None = None
) -> values.Report:
    """Check in every member ticket of a paid checking."""
    moment = at
    checking = groups.get_group(store, reference)
    if checking.status != "paid":
        raise StateError(
            f"only a paid group can check in; this group is {checking.status}",
            code="group_not_paid",
        )
    checked: list[str] = []
    for member in groups.members(store, checking.id):
        ticket_reference = str(member["ticket_reference"])
        ticket_changes.check_in_ticket(store, actor, ticket_reference, at=moment)
        checked.append(ticket_reference)
    return {"group": checking.reference, "checked_in": checked, "count": len(checked)}
