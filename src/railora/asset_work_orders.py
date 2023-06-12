"""Asset work orders: the work an inspection finding raises.

Split from :mod:`railora.asset_inspections` at the work-order seam:
inspections own findings, this module owns the orders they raise --
planned into a possession on the asset's own ground, completed
(optionally renewing the asset) or cancelled, never deleted.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from railora import assets, possessions, records, safety, values
from railora.errors import ConflictError, StateError
from railora.store import Store, utc_now_iso

WORK_ORDER_SEVERITIES = ("minor", "major", "critical")
WORK_ORDER_STATUSES = ("open", "planned", "completed", "cancelled")


@dataclass(frozen=True)
class WorkOrder(records.Record):
    id: int
    reference: str
    asset_code: str
    inspection_id: int | None
    title: str
    severity: str
    status: str
    possession_id: int | None
    hazard_reference: str | None
    due_on: str
    estimated_cost_cents: int
    created_by: str
    completed_on: str | None
    completed_by: str | None
    completion_note: str

    presentation_drop = ("id", "estimated_cost_cents")

    def presentation_extra(self) -> dict[str, object]:
        return records.money_presentation(estimated_cost=self.estimated_cost_cents)


_work_order_from_row = records.row_factory(WorkOrder)

get_work_order = records.reference_getter(
    "SELECT * FROM asset_work_orders WHERE reference = ?", _work_order_from_row, "work order"
)


def raise_work_order(
    store: Store,
    who: str,
    asset: assets.Asset,
    *,
    inspection_id: int | None,
    title: str,
    severity: str,
    due_on: date,
    estimated_cost_cents: int,
    hazard_reference: str | None,
) -> WorkOrder:
    reference = records.new_reference(store, "asset_work_orders", "WO")
    store.execute(
        "INSERT INTO asset_work_orders(reference, asset_code, inspection_id, title, "
        "severity, status, hazard_reference, due_on, estimated_cost_cents, "
        "created_by, created_at) VALUES (?, ?, ?, ?, ?, 'open', ?, ?, ?, ?, ?)",
        (
            reference,
            asset.code,
            inspection_id,
            title,
            severity,
            hazard_reference,
            due_on.isoformat(),
            estimated_cost_cents,
            who,
            utc_now_iso(),
        ),
    )
    store.audit(who, "asset.work_order_raise", "asset", asset.code, f"{reference} {severity}")
    return get_work_order(store, reference)


def create_work_order(
    store: Store,
    actor: str | None,
    asset_code: str,
    *,
    title: str,
    severity: str,
    due_on: str,
    estimated_cost_cents: int = 0,
    hazard_reference: str | None = None,
) -> WorkOrder:
    """Raise a work order by hand, outside an inspection finding."""
    heading = values.require_text(title, field="work order title", max_length=200)
    level = values.require_choice(severity, WORK_ORDER_SEVERITIES, field="severity")
    due = values.parse_date(due_on, field="due_on")
    estimate = values.int_range(estimated_cost_cents, "estimated_cost_cents", 0, 10**12)
    with store.mutation(actor) as who:
        asset = assets.live_asset(store, asset_code, "given new work orders")
        hazard = (
            safety.live_hazard(store, hazard_reference, "given new work orders").reference
            if hazard_reference
            else None
        )
        return raise_work_order(
            store,
            who,
            asset,
            inspection_id=None,
            title=heading,
            severity=level,
            due_on=due,
            estimated_cost_cents=estimate,
            hazard_reference=hazard,
        )


def _live_order(store: Store, reference: str, verb: str) -> WorkOrder:
    """A work order still open to planning, completion or cancellation."""
    order = get_work_order(store, reference)
    if order.status not in ("open", "planned"):
        raise StateError(
            f"work order {order.reference} is {order.status} and cannot be {verb}",
            code="work_order_state",
        )
    return order


def plan_work_order(
    store: Store, actor: str | None, reference: str, *, possession_id: int
) -> WorkOrder:
    """Plan a work order into a possession on the asset's own ground."""
    with store.mutation(actor) as who:
        order = _live_order(store, reference, "planned")
        asset = assets.get_asset(store, order.asset_code)
        possession = possessions.get_possession(store, possession_id)
        if possession.status in ("completed", "cancelled"):
            raise StateError(
                f"possession {possession.id} is {possession.status}; "
                "the work cannot be planned into it",
                code="possession_state",
            )
        on_section = asset.section_id == possession.section_id
        at_station = asset.station_code in (possession.from_code, possession.to_code)
        if not (on_section or at_station):
            raise ConflictError(
                f"possession {possession.id} closes {possession.from_code}-"
                f"{possession.to_code}, which is not where asset {asset.code} sits",
                code="work_order_possession_mismatch",
            )
        store.execute(
            "UPDATE asset_work_orders SET status = 'planned', possession_id = ? WHERE id = ?",
            (possession.id, order.id),
        )
        store.audit(
            who,
            "asset.work_order_plan",
            "asset",
            asset.code,
            f"{order.reference} into possession {possession.id}",
        )
    return get_work_order(store, order.reference)


def complete_work_order(
    store: Store,
    actor: str | None,
    reference: str,
    *,
    on_date: str,
    note: str = "",
    renew: bool = False,
    condition_grade: str | None = None,
) -> WorkOrder:
    """Complete a work order, optionally renewing the asset it fixed."""
    completed = values.on_day(on_date)
    remark = values.note_text(note, max_length=1000)
    grade = assets.require_condition(condition_grade) if condition_grade else None
    with store.mutation(actor) as who:
        order = _live_order(store, reference, "completed")
        store.execute(
            "UPDATE asset_work_orders SET status = 'completed', completed_on = ?, "
            "completed_by = ?, completion_note = ? WHERE id = ?",
            (completed.isoformat(), who, remark, order.id),
        )
        if renew:
            assets.renew_asset(
                store,
                who,
                order.asset_code,
                on_date=completed.isoformat(),
                condition_grade=grade or "good",
            )
        elif grade:
            assets.set_condition(store, order.asset_code, grade)
        store.audit(who, "asset.work_order_complete", "asset", order.asset_code, order.reference)
    return get_work_order(store, order.reference)


def cancel_work_order(
    store: Store, actor: str | None, reference: str, *, note: str = ""
) -> WorkOrder:
    """Cancel an open or planned work order, keeping the record."""
    remark = values.note_text(note, max_length=1000)
    with store.mutation(actor) as who:
        order = _live_order(store, reference, "cancelled")
        store.execute(
            "UPDATE asset_work_orders SET status = 'cancelled', completion_note = ? WHERE id = ?",
            (remark, order.id),
        )
        store.audit(who, "asset.work_order_cancel", "asset", order.asset_code, order.reference)
    return get_work_order(store, order.reference)


def list_work_orders(
    store: Store,
    *,
    asset_code: str | None = None,
    status: str | None = None,
    possession_id: int | None = None,
) -> list[WorkOrder]:
    asset_code = assets.asset_code_or_none(store, asset_code)
    wanted = values.choice_or_none(status, WORK_ORDER_STATUSES, field="status")
    return store.query(
        "SELECT * FROM asset_work_orders WHERE (? IS NULL OR asset_code = ?) "
        "AND (? IS NULL OR status = ?) AND (? IS NULL OR possession_id = ?) "
        "ORDER BY due_on, id",
        (
            *records.nullable_params(asset_code, wanted),
            possession_id,
            possession_id,
        ),
        _work_order_from_row,
    )
