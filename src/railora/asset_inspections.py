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

from railora import (
    asset_restrictions,
    asset_work_orders,
    assets,
    records,
    safety,
    safety_actions,
    values,
)
from railora.errors import ConflictError, ValidationError
from railora.store import Store, utc_now_iso

FINDING_SEVERITIES = ("none", "minor", "major", "critical")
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


_inspection_from_row = records.row_factory(AssetInspection)

get_inspection = records.reference_getter(
    "SELECT * FROM asset_inspections WHERE reference = ?",
    _inspection_from_row,
    "asset inspection",
)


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
            work_order = asset_work_orders.raise_work_order(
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
