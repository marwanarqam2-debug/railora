"""Power command dispatch: feeders to handbook."""

from __future__ import annotations

from typing import TYPE_CHECKING

import railora.electrification as electrification
import railora.power_capacity as capacity
import railora.power_compatibility as compatibility
import railora.power_events as events
import railora.power_feeders as feeders
import railora.power_permits as permits
import railora.power_reference as reference
import railora.power_reports as reports
from railora import cli_handlers as handlers
from railora.values import date_or_today, parse_clock

if TYPE_CHECKING:
    import argparse


def _moment_kwargs(args: argparse.Namespace) -> dict[str, object]:
    """The --on/--at pair permit and event transitions share."""
    return {
        "on_date": getattr(args, "on_date", None),
        "at_min": parse_clock(args.at, field="at") if getattr(args, "at", None) else None,
    }


def _permit_transition(target: str) -> handlers.Handler:
    return lambda args, store: permits.transition_permit(
        store,
        args.actor,
        args.reference,
        target,
        earth_points=getattr(args, "earth_points", None) or 0,
        **_moment_kwargs(args),  # type: ignore[arg-type]
    ).to_dict()


def _event_transition(target: str) -> handlers.Handler:
    return lambda args, store: events.transition_event(
        store,
        args.actor,
        args.reference,
        target,
        **_moment_kwargs(args),  # type: ignore[arg-type]
    ).to_dict()


POWER_COMMANDS: dict[str, handlers.Handler] = {
    "feeder-add": lambda args, store: feeders.register_feeder(
        store,
        args.actor,
        args.code,
        name=args.name,
        station_code=args.station,
        supply_voltage_v=args.voltage_v,
        capacity_kw=args.capacity_kw,
        firm_capacity_kw=args.firm_kw,
        condition_grade=args.condition or "fair",
        commissioned_on=args.commissioned,
    ).to_dict(),
    "feeders": handlers.listed_kwargs(
        feeders.list_feeders, status=None, condition_grade="condition", station_code="station"
    ),
    "feeder-show": handlers.presented(feeders.get_feeder, "code"),
    "feeder-status": lambda args, store: feeders.set_feeder_status(
        store, args.actor, args.code, args.status, reason=args.reason or ""
    ).to_dict(),
    "section-add": lambda args, store: electrification.register_electrical(
        store,
        args.actor,
        args.code,
        kind=args.kind,
        name=args.name,
        section_from=args.section_from or "",
        section_to=args.section_to or "",
        start_chainage_m=args.start_m,
        end_chainage_m=args.end_m,
        feeder_code=args.feeder,
        voltage_v=args.voltage_v or 0,
        max_current_a=args.max_current_a or 0,
        contact_height_mm=args.contact_height_mm,
        condition_grade=args.condition or "fair",
        asset_code=args.asset,
    ).to_dict(),
    "sections": lambda args, store: handlers.dated_list(
        electrification.list_electrical(
            store,
            kind=args.kind,
            status=args.status,
            feeder_code=args.feeder,
            section_from=args.section_from,
            section_to=args.section_to,
            on_date=args.on_date,
        ),
        args.on_date,
    ),
    "section-show": lambda args, store: (
        electrification.get_electrical(store, args.code).dated_dict(
            date_or_today(args.on_date, field="on")
        )
        if args.on_date
        else electrification.get_electrical(store, args.code).to_dict()
    ),
    "section-status": lambda args, store: electrification.set_electrical_status(
        store, args.actor, args.code, args.status, reason=args.reason or ""
    ).to_dict(),
    "check-unit": handlers.call(compatibility.check_unit, "code", "unit"),
    "clearance": handlers.call(compatibility.clearance_check, "code"),
    "permit-request": lambda args, store: permits.request_permit(
        store, args.actor, args.code, int(args.possession), reason=args.reason
    ).to_dict(),
    "permits": handlers.listed_kwargs(
        permits.list_permits, electrical_code="electrical", status=None
    ),
    "permit-show": handlers.presented(permits.get_permit, "reference"),
    "permit-approve": _permit_transition("approved"),
    "permit-activate": _permit_transition("active"),
    "permit-surrender": _permit_transition("surrendered"),
    "permit-cancel": _permit_transition("cancelled"),
    "event": lambda args, store: events.record_event(
        store,
        args.actor,
        args.code,
        kind=args.kind,
        occurred_on=args.date,
        occurred_min=parse_clock(args.at, field="at"),
        severity=args.severity,
        delay_min=args.delay_min or 0,
        incident_id=args.incident,
        disruption_reference=args.disruption,
        description=args.description or "",
    ).to_dict(),
    "events": handlers.listed_kwargs(
        events.list_events,
        electrical_code="electrical",
        status=None,
        kind=None,
        severity=None,
    ),
    "event-show": handlers.presented(events.get_event, "reference"),
    "event-investigate": _event_transition("investigating"),
    "event-restore": _event_transition("restored"),
    "event-close": _event_transition("closed"),
    "degraded": handlers.call(events.degraded_working, on_date=None),
    "feeder-demand": handlers.call(capacity.feeder_demand, "code", on_date=None),
    "section-demand": handlers.call(capacity.electrical_demand, "code", on_date=None),
    "capacity-board": handlers.call(capacity.capacity_board, on_date=None),
    "regen": handlers.range_report(capacity.regen_account),
    "pantograph": lambda args, store: capacity.record_pantograph(
        store,
        args.actor,
        args.unit,
        inspected_on=args.date,
        inspector=args.inspector,
        carbon_tenths_mm=args.carbon_tenths_mm,
        uplift_force_n=args.uplift_n,
        condition_grade=args.condition,
        result=args.result,
        findings=args.findings or "",
    ).to_dict(),
    "pantographs": handlers.listed_kwargs(capacity.list_pantographs, unit_code="unit", result=None),
    "pantograph-show": handlers.presented(capacity.get_pantograph, "reference"),
    "pantograph-due": handlers.dated_report(capacity.pantograph_due),
    "health-index": handlers.call(reports.health_index, "code", on_date=None),
    "health-register": handlers.call(reports.health_register, on_date=None),
    "plan": lambda args, store: reports.power_plan(
        store, on_date=args.on_date, horizon_days=args.horizon_days or 90
    ),
    "snapshot": handlers.call(reports.snapshot, on_date=None),
    "condition-profile": handlers.call(reports.condition_profile, on_date=None),
    "report": handlers.range_report(reports.power_report),
    "event-profile": handlers.range_report(reports.event_profile),
    "handbook": handlers.handbook_handler(reference),
    "glossary": handlers.glossary_handler(reference),
    "standards": handlers.reference_handler(
        reference.standard_search, reference.standard, reference.standards, "standard"
    ),
}
