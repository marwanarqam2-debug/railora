"""Bicycle reservations: finite bike spaces on a service.

Each service carries a small number of bicycle spaces, set explicitly
for that service date. A reservation ties one space to one ticket for
the leg that ticket travels; capacity is checked against live
reservations whose legs overlap, so a space freed at an intermediate
station can be resold for the rest of the journey. Fees are frozen at
booking. Reservations move reserved -> checked_in, or are cancelled /
marked no-show, which releases the space.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from railora import records, tickets, timetable, values
from railora.errors import ConflictError, StateError, ValidationError
from railora.records import get_one
from railora.store import Store, utc_now_iso

DEFAULT_FEE_CENTS = 300
BIKE_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "reserved": ("checked_in", "cancelled", "no_show"),
    "checked_in": (),
    "cancelled": (),
    "no_show": (),
}


@dataclass(frozen=True)
class BikeReservation(records.Record):
    id: int
    reference: str
    ticket_reference: str
    service_code: str
    service_date: str
    origin_code: str
    destination_code: str
    fee_cents: int
    status: str
    booked_on: str

    def presentation_extra(self) -> dict[str, object]:
        return {"fee": values.format_money(self.fee_cents)}


_reservation_from_row = records.row_factory(BikeReservation)
_RESERVATION_SELECT = (
    "SELECT id, reference, ticket_reference, service_code, service_date, "
    "origin_code, destination_code, fee_cents, status, booked_on "
    "FROM bike_reservations "
)


def set_capacity(
    store: Store,
    actor: str | None,
    service_code: str,
    service_date: str,
    *,
    spaces: int,
) -> dict[str, object]:
    requested_spaces = values.require_int_range(spaces, field="spaces", minimum=0, maximum=100)
    with store.mutation(actor) as who:
        target_service = timetable.get_service(store, service_code, service_date)
        if target_service.kind != "passenger":
            raise StateError(
                f"service {target_service.code} is {target_service.kind}; no bicycle spaces",
                code="bike_not_passenger",
            )
        existing_live = _live_reservations(store, target_service.code, target_service.service_date)
        if requested_spaces < len(existing_live):
            raise ConflictError(
                f"{len(existing_live)} live reservations already exceed {requested_spaces} spaces",
                code="bike_capacity_below_bookings",
            )
        store.execute(
            "INSERT INTO bike_capacity(service_code, service_date, spaces) "
            "VALUES (?, ?, ?) ON CONFLICT(service_code, service_date) "
            "DO UPDATE SET spaces = excluded.spaces",
            (target_service.code, target_service.service_date, requested_spaces),
        )
        store.audit(
            who,
            "bike.capacity",
            "service",
            f"{target_service.code} {target_service.service_date}",
            f"{requested_spaces} spaces",
        )
    return capacity_view(store, service_code, service_date)


def capacity_of(store: Store, service_code: str, service_date: str) -> int | None:
    capacity_row = store.fetchone(
        "SELECT spaces FROM bike_capacity WHERE service_code = ? AND service_date = ?",
        (service_code, service_date),
    )
    return int(capacity_row["spaces"]) if capacity_row is not None else None


def _live_reservations(store: Store, service_code: str, service_date: str) -> list[BikeReservation]:
    return store.query(
        _RESERVATION_SELECT + "WHERE service_code = ? AND service_date = ? "
        "AND status IN ('reserved', 'checked_in') ORDER BY reference",
        (service_code, service_date),
        _reservation_from_row,
    )


def _stop_index(service: timetable.Service, station_code: str) -> int:
    return [stop.station_code for stop in service.stops].index(station_code)


def _overlaps(
    service: timetable.Service,
    first: BikeReservation,
    origin_code: str,
    destination_code: str,
) -> bool:
    return _stop_index(service, first.origin_code) < _stop_index(
        service, destination_code
    ) and _stop_index(service, origin_code) < _stop_index(service, first.destination_code)


def capacity_view(store: Store, service_code: str, service_date: str) -> dict[str, object]:
    viewed_service = timetable.get_service(store, service_code, service_date)
    viewed_spaces = capacity_of(store, viewed_service.code, viewed_service.service_date)
    viewed_live = _live_reservations(store, viewed_service.code, viewed_service.service_date)
    return {
        **viewed_service.identity_fields(),
        "spaces": viewed_spaces,
        "live_reservations": len(viewed_live),
        "reservations": [booking.to_dict() for booking in viewed_live],
        "partial": viewed_spaces is None,
    }


def reserve_bike(
    store: Store,
    actor: str | None,
    ticket_reference: str,
    *,
    booked_on: str,
    fee_cents: int = DEFAULT_FEE_CENTS,
) -> BikeReservation:
    booked = values.parse_date(booked_on, field="booked date")
    fee = values.require_int_range(fee_cents, field="fee_cents", minimum=0, maximum=10**6)
    with store.mutation(actor) as who:
        held_ticket = tickets.get_ticket(store, ticket_reference)
        if held_ticket.status == "refunded":
            raise StateError(
                f"ticket {held_ticket.reference} was refunded; no bike reservation",
                code="bike_ticket_refunded",
            )
        if booked.isoformat() > held_ticket.service_date:
            raise ValidationError("a bike space cannot be booked after travel")
        booked_service = timetable.get_service(
            store, held_ticket.service_code, held_ticket.service_date
        )
        available_spaces = capacity_of(store, booked_service.code, booked_service.service_date)
        if available_spaces is None:
            raise StateError(
                f"no bicycle capacity set for {booked_service.code} "
                f"on {booked_service.service_date}",
                code="bike_capacity_unset",
            )
        current_live = _live_reservations(store, booked_service.code, booked_service.service_date)
        overlapping = [
            booking
            for booking in current_live
            if _overlaps(
                booked_service, booking, held_ticket.origin_code, held_ticket.destination_code
            )
        ]
        if len(overlapping) >= available_spaces:
            raise ConflictError(
                f"all {available_spaces} bicycle spaces are taken on that leg",
                code="bike_full",
            )
        if any(booking.ticket_reference == held_ticket.reference for booking in current_live):
            raise ConflictError(
                f"ticket {held_ticket.reference} already holds a bike space",
                code="bike_duplicate",
            )
        reference = records.new_reference(store, "bike_reservations", "B")
        store.insert_id(
            "INSERT INTO bike_reservations(reference, ticket_reference, "
            "service_code, service_date, origin_code, destination_code, "
            "fee_cents, booked_on, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                reference,
                held_ticket.reference,
                booked_service.code,
                booked_service.service_date,
                held_ticket.origin_code,
                held_ticket.destination_code,
                fee,
                booked.isoformat(),
                utc_now_iso(),
            ),
        )
        store.audit(who, "bike.reserve", "bike_reservation", reference, held_ticket.reference)
    return get_reservation(store, reference)


def get_reservation(store: Store, reference: str) -> BikeReservation:
    return get_one(
        store,
        _RESERVATION_SELECT + "WHERE reference = ?",
        values.normalise_reference(reference),
        _reservation_from_row,
        "bicycle reservation",
    )


def transition_reservation(
    store: Store, actor: str | None, reference: str, *, status: str
) -> BikeReservation:
    target_status = values.require_choice(
        status, ("checked_in", "cancelled", "no_show"), field="status"
    )
    with store.mutation(actor) as who:
        moving_booking = get_reservation(store, reference)
        if target_status not in BIKE_TRANSITIONS[moving_booking.status]:
            raise StateError(
                f"bike reservation {moving_booking.reference} cannot move "
                f"{moving_booking.status} -> {target_status}",
                code="bike_transition",
            )
        store.execute(
            "UPDATE bike_reservations SET status = ? WHERE id = ?",
            (target_status, moving_booking.id),
        )
        store.audit(
            who,
            "bike.status",
            "bike_reservation",
            moving_booking.reference,
            f"{moving_booking.status} -> {target_status}",
        )
    return get_reservation(store, reference)


def list_reservations(
    store: Store,
    *,
    service_code: str | None = None,
    service_date: str | None = None,
    status: str | None = None,
) -> list[BikeReservation]:
    bike_service = values.code_or_none(service_code, field="service code")
    bike_day = values.date_or_none(service_date, field="service date")
    bike_status = values.choice_or_none(status, tuple(BIKE_TRANSITIONS), field="status")
    return store.query(
        _RESERVATION_SELECT
        + "WHERE (? IS NULL OR service_code = ?) AND (? IS NULL OR service_date = ?) "
        "AND (? IS NULL OR status = ?) ORDER BY service_date, reference",
        (bike_service, bike_service, bike_day, bike_day, bike_status, bike_status),
        _reservation_from_row,
    )


def bike_report(store: Store, from_date: str, to_date: str) -> dict[str, object]:
    bike_start, bike_end, status_groups = records.range_groups(
        store,
        "SELECT status, COUNT(*) AS reservations, "
        "COALESCE(SUM(fee_cents), 0) AS fee_cents FROM bike_reservations "
        "WHERE service_date >= ? AND service_date <= ? GROUP BY status ORDER BY status",
        from_date,
        to_date,
        "status",
        "reservations",
        "fee_cents",
        int_fields=("reservations", "fee_cents"),
        max_days=None,
    )
    earned = sum(
        records.as_int(group["fee_cents"])
        for group in status_groups
        if group["status"] in ("reserved", "checked_in")
    )
    return {
        **values.range_entry(bike_start, bike_end),
        "groups": status_groups,
        "live_fee_cents": earned,
        "partial": any(str(group["status"]) == "reserved" for group in status_groups),
    }


def full_services(store: Store, *, on_date: str, within_days: int = 7) -> dict[str, object]:
    """Services in the horizon whose bike spaces are all taken somewhere."""
    horizon_from = values.parse_date(on_date, field="on date")
    horizon_span = values.require_int_range(within_days, field="within_days", minimum=0, maximum=90)
    horizon_to = date.fromordinal(horizon_from.toordinal() + horizon_span)
    capacity_rows = store.fetchall(
        "SELECT service_code, service_date, spaces FROM bike_capacity "
        "WHERE service_date >= ? AND service_date <= ? ORDER BY service_date",
        (horizon_from.isoformat(), horizon_to.isoformat()),
    )
    # One query for every live reservation in the horizon, grouped in
    # memory -- not one query per capacity row.
    live_counts: dict[tuple[str, str], int] = {}
    for live_row in store.fetchall(
        "SELECT service_code, service_date, COUNT(*) AS n FROM bike_reservations "
        "WHERE service_date >= ? AND service_date <= ? "
        "AND status IN ('reserved', 'checked_in') GROUP BY service_code, service_date",
        (horizon_from.isoformat(), horizon_to.isoformat()),
    ):
        live_counts[(str(live_row["service_code"]), str(live_row["service_date"]))] = int(
            live_row["n"]
        )
    full: list[dict[str, object]] = []
    for row in capacity_rows:
        live_here = live_counts.get((str(row["service_code"]), str(row["service_date"])), 0)
        if live_here and live_here >= int(row["spaces"]):
            full.append(
                {
                    "service": str(row["service_code"]),
                    "date": str(row["service_date"]),
                    "spaces": int(row["spaces"]),
                    "live_reservations": live_here,
                }
            )
    return {
        "on_date": horizon_from.isoformat(),
        "within_days": horizon_span,
        "full": full,
        "count": len(full),
        "partial": bool(full),
    }


def leg_availability(
    store: Store,
    service_code: str,
    service_date: str,
    origin_code: str,
    destination_code: str,
) -> dict[str, object]:
    """Free bike spaces for one leg, counting only overlapping bookings."""
    leg_service = timetable.get_service(store, service_code, service_date)
    leg_spaces = capacity_of(store, leg_service.code, leg_service.service_date)
    leg_live = _live_reservations(store, leg_service.code, leg_service.service_date)
    leg_taken = sum(
        1 for booking in leg_live if _overlaps(leg_service, booking, origin_code, destination_code)
    )
    return {
        **leg_service.identity_fields(),
        "origin": origin_code,
        "destination": destination_code,
        "spaces": leg_spaces,
        "taken_on_leg": leg_taken,
        "free_on_leg": (leg_spaces - leg_taken) if leg_spaces is not None else None,
        "partial": leg_spaces is None,
    }


def service_bike_summary(store: Store, service_code: str, service_date: str) -> dict[str, object]:
    """One service's bike picture: capacity, states and live fees."""
    summary_service = timetable.get_service(store, service_code, service_date)
    summary_spaces = capacity_of(store, summary_service.code, summary_service.service_date)
    summary_bookings = list_reservations(
        store,
        service_code=summary_service.code,
        service_date=summary_service.service_date,
    )
    by_state: dict[str, int] = {}
    for summary_booking in summary_bookings:
        by_state[summary_booking.status] = by_state.get(summary_booking.status, 0) + 1
    return {
        **summary_service.identity_fields(),
        "spaces": summary_spaces,
        "by_status": by_state,
        "live_fee_cents": sum(
            summary_booking.fee_cents
            for summary_booking in summary_bookings
            if summary_booking.status in ("reserved", "checked_in")
        ),
        "partial": summary_spaces is None,
    }
