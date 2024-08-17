"""Fare products and ticket sales.

Pricing is zone-based and reproducible by hand: a fare product has a base
price and a per-zone price; the zones travelled are the absolute difference
of the origin and destination zones plus one. First class applies the
product's percentage with the shared half-up cent rounding. A ticket can
only be sold for a published passenger service, between stops the service
actually calls at in that order, while formation seats remain.

Everything after the sale -- refunds, check-in, class changes -- lives
in :mod:`railora.ticket_changes`.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

from railora import inventory, network, records, stock, timetable, values
from railora.errors import ConflictError, StateError
from railora.records import insert_register
from railora.store import Store, utc_now_iso
from railora.values import (
    format_money,
    percent_of,
    require_choice,
    require_code,
    require_distinct_stations,
    require_int_range,
    require_text,
)

TRAVEL_CLASSES = ("standard", "first")


def zones_between(start: network.Station, end: network.Station) -> int:
    """Zones travelled: zone distance plus the zone you start in."""
    return abs(start.zone - end.zone) + 1


def leg_price_cents(
    fare: FareProduct, start: network.Station, end: network.Station, travel_class: str
) -> tuple[int, int]:
    """(zones, price) for one leg: the one pricing path quote/sell/change share."""
    zones = zones_between(start, end)
    return zones, fare.price_cents(zones, travel_class)


def stop_datetime(
    service: timetable.Service, station_code: str, *, arrival: bool
) -> datetime:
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

    def presentation_extra(self) -> values.Report:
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
    bucket_code: str | None = None

    @property
    def net_paid_cents(self) -> int:
        """What the passenger actually paid: price plus class adjustment."""
        return self.price_cents + self.class_change_cents

    presentation_drop_extra = (
        "refund_cents",
        "class_change_cents",
        "exchange_fee_cents",
    )

    def presentation_extra(self) -> values.Report:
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
    per_zone = require_int_range(
        per_zone_cents, field="per_zone_cents", minimum=0, maximum=1000000
    )
    percent = require_int_range(
        first_class_percent, field="first_class_percent", minimum=100, maximum=400
    )
    with store.mutation(actor) as who:
        if store.fetchone("SELECT id FROM fare_products WHERE code = ?", (fare_code,)):
            raise ConflictError(f"fare {fare_code} already exists", code="fare_exists")
        insert_register(
            store,
            who,
            "fare_products",
            ("fare.add", "fare_product", fare_code, fare_name),
            code=fare_code,
            name=fare_name,
            base_cents=base,
            per_zone_cents=per_zone,
            first_class_percent=percent,
            refundable=int(bool(refundable)),
        )
    return get_fare(store, fare_code)


get_fare = records.key_getter(
    "SELECT * FROM fare_products WHERE code = ?",
    _fare_from_row,
    "fare",
    prepare=lambda code: require_code(str(code), field="fare code"),
)


def list_fares(store: Store) -> list[FareProduct]:
    return store.query("SELECT * FROM fare_products ORDER BY code", (), _fare_from_row)


def quote(
    store: Store,
    fare_code: str,
    origin: str,
    destination: str,
    travel_class: str = "standard",
) -> values.Report:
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


get_ticket = records.reference_getter(
    _TICKET_SELECT + "WHERE t.reference = ?", _ticket_from_row, "ticket"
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
    published_service = timetable.get_service(store, service_code, service_date)
    require_published_passenger(published_service, action)
    return published_service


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


def leg_params(
    reference: str,
    service: timetable.Service,
    fare: FareProduct,
    start: network.Station,
    end: network.Station,
    travel_class: str,
    price_cents: int | None = None,
) -> tuple[object, ...]:
    """The shared leg columns every ticket-shaped insert binds first.

    Tickets, waitlist entries and group bookings all open with the
    same reference/service/fare/leg/class/price tuple; stating it
    once keeps the three inserts from drifting column by column.
    """
    leg = (reference, service.id, fare.id, start.code, end.code, travel_class)
    return leg if price_cents is None else (*leg, price_cents)


def seat_availability(store: Store, service: timetable.Service) -> values.Report:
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
    bucket_code: str | None = None,
) -> Ticket:
    chosen = require_choice(travel_class, TRAVEL_CLASSES, field="class")
    with store.mutation(actor) as who:
        service = published_passenger_service(
            store, service_code, service_date, "tickets"
        )
        fare, start, end, price = priced_leg(
            store, service, fare_code, origin, destination, chosen
        )
        # Inventory, when set for this class, is the seat control (it may
        # deliberately overbook the formation); otherwise formation seats.
        if not inventory.check_sale(store, service, chosen, bucket_code):
            ensure_seat_available(store, service)
        reference = records.new_reference(store, "tickets", "T")
        store.execute(
            "INSERT INTO tickets(reference, service_id, fare_id, origin_code, "
            "destination_code, travel_class, price_cents, status, sold_by, sold_at, "
            "bucket_code) VALUES (?, ?, ?, ?, ?, ?, ?, 'sold', ?, ?, ?)",
            (
                *leg_params(reference, service, fare, start, end, chosen, price),
                who,
                utc_now_iso(),
                bucket_code.strip().upper() if bucket_code else None,
            ),
        )
        store.audit(who, "ticket.sell", "ticket", reference, format_money(price))
    return get_ticket(store, reference)


def list_tickets(
    store: Store, service: timetable.Service, *, status: str | None = None
) -> list[Ticket]:
    return store.query(
        _TICKET_SELECT
        + "WHERE t.service_id = ? AND (? IS NULL OR t.status = ?) ORDER BY t.id",
        (service.id, status, status),
        _ticket_from_row,
    )
