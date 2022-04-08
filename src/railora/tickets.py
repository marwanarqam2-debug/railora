"""Fare products, ticket sales and refunds.

Pricing is zone-based and reproducible by hand: a fare product has a base
price and a per-zone price; the zones travelled are the absolute difference
of the origin and destination zones plus one. First class applies the
product's percentage with the shared half-up cent rounding. A ticket can
only be sold for a published passenger service, between stops the service
actually calls at in that order, while formation seats remain.

Refunds follow a published ladder based on time before departure. Large
refunds need a second person: the refunder must differ from the seller,
which is segregation of duties for cash leaving the till.
"""

from __future__ import annotations

import secrets
import sqlite3
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

from railora import network, records, stock, timetable
from railora.errors import ConflictError, NotFoundError, StateError, ValidationError
from railora.store import Store, utc_now_iso
from railora.values import (
    format_money,
    percent_of,
    require_choice,
    require_code,
    require_int_range,
    require_text,
)

TRAVEL_CLASSES = ("standard", "first")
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


def zones_between(start: network.Station, end: network.Station) -> int:
    """Zones travelled: zone distance plus the zone you start in."""
    return abs(start.zone - end.zone) + 1


def _stop_datetime(service: timetable.Service, station_code: str, *, arrival: bool) -> datetime:
    """Scheduled instant a service is at a station, as an aware datetime.

    One home for the minutes-since-midnight to instant conversion that
    refunds and check-in both need, including overnight (+1d) stops.
    """
    for stop in service.stops:
        if stop.station_code != station_code:
            continue
        minutes = stop.arrival_min if arrival else stop.departure_min
        if minutes is None:
            minutes = stop.start_min if arrival else stop.end_min
        day = date.fromisoformat(service.service_date)
        midnight = datetime(day.year, day.month, day.day, tzinfo=timezone.utc)
        return midnight + timedelta(minutes=minutes)
    raise StateError(
        f"service {service.code} no longer calls at {station_code}",
        code="stop_not_served",
    )


@dataclass(frozen=True)
class FareProduct:
    id: int
    code: str
    name: str
    base_cents: int
    per_zone_cents: int
    first_class_percent: int
    refundable: bool

    def price_cents(self, zones: int, travel_class: str) -> int:
        standard = self.base_cents + self.per_zone_cents * zones
        if travel_class == "first":
            return percent_of(standard, self.first_class_percent)
        return standard

    def to_dict(self) -> dict[str, object]:
        return records.to_dict(
            self,
            drop=("base_cents", "per_zone_cents"),
            extra={
                "base": format_money(self.base_cents),
                "per_zone": format_money(self.per_zone_cents),
            },
        )


@dataclass(frozen=True)
class Ticket:
    id: int
    reference: str
    service_code: str
    service_date: str
    fare_code: str
    origin_code: str
    destination_code: str
    travel_class: str
    price_cents: int
    status: str
    sold_by: str
    refund_cents: int | None
    checked_in_by: str | None = None

    def to_dict(self) -> dict[str, object]:
        return records.to_dict(
            self,
            rename={
                "service_code": "service",
                "service_date": "date",
                "fare_code": "fare",
                "origin_code": "origin",
                "destination_code": "destination",
                "travel_class": "class",
            },
            drop=("id", "refund_cents"),
            extra={
                "price": format_money(self.price_cents),
                "refund": (
                    format_money(self.refund_cents) if self.refund_cents is not None else None
                ),
            },
        )


def _fare_from_row(row: sqlite3.Row) -> FareProduct:
    return records.from_row(FareProduct, row)


def add_fare(
    store: Store,
    actor: str | None,
    code: str,
    name: str,
    *,
    base_cents: int,
    per_zone_cents: int,
    first_class_percent: int = 150,
    refundable: bool = True,
) -> FareProduct:
    fare_code = require_code(code, field="fare code")
    fare_name = require_text(name, field="fare name")
    base = require_int_range(base_cents, field="base_cents", minimum=0, maximum=1000000)
    per_zone = require_int_range(per_zone_cents, field="per_zone_cents", minimum=0, maximum=1000000)
    percent = require_int_range(
        first_class_percent, field="first_class_percent", minimum=100, maximum=400
    )
    with store.mutation(actor) as who:
        if store.fetchone("SELECT id FROM fare_products WHERE code = ?", (fare_code,)):
            raise ConflictError(f"fare {fare_code} already exists", code="fare_exists")
        store.execute(
            "INSERT INTO fare_products(code, name, base_cents, per_zone_cents, "
            "first_class_percent, refundable, created_by, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                fare_code,
                fare_name,
                base,
                per_zone,
                percent,
                int(bool(refundable)),
                who,
                utc_now_iso(),
            ),
        )
        store.audit(who, "fare.add", "fare_product", fare_code, fare_name)
    return get_fare(store, fare_code)


def get_fare(store: Store, code: str) -> FareProduct:
    wanted = require_code(code, field="fare code")
    row = store.fetchone("SELECT * FROM fare_products WHERE code = ?", (wanted,))
    if row is None:
        raise NotFoundError(f"fare {wanted} does not exist", code="fare_not_found")
    return _fare_from_row(row)


def list_fares(store: Store) -> list[FareProduct]:
    return store.query("SELECT * FROM fare_products ORDER BY code", (), _fare_from_row)


def quote(
    store: Store, fare_code: str, origin: str, destination: str, travel_class: str = "standard"
) -> dict[str, object]:
    fare = get_fare(store, fare_code)
    start = network.get_station(store, origin)
    end = network.get_station(store, destination)
    if start.code == end.code:
        raise ValidationError("origin and destination are the same station")
    chosen = require_choice(travel_class, TRAVEL_CLASSES, field="class")
    zones = zones_between(start, end)
    price = fare.price_cents(zones, chosen)
    return {
        "fare": fare.code,
        "origin": start.code,
        "destination": end.code,
        "zones": zones,
        "class": chosen,
        "price": format_money(price),
        "price_cents": price,
    }


_TICKET_SELECT = (
    "SELECT t.*, s.code AS service_code, s.service_date AS service_date, "
    "f.code AS fare_code FROM tickets t "
    "JOIN services s ON s.id = t.service_id "
    "JOIN fare_products f ON f.id = t.fare_id "
)


def _ticket_from_row(row: sqlite3.Row) -> Ticket:
    # The joined aliases match Ticket field names, so the dataclass
    # declaration is the mapping; no per-row parent fetches.
    return records.from_row(Ticket, row)


def get_ticket(store: Store, reference: str) -> Ticket:
    row = store.fetchone(_TICKET_SELECT + "WHERE t.reference = ?", (reference.strip().upper(),))
    if row is None:
        raise NotFoundError(f"ticket {reference} does not exist", code="ticket_not_found")
    return _ticket_from_row(row)


def sell_ticket(
    store: Store,
    actor: str | None,
    service_code: str,
    service_date: str,
    fare_code: str,
    origin: str,
    destination: str,
    *,
    travel_class: str = "standard",
) -> Ticket:
    chosen = require_choice(travel_class, TRAVEL_CLASSES, field="class")
    with store.mutation(actor) as who:
        service = timetable.get_service(store, service_code, service_date)
        if service.kind != "passenger":
            raise ConflictError(
                f"service {service.code} is a {service.kind} service; no tickets",
                code="not_passenger_service",
            )
        if service.status != "published":
            raise StateError(
                f"tickets need a published service; {service.code} is {service.status}",
                code="service_not_published",
            )
        fare = get_fare(store, fare_code)
        start, end = timetable.require_served_leg(store, service, origin, destination)
        seats = stock.formation_seats(store, service)
        sold_row = store.fetchone(
            "SELECT COUNT(*) AS n FROM tickets WHERE service_id = ? AND status IN ('sold', 'used')",
            (service.id,),
        )
        sold = int(sold_row["n"]) if sold_row else 0
        if sold >= seats:
            raise ConflictError(
                f"service {service.code} is full ({sold}/{seats} seats sold)",
                code="service_full",
            )
        zones = zones_between(start, end)
        price = fare.price_cents(zones, chosen)
        reference = "T" + secrets.token_hex(4).upper()
        while store.fetchone("SELECT id FROM tickets WHERE reference = ?", (reference,)):
            reference = "T" + secrets.token_hex(4).upper()
        store.execute(
            "INSERT INTO tickets(reference, service_id, fare_id, origin_code, "
            "destination_code, travel_class, price_cents, status, sold_by, sold_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, 'sold', ?, ?)",
            (
                reference,
                service.id,
                fare.id,
                start.code,
                end.code,
                chosen,
                price,
                who,
                utc_now_iso(),
            ),
        )
        store.audit(who, "ticket.sell", "ticket", reference, format_money(price))
    return get_ticket(store, reference)


def refund_percent(minutes_before_departure: int) -> int:
    for threshold, percent in REFUND_LADDER:
        if minutes_before_departure >= threshold:
            return percent
    return 0


def refund_ticket(
    store: Store,
    actor: str | None,
    reference: str,
    *,
    now: datetime | None = None,
) -> Ticket:
    moment = now if now is not None else datetime.now(timezone.utc)
    with store.mutation(actor) as who:
        ticket = get_ticket(store, reference)
        if ticket.status != "sold":
            raise StateError(
                f"ticket {ticket.reference} is {ticket.status}, not sold",
                code="ticket_not_refundable",
            )
        fare = get_fare(store, ticket.fare_code)
        if not fare.refundable:
            raise ConflictError(f"fare {fare.code} is non-refundable", code="fare_non_refundable")
        service = timetable.get_service(store, ticket.service_code, ticket.service_date)
        departure_dt = _stop_datetime(service, ticket.origin_code, arrival=False)
        minutes_before = int((departure_dt - moment).total_seconds() // 60)
        percent = refund_percent(minutes_before)
        refund = percent_of(ticket.price_cents, percent)
        if refund > LARGE_REFUND_CENTS and who == ticket.sold_by:
            raise ConflictError(
                "a refund over "
                f"{format_money(LARGE_REFUND_CENTS)} must be made by someone other "
                "than the seller",
                code="segregation_of_duties",
            )
        store.execute(
            "UPDATE tickets SET status = 'refunded', refund_cents = ?, refunded_by = ?, "
            "refunded_at = ? WHERE id = ?",
            (refund, who, utc_now_iso(), ticket.id),
        )
        store.audit(who, "ticket.refund", "ticket", ticket.reference, format_money(refund))
    return get_ticket(store, reference)


def check_in_ticket(
    store: Store,
    actor: str | None,
    reference: str,
    *,
    now: datetime | None = None,
) -> Ticket:
    """Mark a sold ticket used, inside its check-in window only.

    The window is anchored to the ticket's own leg: it opens
    ``CHECK_IN_OPENS_MIN`` before departure from the origin and closes
    ``CHECK_IN_GRACE_MIN`` after scheduled arrival at the destination.
    Outside it the answer is a typed refusal, never a silent acceptance
    that would let yesterday's ticket travel today.
    """
    moment = now if now is not None else datetime.now(timezone.utc)
    with store.mutation(actor) as who:
        ticket = get_ticket(store, reference)
        if ticket.status != "sold":
            raise StateError(
                f"ticket {ticket.reference} is {ticket.status}, not sold",
                code="ticket_not_checkable",
            )
        service = timetable.get_service(store, ticket.service_code, ticket.service_date)
        if service.status not in ("published", "completed"):
            raise StateError(
                f"cannot check in on a {service.status} service",
                code="service_not_published",
            )
        opens = _stop_datetime(service, ticket.origin_code, arrival=False) - timedelta(
            minutes=CHECK_IN_OPENS_MIN
        )
        closes = _stop_datetime(service, ticket.destination_code, arrival=True) + timedelta(
            minutes=CHECK_IN_GRACE_MIN
        )
        if moment < opens:
            raise ConflictError(
                f"check-in for {ticket.reference} opens at {opens.isoformat()}",
                code="checkin_not_open",
            )
        if moment > closes:
            raise ConflictError(
                f"check-in for {ticket.reference} closed at {closes.isoformat()}",
                code="checkin_closed",
            )
        store.execute(
            "UPDATE tickets SET status = 'used', checked_in_by = ?, checked_in_at = ? WHERE id = ?",
            (who, utc_now_iso(), ticket.id),
        )
        store.audit(who, "ticket.check_in", "ticket", ticket.reference, service.ref)
    return get_ticket(store, reference)


def list_tickets(
    store: Store, service_code: str, service_date: str, *, status: str | None = None
) -> list[Ticket]:
    service = timetable.get_service(store, service_code, service_date)
    rows = store.fetchall(
        _TICKET_SELECT + "WHERE t.service_id = ? AND (? IS NULL OR t.status = ?) ORDER BY t.id",
        (service.id, status, status),
    )
    return [_ticket_from_row(row) for row in rows]
