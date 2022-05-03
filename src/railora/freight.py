"""Freight consignments booked onto freight services.

A consignment is priced by weight at a stated rate, and the total booked
weight on a service can never exceed the freight capacity of its formation
wagons. Consignments move booked -> loaded -> in_transit -> delivered, or
are cancelled before loading; every other jump is refused. Weight may be
amended while still booked, repricing and rechecking capacity. Every
booking, amendment and transition appends an event row in the same
transaction, so the history a customer is shown is the history that
actually happened, not a reconstruction from the current status.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass

from railora import records, stock, timetable
from railora.errors import (
    ConflictError,
    StateError,
    Transitions,
    ValidationError,
    require_transition,
)
from railora.store import Store, utc_now_iso
from railora.values import (
    format_money,
    parse_date,
    require_choice,
    require_int_range,
    require_text,
)

CONSIGNMENT_STATUSES = ("booked", "loaded", "in_transit", "delivered", "cancelled")
_TRANSITIONS: Transitions = {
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
        return records.to_dict(
            self,
            drop=("id", "rate_cents_per_kg"),
            extra={
                "rate_per_kg": format_money(self.rate_cents_per_kg),
                "price": format_money(self.price_cents),
            },
        )


@dataclass(frozen=True)
class ConsignmentEvent(records.Record):
    reference: str
    status: str
    actor: str
    note: str
    created_at: str


_CONSIGNMENT_SELECT = (
    "SELECT c.*, s.code AS service_code, s.service_date AS service_date "
    "FROM consignments c JOIN services s ON s.id = c.service_id "
)


def _from_row(row: sqlite3.Row) -> Consignment:
    return records.from_row(Consignment, row)


def get_consignment(store: Store, reference: str) -> Consignment:
    row = store.fetchone(
        _CONSIGNMENT_SELECT + "WHERE c.reference = ?", (reference.strip().upper(),)
    )
    row = records.require_found(
        row, f"consignment {reference} does not exist", "consignment_not_found"
    )
    return _from_row(row)


def booked_weight_kg(store: Store, service: timetable.Service) -> int:
    row = store.fetchone(
        "SELECT COALESCE(SUM(weight_kg), 0) AS total FROM consignments "
        "WHERE service_id = ? AND status IN (SELECT value FROM json_each(?))",
        (service.id, json.dumps(_ACTIVE)),
    )
    return int(row["total"]) if row else 0


def _require_capacity(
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


def _record_event(
    store: Store, consignment_id: int, status: str, actor: str, note: str = ""
) -> None:
    store.execute(
        "INSERT INTO consignment_events(consignment_id, status, actor, note, created_at) "
        "VALUES (?, ?, ?, ?, ?)",
        (consignment_id, status, actor, note, utc_now_iso()),
    )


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
    goods = require_text(commodity, field="commodity")
    weight = require_int_range(weight_kg, field="weight_kg", minimum=1, maximum=200000)
    rate = require_int_range(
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
        _require_capacity(store, service, weight)
        price = weight * rate
        reference = records.new_reference(store, "consignments", "F")
        consignment_id = store.insert_id(
            "INSERT INTO consignments(reference, service_id, origin_code, destination_code, "
            "commodity, weight_kg, rate_cents_per_kg, price_cents, status, booked_by, "
            "booked_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'booked', ?, ?)",
            (
                reference,
                service.id,
                start.code,
                end.code,
                goods,
                weight,
                rate,
                price,
                who,
                utc_now_iso(),
            ),
        )
        _record_event(store, consignment_id, "booked", who)
        store.audit(who, "freight.book", "consignment", reference, format_money(price))
    return get_consignment(store, reference)


# Which service statuses each consignment move may happen under. Loading
# onto a completed train or departing on a draft are operational nonsense
# the status ladder alone would happily allow.
_SERVICE_STATES: dict[str, tuple[str, ...]] = {
    "loaded": ("draft", "published"),
    "in_transit": ("published",),
    "delivered": ("published", "completed"),
    "cancelled": ("draft", "published"),
}


def transition_consignment(
    store: Store, actor: str | None, reference: str, target: str, *, note: str = ""
) -> Consignment:
    wanted = require_choice(target, CONSIGNMENT_STATUSES, field="status")
    with store.mutation(actor) as who:
        consignment = get_consignment(store, reference)
        require_transition(
            f"consignment {consignment.reference}", consignment.status, wanted, _TRANSITIONS
        )
        service = timetable.get_service(store, consignment.service_code, consignment.service_date)
        if service.status not in _SERVICE_STATES[wanted]:
            raise StateError(
                f"cannot move a consignment to {wanted} while service "
                f"{service.code} is {service.status}",
                code="service_not_ready",
            )
        store.execute("UPDATE consignments SET status = ? WHERE id = ?", (wanted, consignment.id))
        _record_event(store, consignment.id, wanted, who, note.strip())
        store.audit(
            who,
            f"freight.{wanted}",
            "consignment",
            consignment.reference,
            f"{consignment.status}->{wanted}",
        )
    return get_consignment(store, reference)


def amend_weight(
    store: Store, actor: str | None, reference: str, weight_kg: int, *, note: str = ""
) -> Consignment:
    """Change the booked weight before loading, repricing at the same rate."""
    weight = require_int_range(weight_kg, field="weight_kg", minimum=1, maximum=200000)
    with store.mutation(actor) as who:
        consignment = get_consignment(store, reference)
        if consignment.status != "booked":
            raise StateError(
                f"only a booked consignment can be amended; this one is {consignment.status}",
                code="consignment_not_amendable",
            )
        service = timetable.get_service(store, consignment.service_code, consignment.service_date)
        if service.status not in ("draft", "published"):
            raise StateError(
                f"cannot amend freight on a {service.status} service",
                code="service_closed",
            )
        _require_capacity(store, service, weight, replacing_kg=consignment.weight_kg)
        price = weight * consignment.rate_cents_per_kg
        store.execute(
            "UPDATE consignments SET weight_kg = ?, price_cents = ? WHERE id = ?",
            (weight, price, consignment.id),
        )
        detail = f"{consignment.weight_kg}kg->{weight}kg"
        _record_event(
            store,
            consignment.id,
            "amended",
            who,
            f"{detail} {note.strip()}".strip(),
        )
        store.audit(who, "freight.amend", "consignment", consignment.reference, detail)
    return get_consignment(store, reference)


def consignment_events(store: Store, reference: str) -> list[ConsignmentEvent]:
    consignment = get_consignment(store, reference)
    return store.query(
        "SELECT c.reference AS reference, e.status AS status, e.actor AS actor, "
        "e.note AS note, e.created_at AS created_at "
        "FROM consignment_events e JOIN consignments c ON c.id = e.consignment_id "
        "WHERE e.consignment_id = ? ORDER BY e.id",
        (consignment.id,),
        lambda row: records.from_row(ConsignmentEvent, row),
    )


def freight_report(store: Store, from_date: str, to_date: str) -> dict[str, object]:
    """Consignments, weight and revenue by commodity and status over a range.

    Revenue excludes cancelled consignments; weight is reported for every
    status so cancelled tonnage is visible rather than silently dropped.
    Attribution is the service date, matching the revenue-range report.
    """
    start = parse_date(from_date, field="from date")
    end = parse_date(to_date, field="to date")
    if end < start:
        raise ValidationError("to date must not be before from date")
    if (end - start).days > 366:
        raise ValidationError("report range must be at most 366 days")
    groups = store.query(
        "SELECT c.commodity AS commodity, c.status AS status, COUNT(*) AS consignments, "
        "COALESCE(SUM(c.weight_kg), 0) AS weight_kg, "
        "COALESCE(SUM(CASE WHEN c.status = 'cancelled' THEN 0 ELSE c.price_cents END), 0) "
        "AS revenue_cents "
        "FROM consignments c JOIN services s ON s.id = c.service_id "
        "WHERE s.service_date BETWEEN ? AND ? "
        "GROUP BY c.commodity, c.status ORDER BY c.commodity, c.status",
        (start.isoformat(), end.isoformat()),
        lambda row: {
            "commodity": row["commodity"],
            "status": row["status"],
            "consignments": int(row["consignments"]),
            "weight_kg": int(row["weight_kg"]),
            "revenue": format_money(int(row["revenue_cents"])),
            "revenue_cents": int(row["revenue_cents"]),
        },
    )
    return {
        "from": start.isoformat(),
        "to": end.isoformat(),
        "groups": groups,
        "consignments": sum(int(group["consignments"]) for group in groups),
        "weight_kg": sum(int(group["weight_kg"]) for group in groups),
        "revenue_cents": sum(int(group["revenue_cents"]) for group in groups),
        "revenue": format_money(sum(int(group["revenue_cents"]) for group in groups)),
    }


def list_consignments(
    store: Store, service_code: str, service_date: str, *, status: str | None = None
) -> list[Consignment]:
    service = timetable.get_service(store, service_code, service_date)
    wanted = require_choice(status, CONSIGNMENT_STATUSES, field="status") if status else None
    return store.query(
        _CONSIGNMENT_SELECT
        + "WHERE c.service_id = ? AND (? IS NULL OR c.status = ?) ORDER BY c.id",
        (service.id, wanted, wanted),
        _from_row,
    )
