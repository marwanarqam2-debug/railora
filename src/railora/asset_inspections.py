"""Track inspections, defect work orders and speed restrictions.

Recording an inspection restates the asset's condition grade as of
that day -- backdated inspections are refused so the register never
rewinds -- and a major or critical finding raises a work order in the
same transaction, due in thirty or seven days. A critical finding
also registers a safety hazard scoped to the asset's section or
station, with a dated safety action against it, so the finding is
visible to possession approval gating straight away. Work orders are
planned into possessions on the asset's own section (or one touching
its station) and completing one may renew the asset. Poor condition
or a serious finding can impose an expiring speed restriction below
line speed; lifting one takes a second person.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from railora import asset_restrictions, assets, possessions, records, safety, safety_actions, values
from railora.errors import ConflictError, StateError, ValidationError
from railora.store import Store, utc_now_iso

FINDING_SEVERITIES = ("none", "minor", "major", "critical")
WORK_ORDER_SEVERITIES = ("minor", "major", "critical")
WORK_ORDER_STATUSES = ("open", "planned", "completed", "cancelled")
_SERIOUS = ("major", "critical")
_DUE_DAYS = {"major": 30, "critical": 7}


@dataclass(frozen=True)
class AssetInspection(records.Record):
    id: int
    reference: str
    asset_code: str
    inspected_on: str
    inspector: str
    condition_grade: str
    severity: str
    findings: str
    recorded_by: str

    presentation_drop = ("id",)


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


_inspection_from_row = records.row_factory(AssetInspection)
_work_order_from_row = records.row_factory(WorkOrder)

get_inspection = records.reference_getter(
    "SELECT * FROM asset_inspections WHERE reference = ?",
    _inspection_from_row,
    "asset inspection",
)
get_work_order = records.reference_getter(
    "SELECT * FROM asset_work_orders WHERE reference = ?", _work_order_from_row, "work order"
)


def _raise_work_order(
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


def _critical_hazard(
    store: Store,
    who: str,
    asset: assets.Asset,
    *,
    findings: str,
    owner: str,
    inspected: date,
) -> tuple[str, str]:
    """Register the hazard and safety action a critical finding demands."""
    hazard = safety.register_hazard(
        store,
        who,
        title=f"Critical condition of {asset.code} ({asset.name})",
        category="level_crossing" if asset.kind == "level_crossing" else "infrastructure",
        scope="station" if asset.station_code else "section",
        station_code=asset.station_code,
        section_from=asset.section.split("-")[0] if asset.section else None,
        section_to=asset.section.split("-")[1] if asset.section else None,
        likelihood=4,
        severity=5,
        controls=findings,
        owner=owner,
        review_due_on=(inspected + timedelta(days=30)).isoformat(),
    )
    action = safety_actions.add_action(
        store,
        who,
        title=f"Make safe {asset.code}: {findings}"[:200],
        owner=owner,
        due_on=(inspected + timedelta(days=14)).isoformat(),
        hazard_reference=hazard.reference,
    )
    return hazard.reference, action.reference


def record_inspection(
    store: Store,
    actor: str | None,
    asset_code: str,
    *,
    inspected_on: str,
    inspector: str,
    condition_grade: str,
    severity: str = "none",
    findings: str = "",
    owner: str | None = None,
    restrict_kmh: int | None = None,
    restrict_days: int = 30,
    section_from: str | None = None,
    section_to: str | None = None,
) -> dict[str, object]:
    """Record an inspection and everything a serious finding triggers."""
    inspected = values.parse_date(inspected_on, field="inspected_on")
    examiner = values.require_text(inspector, field="inspector", max_length=80)
    grade = assets.require_condition(condition_grade)
    level = values.require_choice(severity, FINDING_SEVERITIES, field="severity")
    note = values.optional_text(findings, field="findings", max_length=1000)
    if level in _SERIOUS and not note:
        raise ValidationError(
            f"a {level} finding must say what was found", code="findings_required"
        )
    if restrict_kmh is not None and level not in _SERIOUS and grade not in ("poor", "critical"):
        raise ValidationError(
            "a speed restriction needs poor condition or a major/critical finding",
            code="restriction_unjustified",
        )
    span = values.int_range(restrict_days, "restrict_days", 1, 365)
    with store.mutation(actor) as who:
        asset = assets.live_asset(store, asset_code, "inspected")
        if inspected.isoformat() < asset.installed_on:
            raise ValidationError(
                f"asset {asset.code} was installed on {asset.installed_on}",
                code="inspection_before_install",
            )
        if asset.last_inspected_on and inspected.isoformat() < asset.last_inspected_on:
            raise ConflictError(
                f"asset {asset.code} was last inspected on {asset.last_inspected_on}; "
                "inspections are recorded in order",
                code="inspection_backdated",
            )
        reference = records.new_reference(store, "asset_inspections", "AI")
        inspection_id = store.insert_id(
            "INSERT INTO asset_inspections(reference, asset_code, inspected_on, inspector, "
            "condition_grade, severity, findings, recorded_by, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                reference,
                asset.code,
                inspected.isoformat(),
                examiner,
                grade,
                level,
                note,
                who,
                utc_now_iso(),
            ),
        )
        assets.set_condition(store, asset.code, grade)
        store.audit(
            who, "asset.inspect", "asset", asset.code, f"{reference} {grade} {level} by {examiner}"
        )
        hazard_reference = action_reference = None
        if level == "critical":
            hazard_reference, action_reference = _critical_hazard(
                store,
                who,
                asset,
                findings=note,
                owner=values.require_text(owner or examiner, field="owner", max_length=80),
                inspected=inspected,
            )
        work_order = None
        if level in _SERIOUS:
            work_order = _raise_work_order(
                store,
                who,
                asset,
                inspection_id=inspection_id,
                title=f"{level} finding on {asset.code}: {note}"[:200],
                severity=level,
                due_on=inspected + timedelta(days=_DUE_DAYS[level]),
                estimated_cost_cents=0,
                hazard_reference=hazard_reference,
            )
        restriction = None
        if restrict_kmh is not None:
            restriction = asset_restrictions.impose_on_section(
                store,
                who,
                asset,
                asset_restrictions.restriction_section(store, asset, section_from, section_to),
                inspection_id=inspection_id,
                limit_kmh=restrict_kmh,
                imposed=inspected,
                expires=inspected + timedelta(days=span),
                reason=note or f"{grade} condition of {asset.code}",
            )
    return {
        **get_inspection(store, reference).to_dict(),
        "work_order": work_order.reference if work_order else None,
        "hazard": hazard_reference,
        "safety_action": action_reference,
        "speed_restriction": restriction.reference if restriction else None,
    }


def list_inspections(
    store: Store, *, asset_code: str | None = None, severity: str | None = None
) -> list[AssetInspection]:
    asset_code = assets.asset_code_or_none(store, asset_code)
    level = values.choice_or_none(severity, FINDING_SEVERITIES, field="severity")
    return store.query(
        "SELECT * FROM asset_inspections WHERE (? IS NULL OR asset_code = ?) "
        "AND (? IS NULL OR severity = ?) ORDER BY inspected_on DESC, id DESC",
        records.nullable_params(asset_code, level),
        _inspection_from_row,
    )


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
        return _raise_work_order(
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
    return get_work_order(store, reference)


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
    completed = values.parse_date(on_date, field="on_date")
    remark = values.optional_text(note, field="note", max_length=1000)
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
    return get_work_order(store, reference)


def cancel_work_order(
    store: Store, actor: str | None, reference: str, *, note: str = ""
) -> WorkOrder:
    """Cancel an open or planned work order, keeping the record."""
    remark = values.optional_text(note, field="note", max_length=1000)
    with store.mutation(actor) as who:
        order = _live_order(store, reference, "cancelled")
        store.execute(
            "UPDATE asset_work_orders SET status = 'cancelled', completion_note = ? WHERE id = ?",
            (remark, order.id),
        )
        store.audit(who, "asset.work_order_cancel", "asset", order.asset_code, order.reference)
    return get_work_order(store, reference)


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
