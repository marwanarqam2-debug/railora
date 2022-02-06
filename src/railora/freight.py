"""Freight consignments booked onto freight services.

A consignment is priced by weight at a stated rate, and the total booked
weight on a service can never exceed the freight capacity of its formation
wagons. Consignments move booked -> loaded -> in_transit -> delivered, or
are cancelled before loading; every other jump is refused.
"""

from __future__ import annotations

import secrets
import sqlite3
from dataclasses import dataclass

from railora import network, stock, timetable
from railora.errors import ConflictError, NotFoundError, StateError, require_actor
from railora.store import Store, utc_now_iso
from railora.values import format_money, require_choice, require_int_range, require_text

CONSIGNMENT_STATUSES = ("booked", "loaded", "in_transit", "delivered", "cancelled")
_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "booked": ("loaded", "cancelled"),
    "loaded": ("in_transit",),
    "in_transit": ("delivered",),
    "delivered": (),
    "cancelled": (),
}
_ACTIVE = ("booked", "loaded", "in_transit")


@dataclass(frozen=True)
class Consignment:
    id: int
    reference: str
    service_code: str
    service_date: str
    origin_code: str
    destination_code: str
    commodity: str
    weight_kg: int
    rate_cents_per_kg: int
    price_cents: int
    status: str

    def to_dict(self) -> dict[str, object]:
        return {
            "reference": self.reference,
            "service": self.service_code,
            "date": self.service_date,
            "origin": self.origin_code,
            "destination": self.destination_code,
            "commodity": self.commodity,
            "weight_kg": self.weight_kg,
            "rate_per_kg": format_money(self.rate_cents_per_kg),
            "price": format_money(self.price_cents),
            "price_cents": self.price_cents,
            "status": self.status,
        }


def _from_row(store: Store, row: sqlite3.Row) -> Consignment:
    service = store.fetchone(
        "SELECT code, service_date FROM services WHERE id = ?", (row["service_id"],)
    )
    assert service is not None
    return Consignment(
        id=row["id"], reference=row["reference"], service_code=service["code"],
        service_date=service["service_date"], origin_code=row["origin_code"],
        destination_code=row["destination_code"], commodity=row["commodity"],
        weight_kg=row["weight_kg"], rate_cents_per_kg=row["rate_cents_per_kg"],
        price_cents=row["price_cents"], status=row["status"],
    )


def get_consignment(store: Store, reference: str) -> Consignment:
    row = store.fetchone(
        "SELECT * FROM consignments WHERE reference = ?", (reference.strip().upper(),)
    )
    if row is None:
        raise NotFoundError(
            f"consignment {reference} does not exist", code="consignment_not_found"
        )
    return _from_row(store, row)


def booked_weight_kg(store: Store, service: timetable.Service) -> int:
    row = store.fetchone(
        "SELECT COALESCE(SUM(weight_kg), 0) AS total FROM consignments "
        "WHERE service_id = ? AND status IN ('booked', 'loaded', 'in_transit')",
        (service.id,),
    )
    return int(row["total"]) if row else 0


def book_consignment(
    store: Store,
    actor: str | None,
    service_code: str,
    service_date: str,
    origin: str,
    destination: str,
    *,
    commodity: str,
    weight_kg: int,
    rate_cents_per_kg: int,
) -> Consignment:
    who = require_actor(actor)
    goods = require_text(commodity, field="commodity")
    weight = require_int_range(weight_kg, field="weight_kg", minimum=1, maximum=200000)
    rate = require_int_range(
        rate_cents_per_kg, field="rate_cents_per_kg", minimum=0, maximum=100000
    )
    with store.transaction():
        service = timetable.get_service(store, service_code, service_date)
        if service.kind != "freight":
            raise ConflictError(
                f"service {service.code} is a {service.kind} service; no freight",
                code="not_freight_service",
            )
        if service.status not in ("draft", "published"):
            raise StateError(
                f"cannot book freight on a {service.status} service", code="service_closed"
            )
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
        capacity = stock.formation_capacity_kg(store, service)
        already = booked_weight_kg(store, service)
        if already + weight > capacity:
            raise ConflictError(
                f"formation capacity is {capacity} kg, {already} kg already booked; "
                f"{weight} kg does not fit",
                code="freight_capacity_exceeded",
            )
        price = weight * rate
        reference = "F" + secrets.token_hex(4).upper()
        while store.fetchone("SELECT id FROM consignments WHERE reference = ?", (reference,)):
            reference = "F" + secrets.token_hex(4).upper()
        store.execute(
            "INSERT INTO consignments(reference, service_id, origin_code, destination_code, "
            "commodity, weight_kg, rate_cents_per_kg, price_cents, status, booked_by, "
            "booked_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'booked', ?, ?)",
            (reference, service.id, start.code, end.code, goods, weight, rate, price, who,
             utc_now_iso()),
        )
        store.audit(who, "freight.book", "consignment", reference, format_money(price))
    return get_consignment(store, reference)


def transition_consignment(
    store: Store, actor: str | None, reference: str, target: str
) -> Consignment:
    who = require_actor(actor)
    wanted = require_choice(target, CONSIGNMENT_STATUSES, field="status")
    with store.transaction():
        consignment = get_consignment(store, reference)
        if wanted not in _TRANSITIONS[consignment.status]:
            raise StateError(
                f"consignment {consignment.reference} cannot go from "
                f"{consignment.status} to {wanted}",
                code="illegal_transition",
            )
        store.execute(
            "UPDATE consignments SET status = ? WHERE id = ?", (wanted, consignment.id)
        )
        store.audit(
            who, f"freight.{wanted}", "consignment", consignment.reference,
            f"{consignment.status}->{wanted}",
        )
    return get_consignment(store, reference)


def list_consignments(
    store: Store, service_code: str, service_date: str, *, status: str | None = None
) -> list[Consignment]:
    service = timetable.get_service(store, service_code, service_date)
    wanted = (
        require_choice(status, CONSIGNMENT_STATUSES, field="status") if status else None
    )
    rows = store.fetchall(
        "SELECT * FROM consignments WHERE service_id = ? AND (? IS NULL OR status = ?) "
        "ORDER BY id",
        (service.id, wanted, wanted),
    )
    return [_from_row(store, row) for row in rows]
