"""Asset reporting: inspection plan, renewal planning, asset detail.

Risk is derived, never stored: condition grade weights most, then
being past expected life, an overdue inspection and open work
orders, so the renewal plan always ranks the asset an engineer would
worry about first. Renewal money is the register's own estimate in
cents, totalled for assets past life and for those expiring inside
the planning horizon, grouped by kind for budgeting.
"""

from __future__ import annotations

from datetime import date, timedelta

from railora import (
    asset_restrictions,
    asset_work_orders,
    assets,
    records,
    values,
)
from railora.store import Store


def _risk_score(asset: assets.Asset, on_day: date) -> int:
    score = assets.CONDITION_RISK[asset.condition_grade] * 10
    if asset.life_expires_on < on_day:
        score += 25
    elif asset.life_expires_on < on_day + timedelta(days=365):
        score += 10
    if asset.next_inspection_due_on < on_day:
        score += 15
    return score + min(asset.open_work_orders * 5, 20)


def _dated(asset: assets.Asset, on_day: date) -> dict[str, object]:
    return {**asset.dated_dict(on_day), "risk_score": _risk_score(asset, on_day)}


def inspection_plan(store: Store, *, on_date: str, horizon_days: int = 30) -> dict[str, object]:
    """Inspections overdue now and falling due inside the horizon."""
    plan_day = values.on_day(on_date)
    horizon = values.int_range(horizon_days, "horizon_days", 0, 3650)
    live = assets.list_assets(store, status="active")
    overdue = [a for a in live if a.next_inspection_due_on < plan_day]
    due_soon = [
        a
        for a in live
        if plan_day <= a.next_inspection_due_on <= plan_day + timedelta(days=horizon)
    ]
    overdue.sort(key=lambda a: a.next_inspection_due_on)
    due_soon.sort(key=lambda a: a.next_inspection_due_on)
    return {
        "on_date": plan_day.isoformat(),
        "horizon_days": horizon,
        "overdue": [_dated(a, plan_day) for a in overdue],
        "overdue_count": len(overdue),
        "due_soon": [_dated(a, plan_day) for a in due_soon],
        "due_soon_count": len(due_soon),
    }


def renewal_plan(store: Store, *, on_date: str, horizon_days: int = 1825) -> dict[str, object]:
    """Assets past life or expiring in the horizon, riskiest first."""
    day, horizon = values.on_day(on_date), values.int_range(horizon_days, "horizon_days", 0, 36500)
    cutoff = day + timedelta(days=horizon)
    live = assets.list_assets(store, status="active")
    past_life = [a for a in live if a.life_expires_on < day]
    expiring = [a for a in live if day <= a.life_expires_on <= cutoff]
    candidates = sorted(past_life + expiring, key=lambda a: -_risk_score(a, day))
    by_kind: dict[str, dict[str, int]] = {}
    for asset in candidates:
        bucket = by_kind.setdefault(asset.kind, {"assets": 0, "renewal_cost_cents": 0})
        bucket["assets"] += 1
        bucket["renewal_cost_cents"] += asset.renewal_cost_cents
    past_cost = sum(a.renewal_cost_cents for a in past_life)
    horizon_cost = sum(a.renewal_cost_cents for a in candidates)
    return {
        "on_date": day.isoformat(),
        "horizon_days": horizon,
        "past_life_count": len(past_life),
        "past_life_renewal_cost_cents": past_cost,
        "past_life_renewal_cost": values.format_money(past_cost),
        "candidate_count": len(candidates),
        "horizon_renewal_cost_cents": horizon_cost,
        "horizon_renewal_cost": values.format_money(horizon_cost),
        "by_kind": by_kind,
        "assets": [_dated(a, day) for a in candidates],
        "highest_risk": [
            _dated(a, day) for a in sorted(live, key=lambda a: -_risk_score(a, day))[:5]
        ],
    }


def asset_detail(store: Store, code: str, *, on_date: str) -> dict[str, object]:
    """One asset with its inspections, work orders and restrictions."""
    asset, day = assets.get_asset(store, code), values.on_day(on_date)
    orders = asset_work_orders.list_work_orders(store, asset_code=asset.code)
    restrictions = [
        row for row in asset_restrictions.list_restrictions(store) if row.asset_code == asset.code
    ]
    return {
        **_dated(asset, day),
        "inspections": records.dict_rows(
            store,
            "SELECT reference, inspected_on, inspector, condition_grade, severity, "
            "findings FROM asset_inspections WHERE asset_code = ? "
            "ORDER BY inspected_on DESC, id DESC LIMIT 10",
            (asset.code,),
        ),
        "open_work_orders_detail": [
            order.to_dict() for order in orders if order.status in ("open", "planned")
        ],
        "speed_restrictions": [row.to_dict() for row in restrictions],
        "restrictions_in_force": sum(1 for row in restrictions if row.in_force_on(day)),
    }
