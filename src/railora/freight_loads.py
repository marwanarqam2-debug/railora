"""Wagonload consolidation and billing delivered flows.

Flows sharing a corridor and planned day consolidate into a load up
to its capacity; dangerous-goods classes segregate inside a load --
existing freight carried only free-text commodity, so the hazard
class introduced with flows is what segregation keys on. Sealing
freezes membership, departing moves every member flow to in_transit
together. A delivered flow bills through the ordinary freight
invoice machinery at distance price plus handling plus dwell.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from railora import errors, freight_flows, invoicing, records, values
from railora.errors import ConflictError, StateError
from railora.freight_terminals import terminal_corridor
from railora.records import get_one
from railora.store import Store, utc_now_iso

LOAD_STATUSES = ("open", "sealed", "departed", "cancelled")
LOAD_TRANSITIONS: errors.Transitions = {
    "open": ("sealed", "cancelled"),
    "sealed": ("departed", "cancelled"),
    "departed": (),
    "cancelled": (),
}
# Pairs that may never share a wagonload, whichever order they arrive.
_SEGREGATED = frozenset(
    frozenset(pair)
    for pair in (
        ("explosive", "flammable"),
        ("explosive", "corrosive"),
        ("explosive", "toxic"),
        ("flammable", "corrosive"),
    )
)
WAGON_CAPACITY_KG = 60000


@dataclass(frozen=True)
class FreightLoad(records.Record):
    id: int
    reference: str
    origin_terminal: str
    destination_terminal: str
    planned_on: str
    capacity_kg: int
    status: str
    created_by: str
    flow_count: int = 0
    weight_kg: int = 0

    @property
    def wagons(self) -> int:
        return math.ceil(self.weight_kg / WAGON_CAPACITY_KG) if self.weight_kg else 0

    presentation_drop = ("id",)

    def presentation_extra(self) -> dict[str, object]:
        return {"wagons": self.wagons, "free_kg": self.capacity_kg - self.weight_kg}


_load_from_row = records.row_factory(FreightLoad)
_LOAD_SELECT = (
    "SELECT l.*, COUNT(f.id) AS flow_count, COALESCE(SUM(f.weight_kg), 0) AS weight_kg "
    "FROM freight_loads l LEFT JOIN freight_load_flows lf ON lf.load_id = l.id "
    "LEFT JOIN freight_flows f ON f.id = lf.flow_id "
)


def get_load(store: Store, reference: str) -> FreightLoad:
    return get_one(
        store,
        _LOAD_SELECT + "WHERE l.reference = ? GROUP BY l.id",
        values.normalise_reference(reference),
        _load_from_row,
        "freight load",
        "load_not_found",
    )


def list_loads(store: Store, *, status: str | None = None) -> list[FreightLoad]:
    wanted = values.choice_or_none(status, LOAD_STATUSES, field="status")
    return store.query(
        _LOAD_SELECT + "WHERE (? IS NULL OR l.status = ?) GROUP BY l.id ORDER BY l.id",
        (wanted, wanted),
        _load_from_row,
    )


def _load_of_flow(store: Store, flow_id: int) -> FreightLoad | None:
    membership = freight_flows.load_membership(store, flow_id)
    return get_load(store, str(membership["reference"])) if membership is not None else None


def create_load(
    store: Store,
    actor: str | None,
    origin_terminal: str,
    destination_terminal: str,
    *,
    planned_on: str,
    capacity_kg: int,
) -> FreightLoad:
    """Open a wagonload consolidation for one corridor and day."""
    capacity = values.int_range(capacity_kg, "capacity_kg", 1, 10000000)
    day = values.parse_date(planned_on, field="planned_on").isoformat()
    with store.mutation(actor) as who:
        origin, destination = terminal_corridor(store, origin_terminal, destination_terminal)
        reference = records.new_reference(store, "freight_loads", "LD")
        store.execute(
            "INSERT INTO freight_loads(reference, origin_terminal, destination_terminal, "
            "planned_on, capacity_kg, status, created_by, created_at) "
            "VALUES (?, ?, ?, ?, ?, 'open', ?, ?)",
            (reference, origin.code, destination.code, day, capacity, who, utc_now_iso()),
        )
        store.audit(
            who,
            "freight.load_create",
            "freight_load",
            reference,
            f"{origin.code}->{destination.code}",
        )
    return get_load(store, reference)


def add_flow_to_load(
    store: Store, actor: str | None, load_reference: str, flow_reference: str
) -> FreightLoad:
    """Consolidate a routed flow, respecting capacity and segregation."""
    with store.mutation(actor) as who:
        load = get_load(store, load_reference)
        if load.status != "open":
            raise StateError(
                f"only an open load takes flows; this one is {load.status}", code="load_not_open"
            )
        flow = freight_flows.get_flow(store, flow_reference)
        if flow.status != "routed":
            raise StateError(
                f"only a routed flow consolidates; this one is {flow.status}",
                code="flow_not_routed",
            )
        if (flow.origin_terminal, flow.destination_terminal, flow.planned_on) != (
            load.origin_terminal,
            load.destination_terminal,
            load.planned_on,
        ):
            raise ConflictError(
                f"flow {flow.reference} is not on load {load.reference}'s corridor and day",
                code="load_corridor_mismatch",
            )
        existing = _load_of_flow(store, flow.id)
        if existing is not None and existing.status != "cancelled":
            raise ConflictError(
                f"flow {flow.reference} is already in load {existing.reference}",
                code="flow_already_loaded",
            )
        if existing is not None:
            store.execute("DELETE FROM freight_load_flows WHERE flow_id = ?", (flow.id,))
        for member in store.fetchall(
            "SELECT f.hazard_class AS hazard_class FROM freight_load_flows lf "
            "JOIN freight_flows f ON f.id = lf.flow_id WHERE lf.load_id = ?",
            (load.id,),
        ):
            pair = frozenset((str(member["hazard_class"]), flow.hazard_class))
            if len(pair) == 2 and pair in _SEGREGATED:
                raise ConflictError(
                    f"{flow.hazard_class} freight segregates from "
                    f"{member['hazard_class']} freight in one load",
                    code="hazard_segregation",
                )
        if load.weight_kg + flow.weight_kg > load.capacity_kg:
            raise ConflictError(
                f"load {load.reference} holds {load.capacity_kg} kg, {load.weight_kg} kg "
                f"already consolidated; {flow.weight_kg} kg does not fit",
                code="load_capacity_exceeded",
            )
        store.execute(
            "INSERT INTO freight_load_flows(load_id, flow_id, added_by, added_at) "
            "VALUES (?, ?, ?, ?)",
            (load.id, flow.id, who, utc_now_iso()),
        )
        freight_flows.record_flow_event(store, flow.id, "consolidated", who, note=load.reference)
        store.audit(who, "freight.load_add", "freight_load", load.reference, flow.reference)
    return get_load(store, load_reference)


def transition_load(store: Store, actor: str | None, reference: str, target: str) -> FreightLoad:
    """Seal, depart or cancel a load; departing moves its flows."""
    wanted = values.require_choice(target, LOAD_STATUSES, field="status")
    with store.mutation(actor) as who:
        load = get_load(store, reference)
        errors.require_transition(f"load {load.reference}", load.status, wanted, LOAD_TRANSITIONS)
        if wanted == "sealed" and load.flow_count == 0:
            raise StateError("an empty load cannot be sealed", code="load_empty")
        store.execute("UPDATE freight_loads SET status = ? WHERE id = ?", (wanted, load.id))
        if wanted == "departed":
            for row in store.fetchall(
                "SELECT flow_id FROM freight_load_flows WHERE load_id = ?", (load.id,)
            ):
                flow_id = int(row["flow_id"])
                store.execute(
                    "UPDATE freight_flows SET status = 'in_transit' WHERE id = ? "
                    "AND status = 'routed'",
                    (flow_id,),
                )
                freight_flows.record_flow_event(
                    store, flow_id, "in_transit", who, note=f"load {load.reference}"
                )
        store.audit(who, f"freight.load_{wanted}", "freight_load", load.reference, wanted)
    return get_load(store, load.reference)


def load_detail(store: Store, reference: str) -> dict[str, object]:
    load = get_load(store, reference)
    members = records.dict_rows(
        store,
        "SELECT f.reference AS reference, f.commodity AS commodity, "
        "f.hazard_class AS hazard_class, f.weight_kg AS weight_kg, f.status AS status "
        "FROM freight_load_flows lf JOIN freight_flows f ON f.id = lf.flow_id "
        "WHERE lf.load_id = ? ORDER BY f.id",
        (load.id,),
    )
    return {**load.to_dict(), "flows": members}


def invoice_flow(store: Store, actor: str | None, reference: str) -> invoicing.FreightInvoice:
    """Draft an invoice for a delivered flow at its billable total."""
    with store.mutation(actor) as who:
        flow = freight_flows.get_flow(store, reference)
        if flow.status != "delivered":
            raise StateError(
                f"only a delivered flow can be invoiced; this one is {flow.status}",
                code="flow_not_delivered",
            )
        if flow.customer_code is None:
            raise ConflictError(
                f"flow {flow.reference} has no customer to bill", code="flow_no_customer"
            )
        invoiced_row = store.fetchone(
            "SELECT i.reference AS reference FROM freight_invoice_lines l "
            "JOIN freight_invoices i ON i.id = l.invoice_id "
            "WHERE l.flow_id = ? AND i.status <> 'void'",
            (flow.id,),
        )
        if invoiced_row is not None:
            raise ConflictError(
                f"flow {flow.reference} is already on invoice {invoiced_row['reference']}",
                code="flow_already_invoiced",
            )
        amount = flow.total_cents + freight_flows.dwell_cents(store, flow)
        invoice_id, invoice_reference = invoicing.draft_invoice(store, who, flow.customer_code)
        store.execute(
            "INSERT INTO freight_invoice_lines(invoice_id, flow_id, amount_cents, description) "
            "VALUES (?, ?, ?, ?)",
            (
                invoice_id,
                flow.id,
                amount,
                f"flow {flow.reference} {flow.commodity} {flow.origin_terminal}->"
                f"{flow.destination_terminal} {flow.weight_kg}kg {flow.distance_m / 1000:.1f}km",
            ),
        )
        store.audit(
            who,
            "freight.flow_invoice",
            "freight_invoice",
            invoice_reference,
            f"{flow.reference} {values.format_money(amount)}",
        )
    return invoicing.get_invoice(store, invoice_reference)
