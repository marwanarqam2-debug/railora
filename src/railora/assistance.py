"""Passenger assistance bookings tied to a ticket.

A passenger who needs a ramp, a wheelchair space, guidance through a
station or help with luggage books it against their ticket, so the
assistance follows the journey they actually travel. Stations must be
stops on that ticket's leg. Requests move requested -> confirmed ->
completed, or are cancelled / marked no-show; confirmation assigns a
named member of staff, and the daily station list is what the team on
the platform works from. A confirmed booking the railway fails to meet
is marked missed (never confused with a passenger no-show): that
freezes compensation at the full net ticket price, due until a second
person pays or waives it.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import date

from railora import network, records, tickets, timetable, values
from railora.errors import StateError, ValidationError
from railora.records import get_by_reference
from railora.store import Store, utc_now_iso

ASSISTANCE_KINDS = ("ramp", "wheelchair_space", "guidance", "luggage", "boarding")
ASSISTANCE_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "requested": ("confirmed", "cancelled"),
    "confirmed": ("completed", "cancelled", "no_show", "missed"),
    "completed": (),
    "cancelled": (),
    "no_show": (),
    "missed": (),
}


@dataclass(frozen=True)
class AssistanceBooking(records.Record):
    id: int
    reference: str
    ticket_reference: str
    service_code: str
    service_date: str
    kind: str
    from_station: str
    to_station: str
    passenger_name: str
    notes: str
    status: str
    requested_on: str
    assigned_staff: str | None = None
    completed_by: str | None = None
    missed_reason: str | None = None
    missed_by: str | None = None
    compensation_cents: int = 0
    compensation_status: str = "none"
    compensation_note: str = ""

    def presentation_extra(self) -> dict[str, object]:
        return records.money_presentation(compensation=self.compensation_cents)


_booking_from_row = records.row_factory(AssistanceBooking)
_BOOKING_SELECT = (
    "SELECT id, reference, ticket_reference, service_code, service_date, kind, "
    "from_station, to_station, passenger_name, notes, status, requested_on, "
    "assigned_staff, completed_by, missed_reason, missed_by, "
    "compensation_cents, compensation_status, compensation_note "
    "FROM assistance_bookings "
)


def _leg_stations(store: Store, ticket: tickets.Ticket) -> list[str]:
    service = timetable.get_service(store, ticket.service_code, ticket.service_date)
    codes = [stop.station_code for stop in service.stops]
    start = codes.index(ticket.origin_code)
    end = codes.index(ticket.destination_code)
    return codes[start : end + 1]


def request_assistance(
    store: Store,
    actor: str | None,
    ticket_reference: str,
    kind: str,
    *,
    passenger_name: str,
    from_station: str,
    to_station: str,
    requested_on: str,
    notes: str = "",
) -> AssistanceBooking:
    chosen_kind = values.require_choice(kind, ASSISTANCE_KINDS, field="kind")
    named_passenger = values.require_passenger_name(passenger_name)
    note_text = values.require_text(notes, field="notes", max_length=500) if notes else ""
    requested = values.parse_date(requested_on, field="requested date")
    with store.mutation(actor) as who:
        held = tickets.get_ticket(store, ticket_reference)
        if held.status == "refunded":
            raise StateError(
                f"ticket {held.reference} was refunded; no assistance booking",
                code="assistance_ticket_refunded",
            )
        if requested.isoformat() > held.service_date:
            raise ValidationError("assistance cannot be requested after travel")
        leg = _leg_stations(store, held)
        boarding = network.require_station_code(store, from_station)
        alighting = network.require_station_code(store, to_station)
        if boarding not in leg or alighting not in leg:
            raise ValidationError(
                f"assistance stations must be stops on the ticket's leg ({' -> '.join(leg)})"
            )
        if leg.index(boarding) > leg.index(alighting):
            raise ValidationError("assistance must run in the direction of travel")
        live_clash = store.fetchone(
            "SELECT id FROM assistance_bookings WHERE ticket_reference = ? "
            "AND kind = ? AND status IN ('requested', 'confirmed')",
            (held.reference, chosen_kind),
        )
        if live_clash is not None:
            raise StateError(
                f"ticket {held.reference} already has live {chosen_kind} assistance",
                code="assistance_duplicate",
            )
        reference = records.new_reference(store, "assistance_bookings", "A")
        store.insert_id(
            "INSERT INTO assistance_bookings(reference, ticket_reference, "
            "service_code, service_date, kind, from_station, to_station, "
            "passenger_name, notes, requested_on, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                reference,
                held.reference,
                held.service_code,
                held.service_date,
                chosen_kind,
                boarding,
                alighting,
                named_passenger,
                note_text,
                requested.isoformat(),
                utc_now_iso(),
            ),
        )
        store.audit(who, "assistance.request", "assistance_booking", reference, chosen_kind)
    return get_booking(store, reference)


def get_booking(store: Store, reference: str) -> AssistanceBooking:
    return get_by_reference(
        store,
        _BOOKING_SELECT + "WHERE reference = ?",
        reference,
        _booking_from_row,
        "assistance booking",
    )


def transition_booking(
    store: Store,
    actor: str | None,
    reference: str,
    *,
    status: str,
    staff: str | None = None,
    reason: str = "",
) -> AssistanceBooking:
    wanted = values.require_choice(
        status,
        ("confirmed", "completed", "cancelled", "no_show", "missed"),
        field="status",
    )
    with store.mutation(actor) as who:
        booking = get_booking(store, reference)
        if wanted not in ASSISTANCE_TRANSITIONS[booking.status]:
            raise StateError(
                f"assistance {booking.reference} cannot move {booking.status} -> {wanted}",
                code="assistance_transition",
            )
        if wanted == "confirmed":
            assigned = values.require_text(staff or "", field="assigned staff", max_length=120)
            store.execute(
                "UPDATE assistance_bookings SET status = 'confirmed', "
                "assigned_staff = ? WHERE id = ?",
                (assigned, booking.id),
            )
        elif wanted == "missed":
            why = values.require_text(reason, field="missed reason", max_length=500)
            owed = tickets.get_ticket(store, booking.ticket_reference).net_paid_cents
            store.execute(
                "UPDATE assistance_bookings SET status = 'missed', "
                "missed_reason = ?, missed_by = ?, compensation_cents = ?, "
                "compensation_status = 'due' WHERE id = ?",
                (why, who, owed, booking.id),
            )
        elif wanted == "completed":
            store.execute(
                "UPDATE assistance_bookings SET status = 'completed', "
                "completed_by = ? WHERE id = ?",
                (who, booking.id),
            )
        else:
            store.execute(
                "UPDATE assistance_bookings SET status = ? WHERE id = ?",
                (wanted, booking.id),
            )
        store.audit(
            who,
            "assistance.status",
            "assistance_booking",
            booking.reference,
            f"{booking.status} -> {wanted}",
        )
    return get_booking(store, reference)


def settle_compensation(
    store: Store,
    actor: str | None,
    reference: str,
    *,
    outcome: str,
    note: str = "",
) -> AssistanceBooking:
    """Pay or waive missed-assistance compensation, second person only.

    The person who recorded the miss cannot settle its money, and a
    waiver must say why -- quietly writing off what a stranded
    passenger is owed is exactly what the audit trail exists to stop.
    """
    settled = values.require_choice(outcome, ("paid", "waived"), field="outcome")
    note_text = values.require_text(note, field="note", max_length=500) if note else ""
    if settled == "waived" and not note_text:
        raise ValidationError("waiving compensation needs a note saying why")
    with store.mutation(actor) as who:
        booking = get_booking(store, reference)
        if booking.compensation_status != "due":
            raise StateError(
                f"assistance {booking.reference} has no compensation due "
                f"(status {booking.compensation_status})",
                code="assistance_compensation_not_due",
            )
        if who == booking.missed_by:
            raise StateError(
                "the person who recorded the miss cannot settle its compensation",
                code="assistance_compensation_same_person",
            )
        store.execute(
            "UPDATE assistance_bookings SET compensation_status = ?, "
            "compensation_note = ? WHERE id = ?",
            (settled, note_text, booking.id),
        )
        store.audit(
            who,
            f"assistance.compensation_{settled}",
            "assistance_booking",
            booking.reference,
            f"{booking.compensation_cents} cents",
        )
    return get_booking(store, reference)


def list_bookings(
    store: Store,
    *,
    service_date: str | None = None,
    station: str | None = None,
    status: str | None = None,
) -> list[AssistanceBooking]:
    booking_day = values.date_or_none(service_date, field="service date")
    booking_station = network.require_station_code(store, station) if station else None
    booking_status = values.choice_or_none(status, tuple(ASSISTANCE_TRANSITIONS), field="status")
    return store.query(
        _BOOKING_SELECT + "WHERE (? IS NULL OR service_date = ?) "
        "AND (? IS NULL OR from_station = ? OR to_station = ?) "
        "AND (? IS NULL OR status = ?) ORDER BY service_date, reference",
        (
            booking_day,
            booking_day,
            booking_station,
            booking_station,
            booking_station,
            booking_status,
            booking_status,
        ),
        _booking_from_row,
    )


def station_day_list(store: Store, station: str, service_date: str) -> dict[str, object]:
    """Boardings and alightings needing staff at one station on one day."""
    day_station = network.require_station_code(store, station)
    day = values.parse_date(service_date, field="service date")
    bookings = list_bookings(store, service_date=day.isoformat(), station=day_station)
    live = [b for b in bookings if b.status in ("requested", "confirmed")]
    return {
        "station": day_station,
        "service_date": day.isoformat(),
        "boardings": [b.to_dict() for b in live if b.from_station == day_station],
        "alightings": [
            b.to_dict()
            for b in live
            if b.to_station == day_station and b.from_station != day_station
        ],
        "unconfirmed": sum(1 for b in live if b.status == "requested"),
        "partial": any(b.status == "requested" for b in live),
    }


def _lead_bucket(lead_days: int) -> str:
    if lead_days <= 0:
        return "same_day"
    if lead_days == 1:
        return "one_day"
    return "two_to_six_days" if lead_days < 7 else "week_plus"


def assistance_report(store: Store, from_date: str, to_date: str) -> dict[str, object]:
    """Kind/status groups plus the SLA view: lead time and fulfilment.

    One computation serves the plain report and the SLA report, so the
    two can never disagree. Fulfilment is completed over settled
    bookings (completed, missed, passenger no-show); lead time is
    service date minus requested date, cancelled bookings excluded;
    missed-assistance compensation is stated due, paid and waived.
    """
    range_start, range_end = values.parse_date_range(from_date, to_date)
    bookings = [
        booking
        for booking in list_bookings(store)
        if range_start.isoformat() <= booking.service_date <= range_end.isoformat()
    ]
    groups = Counter((booking.kind, booking.status) for booking in bookings)
    statuses = Counter(booking.status for booking in bookings)
    leads = [
        (date.fromisoformat(booking.service_date) - date.fromisoformat(booking.requested_on)).days
        for booking in bookings
        if booking.status != "cancelled"
    ]
    buckets = Counter(_lead_bucket(lead) for lead in leads)
    settled = statuses["completed"] + statuses["missed"] + statuses["no_show"]
    by_station: dict[str, Counter[str]] = {}
    for booking in bookings:
        by_station.setdefault(booking.from_station, Counter())[booking.status] += 1
    money = {
        status: sum(
            booking.compensation_cents
            for booking in bookings
            if booking.compensation_status == status
        )
        for status in ("due", "paid", "waived")
    }
    live_total = sum(count for status, count in statuses.items() if status != "cancelled")
    return {
        **values.range_entry(range_start, range_end),
        "groups": [
            {"kind": kind, "status": status, "count": count}
            for (kind, status), count in sorted(groups.items())
        ],
        "bookings": len(bookings),
        "by_status": dict(sorted(statuses.items())),
        "completed": statuses["completed"],
        "missed": statuses["missed"],
        "unconfirmed": statuses["requested"],
        "completion_rate_percent": (
            round(100 * statuses["completed"] / live_total, 1) if live_total else 0.0
        ),
        "fulfilment_percent": (round(100 * statuses["completed"] / settled, 1) if settled else 0.0),
        "lead_time_buckets": {
            bucket: buckets[bucket]
            for bucket in ("same_day", "one_day", "two_to_six_days", "week_plus")
        },
        "booked_in_advance_percent": (
            round(100 * sum(1 for lead in leads if lead >= 1) / len(leads), 1) if leads else 0.0
        ),
        "compensation_due_cents": money["due"],
        "compensation_paid_cents": money["paid"],
        "compensation_waived_cents": money["waived"],
        "by_station": [
            {"station": station, **dict(sorted(counts.items()))}
            for station, counts in sorted(by_station.items())
        ],
        "partial": bool(statuses["requested"] or statuses["missed"] or money["due"]),
    }


def upcoming_unconfirmed(store: Store, *, on_date: str, within_days: int = 7) -> dict[str, object]:
    pending_from = values.parse_date(on_date, field="on date")
    horizon_days = values.require_int_range(within_days, field="within_days", minimum=0, maximum=90)
    pending = [
        booking
        for booking in list_bookings(store, status="requested")
        if pending_from.isoformat()
        <= booking.service_date
        <= date.fromordinal(pending_from.toordinal() + horizon_days).isoformat()
    ]
    return {
        "on_date": pending_from.isoformat(),
        "within_days": horizon_days,
        "pending": [booking.to_dict() for booking in pending],
        "count": len(pending),
        "partial": bool(pending),
    }
