"""Structure command dispatch: register to health index."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from typing import Protocol

import railora.structure_analytics as analytics
import railora.structure_events as events
import railora.structure_export as exporter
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
    call,
    dated_report,
    dicts,
    glossary_handler,
    handbook_handler,
    listed_kwargs,
    presented,
    range_report,
    reference_handler,
)
from railora.values import date_or_today, parse_clock, parse_money_cents


class _Dated(Protocol):
    """A register record presenting itself as of a day."""

    def to_dict(self) -> dict[str, object]: ...

    def dated_dict(self, day: date) -> dict[str, object]: ...


def _dated_list(items: Sequence[_Dated], on_date: str | None) -> object:
    """Present a register as of a day when one is stated."""
    if not on_date:
        return dicts(items)
    day = date_or_today(on_date, field="on")
    return [item.dated_dict(day) for item in items]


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
    "check-unit": call(structures.check_unit, "code", "unit"),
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
    "inspections": listed_kwargs(
        inspections.list_inspections, structure_code="structure", regime=None, severity=None
    ),
    "inspection-show": presented(inspections.get_inspection, "reference"),
    "inspections-due": dated_report(inspections.inspection_due),
    "defect-report": presented(
        inspections.report_defect,
        "actor",
        "code",
        category=None,
        grade=None,
        description=None,
        reported_on="date",
        inspection_reference="inspection",
        possession_id="possession",
    ),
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
    "defect-show": presented(inspections.get_defect, "reference"),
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
    "works": listed_kwargs(
        inspections.list_works, structure_code="structure", status=None, kind=None
    ),
    "work-show": presented(inspections.get_work, "reference"),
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
    "system-show": presented(systems.get_system, "code", "system", "name"),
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
    "system-tests": listed_kwargs(systems.list_tests, structure_code="structure", result=None),
    "evacuation": call(systems.evacuation_readiness, "code", on_date=None),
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
    "strikes": listed_kwargs(
        events.list_strikes, structure_code="structure", status=None, damage=None
    ),
    "strike-show": presented(events.get_strike, "reference"),
    "strike-investigate": _strike_transition("investigating"),
    "strike-close": _strike_transition("closed"),
    "watch": presented(
        events.raise_watch,
        "actor",
        "code",
        kind=None,
        level=None,
        starts_on="starts",
        ends_on="ends",
        action=None,
        weather_reference="weather",
        river_level_mm=None,
        threshold_mm=None,
    ),
    "watches": listed_kwargs(
        events.list_watches, structure_code="structure", status=None, kind=None, on_date=None
    ),
    "watch-show": presented(events.get_watch, "reference"),
    "watch-stand-down": presented(events.stand_down_watch, "actor", "reference", on_date=None),
    "watch-board": dated_report(events.watch_board),
    "restrict": presented(
        restrictions.impose_restriction,
        "actor",
        "code",
        kind=None,
        imposed_on="imposed",
        expires_on="expires",
        reason=None,
        limit_kmh=None,
        max_axle_tenths_t=None,
        max_height_mm=None,
        defect_reference="defect",
    ),
    "restrictions": listed_kwargs(
        restrictions.list_restrictions,
        structure_code="structure",
        status=None,
        kind=None,
        section_from=None,
        section_to=None,
        on_date=None,
    ),
    "restriction-show": presented(restrictions.get_restriction, "reference"),
    "restriction-lift": lambda a, s: restrictions.lift_restriction(
        s, a.actor, a.reference, on_date=a.on_date, note=a.note or ""
    ).to_dict(),
    "limits": call(restrictions.effective_limits, "from_code", "to_code", on_date=None),
    "health-index": call(reports.health_index, "code", on_date=None),
    "health-register": call(reports.health_register, on_date=None),
    "plan": lambda a, s: reports.structure_plan(
        s, on_date=a.on_date, horizon_days=a.horizon_days or 365
    ),
    "report": range_report(reports.structure_report),
    "snapshot": call(reports.snapshot, on_date=None),
    "defect-ageing": call(analytics.defect_ageing, on_date=None),
    "examination-compliance": call(analytics.examination_compliance, on_date=None),
    "strike-profile": range_report(analytics.strike_profile),
    "restriction-burden": range_report(analytics.restriction_burden),
    "readiness-board": call(analytics.readiness_board, on_date=None),
    "watch-history": range_report(analytics.watch_history),
    "defect-recurrence": range_report(analytics.defect_recurrence),
    "works-variance": range_report(analytics.works_variance),
    "findings-trend": range_report(analytics.findings_trend),
    "system-reliability": range_report(analytics.system_reliability),
    "age-profile": call(analytics.age_profile, on_date=None),
    "restriction-audit": call(analytics.restriction_audit, on_date=None),
    "export-csv": lambda a, s: exporter.write_structure_csv(s, a.kind, a.path),
    "export-snapshot": lambda _a, s: exporter.structure_snapshot(s),
    "handbook": handbook_handler(handbook_module),
    "glossary": glossary_handler(glossary_module),
    "standards": reference_handler(
        standards_module.standard_search,
        standards_module.standard,
        standards_module.standards,
        "standard",
    ),
}
