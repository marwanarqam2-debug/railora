"""Post-booking consignment changes: delivery, amendment, repacking.

Split from :mod:`railora.freight` at the post-booking seam: booking,
capacity and the status ladder stay there, while everything that
changes a consignment after it exists -- delivery against proof of
receipt with demurrage frozen on the row, weight amendment before
loading, and split/merge repacking that conserves total weight and
price -- lives here. Every change appends its event row in the same
transaction, through the shared helpers freight exports for the purpose.
"""

from __future__ import annotations

import datetime

from railora import freight, timetable, values
from railora.errors import ConflictError, StateError, require_transition
from railora.store import Store


def demurrage_cents(
    weight_kg: int, service_date: str, delivered_on: datetime.date
) -> int:
    """Storage charge past the free days, per started day per tonne."""
    held_days = (delivered_on - datetime.date.fromisoformat(service_date)).days
    chargeable = max(0, held_days - freight.DEMURRAGE_FREE_DAYS)
    tonnes = (weight_kg + 999) // 1000
    return chargeable * tonnes * freight.DEMURRAGE_CENTS_PER_TONNE_DAY


def deliver_consignment(
    store: Store,
    actor: str | None,
    reference: str,
    *,
    received_by: str,
    proof: str,
    on_date: str | None = None,
    note: str = "",
) -> freight.Consignment:
    """Deliver an in-transit consignment against proof of receipt.

    The delivery date may not precede the service date. Demurrage for
    storage past the free days is computed here and frozen on the row;
    the event history carries the receiver and proof so the customer
    can be shown exactly who signed for the goods.
    """
    receiver = values.require_text(received_by, field="received_by", max_length=120)
    evidence = values.require_text(proof, field="proof", max_length=200)
    day = values.date_or_today(on_date, field="date")
    with store.mutation(actor) as who:
        consignment = freight.get_consignment(store, reference)
        require_transition(
            f"consignment {consignment.reference}",
            consignment.status,
            "delivered",
            freight.CONSIGNMENT_TRANSITIONS,
        )
        service = freight.service_in_state(
            store, consignment, freight.SERVICE_STATES["delivered"], "deliver freight"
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
        freight.record_event(
            store, consignment.id, "delivered", who, f"{detail} {note.strip()}".strip()
        )
        store.audit(
            who, "freight.delivered", "consignment", consignment.reference, detail
        )
    return freight.get_consignment(store, reference)


def amend_weight(
    store: Store, actor: str | None, reference: str, weight_kg: int, *, note: str = ""
) -> freight.Consignment:
    """Change the booked weight before loading, repricing at the same rate."""
    weight = values.require_int_range(
        weight_kg, field="weight_kg", minimum=1, maximum=200000
    )
    with store.mutation(actor) as who:
        consignment, service = _require_booked(
            store, reference, "amended", "consignment_not_amendable"
        )
        freight.require_capacity(
            store, service, weight, replacing_kg=consignment.weight_kg
        )
        price = weight * consignment.rate_cents_per_kg
        store.execute(
            "UPDATE consignments SET weight_kg = ?, price_cents = ? WHERE id = ?",
            (weight, price, consignment.id),
        )
        detail = f"{consignment.weight_kg}kg->{weight}kg"
        freight.record_event(
            store,
            consignment.id,
            "amended",
            who,
            f"{detail} {note.strip()}".strip(),
        )
        store.audit(who, "freight.amend", "consignment", consignment.reference, detail)
    return freight.get_consignment(store, reference)


def _require_booked(
    store: Store, reference: str, action: str, code: str = "consignment_not_booked"
) -> tuple[freight.Consignment, timetable.Service]:
    consignment = freight.get_consignment(store, reference)
    if consignment.status != "booked":
        raise StateError(
            f"only a booked consignment can be {action}; this one is {consignment.status}",
            code=code,
        )
    service = freight.service_in_state(
        store,
        consignment,
        ("draft", "published"),
        f"{action} freight",
        code="service_closed",
    )
    return consignment, service


def split_consignment(
    store: Store,
    actor: str | None,
    reference: str,
    split_weight_kg: int,
    *,
    note: str = "",
) -> values.Report:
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
        consignment, service = _require_booked(store, reference, "split")
        if split_weight >= consignment.weight_kg:
            raise ConflictError(
                f"split weight {split_weight} kg must leave some of the "
                f"{consignment.weight_kg} kg on {consignment.reference}",
                code="split_weight_too_large",
            )
        remaining = consignment.weight_kg - split_weight
        new_id, new_reference = freight.insert_consignment(
            store,
            service_id=service.id,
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
        freight.record_event(
            store, consignment.id, "amended", who, f"{detail} {note.strip()}".strip()
        )
        freight.record_event(
            store,
            new_id,
            "booked",
            who,
            f"split from {consignment.reference} {note.strip()}".strip(),
        )
        store.audit(who, "freight.split", "consignment", consignment.reference, detail)
    return {
        "original": freight.get_consignment(store, reference).to_dict(),
        "split": freight.get_consignment(store, new_reference).to_dict(),
    }


def merge_consignments(
    store: Store,
    actor: str | None,
    reference: str,
    other_reference: str,
    *,
    note: str = "",
) -> freight.Consignment:
    """Merge two booked consignments that are identical but for weight.

    Same service, leg, commodity and rate are required; anything else
    would silently reprice or reroute freight. The absorbed consignment
    is cancelled with the merge on its history, never deleted, and
    total booked weight is unchanged.
    """
    with store.mutation(actor) as who:
        consignment, _service = _require_booked(store, reference, "merged")
        other, _other_service = _require_booked(store, other_reference, "merged")
        if consignment.id == other.id:
            raise ConflictError(
                "a consignment cannot merge with itself", code="merge_with_self"
            )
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
        store.execute(
            "UPDATE consignments SET status = 'cancelled' WHERE id = ?", (other.id,)
        )
        detail = f"merged {other.weight_kg}kg from {other.reference}"
        freight.record_event(
            store, consignment.id, "amended", who, f"{detail} {note.strip()}".strip()
        )
        freight.record_event(
            store,
            other.id,
            "cancelled",
            who,
            f"merged into {consignment.reference} {note.strip()}".strip(),
        )
        store.audit(who, "freight.merge", "consignment", consignment.reference, detail)
    return freight.get_consignment(store, reference)
