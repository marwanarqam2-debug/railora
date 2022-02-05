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
from datetime import date, datetime, timezone

from railora import network, stock, timetable
from railora.errors import ConflictError, NotFoundError, StateError, ValidationError, require_actor
from railora.store import Store, utc_now_iso
from railora.values import format_money, percent_of, require_choice, require_code, require_int_range, require_text

TRAVEL_CLASSES = ("standard", "first")
# (minimum minutes before departure, percent refunded), checked in order.
REFUND_LADDER: tuple[tuple[int, int], ...] = (
    (48 * 60, 90),
    (24 * 60, 75),
    (2 * 60, 50),
    (0, 0),
)
LARGE_REFUND_CENTS = 5000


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
        return {
            "id": self.id,
            "code": self.code,
            "name": self.name,
            "base": format_money(self.base_cents),
            "per_zone": format_money(self.per_zone_cents),
            "first_class_percent": self.first_class_percent,
            "refundable": self.refundable,
        }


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

    def to_dict(self) -> dict[str, object]:
        return {
            "reference": self.reference,
            "service": self.service_code,
            "date": self.service_date,
            "fare": self.fare_code,
            "origin": self.origin_code,
            "destination": self.destination_code,
            "class": self.travel_class,
            "price": format_money(self.price_cents),
            "price_cents": self.price_cents,
            "status": self.status,
            "sold_by": self.sold_by,
            "refund": format_money(self.refund_cents) if self.refund_cents is not None else None,
        }


def _fare_from_row(row: sqlite3.Row) -> FareProduct:
    return FareProduct(
        id=row["id"], code=row["code"], name=row["name"], base_cents=row["base_cents"],
        per_zone_cents=row["per_zone_cents"],
        first_class_percent=row["first_class_percent"], refundable=bool(row["refundable"]),
    )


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
    who = require_actor(actor)
    fare_code = require_code(code, field="fare code")
    fare_name = require_text(name, field="fare name")
    base = require_int_range(base_cents, field="base_cents", minimum=0, maximum=1000000)
    per_zone = require_int_range(
        per_zone_cents, field="per_zone_cents", minimum=0, maximum=1000000
    )
    percent = require_int_range(
        first_class_percent, field="first_class_percent", minimum=100, maximum=400
    )
    with store.transaction():
        if store.fetchone("SELECT id FROM fare_products WHERE code = ?", (fare_code,)):
            raise ConflictError(f"fare {fare_code} already exists", code="fare_exists")
        store.execute(
            "INSERT INTO fare_products(code, name, base_cents, per_zone_cents, "
            "first_class_percent, refundable, created_by, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (fare_code, fare_name, base, per_zone, percent, int(bool(refundable)), who,
             utc_now_iso()),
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
    return [_fare_from_row(row) for row in store.fetchall("SELECT * FROM fare_products ORDER BY code")]


def quote(
    store: Store, fare_code: str, origin: str, destination: str, travel_class: str = "standard"
) -> dict[str, object]:
    fare = get_fare(store, fare_code)
    start = network.get_station(store, origin)
    end = network.get_station(store, destination)
    if start.code == end.code:
        raise ValidationError("origin and destination are the same station")
    chosen = require_choice(travel_class, TRAVEL_CLASSES, field="class")
    zones = abs(start.zone - end.zone) + 1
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


def _ticket_from_row(store: Store, row: sqlite3.Row) -> Ticket:
    service = store.fetchone("SELECT code, service_date FROM services WHERE id = ?",
                             (row["service_id"],))
    fare = store.fetchone("SELECT code FROM fare_products WHERE id = ?", (row["fare_id"],))
    assert service is not None and fare is not None
    return Ticket(
        id=row["id"], reference=row["reference"], service_code=service["code"],
        service_date=service["service_date"], fare_code=fare["code"],
        origin_code=row["origin_code"], destination_code=row["destination_code"],
        travel_class=row["travel_class"], price_cents=row["price_cents"],
        status=row["status"], sold_by=row["sold_by"], refund_cents=row["refund_cents"],
    )


def get_ticket(store: Store, reference: str) -> Ticket:
    row = store.fetchone("SELECT * FROM tickets WHERE reference = ?", (reference.strip().upper(),))
    if row is None:
        raise NotFoundError(f"ticket {reference} does not exist", code="ticket_not_found")
    return _ticket_from_row(store, row)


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
    who = require_actor(actor)
    chosen = require_choice(travel_class, TRAVEL_CLASSES, field="class")
    with store.transaction():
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
        start = network.get_station(store, origin)
        end = network.get_station(store, destination)
        stop_codes = [stop.station_code for stop in service.stops]
        if start.code not in stop_codes or end.code not in stop_codes:
            raise ConflictError(
                f"service {service.code} does not call at both {start.code} and {end.code}",
                code="stop_not_served",
            )
        if stop_codes.index(start.code) >= stop_codes.index(end.code):
            raise ConflictError(
                f"service {service.code} reaches {end.code} before {start.code}",
                code="wrong_direction",
            )
        seats = stock.formation_seats(store, service)
        sold_row = store.fetchone(
            "SELECT COUNT(*) AS n FROM tickets WHERE service_id = ? AND status = 'sold'",
            (service.id,),
        )
        sold = int(sold_row["n"]) if sold_row else 0
        if sold >= seats:
            raise ConflictError(
                f"service {service.code} is full ({sold}/{seats} seats sold)",
                code="service_full",
            )
        zones = abs(start.zone - end.zone) + 1
        price = fare.price_cents(zones, chosen)
        reference = "T" + secrets.token_hex(4).upper()
        while store.fetchone("SELECT id FROM tickets WHERE reference = ?", (reference,)):
            reference = "T" + secrets.token_hex(4).upper()
        store.execute(
            "INSERT INTO tickets(reference, service_id, fare_id, origin_code, "
            "destination_code, travel_class, price_cents, status, sold_by, sold_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, 'sold', ?, ?)",
            (reference, service.id, fare.id, start.code, end.code, chosen, price, who,
             utc_now_iso()),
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
    who = require_actor(actor)
    moment = now if now is not None else datetime.now(timezone.utc)
    with store.transaction():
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
        departure = None
        for stop in service.stops:
            if stop.station_code == ticket.origin_code:
                departure = stop.departure_min if stop.departure_min is not None else stop.start_min
        assert departure is not None
        service_day = date.fromisoformat(service.service_date)
        departure_dt = datetime(
            service_day.year, service_day.month, service_day.day, tzinfo=timezone.utc
        ).timestamp() + departure * 60
        minutes_before = int((departure_dt - moment.timestamp()) // 60)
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


def list_tickets(
    store: Store, service_code: str, service_date: str, *, status: str | None = None
) -> list[Ticket]:
    service = timetable.get_service(store, service_code, service_date)
    rows = store.fetchall(
        "SELECT * FROM tickets WHERE service_id = ? AND (? IS NULL OR status = ?) "
        "ORDER BY id",
        (service.id, status, status),
    )
    return [_ticket_from_row(store, row) for row in rows]
