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

import sqlite3
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

from railora import network, records, stock, timetable
from railora.errors import ConflictError, StateError, ValidationError
from railora.records import get_one
from railora.store import Store, utc_now_iso
from railora.values import (
    format_money,
    minutes_between,
    moment_or_now,
    normalise_reference,
    percent_of,
    require_choice,
    require_code,
    require_distinct_stations,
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


def leg_price_cents(
    fare: FareProduct, start: network.Station, end: network.Station, travel_class: str
) -> tuple[int, int]:
    """(zones, price) for one leg: the one pricing path quote/sell/change share."""
    zones = zones_between(start, end)
    return zones, fare.price_cents(zones, travel_class)


def stop_datetime(service: timetable.Service, station_code: str, *, arrival: bool) -> datetime:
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
class FareProduct(records.Record):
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

    presentation_drop = ("base_cents", "per_zone_cents")

    def presentation_extra(self) -> dict[str, object]:
        return {
            "base": format_money(self.base_cents),
            "per_zone": format_money(self.per_zone_cents),
        }


@dataclass(frozen=True)
class Ticket(records.LegRecord):
    sold_by: str
    refund_cents: int | None
    checked_in_by: str | None = None
    class_change_cents: int = 0
    exchange_fee_cents: int = 0
    exchanged_from: str | None = None

    @property
    def net_paid_cents(self) -> int:
        """What the passenger actually paid: price plus class adjustment."""
        return self.price_cents + self.class_change_cents

    presentation_drop = ("id", "refund_cents", "class_change_cents", "exchange_fee_cents")

    def presentation_extra(self) -> dict[str, object]:
        return {
            **records.money_pair(self.price_cents, self.refund_cents),
            "class_change": format_money(self.class_change_cents),
            "class_change_cents": self.class_change_cents,
            "exchange_fee": format_money(self.exchange_fee_cents),
            "exchange_fee_cents": self.exchange_fee_cents,
            "net_paid_cents": self.net_paid_cents,
        }


_fare_from_row = records.row_factory(FareProduct)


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
    return get_one(
        store, "SELECT * FROM fare_products WHERE code = ?", wanted, _fare_from_row, "fare"
    )


def list_fares(store: Store) -> list[FareProduct]:
    return store.query("SELECT * FROM fare_products ORDER BY code", (), _fare_from_row)


def quote(
    store: Store, fare_code: str, origin: str, destination: str, travel_class: str = "standard"
) -> dict[str, object]:
    fare = get_fare(store, fare_code)
    start = network.get_station(store, origin)
    end = network.get_station(store, destination)
    require_distinct_stations(start.code, end.code)
    chosen = require_choice(travel_class, TRAVEL_CLASSES, field="class")
    zones, price = leg_price_cents(fare, start, end, chosen)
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
    return get_one(
        store,
        _TICKET_SELECT + "WHERE t.reference = ?",
        normalise_reference(reference),
        _ticket_from_row,
        "ticket",
    )


def require_published_passenger(service: timetable.Service, action: str) -> None:
    """Tickets and exchanges need a published passenger service."""
    if service.kind != "passenger":
        raise ConflictError(
            f"service {service.code} is a {service.kind} service; no tickets",
            code="not_passenger_service",
        )
    if service.status != "published":
        raise StateError(
            f"{action} need a published service; {service.code} is {service.status}",
            code="service_not_published",
        )


def published_passenger_service(
    store: Store, service_code: str, service_date: str, action: str
) -> timetable.Service:
    """The dated service, refusing anything tickets cannot be sold on."""
    service = timetable.get_service(store, service_code, service_date)
    require_published_passenger(service, action)
    return service


def priced_leg(
    store: Store,
    service: timetable.Service,
    fare_code: str,
    origin: str,
    destination: str,
    travel_class: str,
) -> tuple[FareProduct, network.Station, network.Station, int]:
    """Fare, served leg and price: the shared opening of every leg sale."""
    fare = get_fare(store, fare_code)
    start, end = timetable.require_served_leg(store, service, origin, destination)
    _zones, price = leg_price_cents(fare, start, end, travel_class)
    return fare, start, end, price


def seat_availability(store: Store, service: timetable.Service) -> dict[str, object]:
    """Formation seats, sold/used tickets and the seats still sellable."""
    seats = stock.formation_seats(store, service)
    sold = store.scalar_int(
        "SELECT COUNT(*) AS n FROM tickets WHERE service_id = ? AND status IN ('sold', 'used')",
        (service.id,),
        "n",
    )
    reserved = store.scalar_int(
        "SELECT COALESCE(SUM(seats_requested), 0) AS n FROM group_bookings "
        "WHERE service_id = ? AND status = 'confirmed'",
        (service.id,),
        "n",
    )
    return {
        "seats": seats,
        "sold": sold,
        "group_reserved": reserved,
        "available": max(seats - sold - reserved, 0),
    }


def ensure_seat_available(store: Store, service: timetable.Service) -> None:
    """Refuse when formation seats are already sold or used."""
    availability = seat_availability(store, service)
    if records.as_int(availability["available"]) == 0:
        raise ConflictError(
            f"service {service.code} is full "
            f"({availability['sold']}/{availability['seats']} seats sold)",
            code="service_full",
        )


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
        service = published_passenger_service(store, service_code, service_date, "tickets")
        fare, start, end, price = priced_leg(store, service, fare_code, origin, destination, chosen)
        ensure_seat_available(store, service)
        reference = records.new_reference(store, "tickets", "T")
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


def require_second_person(refund_cents: int, who: str, seller: str) -> None:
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


def require_sold_ticket(store: Store, reference: str, action: str) -> Ticket:
    ticket = get_ticket(store, reference)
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
) -> Ticket:
    refund_moment = moment_or_now(now)
    with store.mutation(actor) as who:
        ticket = require_sold_ticket(store, reference, "refundable")
        fare = get_fare(store, ticket.fare_code)
        if not fare.refundable:
            raise ConflictError(f"fare {fare.code} is non-refundable", code="fare_non_refundable")
        service = timetable.service_of(store, ticket)
        departure_dt = stop_datetime(service, ticket.origin_code, arrival=False)
        minutes_before = minutes_between(departure_dt, refund_moment)
        percent = refund_percent(minutes_before)
        refund = percent_of(ticket.price_cents, percent)
        require_second_person(refund, who, ticket.sold_by)
        store.execute(
            "UPDATE tickets SET status = 'refunded', refund_cents = ?, refunded_by = ?, "
            "refunded_at = ? WHERE id = ?",
            (refund, who, utc_now_iso(), ticket.id),
        )
        store.audit(who, "ticket.refund", "ticket", ticket.reference, format_money(refund))
    return get_ticket(store, reference)


def check_in_ticket(
    store: Store, actor: str | None, reference: str, *, at: datetime | None = None
) -> Ticket:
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
        opens = stop_datetime(service, ticket.origin_code, arrival=False) - timedelta(
            minutes=CHECK_IN_OPENS_MIN
        )
        closes = stop_datetime(service, ticket.destination_code, arrival=True) + timedelta(
            minutes=CHECK_IN_GRACE_MIN
        )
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
    return get_ticket(store, reference)


def change_ticket_class(
    store: Store,
    actor: str | None,
    reference: str,
    new_class: str,
    *,
    now: datetime | None = None,
) -> Ticket:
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
    chosen = require_choice(new_class, TRAVEL_CLASSES, field="class")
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
        departure_dt = stop_datetime(service, ticket.origin_code, arrival=False)
        if change_moment >= departure_dt:
            raise ConflictError(
                f"ticket {ticket.reference} departs at {departure_dt.isoformat()}; "
                "class changes close at departure",
                code="class_change_closed",
            )
        fare = get_fare(store, ticket.fare_code)
        start = network.get_station(store, ticket.origin_code)
        end = network.get_station(store, ticket.destination_code)
        _zones, new_price = leg_price_cents(fare, start, end, chosen)
        _zones, current_price = leg_price_cents(fare, start, end, ticket.travel_class)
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
            require_second_person(-adjustment, who, ticket.sold_by)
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
    return get_ticket(store, reference)


def list_tickets(
    store: Store, service: timetable.Service, *, status: str | None = None
) -> list[Ticket]:
    return store.query(
        _TICKET_SELECT + "WHERE t.service_id = ? AND (? IS NULL OR t.status = ?) ORDER BY t.id",
        (service.id, status, status),
        _ticket_from_row,
    )
