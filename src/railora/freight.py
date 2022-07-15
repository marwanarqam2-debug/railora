"""Freight consignments booked onto freight services.

A consignment is priced by weight at a stated rate, and the total booked
weight on a service can never exceed the freight capacity of its formation
wagons. Consignments move booked -> loaded -> in_transit -> delivered, or
are cancelled before loading; every other jump is refused. Weight may be
amended while still booked, repricing and rechecking capacity. Every
booking, amendment and transition appends an event row in the same
transaction, so the history a customer is shown is the history that
actually happened, not a reconstruction from the current status.

Delivery needs proof: who received the goods and on what evidence, on a
stated date. Storage beyond two free days after the service date is
charged as demurrage per started day per tonne (rounded up), computed
at delivery and frozen on the consignment.
"""

from __future__ import annotations

import datetime
import json
import sqlite3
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
_TRANSITIONS: Transitions = {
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


_CONSIGNMENT_SELECT = (
    "SELECT c.*, s.code AS service_code, s.service_date AS service_date "
    "FROM consignments c JOIN services s ON s.id = c.service_id "
)


_from_row = records.row_factory(Consignment)


def get_consignment(store: Store, reference: str) -> Consignment:
    return get_one(
        store,
        _CONSIGNMENT_SELECT + "WHERE c.reference = ?",
        reference.strip().upper(),
        _from_row,
        "consignment",
    )


def booked_weight_kg(store: Store, service: timetable.Service) -> int:
    return store.scalar_int(
        "SELECT COALESCE(SUM(weight_kg), 0) AS total FROM consignments "
        "WHERE service_id = ? AND status IN (SELECT value FROM json_each(?))",
        (service.id, json.dumps(_ACTIVE)),
        "total",
    )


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


def _insert_consignment(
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
        _require_capacity(store, service, weight)
        price = weight * rate
        consignment_id, reference = _insert_consignment(
            store,
            service_id=service.id,
            origin_code=start.code,
            destination_code=end.code,
            commodity=goods,
            weight_kg=weight,
            rate_cents_per_kg=rate,
            booked_by=who,
        )
        _record_event(store, consignment_id, "booked", who)
        store.audit(who, "freight.book", "consignment", reference, values.format_money(price))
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
    wanted = values.require_choice(target, CONSIGNMENT_STATUSES, field="status")
    if wanted == "delivered":
        raise StateError(
            "delivery needs proof of receipt; use the deliver command",
            code="delivery_proof_required",
        )
    with store.mutation(actor) as who:
        consignment = get_consignment(store, reference)
        require_transition(
            f"consignment {consignment.reference}", consignment.status, wanted, _TRANSITIONS
        )
        service = timetable.service_of(store, consignment)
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


def demurrage_cents(weight_kg: int, service_date: str, delivered_on: datetime.date) -> int:
    """Storage charge past the free days, per started day per tonne."""
    held_days = (delivered_on - datetime.date.fromisoformat(service_date)).days
    chargeable = max(0, held_days - DEMURRAGE_FREE_DAYS)
    tonnes = (weight_kg + 999) // 1000
    return chargeable * tonnes * DEMURRAGE_CENTS_PER_TONNE_DAY


def deliver_consignment(
    store: Store,
    actor: str | None,
    reference: str,
    *,
    received_by: str,
    proof: str,
    on_date: str | None = None,
    note: str = "",
) -> Consignment:
    """Deliver an in-transit consignment against proof of receipt.

    The delivery date may not precede the service date. Demurrage for
    storage past the free days is computed here and frozen on the row;
    the event history carries the receiver and proof so the customer
    can be shown exactly who signed for the goods.
    """
    receiver = values.require_text(received_by, field="received_by", max_length=120)
    evidence = values.require_text(proof, field="proof", max_length=200)
    day = values.parse_date(on_date, field="date") if on_date else datetime.date.today()
    with store.mutation(actor) as who:
        consignment = get_consignment(store, reference)
        require_transition(
            f"consignment {consignment.reference}",
            consignment.status,
            "delivered",
            _TRANSITIONS,
        )
        service = timetable.service_of(store, consignment)
        if service.status not in _SERVICE_STATES["delivered"]:
            raise StateError(
                f"cannot deliver freight while service {service.code} is {service.status}",
                code="service_not_ready",
            )
        if day.isoformat() < service.service_date:
            raise ConflictError(
                f"delivery date {day} is before service date {service.service_date}",
                code="delivery_before_service",
            )
        charge = demurrage_cents(consignment.weight_kg, service.service_date, day)
        store.execute(
            "UPDATE consignments SET status = 'delivered', delivered_on = ?, "
            "delivered_to = ?, delivery_proof = ?, demurrage_cents = ? WHERE id = ?",
            (day.isoformat(), receiver, evidence, charge, consignment.id),
        )
        detail = f"received by {receiver}; proof {evidence}"
        if charge:
            detail += f"; demurrage {values.format_money(charge)}"
        _record_event(store, consignment.id, "delivered", who, f"{detail} {note.strip()}".strip())
        store.audit(who, "freight.delivered", "consignment", consignment.reference, detail)
    return get_consignment(store, reference)


def amend_weight(
    store: Store, actor: str | None, reference: str, weight_kg: int, *, note: str = ""
) -> Consignment:
    """Change the booked weight before loading, repricing at the same rate."""
    weight = values.require_int_range(weight_kg, field="weight_kg", minimum=1, maximum=200000)
    with store.mutation(actor) as who:
        consignment = _require_booked(store, reference, "amended", "consignment_not_amendable")
        service = timetable.service_of(store, consignment)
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


def _require_booked(
    store: Store, reference: str, action: str, code: str = "consignment_not_booked"
) -> Consignment:
    consignment = get_consignment(store, reference)
    if consignment.status != "booked":
        raise StateError(
            f"only a booked consignment can be {action}; this one is {consignment.status}",
            code=code,
        )
    service = timetable.service_of(store, consignment)
    if service.status not in ("draft", "published"):
        raise StateError(
            f"cannot {action} freight on a {service.status} service",
            code="service_closed",
        )
    return consignment


def split_consignment(
    store: Store, actor: str | None, reference: str, split_weight_kg: int, *, note: str = ""
) -> dict[str, object]:
    """Split a booked consignment into two, conserving weight and price.

    Both parts keep the original service, leg, commodity and rate, so
    total booked weight (and therefore formation load) is unchanged;
    each part reprices at the same rate and the two prices sum to the
    original exactly. Both histories record the split.
    """
    split_weight = values.require_int_range(
        split_weight_kg, field="weight_kg", minimum=1, maximum=200000
    )
    with store.mutation(actor) as who:
        consignment = _require_booked(store, reference, "split")
        if split_weight >= consignment.weight_kg:
            raise ConflictError(
                f"split weight {split_weight} kg must leave some of the "
                f"{consignment.weight_kg} kg on {consignment.reference}",
                code="split_weight_too_large",
            )
        remaining = consignment.weight_kg - split_weight
        new_id, new_reference = _insert_consignment(
            store,
            service_id=timetable.service_of(store, consignment).id,
            origin_code=consignment.origin_code,
            destination_code=consignment.destination_code,
            commodity=consignment.commodity,
            weight_kg=split_weight,
            rate_cents_per_kg=consignment.rate_cents_per_kg,
            booked_by=who,
        )
        store.execute(
            "UPDATE consignments SET weight_kg = ?, price_cents = ? WHERE id = ?",
            (remaining, remaining * consignment.rate_cents_per_kg, consignment.id),
        )
        detail = f"split {split_weight}kg to {new_reference}"
        _record_event(store, consignment.id, "amended", who, f"{detail} {note.strip()}".strip())
        _record_event(
            store,
            new_id,
            "booked",
            who,
            f"split from {consignment.reference} {note.strip()}".strip(),
        )
        store.audit(who, "freight.split", "consignment", consignment.reference, detail)
    return {
        "original": get_consignment(store, reference).to_dict(),
        "split": get_consignment(store, new_reference).to_dict(),
    }


def merge_consignments(
    store: Store, actor: str | None, reference: str, other_reference: str, *, note: str = ""
) -> Consignment:
    """Merge two booked consignments that are identical but for weight.

    Same service, leg, commodity and rate are required; anything else
    would silently reprice or reroute freight. The absorbed consignment
    is cancelled with the merge on its history, never deleted, and
    total booked weight is unchanged.
    """
    with store.mutation(actor) as who:
        consignment = _require_booked(store, reference, "merged")
        other = _require_booked(store, other_reference, "merged")
        if consignment.id == other.id:
            raise ConflictError("a consignment cannot merge with itself", code="merge_with_self")
        mismatches = [
            name
            for name, mine, theirs in (
                ("service", consignment.service_code, other.service_code),
                ("date", consignment.service_date, other.service_date),
                ("origin", consignment.origin_code, other.origin_code),
                ("destination", consignment.destination_code, other.destination_code),
                ("commodity", consignment.commodity, other.commodity),
                ("rate", consignment.rate_cents_per_kg, other.rate_cents_per_kg),
            )
            if mine != theirs
        ]
        if mismatches:
            raise ConflictError(
                f"consignments differ in {', '.join(mismatches)}; cannot merge",
                code="merge_mismatch",
            )
        weight = consignment.weight_kg + other.weight_kg
        store.execute(
            "UPDATE consignments SET weight_kg = ?, price_cents = ? WHERE id = ?",
            (weight, weight * consignment.rate_cents_per_kg, consignment.id),
        )
        store.execute("UPDATE consignments SET status = 'cancelled' WHERE id = ?", (other.id,))
        detail = f"merged {other.weight_kg}kg from {other.reference}"
        _record_event(store, consignment.id, "amended", who, f"{detail} {note.strip()}".strip())
        _record_event(
            store,
            other.id,
            "cancelled",
            who,
            f"merged into {consignment.reference} {note.strip()}".strip(),
        )
        store.audit(who, "freight.merge", "consignment", consignment.reference, detail)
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


_FREIGHT_REPORT_FIELDS = ("consignments", "weight_kg", "revenue_cents", "demurrage_cents")


def _report_group(row: sqlite3.Row) -> dict[str, object]:
    group = records.dict_factory(
        "commodity", "status", *_FREIGHT_REPORT_FIELDS, int_fields=_FREIGHT_REPORT_FIELDS
    )(row)
    group["revenue"] = values.format_money(records.as_int(group["revenue_cents"]))
    return group


def freight_report(store: Store, from_date: str, to_date: str) -> dict[str, object]:
    """Consignments, weight and revenue by commodity and status over a range.

    Revenue excludes cancelled consignments; weight is reported for every
    status so cancelled tonnage is visible rather than silently dropped.
    Attribution is the service date, matching the revenue-range report.
    """
    start, end = values.parse_date_range(from_date, to_date, max_days=366)
    groups = store.query(
        "SELECT c.commodity AS commodity, c.status AS status, COUNT(*) AS consignments, "
        "COALESCE(SUM(c.weight_kg), 0) AS weight_kg, "
        "COALESCE(SUM(CASE WHEN c.status = 'cancelled' THEN 0 ELSE c.price_cents END), 0) "
        "AS revenue_cents, "
        "COALESCE(SUM(c.demurrage_cents), 0) AS demurrage_cents "
        "FROM consignments c JOIN services s ON s.id = c.service_id "
        "WHERE s.service_date BETWEEN ? AND ? "
        "GROUP BY c.commodity, c.status ORDER BY c.commodity, c.status",
        (start.isoformat(), end.isoformat()),
        _report_group,
    )
    report = records.grouped_range_report(
        start,
        end,
        groups,
        ("consignments", "weight_kg", "revenue_cents", "demurrage_cents"),
    )
    report["revenue"] = values.format_money(records.as_int(report["revenue_cents"]))
    report["demurrage"] = values.format_money(records.as_int(report["demurrage_cents"]))
    return report


def list_consignments(
    store: Store, service: timetable.Service, *, status: str | None = None
) -> list[Consignment]:
    wanted = values.require_choice(status, CONSIGNMENT_STATUSES, field="status") if status else None
    return store.query(
        _CONSIGNMENT_SELECT
        + "WHERE c.service_id = ? AND (? IS NULL OR c.status = ?) ORDER BY c.id",
        (service.id, wanted, wanted),
        _from_row,
    )
