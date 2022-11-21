"""Group bookings: block seats, tiered discount, bulk ticketing.

A group enquiry holds no seats. Confirming reserves the requested
block against formation capacity -- reserved seats are subtracted in
the shared seat-availability calculation, so individual sales and the
waitlist see the same remaining capacity. The discount tier is frozen
at confirmation from the block size. Payment issues one ordinary
ticket per named member at the quoted fare and records the discount
as the difference between ticket value and amount paid; from then on
the tickets themselves occupy the seats and the reservation no longer
counts separately. Cancelling a paid group refunds its member
tickets through the ordinary refund rules.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime

from railora import records, ticket_changes, tickets, values
from railora.errors import ConflictError, StateError, ValidationError
from railora.records import get_one
from railora.store import Store, utc_now_iso

GROUP_STATUSES = ("enquiry", "confirmed", "paid", "cancelled")
_DISCOUNT_TIERS = ((50, 30), (20, 20), (10, 10))


def discount_percent(seats: int) -> int:
    """Block-size discount tier: 10+ seats 10%, 20+ 20%, 50+ 30%."""
    for threshold, percent in _DISCOUNT_TIERS:
        if seats >= threshold:
            return percent
    return 0


@dataclass(frozen=True)
class GroupBooking(records.LegRecord):
    organiser: str = ""
    group_name: str = ""
    seats_requested: int = 0
    discount_percent: int = 0
    hold_expires_on: str | None = None
    paid_cents: int | None = None
    created_by: str = ""
    member_count: int = 0

    @property
    def gross_cents(self) -> int:
        return self.price_cents * self.seats_requested

    @property
    def total_cents(self) -> int:
        return values.percent_of(self.gross_cents, 100 - self.discount_percent)

    presentation_drop = ("id", "price_cents", "paid_cents")

    def presentation_extra(self) -> dict[str, object]:
        return records.money_presentation(
            unit_price=self.price_cents,
            gross=self.gross_cents,
            total=self.total_cents,
            paid=self.paid_cents or 0,
        )


_GROUP_SELECT = (
    "SELECT g.*, s.code AS service_code, s.service_date AS service_date, "
    "f.code AS fare_code, "
    "(SELECT COUNT(*) FROM group_members m WHERE m.group_id = g.id) AS member_count "
    "FROM group_bookings g JOIN services s ON s.id = g.service_id "
    "JOIN fare_products f ON f.id = g.fare_id "
)
_group_from_row = records.row_factory(GroupBooking)


def get_group(store: Store, reference: str) -> GroupBooking:
    return get_one(
        store,
        _GROUP_SELECT + "WHERE g.reference = ?",
        values.normalise_reference(reference),
        _group_from_row,
        "group booking",
        "group_not_found",
    )


def create_group(
    store: Store,
    actor: str | None,
    service_code: str,
    organiser: str,
    service_date: str,
    fare_code: str,
    origin: str,
    destination: str,
    *,
    group_name: str,
    seats: int,
    travel_class: str = "standard",
    hold_expires_on: str | None = None,
) -> GroupBooking:
    """Open a group enquiry priced at today's fare for the leg."""
    block = values.require_int_range(seats, field="seats", minimum=2, maximum=500)
    organiser_name = values.require_passenger_name(organiser)
    name = values.require_text(group_name, field="group_name", max_length=120)
    expiry = (
        values.parse_date(hold_expires_on, field="hold expiry").isoformat()
        if hold_expires_on
        else None
    )
    with store.mutation(actor) as who:
        service = tickets.published_passenger_service(
            store, service_code, service_date, "group bookings"
        )
        fare, start, end, unit_price = tickets.priced_leg(
            store, service, fare_code, origin, destination, travel_class
        )
        if expiry is not None and expiry > service.service_date:
            raise ValidationError("hold expiry must not be after the service date")
        reference = records.new_reference(store, "group_bookings", "G")
        group_id = store.insert_id(
            "INSERT INTO group_bookings(reference, service_id, fare_id, origin_code, "
            "destination_code, travel_class, organiser, group_name, seats_requested, "
            "price_cents, discount_percent, status, hold_expires_on, created_by, "
            "created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'enquiry', ?, ?, ?)",
            (
                reference,
                service.id,
                fare.id,
                start.code,
                end.code,
                travel_class,
                organiser_name,
                name,
                block,
                unit_price,
                discount_percent(block),
                expiry,
                who,
                utc_now_iso(),
            ),
        )
        store.audit(
            who,
            "ticket.group_create",
            "group_booking",
            reference,
            f"{name} {block} seats {service.ref}",
        )
        del group_id
    return get_group(store, reference)


def _members(store: Store, group_id: int) -> list[dict[str, object]]:
    rows = store.fetchall(
        "SELECT id, passenger_name, ticket_reference FROM group_members "
        "WHERE group_id = ? ORDER BY id",
        (group_id,),
    )
    return [dict(row) for row in rows]


def group_detail(store: Store, reference: str) -> dict[str, object]:
    group = get_group(store, reference)
    return {**group.to_dict(), "members": _members(store, group.id)}


def _open_group(store: Store, reference: str) -> GroupBooking:
    group = get_group(store, reference)
    if group.status not in ("enquiry", "confirmed"):
        raise StateError(f"members cannot change on a {group.status} group", code="group_not_open")
    return group


def add_member(
    store: Store, actor: str | None, reference: str, traveller: str
) -> dict[str, object]:
    """Name one traveller in the block, before payment."""
    name = values.require_passenger_name(traveller)
    with store.mutation(actor) as who:
        group = _open_group(store, reference)
        if group.member_count >= group.seats_requested:
            raise ConflictError(
                f"group {group.reference} already names {group.member_count} travellers "
                f"for {group.seats_requested} seats",
                code="group_full",
            )
        duplicate = store.fetchone(
            "SELECT id FROM group_members WHERE group_id = ? AND lower(passenger_name) = lower(?)",
            (group.id, name),
        )
        if duplicate is not None:
            raise ConflictError(
                f"{name} is already named in group {group.reference}",
                code="group_member_duplicate",
            )
        store.execute(
            "INSERT INTO group_members(group_id, passenger_name, created_by, created_at) "
            "VALUES (?, ?, ?, ?)",
            (group.id, name, who, utc_now_iso()),
        )
        store.audit(who, "ticket.group_member_add", "group_booking", group.reference, name)
    return group_detail(store, reference)


def remove_member(
    store: Store, actor: str | None, reference: str, traveller: str
) -> dict[str, object]:
    """Remove a named traveller before payment."""
    name = values.require_passenger_name(traveller)
    with store.mutation(actor) as who:
        group = _open_group(store, reference)
        cursor = store.execute(
            "DELETE FROM group_members WHERE group_id = ? AND lower(passenger_name) = lower(?)",
            (group.id, name),
        )
        if cursor.rowcount == 0:
            raise ConflictError(
                f"{name} is not named in group {group.reference}",
                code="group_member_not_found",
            )
        store.audit(who, "ticket.group_member_remove", "group_booking", group.reference, name)
    return group_detail(store, reference)


def confirm_group(
    store: Store, actor: str | None, reference: str, *, on_date: str | None = None
) -> GroupBooking:
    """Reserve the block against remaining formation capacity."""
    confirmed_on = values.parse_date(on_date, field="date") if on_date else date.today()
    with store.mutation(actor) as who:
        confirming = get_group(store, reference)
        if confirming.status != "enquiry":
            raise StateError(
                f"only an enquiry can be confirmed; this group is {confirming.status}",
                code="group_not_enquiry",
            )
        if confirming.hold_expires_on and confirmed_on.isoformat() > confirming.hold_expires_on:
            raise ConflictError(
                f"group {confirming.reference} hold expired on {confirming.hold_expires_on}",
                code="group_hold_expired",
            )
        service = tickets.published_passenger_service(
            store, confirming.service_code, confirming.service_date, "group bookings"
        )
        availability = tickets.seat_availability(store, service)
        if records.as_int(availability["available"]) < confirming.seats_requested:
            raise ConflictError(
                f"group {confirming.reference} needs {confirming.seats_requested} seats; "
                f"{availability['available']} remain on {service.ref}",
                code="group_seats_unavailable",
            )
        store.execute(
            "UPDATE group_bookings SET status = 'confirmed', discount_percent = ? WHERE id = ?",
            (discount_percent(confirming.seats_requested), confirming.id),
        )
        store.audit(
            who,
            "ticket.group_confirm",
            "group_booking",
            confirming.reference,
            f"{confirming.seats_requested} seats {values.format_money(confirming.total_cents)}",
        )
    return get_group(store, reference)


def pay_group(store: Store, actor: str | None, reference: str) -> GroupBooking:
    """Pay the discounted total and issue one ticket per named member.

    Every seat in the block must be named first, so issued tickets and
    the reservation always cover exactly the same travellers.
    """
    with store.mutation(actor) as who:
        paying = get_group(store, reference)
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
        ticket_changes.require_second_person(paying.total_cents, who, paying.created_by)
        store.execute(
            "UPDATE group_bookings SET status = 'paid', paid_cents = ?, paid_by = ?, "
            "paid_at = ? WHERE id = ?",
            (paying.total_cents, who, utc_now_iso(), paying.id),
        )
        for member in _members(store, paying.id):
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
    return get_group(store, reference)


def cancel_group(store: Store, actor: str | None, reference: str) -> GroupBooking:
    """Cancel a group, refunding member tickets when it was paid."""
    with store.mutation(actor) as who:
        cancelling = get_group(store, reference)
        if cancelling.status == "cancelled":
            raise StateError(
                f"group {cancelling.reference} is already cancelled", code="group_cancelled"
            )
        if cancelling.status == "paid":
            for member in _members(store, cancelling.id):
                ticket_reference = member["ticket_reference"]
                if ticket_reference:
                    ticket_changes.refund_ticket(store, who, str(ticket_reference))
        store.execute(
            "UPDATE group_bookings SET status = 'cancelled', cancelled_by = ?, "
            "cancelled_at = ? WHERE id = ?",
            (who, utc_now_iso(), cancelling.id),
        )
        store.audit(
            who, "ticket.group_cancel", "group_booking", cancelling.reference, cancelling.status
        )
    return get_group(store, reference)


def check_in_group(
    store: Store, actor: str | None, reference: str, *, at: datetime | None = None
) -> dict[str, object]:
    """Check in every member ticket of a paid checking."""
    moment = at
    checking = get_group(store, reference)
    if checking.status != "paid":
        raise StateError(
            f"only a paid group can check in; this group is {checking.status}",
            code="group_not_paid",
        )
    checked: list[str] = []
    for member in _members(store, checking.id):
        ticket_reference = str(member["ticket_reference"])
        ticket_changes.check_in_ticket(store, actor, ticket_reference, at=moment)
        checked.append(ticket_reference)
    return {"group": checking.reference, "checked_in": checked, "count": len(checked)}


def list_groups(
    store: Store, *, status: str | None = None, service_code: str | None = None
) -> list[GroupBooking]:
    wanted = values.require_choice(status, GROUP_STATUSES, field="status") if status else None
    return store.query(
        _GROUP_SELECT
        + "WHERE (? IS NULL OR g.status = ?) AND (? IS NULL OR s.code = ?) ORDER BY g.id",
        (wanted, wanted, service_code, service_code),
        _group_from_row,
    )


def group_report(store: Store, from_date: str, to_date: str) -> dict[str, object]:
    """Groups by status over service dates, with seats and money."""
    summary, groups = records.range_report(
        store,
        "SELECT g.status AS status, COUNT(*) AS groups, "
        "COALESCE(SUM(g.seats_requested), 0) AS seats, "
        "COALESCE(SUM(g.paid_cents), 0) AS paid_cents "
        "FROM group_bookings g JOIN services s ON s.id = g.service_id "
        "WHERE s.service_date BETWEEN ? AND ? GROUP BY g.status ORDER BY g.status",
        from_date,
        to_date,
        "status",
        "groups",
        "seats",
        "paid_cents",
        int_fields=("groups", "seats", "paid_cents"),
        total_fields=("groups", "seats", "paid_cents"),
    )
    summary["partial"] = any(group["status"] in ("enquiry", "confirmed") for group in groups)
    return summary


def group_occupancy(store: Store, service_code: str, service_date: str) -> dict[str, object]:
    """Seat occupancy split between individual sales and group blocks.

    Confirmed groups reserve seats without tickets; paid groups occupy
    through their member tickets, so the two are reported apart to
    avoid double counting while still showing total commitment.
    """
    service = tickets.published_passenger_service(
        store, service_code, service_date, "group bookings"
    )
    availability = tickets.seat_availability(store, service)
    rows = store.fetchall(
        "SELECT status, COUNT(*) AS groups, COALESCE(SUM(seats_requested), 0) AS seats "
        "FROM group_bookings WHERE service_id = ? AND status IN ('confirmed', 'paid') "
        "GROUP BY status",
        (service.id,),
    )
    by_status = {str(row["status"]): row for row in rows}
    confirmed = by_status.get("confirmed")
    paid = by_status.get("paid")
    seats = records.as_int(availability["seats"])
    committed = records.as_int(availability["sold"]) + records.as_int(
        availability["group_reserved"]
    )
    return service.entry(
        seats=seats,
        sold_individually=records.as_int(availability["sold"])
        - (int(paid["seats"]) if paid else 0),
        group_reserved=records.as_int(availability["group_reserved"]),
        group_paid_seats=int(paid["seats"]) if paid else 0,
        confirmed_groups=int(confirmed["groups"]) if confirmed else 0,
        paid_groups=int(paid["groups"]) if paid else 0,
        available=records.as_int(availability["available"]),
        commitment_percent=round(committed / seats * 100, 1) if seats else None,
        partial=committed >= seats and seats > 0,
    )
