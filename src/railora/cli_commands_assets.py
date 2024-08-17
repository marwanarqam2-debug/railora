"""Asset dispatch: register, inspection and restriction handlers.

Split from :mod:`railora.cli_commands_operations` at the asset seam,
following the depot and energy dispatch splits. Handlers remain one
expression each -- translation only.
"""

from __future__ import annotations

from railora import (
    asset_inspections,
    asset_reports,
    asset_restrictions,
    asset_work_orders,
    assets,
    cli_handlers,
)
from railora.cli_handlers import (
    Handler,
    call,
    listed,
    listed_kwargs,
    presented,
    register_kwargs,
    section_pair,
)
from railora.cli_handlers import dated as dated_arg
from railora.values import parse_money_cents

ASSET_COMMANDS: dict[str, Handler] = {
    "add": lambda a, s: assets.register_asset(
        s,
        a.actor,
        a.code,
        condition_grade=a.condition or "fair",
        expected_life_years=a.life_years,
        last_renewed_on=a.renewed_on,
        renewal_cost_cents=parse_money_cents(a.renewal_cost, field="renewal-cost"),
        **register_kwargs(a),
        **section_pair(a),
    ).to_dict(),
    "list": lambda a, s: [
        asset.dated_dict(dated_arg(a))
        for asset in assets.list_assets(
            s,
            kind=a.kind,
            status=a.status,
            condition_grade=a.condition,
            station_code=a.station,
            **section_pair(a),
        )
    ],
    "show": lambda a, s: asset_reports.asset_detail(
        s, a.code, on_date=str(dated_arg(a))
    ),
    "renew": lambda a, s: assets.renew_asset(
        s,
        a.actor,
        a.code,
        on_date=a.on_date,
        condition_grade=a.condition or "good",
        renewal_cost_cents=(
            parse_money_cents(a.renewal_cost, field="renewal-cost")
            if a.renewal_cost
            else None
        ),
    ).to_dict(),
    "retire": presented(assets.retire_asset, "actor", "code"),
    "inspect": lambda a, s: asset_inspections.record_inspection(
        s,
        a.actor,
        a.code,
        owner=a.owner,
        restrict_kmh=a.restrict_kmh,
        restrict_days=a.restrict_days or 30,
        **cli_handlers.inspection_kwargs(a),
        **section_pair(a),
    ),
    "inspections": listed_kwargs(
        asset_inspections.list_inspections, asset_code="asset", severity=None
    ),
    "work-add": lambda a, s: asset_work_orders.create_work_order(
        s,
        a.actor,
        a.code,
        title=a.title,
        severity=a.severity,
        due_on=a.due,
        estimated_cost_cents=parse_money_cents(a.estimate, field="estimate"),
        hazard_reference=a.hazard,
    ).to_dict(),
    "work-list": listed_kwargs(
        asset_work_orders.list_work_orders,
        asset_code="asset",
        status=None,
        possession_id="possession",
    ),
    "work-plan": presented(
        asset_work_orders.plan_work_order,
        "actor",
        "reference",
        possession_id="possession",
    ),
    "work-complete": lambda a, s: asset_work_orders.complete_work_order(
        s,
        a.actor,
        a.reference,
        on_date=a.on_date,
        note=a.note or "",
        renew=a.renew,
        condition_grade=a.condition,
    ).to_dict(),
    "work-cancel": lambda a, s: asset_work_orders.cancel_work_order(
        s, a.actor, a.reference, note=a.note or ""
    ).to_dict(),
    "restrict": lambda a, s: asset_restrictions.impose_restriction(
        s,
        a.actor,
        a.code,
        limit_kmh=a.limit_kmh,
        imposed_on=a.on_date,
        expires_on=a.expires,
        reason=a.reason,
        **section_pair(a),
    ).to_dict(),
    "restrictions": listed(
        lambda a, s: asset_restrictions.list_restrictions(
            s, status=a.status, on_date=a.on_date, **section_pair(a)
        )
    ),
    "restriction-lift": lambda a, s: asset_restrictions.lift_restriction(
        s, a.actor, a.reference, on_date=a.on_date, note=a.note or ""
    ).to_dict(),
    "speed": call(
        asset_restrictions.effective_speed_limit, "from_code", "to_code", on_date=None
    ),
    "inspection-plan": cli_handlers.horizon_plan(
        asset_reports.inspection_plan, default_days=30
    ),
    "renewal-plan": cli_handlers.horizon_plan(
        asset_reports.renewal_plan, default_days=1825
    ),
}
