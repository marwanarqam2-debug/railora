"""Crossing dispatch: register, event, risk, proposal and lineside handlers.

Split from :mod:`railora.cli_commands_operations` at the crossing
seam, following the signal dispatch split. Handlers remain one
expression each -- translation only.
"""

from __future__ import annotations

from railora import crossing_analytics as analytics
from railora import crossing_audit as audit_module
from railora import crossing_events as events
from railora import crossing_proposals as proposals
from railora import crossing_reports as reports
from railora import crossing_risk as risk
from railora import crossings, lineside
from railora.cli_handlers import (
    Handler,
    dated,
    horizon_plan,
    inspection_kwargs,
    listed,
    section_pair,
)
from railora.values import parse_clock, parse_money_cents

CROSSING_COMMANDS: dict[str, Handler] = {
    "add": lambda a, s: crossings.register_crossing(
        s,
        a.actor,
        a.code,
        name=a.name,
        section_from=a.section_from,
        section_to=a.section_to,
        position_m=a.position_m,
        installed_on=a.installed,
        kind=a.kind or "passive",
        barriers=a.barriers,
        lights=a.lights,
        bells=a.bells,
        road_name=a.road_name or "",
        road_speed_kmh=a.road_speed_kmh or 50,
        sight_distance_m=a.sight_distance_m or 0,
        trains_per_day=a.trains_per_day or 0,
        road_vehicles_per_day=a.road_vehicles_per_day or 0,
        asset_code=a.asset,
        inspection_interval_days=a.interval_days,
    ).to_dict(),
    "list": lambda a, s: [
        crossing.dated_dict(dated(a))
        for crossing in crossings.list_crossings(s, kind=a.kind, status=a.status, **section_pair(a))
    ],
    "show": lambda a, s: events.crossing_history(s, a.code),
    "inspect": lambda a, s: crossings.inspect_crossing(
        s, a.actor, a.code, **inspection_kwargs(a, condition_default="good")
    ),
    "degrade": lambda a, s: crossings.degrade_crossing(
        s, a.actor, a.code, reason=a.reason
    ).to_dict(),
    "restore": lambda a, s: crossings.restore_crossing(s, a.actor, a.code).to_dict(),
    "close": lambda a, s: crossings.close_crossing(s, a.actor, a.code, reason=a.reason).to_dict(),
    "event-record": lambda a, s: events.record_event(
        s,
        a.actor,
        a.code,
        kind=a.kind,
        severity=a.severity,
        occurred_on=a.on_date,
        occurred_min=parse_clock(a.at, field="at"),
        description=a.description,
        incident_id=a.incident,
        degraded_working=a.degraded_working or "",
    ).to_dict(),
    "event-clear": lambda a, s: events.clear_event(
        s,
        a.actor,
        a.reference,
        cleared_on=a.on_date,
        cleared_min=parse_clock(a.at, field="at"),
        note=a.note or "",
    ).to_dict(),
    "events": listed(
        lambda a, s: events.list_events(
            s,
            crossing_code=a.crossing,
            kind=a.kind,
            status=a.status,
            severity=a.severity,
        )
    ),
    "assess": lambda a, s: risk.assess_crossing(
        s,
        a.actor,
        a.code,
        assessed_on=a.on_date,
        assessor=a.assessor,
        sight_distance_m=a.sight_distance_m,
        trains_per_day=a.trains_per_day,
        train_speed_kmh=a.train_speed_kmh,
        road_speed_kmh=a.road_speed_kmh,
        road_vehicles_per_day=a.road_vehicles_per_day,
        recommendation=a.recommendation or "",
        next_review_on=a.next_review,
    ).to_dict(),
    "assessments": listed(
        lambda a, s: risk.list_assessments(s, crossing_code=a.crossing, risk_band_filter=a.band)
    ),
    "assess-preview": lambda a, s: risk.preview_assessment(
        s,
        a.code,
        sight_distance_m=a.sight_distance_m,
        trains_per_day=a.trains_per_day,
        road_vehicles_per_day=a.road_vehicles_per_day,
        protection=a.protection,
    ),
    "propose": lambda a, s: proposals.propose_crossing_change(
        s,
        a.actor,
        a.code,
        kind=a.kind,
        title=a.title,
        cost_cents=parse_money_cents(a.cost, field="cost"),
        annual_benefit_cents=parse_money_cents(a.annual_benefit, field="annual-benefit"),
        proposed_on=a.on_date,
    ).to_dict(),
    "proposal-decide": lambda a, s: proposals.decide_proposal(
        s,
        a.actor,
        a.reference,
        decision=a.decision,
        decided_on=a.on_date,
        note=a.note or "",
    ).to_dict(),
    "proposal-complete": lambda a, s: proposals.complete_proposal(
        s, a.actor, a.reference, barriers=a.barriers, lights=a.lights, bells=a.bells
    ).to_dict(),
    "proposals": listed(
        lambda a, s: proposals.list_proposals(
            s, crossing_code=a.crossing, kind=a.kind, status=a.status
        )
    ),
    "lineside-inspect": lambda a, s: lineside.record_inspection(
        s,
        a.actor,
        a.section_from,
        a.section_to,
        kind=a.kind,
        from_m=a.from_m,
        to_m=a.to_m,
        condition_grade=a.condition,
        inspected_on=a.on_date,
        inspector=a.inspector,
        side=a.side or "both",
        defects=a.defects or "",
        vegetation_height_cm=a.vegetation_height_cm,
        crossing_code=a.crossing,
        sighting_obstructed=a.sighting_obstructed,
        remedial_due_on=a.remedial_due,
    ).to_dict(),
    "lineside-remedial-done": lambda a, s: lineside.complete_remedial(
        s, a.actor, a.reference, done_on=a.on_date, note=a.note or ""
    ).to_dict(),
    "lineside-list": lambda a, s: [
        inspection.dated_dict(dated(a))
        for inspection in lineside.list_inspections(
            s,
            kind=a.kind,
            remedial_status=a.remedial_status,
            crossing_code=a.crossing,
            **section_pair(a),
        )
    ],
    "trespass-report": lambda a, s: lineside.report_trespass(
        s,
        a.actor,
        a.section_from,
        a.section_to,
        position_m=a.position_m,
        kind=a.kind,
        reported_on=a.on_date,
        reported_min=parse_clock(a.at, field="at"),
        description=a.description,
        crossing_code=a.crossing,
        incident_id=a.incident,
    ).to_dict(),
    "trespass-close": lambda a, s: lineside.close_trespass(
        s, a.actor, a.reference, closed_on=a.on_date, note=a.note or ""
    ).to_dict(),
    "trespass-list": listed(
        lambda a, s: lineside.list_trespass(
            s,
            kind=a.kind,
            status=a.status,
            crossing_code=a.crossing,
            **section_pair(a),
        )
    ),
    "trespass-hotspots": lambda a, s: lineside.trespass_hotspots(
        s, a.from_date, a.to_date, bucket_m=a.bucket_m or 1000
    ),
    "report": lambda a, s: reports.crossing_report(s, a.from_date, a.to_date),
    "inspection-plan": horizon_plan(reports.inspection_plan, default_days=30),
    "risk-register": lambda a, s: reports.risk_register(s, a.on_date),
    "lineside-summary": lambda a, s: reports.lineside_summary(s, a.on_date),
}

CROSSING_ANALYTICS_COMMANDS: dict[str, Handler] = {
    "monthly-trend": lambda a, s: analytics.monthly_trend(s, a.from_date, a.to_date),
    "misuse-profile": lambda a, s: analytics.misuse_profile(s, a.from_date, a.to_date),
    "kit-reliability": lambda a, s: analytics.kit_reliability(s, a.from_date, a.to_date),
    "proposal-pipeline": lambda a, s: analytics.proposal_pipeline(s, a.on_date),
    "band-movement": lambda _a, s: analytics.band_movement(s),
    "remedial-ageing": lambda a, s: analytics.remedial_ageing(s, a.on_date),
    "audit": lambda a, s: audit_module.crossing_audit(s, a.on_date),
}
