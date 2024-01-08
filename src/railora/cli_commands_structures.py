"""Structure command dispatch: register to health index."""

from __future__ import annotations

import railora.structure_analytics as analytics
import railora.structure_events as events
import railora.structure_glossary as glossary_module
import railora.structure_handbook as handbook_module
import railora.structure_inspections as inspections
import railora.structure_reports as reports
import railora.structure_restrictions as restrictions
import railora.structure_standards as standards_module
import railora.structure_systems as systems
import railora.structures as structures
from railora.cli_handlers import (
    Handler,
    dated_report,
    dicts,
    glossary_handler,
    handbook_handler,
    listed,
    range_report,
    reference_handler,
)
from railora.values import date_or_today, parse_clock, parse_money_cents


def _dated_list(items: list[object], on_date: str | None) -> object:
    """Present a register as of a day when one is stated."""
    if not on_date:
        return dicts(items)  # type: ignore[arg-type]
    day = date_or_today(on_date, field="on")
    return [item.dated_dict(day) for item in items]  # type: ignore[attr-defined]


def _defect_transition(target: str) -> Handler:
    return lambda a, s: inspections.transition_defect(
        s,
        a.actor,
        a.reference,
        target,
        on_date=a.on_date,
        note=a.note or "",
        possession_id=a.possession,
    ).to_dict()


def _work_transition(target: str) -> Handler:
    return lambda a, s: inspections.transition_work(s, a.actor, a.reference, target).to_dict()


def _strike_transition(target: str) -> Handler:
    return lambda a, s: events.transition_strike(s, a.actor, a.reference, target).to_dict()


STRUCTURE_COMMANDS: dict[str, Handler] = {
    "add": lambda a, s: structures.register_structure(
        s,
        a.actor,
        a.code,
        kind=a.kind,
        name=a.name,
        section_from=a.section_from or "",
        section_to=a.section_to or "",
        chainage_m=a.chainage_m,
        length_m=a.length_m,
        max_axle_tenths_t=a.max_axle_tenths_t,
        span_m=a.span_m,
        height_m=a.height_m,
        clearance_mm=a.clearance_mm,
        width_mm=a.width_mm,
        gauge_mm=a.gauge_mm or 1435,
        built_on=a.built,
        condition_grade=a.condition or "fair",
        asset_code=a.asset,
        watercourse=a.watercourse or "",
    ).to_dict(),
    "list": lambda a, s: _dated_list(
        structures.list_structures(
            s,
            kind=a.kind,
            status=a.status,
            condition_grade=a.condition,
            section_from=a.section_from,
            section_to=a.section_to,
            on_date=a.on_date,
        ),
        a.on_date,
    ),
    "show": lambda a, s: (
        structures.get_structure(s, a.code).dated_dict(date_or_today(a.on_date, field="on"))
        if a.on_date
        else structures.get_structure(s, a.code).to_dict()
    ),
    "status": lambda a, s: structures.set_structure_status(
        s, a.actor, a.code, a.status, reason=a.reason or ""
    ).to_dict(),
    "check-unit": lambda a, s: structures.check_unit(s, a.code, a.unit),
    "inspect": lambda a, s: inspections.record_inspection(
        s,
        a.actor,
        a.code,
        regime=a.regime,
        inspected_on=a.date,
        inspector=a.inspector,
        condition_grade=a.condition,
        severity=a.severity or "none",
        findings=a.findings or "",
        asset_inspection_reference=a.asset_inspection,
        defect_category=a.defect_category,
        defect_grade=a.defect_grade,
    ).to_dict(),
    "inspections": listed(
        lambda a, s: inspections.list_inspections(
            s, structure_code=a.structure, regime=a.regime, severity=a.severity
        )
    ),
    "inspection-show": lambda a, s: inspections.get_inspection(s, a.reference).to_dict(),
    "inspections-due": dated_report(inspections.inspection_due),
    "defect-report": lambda a, s: inspections.report_defect(
        s,
        a.actor,
        a.code,
        category=a.category,
        grade=a.grade,
        description=a.description,
        reported_on=a.date,
        inspection_reference=a.inspection,
        possession_id=a.possession,
    ).to_dict(),
    "defects": lambda a, s: _dated_list(
        inspections.list_defects(
            s,
            structure_code=a.structure,
            status=a.status,
            category=a.category,
            on_date=a.on_date,
        ),
        a.on_date,
    ),
    "defect-show": lambda a, s: inspections.get_defect(s, a.reference).to_dict(),
    "defect-monitor": _defect_transition("monitoring"),
    "defect-planned": _defect_transition("remedial_planned"),
    "defect-reopen": _defect_transition("open"),
    "defect-close": _defect_transition("closed"),
    "work-plan": lambda a, s: inspections.plan_work(
        s,
        a.actor,
        a.code,
        kind=a.kind,
        title=a.title,
        planned_on=a.date,
        defect_reference=a.defect,
        possession_id=a.possession,
        estimated_cents=(parse_money_cents(a.estimate, field="estimate") if a.estimate else 0),
        contractor=a.contractor or "",
    ).to_dict(),
    "works": listed(
        lambda a, s: inspections.list_works(
            s, structure_code=a.structure, status=a.status, kind=a.kind
        )
    ),
    "work-show": lambda a, s: inspections.get_work(s, a.reference).to_dict(),
    "work-approve": _work_transition("approved"),
    "work-start": _work_transition("in_progress"),
    "work-cancel": _work_transition("cancelled"),
    "work-complete": lambda a, s: inspections.transition_work(
        s,
        a.actor,
        a.reference,
        "completed",
        on_date=a.on_date,
        actual_cents=parse_money_cents(a.actual, field="actual"),
        close_defect=a.close_defect,
    ).to_dict(),
    "system-add": lambda a, s: systems.register_system(
        s,
        a.actor,
        a.code,
        system=a.system,
        name=a.name,
        installed_on=a.installed,
        test_interval_days=a.interval_days,
        spacing_m=a.spacing_m,
        capacity_note=a.capacity_note or "",
    ).to_dict(),
    "systems": lambda a, s: _dated_list(
        systems.list_systems(s, structure_code=a.structure, system=a.system, status=a.status),
        a.on_date,
    ),
    "system-show": lambda a, s: systems.get_system(s, a.code, a.system, a.name).to_dict(),
    "system-status": lambda a, s: systems.set_system_status(
        s, a.actor, a.code, a.system, a.name, a.status, reason=a.reason or ""
    ).to_dict(),
    "system-test": lambda a, s: systems.record_test(
        s,
        a.actor,
        a.code,
        system=a.system,
        name=a.name,
        tested_on=a.date,
        tester=a.tester,
        result=a.result,
        measured_value=a.measured_value,
        measured_unit=a.measured_unit or "",
        findings=a.findings or "",
    ).to_dict(),
    "system-tests": listed(
        lambda a, s: systems.list_tests(s, structure_code=a.structure, result=a.result)
    ),
    "evacuation": lambda a, s: systems.evacuation_readiness(s, a.code, on_date=a.on_date),
    "strike": lambda a, s: events.record_strike(
        s,
        a.actor,
        a.code,
        occurred_on=a.date,
        occurred_min=parse_clock(a.at, field="at"),
        vehicle_kind=a.vehicle,
        vehicle_height_mm=a.vehicle_height_mm,
        damage=a.damage,
        incident_id=a.incident,
        crossing_code=a.crossing,
        road_closed=a.road_closed,
        delay_min=a.delay_min or 0,
        description=a.description or "",
    ).to_dict(),
    "strikes": listed(
        lambda a, s: events.list_strikes(
            s, structure_code=a.structure, status=a.status, damage=a.damage
        )
    ),
    "strike-show": lambda a, s: events.get_strike(s, a.reference).to_dict(),
    "strike-investigate": _strike_transition("investigating"),
    "strike-close": _strike_transition("closed"),
    "watch": lambda a, s: events.raise_watch(
        s,
        a.actor,
        a.code,
        kind=a.kind,
        level=a.level,
        starts_on=a.starts,
        ends_on=a.ends,
        action=a.action,
        weather_reference=a.weather,
        river_level_mm=a.river_level_mm,
        threshold_mm=a.threshold_mm,
    ).to_dict(),
    "watches": listed(
        lambda a, s: events.list_watches(
            s, structure_code=a.structure, status=a.status, kind=a.kind, on_date=a.on_date
        )
    ),
    "watch-show": lambda a, s: events.get_watch(s, a.reference).to_dict(),
    "watch-stand-down": lambda a, s: events.stand_down_watch(
        s, a.actor, a.reference, on_date=a.on_date
    ).to_dict(),
    "watch-board": dated_report(events.watch_board),
    "restrict": lambda a, s: restrictions.impose_restriction(
        s,
        a.actor,
        a.code,
        kind=a.kind,
        imposed_on=a.imposed,
        expires_on=a.expires,
        reason=a.reason,
        limit_kmh=a.limit_kmh,
        max_axle_tenths_t=a.max_axle_tenths_t,
        max_height_mm=a.max_height_mm,
        defect_reference=a.defect,
    ).to_dict(),
    "restrictions": listed(
        lambda a, s: restrictions.list_restrictions(
            s,
            structure_code=a.structure,
            status=a.status,
            kind=a.kind,
            section_from=a.section_from,
            section_to=a.section_to,
            on_date=a.on_date,
        )
    ),
    "restriction-show": lambda a, s: restrictions.get_restriction(s, a.reference).to_dict(),
    "restriction-lift": lambda a, s: restrictions.lift_restriction(
        s, a.actor, a.reference, on_date=a.on_date, note=a.note or ""
    ).to_dict(),
    "limits": lambda a, s: restrictions.effective_limits(
        s, a.from_code, a.to_code, on_date=a.on_date
    ),
    "health-index": lambda a, s: reports.health_index(s, a.code, on_date=a.on_date),
    "health-register": lambda a, s: reports.health_register(s, on_date=a.on_date),
    "plan": lambda a, s: reports.structure_plan(
        s, on_date=a.on_date, horizon_days=a.horizon_days or 365
    ),
    "report": range_report(reports.structure_report),
    "snapshot": lambda a, s: reports.snapshot(s, on_date=a.on_date),
    "defect-ageing": lambda a, s: analytics.defect_ageing(s, on_date=a.on_date),
    "examination-compliance": lambda a, s: analytics.examination_compliance(s, on_date=a.on_date),
    "strike-profile": range_report(analytics.strike_profile),
    "restriction-burden": range_report(analytics.restriction_burden),
    "readiness-board": lambda a, s: analytics.readiness_board(s, on_date=a.on_date),
    "watch-history": range_report(analytics.watch_history),
    "handbook": handbook_handler(handbook_module),
    "glossary": glossary_handler(glossary_module),
    "standards": reference_handler(
        standards_module.standard_search,
        standards_module.standard,
        standards_module.standards,
        "standard",
    ),
}
