"""Ticket waitlist for full services: queue, expiry and promotion.

A waitlist entry is a priced promise to buy if a seat frees: the fare
is quoted and frozen at joining, the queue is strictly first-in
first-out per service, and promotion creates an ordinary ticket
through the ordinary sale path, so capacity, leg and class rules are
never bypassed. Joining is refused while seats remain -- a passenger
who can simply buy a ticket is told to -- and one live entry per
passenger, service, leg and class stops queue stuffing. Entries
expire on a date no later than the service date; the expiry sweep runs
before promotion so a stale entry never takes a seat from a live one
behind it.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date

from railora import records, tickets, timetable, values
from railora.errors import ConflictError, StateError, ValidationError
from railora.records import get_by_reference
from railora.store import Store

WAITLIST_STATUSES = ("waiting", "promoted", "cancelled", "expired")
_LIVE = ("waiting",)


@dataclass(frozen=True)
class WaitlistEntry(records.LegRecord):
    passenger_name: str
    joined_on: str
    expires_on: str
    created_by: str
    promoted_ticket: str | None = None
    position: int | None = None

    presentation_drop_extra = ("price_cents",)

    presentation_money = (("price", "price_cents"),)


_SELECT = (
    "SELECT w.*, s.code AS service_code, s.service_date AS service_date, "
    "f.code AS fare_code FROM waitlist_entries w "
    "JOIN services s ON s.id = w.service_id "
    "JOIN fare_products f ON f.id = w.fare_id "
)


def _from_row(row: object) -> WaitlistEntry:
    return records.from_row(WaitlistEntry, row)  # type: ignore[arg-type]


def get_entry(store: Store, reference: str) -> WaitlistEntry:
    entry = get_by_reference(
        store,
        _SELECT + "WHERE w.reference = ?",
        reference,
        _from_row,
        "waitlist entry",
        "waitlist_not_found",
    )
    return _with_position(store, entry)


def _with_position(store: Store, entry: WaitlistEntry) -> WaitlistEntry:
    if entry.status not in _LIVE:
        return entry
    ahead = store.scalar_int(
        "SELECT COUNT(*) AS n FROM waitlist_entries w JOIN services s ON s.id = w.service_id "
        "WHERE s.code = ? AND s.service_date = ? AND w.status = 'waiting' AND w.id < ?",
        (entry.service_code, entry.service_date, entry.id),
        "n",
    )
    return replace(entry, position=ahead + 1)


def join_waitlist(
    store: Store,
    actor: str | None,
    service_code: str,
    service_date: str,
    passenger_name: str,
    fare_code: str,
    origin: str,
    destination: str,
    *,
    travel_class: str = "standard",
    joined_on: str | None = None,
    expires_on: str | None = None,
) -> WaitlistEntry:
    """Queue for a full service at the fare quoted today."""
    chosen = values.require_choice(travel_class, tickets.TRAVEL_CLASSES, field="class")
    passenger = values.require_passenger_name(passenger_name)
    joined = values.date_or_today(joined_on, field="joined date")
    with store.mutation(actor) as who:
        service = tickets.published_passenger_service(
            store, service_code, service_date, "waitlist entries"
        )
        availability = tickets.seat_availability(store, service)
        if records.as_int(availability["available"]) > 0:
            raise ConflictError(
                f"service {service.code} still has seats; sell a ticket instead",
                code="service_not_full",
            )
        fare, start, end, price = tickets.priced_leg(
            store, service, fare_code, origin, destination, chosen
        )
        service_day = date.fromisoformat(service.service_date)
        expires = (
            values.parse_date(expires_on, field="expiry date")
            if expires_on
            else service_day
        )
        if expires < joined:
            raise ValidationError("waitlist expiry must not be before the joining date")
        if expires > service_day:
            raise ValidationError("waitlist expiry must not be after the service date")
        duplicate = store.fetchone(
            "SELECT reference FROM waitlist_entries WHERE service_id = ? "
            "AND lower(passenger_name) = lower(?) AND origin_code = ? "
            "AND destination_code = ? AND travel_class = ? AND status = 'waiting'",
            (service.id, passenger, start.code, end.code, chosen),
        )
        if duplicate is not None:
            raise ConflictError(
                f"{passenger} already waits on {service.ref} as {duplicate['reference']}",
                code="waitlist_duplicate",
            )
        reference = records.new_reference(store, "waitlist_entries", "W")
        store.insert_audited(
            who,
            "INSERT INTO waitlist_entries(passenger_name, status, reference, service_id, "
            "fare_id, origin_code, destination_code, travel_class, price_cents, "
            "joined_on, expires_on, created_by, created_at) "
            "VALUES (?, 'waiting', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                passenger,
                *tickets.leg_params(
                    reference, service, fare, start, end, chosen, price
                ),
                joined.isoformat(),
                expires.isoformat(),
            ),
            ("waitlist.join", "service", service.ref, f"{reference} {passenger}"),
        )
    return get_entry(store, reference)


def list_entries(
    store: Store,
    *,
    service_code: str | None = None,
    service_date: str | None = None,
    status: str | None = None,
) -> list[WaitlistEntry]:
    wanted = values.choice_or_none(status, WAITLIST_STATUSES, field="status")
    entry_rows = store.fetchall(
        _SELECT
        + "WHERE (? IS NULL OR s.code = ?) AND (? IS NULL OR s.service_date = ?) "
        "AND (? IS NULL OR w.status = ?) ORDER BY w.id",
        records.nullable_params(service_code, service_date, wanted),
    )
    return [_with_position(store, _from_row(row)) for row in entry_rows]


def cancel_entry(store: Store, actor: str | None, reference: str) -> WaitlistEntry:
    with store.mutation(actor) as who:
        entry = get_entry(store, reference)
        if entry.status != "waiting":
            raise StateError(
                f"only a waiting entry can be cancelled; this one is {entry.status}",
                code="waitlist_not_waiting",
            )
        store.execute(
            "UPDATE waitlist_entries SET status = 'cancelled' WHERE id = ?", (entry.id,)
        )
        store.audit(
            who,
            "waitlist.cancel",
            "waitlist_entry",
            entry.reference,
            entry.passenger_name,
        )
    return get_entry(store, reference)


def expire_entries(store: Store, actor: str | None, *, on_date: str) -> values.Report:
    """Expire waiting entries whose expiry date has passed."""
    expire_day = values.parse_date(on_date, field="date")
    with store.mutation(actor) as who:
        expiring_rows = store.fetchall(
            "SELECT reference FROM waitlist_entries "
            "WHERE status = 'waiting' AND expires_on < ? ORDER BY id",
            (expire_day.isoformat(),),
        )
        references = [str(row["reference"]) for row in expiring_rows]
        store.execute(
            "UPDATE waitlist_entries SET status = 'expired' "
            "WHERE status = 'waiting' AND expires_on < ?",
            (expire_day.isoformat(),),
        )
        if references:
            store.audit(
                who,
                "waitlist.expire",
                "waitlist",
                expire_day.isoformat(),
                ",".join(references),
            )
    return {
        "on": expire_day.isoformat(),
        "expired": references,
        "expired_count": len(references),
    }


def _waiting(store: Store, service: timetable.Service) -> list[WaitlistEntry]:
    return list_entries(
        store,
        service_code=service.code,
        service_date=service.service_date,
        status="waiting",
    )


def promote_available(
    store: Store,
    actor: str | None,
    service_code: str,
    service_date: str,
    *,
    on_date: str,
) -> values.Report:
    """Promote waiting entries into free seats, oldest first.

    Expired entries are swept first. Each promotion sells an ordinary
    ticket at the frozen quoted price's fare, leg and class; if the
    fare product has changed price since joining, the ticket carries
    the current price and the entry records what was quoted, so the
    difference is visible rather than hidden.
    """
    promote_day = values.parse_date(on_date, field="date")
    expire_entries(store, actor, on_date=promote_day.isoformat())
    promote_service = timetable.get_service(store, service_code, service_date)
    tickets.require_published_passenger(promote_service, "waitlist promotion")
    promoted: list[values.Report] = []
    while (
        records.as_int(tickets.seat_availability(store, promote_service)["available"])
        > 0
    ):
        waiting = _waiting(store, promote_service)
        if not waiting:
            break
        entry = waiting[0]
        ticket = tickets.sell_ticket(
            store,
            actor,
            promote_service.code,
            promote_service.service_date,
            entry.fare_code,
            entry.origin_code,
            entry.destination_code,
            travel_class=entry.travel_class,
        )
        with store.mutation(actor) as who:
            store.execute(
                "UPDATE waitlist_entries SET status = 'promoted', promoted_ticket = ? "
                "WHERE id = ? AND status = 'waiting'",
                (ticket.reference, entry.id),
            )
            store.audit(
                who,
                "waitlist.promote",
                "waitlist_entry",
                entry.reference,
                f"{entry.passenger_name} -> {ticket.reference}",
            )
        promoted.append(
            {
                "reference": entry.reference,
                "passenger_name": entry.passenger_name,
                "ticket": ticket.reference,
                "quoted_cents": entry.price_cents,
                "charged_cents": ticket.price_cents,
            }
        )
    remaining = _waiting(store, promote_service)
    return promote_service.entry(
        promoted=promoted,
        promoted_count=len(promoted),
        still_waiting=len(remaining),
        availability=tickets.seat_availability(store, promote_service),
    )


def waitlist_report(store: Store, from_date: str, to_date: str) -> values.Report:
    """Entries by status and class over a service-date range, with conversion."""
    waitlist_summary, groups = records.range_report(
        store,
        "SELECT w.status AS status, w.travel_class AS class, COUNT(*) AS entries, "
        "COALESCE(SUM(w.price_cents), 0) AS quoted_cents "
        "FROM waitlist_entries w JOIN services s ON s.id = w.service_id "
        "WHERE s.service_date BETWEEN ? AND ? "
        "GROUP BY w.status, w.travel_class ORDER BY w.status, w.travel_class",
        from_date,
        to_date,
        "status",
        "class",
        "entries",
        "quoted_cents",
        int_fields=("entries", "quoted_cents"),
        total_fields=("entries", "quoted_cents"),
    )
    total = records.as_int(waitlist_summary["entries"])
    promoted = sum(
        records.as_int(group["entries"])
        for group in groups
        if group["status"] == "promoted"
    )
    waiting = sum(
        records.as_int(group["entries"])
        for group in groups
        if group["status"] == "waiting"
    )
    waitlist_summary["promoted"] = promoted
    waitlist_summary["still_waiting"] = waiting
    waitlist_summary["conversion_percent"] = (
        round(promoted / total * 100, 1) if total else None
    )
    waitlist_summary["partial"] = waiting > 0
    return waitlist_summary
