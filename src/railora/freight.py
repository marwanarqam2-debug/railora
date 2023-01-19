"""Freight consignments booked onto freight services.

A consignment is priced by weight at a stated rate, and the total booked
weight on a service can never exceed the freight capacity of its formation
wagons. Consignments move booked -> loaded -> in_transit -> delivered, or
are cancelled before loading; every other jump is refused. Weight may be
amended while still booked, repricing and rechecking capacity. Every
booking, amendment and transition appends an event row in the same
transaction, so the history a customer is shown is the history that
actually happened, not a reconstruction from the current status.

Post-booking changes -- delivery against proof (with demurrage),
weight amendment, splitting and merging -- live in
:mod:`railora.freight_changes`, split at that seam so this module
stays the booking and status-ladder core.
"""

from __future__ import annotations

import json
from dataclasses import dataclass

from railora import records, stock, timetable, values
from railora.errors import (
    ConflictError,
    StateError,
    Transitions,
    require_transition,
)
from railora.records import get_one
from railora.store import Store, utc_now_iso

CONSIGNMENT_STATUSES = ("booked", "loaded", "in_transit", "delivered", "cancelled")
CONSIGNMENT_TRANSITIONS: Transitions = {
    "booked": ("loaded", "cancelled"),
    "loaded": ("in_transit",),
    "in_transit": ("delivered",),
    "delivered": (),
    "cancelled": (),
}
_ACTIVE = ("booked", "loaded", "in_transit")
DEMURRAGE_FREE_DAYS = 2
DEMURRAGE_CENTS_PER_TONNE_DAY = 150


@dataclass(frozen=True)
class Consignment(records.Record):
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
    delivered_on: str | None = None
    delivered_to: str | None = None
    delivery_proof: str | None = None
    demurrage_cents: int = 0

    @property
    def total_cents(self) -> int:
        """Freight price plus any demurrage charged at delivery."""
        return self.price_cents + self.demurrage_cents

    presentation_drop = ("id", "rate_cents_per_kg", "demurrage_cents")

    def presentation_extra(self) -> dict[str, object]:
        return {
            "rate_per_kg": values.format_money(self.rate_cents_per_kg),
            "price": values.format_money(self.price_cents),
            "demurrage": values.format_money(self.demurrage_cents),
            "demurrage_cents": self.demurrage_cents,
            "total_cents": self.total_cents,
        }


@dataclass(frozen=True)
class ConsignmentEvent(records.Record):
    reference: str
    status: str
    actor: str
    note: str
    created_at: str


CONSIGNMENT_SELECT = (
    "SELECT c.*, s.code AS service_code, s.service_date AS service_date "
    "FROM consignments c JOIN services s ON s.id = c.service_id "
)


consignment_from_row = records.row_factory(Consignment)


def get_consignment(store: Store, reference: str) -> Consignment:
    return get_one(
        store,
        CONSIGNMENT_SELECT + "WHERE c.reference = ?",
        values.normalise_reference(reference),
        consignment_from_row,
        "consignment",
    )


def booked_weight_kg(store: Store, service: timetable.Service) -> int:
    return store.scalar_int(
        "SELECT COALESCE(SUM(weight_kg), 0) AS total FROM consignments "
        "WHERE service_id = ? AND status IN (SELECT value FROM json_each(?))",
        (service.id, json.dumps(_ACTIVE)),
        "total",
    )


def require_capacity(
    store: Store, service: timetable.Service, weight: int, *, replacing_kg: int = 0
) -> None:
    """Refuse a booking/amendment that would overload the formation.

    ``replacing_kg`` is the weight already counted for the consignment
    being amended, so growing one booking is judged on the new total,
    not on old-plus-new double-counted.
    """
    capacity = stock.formation_capacity_kg(store, service)
    already = booked_weight_kg(store, service) - replacing_kg
    if already + weight > capacity:
        raise ConflictError(
            f"formation capacity is {capacity} kg, {already} kg already booked; "
            f"{weight} kg does not fit",
            code="freight_capacity_exceeded",
        )


def record_event(
    store: Store, consignment_id: int, status: str, actor: str, note: str = ""
) -> None:
    store.execute(
        "INSERT INTO consignment_events(consignment_id, status, actor, note, created_at) "
        "VALUES (?, ?, ?, ?, ?)",
        (consignment_id, status, actor, note, utc_now_iso()),
    )


def insert_consignment(
    store: Store,
    *,
    service_id: int,
    origin_code: str,
    destination_code: str,
    commodity: str,
    weight_kg: int,
    rate_cents_per_kg: int,
    booked_by: str,
) -> tuple[int, str]:
    """Insert one booked consignment and mint its reference.

    Booking and splitting share this so a split-off part is a real
    consignment in every respect, not a second-class row.
    """
    reference = records.new_reference(store, "consignments", "F")
    consignment_id = store.insert_id(
        "INSERT INTO consignments(reference, service_id, origin_code, destination_code, "
        "commodity, weight_kg, rate_cents_per_kg, price_cents, status, booked_by, "
        "booked_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'booked', ?, ?)",
        (
            reference,
            service_id,
            origin_code,
            destination_code,
            commodity,
            weight_kg,
            rate_cents_per_kg,
            weight_kg * rate_cents_per_kg,
            booked_by,
            utc_now_iso(),
        ),
    )
    return consignment_id, reference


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
    goods = values.require_text(commodity, field="commodity")
    weight = values.require_int_range(weight_kg, field="weight_kg", minimum=1, maximum=200000)
    rate = values.require_int_range(
        rate_cents_per_kg, field="rate_cents_per_kg", minimum=0, maximum=100000
    )
    with store.mutation(actor) as who:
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
        start, end = timetable.require_served_leg(store, service, origin, destination)
        require_capacity(store, service, weight)
        price = weight * rate
        consignment_id, reference = insert_consignment(
            store,
            service_id=service.id,
            origin_code=start.code,
            destination_code=end.code,
            commodity=goods,
            weight_kg=weight,
            rate_cents_per_kg=rate,
            booked_by=who,
        )
        record_event(store, consignment_id, "booked", who)
        store.audit(who, "freight.book", "consignment", reference, values.format_money(price))
    return get_consignment(store, reference)


# Which service statuses each consignment move may happen under. Loading
# onto a completed train or departing on a draft are operational nonsense
# the status ladder alone would happily allow.
SERVICE_STATES: dict[str, tuple[str, ...]] = {
    "loaded": ("draft", "published"),
    "in_transit": ("published",),
    "delivered": ("published", "completed"),
    "cancelled": ("draft", "published"),
}


def service_in_state(
    store: Store,
    consignment: Consignment,
    states: tuple[str, ...],
    action: str,
    code: str = "service_not_ready",
) -> timetable.Service:
    """The consignment's service, refusing states the action cannot run in."""
    service = timetable.service_of(store, consignment)
    if service.status not in states:
        raise StateError(
            f"cannot {action} while service {service.code} is {service.status}", code=code
        )
    return service


def transition_consignment(
    store: Store, actor: str | None, reference: str, target: str, *, note: str = ""
) -> Consignment:
    wanted = values.require_choice(target, CONSIGNMENT_STATUSES, field="status")
    if wanted == "delivered":
        raise StateError(
            "delivery needs proof of receipt; use the deliver command",
            code="delivery_proof_required",
        )
    with store.mutation(actor) as who:
        consignment = get_consignment(store, reference)
        require_transition(
            f"consignment {consignment.reference}",
            consignment.status,
            wanted,
            CONSIGNMENT_TRANSITIONS,
        )
        service_in_state(
            store, consignment, SERVICE_STATES[wanted], f"move a consignment to {wanted}"
        )
        store.execute("UPDATE consignments SET status = ? WHERE id = ?", (wanted, consignment.id))
        record_event(store, consignment.id, wanted, who, note.strip())
        store.audit(
            who,
            f"freight.{wanted}",
            "consignment",
            consignment.reference,
            f"{consignment.status}->{wanted}",
        )
    return get_consignment(store, reference)
