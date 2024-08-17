"""Crossing dispatch: register, event, risk, proposal and lineside handlers.

Split from :mod:`railora.cli_commands_operations` at the crossing
seam, following the signal dispatch split. Handlers remain one
expression each -- translation only.
"""

from __future__ import annotations

from railora import crossing_analytics as analytics
from railora import crossing_audit as audit_module
from railora import crossing_checklists as checklists_module
from railora import crossing_events as events
from railora import crossing_export as exporter
from railora import crossing_finance as finance_module
from railora import crossing_glossary as glossary_module
from railora import crossing_handbook as handbook_module
from railora import crossing_possessions as possession_context
from railora import crossing_proposals as proposals
from railora import crossing_reports as reports
from railora import crossing_risk as risk
from railora import crossing_signalling as signal_context
from railora import crossing_standards as standards
from railora import crossing_training as training_module
from railora import crossing_weather as weather_context
from railora import crossings, lineside
from railora.cli_handlers import (
    Handler,
    call,
    dated,
    glossary_handler,
    handbook_handler,
    horizon_plan,
    listed,
    listed_kwargs,
    presented,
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
        for crossing in crossings.list_crossings(
            s, crossing_kind=a.kind, crossing_status=a.status, **section_pair(a)
        )
    ],
    "show": call(events.crossing_history, "code"),
    "inspect": lambda a, s: crossings.inspect_crossing(
        s,
        a.actor,
        a.code,
        examined_on=a.on_date,
        examiner_name=a.inspector,
        grade=a.condition or "good",
        finding_severity=a.severity or "none",
        notes=a.findings or "",
    ),
    "degrade": presented(crossings.degrade_crossing, "actor", "code", reason=None),
    "restore": presented(crossings.restore_crossing, "actor", "code"),
    "close": presented(crossings.close_crossing, "actor", "code", reason=None),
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
    "events": listed_kwargs(
        events.list_events,
        event_crossing="crossing",
        event_kind="kind",
        event_status="status",
        event_severity="severity",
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
    "assessments": listed_kwargs(
        risk.list_assessments, assessed_crossing="crossing", band=None
    ),
    "assess-preview": call(
        risk.preview_assessment,
        "code",
        sight_distance_m=None,
        trains_per_day=None,
        road_vehicles_per_day=None,
        protection=None,
    ),
    "propose": lambda a, s: proposals.propose_crossing_change(
        s,
        a.actor,
        a.code,
        kind=a.kind,
        title=a.title,
        cost_cents=parse_money_cents(a.cost, field="cost"),
        annual_benefit_cents=parse_money_cents(
            a.annual_benefit, field="annual-benefit"
        ),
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
    "proposal-complete": presented(
        proposals.complete_proposal,
        "actor",
        "reference",
        barriers=None,
        lights=None,
        bells=None,
    ),
    "proposals": listed_kwargs(
        proposals.list_proposals,
        proposal_crossing="crossing",
        proposal_kind="kind",
        proposal_status="status",
    ),
    "lineside-inspect": lambda a, s: lineside.record_inspection(
        s,
        a.actor,
        a.section_from,
        a.section_to,
        inspection_kind=a.kind,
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
            inspection_kind=a.kind,
            remedial=a.remedial_status,
            inspection_crossing=a.crossing,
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
            report_kind=a.kind,
            report_status=a.status,
            report_crossing=a.crossing,
            **section_pair(a),
        )
    ),
    "trespass-hotspots": lambda a, s: lineside.trespass_hotspots(
        s, a.from_date, a.to_date, bucket_m=a.bucket_m or 1000
    ),
    "report": call(reports.crossing_report, "from_date", "to_date"),
    "inspection-plan": horizon_plan(reports.inspection_plan, default_days=30),
    "risk-register": call(reports.risk_register, "on_date"),
    "lineside-summary": call(reports.lineside_summary, "on_date"),
}

CROSSING_ANALYTICS_COMMANDS: dict[str, Handler] = {
    "monthly-trend": call(analytics.monthly_trend, "from_date", "to_date"),
    "misuse-profile": call(analytics.misuse_profile, "from_date", "to_date"),
    "kit-reliability": call(analytics.kit_reliability, "from_date", "to_date"),
    "proposal-pipeline": call(analytics.proposal_pipeline, "on_date"),
    "band-movement": call(analytics.band_movement),
    "remedial-ageing": call(analytics.remedial_ageing, "on_date"),
    "audit": call(audit_module.crossing_audit, "on_date"),
}


CROSSING_COMMANDS["export-csv"] = lambda a, s: exporter.write_crossing_csv(
    s, a.kind, a.path
)
CROSSING_COMMANDS["snapshot"] = lambda _a, s: exporter.crossing_snapshot(s)

CROSSING_CONTEXT_COMMANDS: dict[str, Handler] = {
    "weather-watch": call(weather_context.weather_crossing_watch, "on_date"),
    "weather-history": call(
        weather_context.crossing_weather_history, "code", "from_date", "to_date"
    ),
    "possession-impact": call(possession_context.possession_crossing_impact, "on_date"),
    "possession-history": call(
        possession_context.crossing_possession_history, "code", "from_date", "to_date"
    ),
}

CROSSING_REFERENCE_COMMANDS: dict[str, Handler] = {
    "protection-standard": lambda a, _s: (
        standards.protection_gap(a.fitted, a.traffic_moment, a.line_speed_kmh)
        if a.fitted
        else standards.recommended_protection(a.traffic_moment, a.line_speed_kmh)
    ),
    "fencing-standard": lambda a, _s: standards.fencing_standard(a.land_use),
    "vegetation-clearance": lambda a, _s: standards.vegetation_clearance(
        a.line_speed_kmh
    ),
    "surface-standard": lambda a, _s: standards.surface_standard(a.surface),
    "signage-standard": lambda a, _s: standards.signage_standard(a.protection),
    "pedestrian-standard": lambda a, _s: standards.pedestrian_standard(a.route_kind),
    "standards": lambda _a, _s: standards.standards_summary(),
    "handbook": handbook_handler(handbook_module),
    "glossary": glossary_handler(glossary_module),
    "training": lambda a, _s: (
        training_module.role_standard(a.role)
        if a.role
        else training_module.exercise_standard(a.exercise)
        if a.exercise
        else training_module.training_summary()
    ),
    "checklist": lambda a, _s: (
        checklists_module.checklist(a.kind)
        if a.kind
        else checklists_module.checklist_summary()
    ),
}

CROSSING_SIGNAL_COMMANDS: dict[str, Handler] = {
    "route-watch": call(signal_context.route_crossing_watch, "on_date"),
    "protecting-signals": call(signal_context.protecting_signals, "code"),
    "degraded-cover": call(signal_context.degraded_crossing_cover, "on_date"),
}

CROSSING_FINANCE_COMMANDS: dict[str, Handler] = {
    "portfolio": lambda a, s: finance_module.portfolio_ranking(
        s, discount_percent=a.discount_percent or 4, horizon_years=a.horizon_years or 30
    ),
    "proposal": lambda a, s: finance_module.proposal_finance_detail(
        s,
        a.reference,
        discount_percent=a.discount_percent or 4,
        horizon_years=a.horizon_years or 30,
    ),
    "closure-cost": lambda a, s: finance_module.closure_compensation_estimate(
        s,
        a.code,
        diversion_minutes=a.diversion_minutes,
        value_of_time_cents_per_hour=a.value_of_time_cents or 1500,
        years=a.years or 10,
    ),
}
