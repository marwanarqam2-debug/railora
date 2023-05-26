"""Asset dispatch: register, inspection and restriction handlers.

Split from :mod:`railora.cli_commands_operations` at the asset seam,
following the depot and energy dispatch splits. Handlers remain one
expression each -- translation only.
"""

from __future__ import annotations

import argparse
from datetime import date

from railora import asset_inspections, asset_reports, asset_restrictions, assets
from railora.cli_handlers import Handler, listed
from railora.values import date_or_today, parse_money_cents


def _section_pair(args: argparse.Namespace) -> dict[str, object]:
    return {"section_from": args.section_from, "section_to": args.section_to}


def _dated(args: argparse.Namespace) -> date:
    return date_or_today(args.on_date, field="on")


ASSET_COMMANDS: dict[str, Handler] = {
    "add": lambda a, s: assets.register_asset(
        s,
        a.actor,
        a.code,
        kind=a.kind,
        name=a.name,
        station_code=a.station,
        condition_grade=a.condition or "fair",
        installed_on=a.installed,
        expected_life_years=a.life_years,
        last_renewed_on=a.renewed_on,
        renewal_cost_cents=parse_money_cents(a.renewal_cost, field="renewal-cost"),
        inspection_interval_days=a.interval_days,
        **_section_pair(a),  # type: ignore[arg-type]
    ).to_dict(),
    "list": lambda a, s: [
        asset.dated_dict(_dated(a))
        for asset in assets.list_assets(
            s,
            kind=a.kind,
            status=a.status,
            condition_grade=a.condition,
            station_code=a.station,
            **_section_pair(a),  # type: ignore[arg-type]
        )
    ],
    "show": lambda a, s: asset_reports.asset_detail(s, a.code, on_date=str(_dated(a))),
    "renew": lambda a, s: assets.renew_asset(
        s,
        a.actor,
        a.code,
        on_date=a.on_date,
        condition_grade=a.condition or "good",
        renewal_cost_cents=(
            parse_money_cents(a.renewal_cost, field="renewal-cost") if a.renewal_cost else None
        ),
    ).to_dict(),
    "retire": lambda a, s: assets.retire_asset(s, a.actor, a.code).to_dict(),
    "inspect": lambda a, s: asset_inspections.record_inspection(
        s,
        a.actor,
        a.code,
        inspected_on=a.on_date,
        inspector=a.inspector,
        condition_grade=a.condition,
        severity=a.severity or "none",
        findings=a.findings or "",
        owner=a.owner,
        restrict_kmh=a.restrict_kmh,
        restrict_days=a.restrict_days or 30,
        **_section_pair(a),  # type: ignore[arg-type]
    ),
    "inspections": listed(
        lambda a, s: asset_inspections.list_inspections(s, asset_code=a.asset, severity=a.severity)
    ),
    "work-add": lambda a, s: asset_inspections.create_work_order(
        s,
        a.actor,
        a.code,
        title=a.title,
        severity=a.severity,
        due_on=a.due,
        estimated_cost_cents=parse_money_cents(a.estimate, field="estimate"),
        hazard_reference=a.hazard,
    ).to_dict(),
    "work-list": listed(
        lambda a, s: asset_inspections.list_work_orders(
            s, asset_code=a.asset, status=a.status, possession_id=a.possession
        )
    ),
    "work-plan": lambda a, s: asset_inspections.plan_work_order(
        s, a.actor, a.reference, possession_id=a.possession
    ).to_dict(),
    "work-complete": lambda a, s: asset_inspections.complete_work_order(
        s,
        a.actor,
        a.reference,
        on_date=a.on_date,
        note=a.note or "",
        renew=a.renew,
        condition_grade=a.condition,
    ).to_dict(),
    "work-cancel": lambda a, s: asset_inspections.cancel_work_order(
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
        **_section_pair(a),  # type: ignore[arg-type]
    ).to_dict(),
    "restrictions": listed(
        lambda a, s: asset_restrictions.list_restrictions(
            s,
            status=a.status,
            on_date=a.on_date,
            **_section_pair(a),  # type: ignore[arg-type]
        )
    ),
    "restriction-lift": lambda a, s: asset_restrictions.lift_restriction(
        s, a.actor, a.reference, on_date=a.on_date, note=a.note or ""
    ).to_dict(),
    "speed": lambda a, s: asset_restrictions.effective_speed_limit(
        s, a.from_code, a.to_code, on_date=a.on_date
    ),
    "inspection-plan": lambda a, s: asset_reports.inspection_plan(
        s, on_date=a.on_date, horizon_days=a.horizon_days or 30
    ),
    "renewal-plan": lambda a, s: asset_reports.renewal_plan(
        s, on_date=a.on_date, horizon_days=a.horizon_days or 1825
    ),
}
