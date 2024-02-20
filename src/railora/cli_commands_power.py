"""Power command dispatch: feeders to handbook."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from typing import Protocol

import railora.electrification as electrification
import railora.power_capacity as capacity
import railora.power_compatibility as compatibility
import railora.power_events as events
import railora.power_feeders as feeders
import railora.power_permits as permits
import railora.power_reference as reference
import railora.power_reports as reports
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
from railora.values import date_or_today, parse_clock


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


def _permit_transition(target: str) -> Handler:
    return lambda a, s: permits.transition_permit(
        s,
        a.actor,
        a.reference,
        target,
        earth_points=getattr(a, "earth_points", None) or 0,
        on_date=getattr(a, "on_date", None),
        at_min=parse_clock(a.at, field="at") if getattr(a, "at", None) else None,
    ).to_dict()


def _event_transition(target: str) -> Handler:
    return lambda a, s: events.transition_event(
        s,
        a.actor,
        a.reference,
        target,
        on_date=getattr(a, "on_date", None),
        at_min=parse_clock(a.at, field="at") if getattr(a, "at", None) else None,
    ).to_dict()


POWER_COMMANDS: dict[str, Handler] = {
    "feeder-add": lambda a, s: feeders.register_feeder(
        s,
        a.actor,
        a.code,
        name=a.name,
        station_code=a.station,
        supply_voltage_v=a.voltage_v,
        capacity_kw=a.capacity_kw,
        firm_capacity_kw=a.firm_kw,
        condition_grade=a.condition or "fair",
        commissioned_on=a.commissioned,
    ).to_dict(),
    "feeders": listed_kwargs(
        feeders.list_feeders, status=None, condition_grade="condition", station_code="station"
    ),
    "feeder-show": presented(feeders.get_feeder, "code"),
    "feeder-status": lambda a, s: feeders.set_feeder_status(
        s, a.actor, a.code, a.status, reason=a.reason or ""
    ).to_dict(),
    "section-add": lambda a, s: electrification.register_electrical(
        s,
        a.actor,
        a.code,
        kind=a.kind,
        name=a.name,
        section_from=a.section_from or "",
        section_to=a.section_to or "",
        start_chainage_m=a.start_m,
        end_chainage_m=a.end_m,
        feeder_code=a.feeder,
        voltage_v=a.voltage_v or 0,
        max_current_a=a.max_current_a or 0,
        contact_height_mm=a.contact_height_mm,
        condition_grade=a.condition or "fair",
        asset_code=a.asset,
    ).to_dict(),
    "sections": lambda a, s: _dated_list(
        electrification.list_electrical(
            s,
            kind=a.kind,
            status=a.status,
            feeder_code=a.feeder,
            section_from=a.section_from,
            section_to=a.section_to,
            on_date=a.on_date,
        ),
        a.on_date,
    ),
    "section-show": lambda a, s: (
        electrification.get_electrical(s, a.code).dated_dict(date_or_today(a.on_date, field="on"))
        if a.on_date
        else electrification.get_electrical(s, a.code).to_dict()
    ),
    "section-status": lambda a, s: electrification.set_electrical_status(
        s, a.actor, a.code, a.status, reason=a.reason or ""
    ).to_dict(),
    "check-unit": call(compatibility.check_unit, "code", "unit"),
    "clearance": call(compatibility.clearance_check, "code"),
    "permit-request": lambda a, s: permits.request_permit(
        s, a.actor, a.code, int(a.possession), reason=a.reason
    ).to_dict(),
    "permits": listed_kwargs(permits.list_permits, electrical_code="electrical", status=None),
    "permit-show": presented(permits.get_permit, "reference"),
    "permit-approve": _permit_transition("approved"),
    "permit-activate": _permit_transition("active"),
    "permit-surrender": _permit_transition("surrendered"),
    "permit-cancel": _permit_transition("cancelled"),
    "event": lambda a, s: events.record_event(
        s,
        a.actor,
        a.code,
        kind=a.kind,
        occurred_on=a.date,
        occurred_min=parse_clock(a.at, field="at"),
        severity=a.severity,
        delay_min=a.delay_min or 0,
        incident_id=a.incident,
        disruption_reference=a.disruption,
        description=a.description or "",
    ).to_dict(),
    "events": listed_kwargs(
        events.list_events,
        electrical_code="electrical",
        status=None,
        kind=None,
        severity=None,
    ),
    "event-show": presented(events.get_event, "reference"),
    "event-investigate": _event_transition("investigating"),
    "event-restore": _event_transition("restored"),
    "event-close": _event_transition("closed"),
    "degraded": call(events.degraded_working, on_date=None),
    "feeder-demand": call(capacity.feeder_demand, "code", on_date=None),
    "section-demand": call(capacity.electrical_demand, "code", on_date=None),
    "capacity-board": call(capacity.capacity_board, on_date=None),
    "regen": range_report(capacity.regen_account),
    "pantograph": lambda a, s: capacity.record_pantograph(
        s,
        a.actor,
        a.unit,
        inspected_on=a.date,
        inspector=a.inspector,
        carbon_tenths_mm=a.carbon_tenths_mm,
        uplift_force_n=a.uplift_n,
        condition_grade=a.condition,
        result=a.result,
        findings=a.findings or "",
    ).to_dict(),
    "pantographs": listed_kwargs(capacity.list_pantographs, unit_code="unit", result=None),
    "pantograph-show": presented(capacity.get_pantograph, "reference"),
    "pantograph-due": dated_report(capacity.pantograph_due),
    "health-index": call(reports.health_index, "code", on_date=None),
    "health-register": call(reports.health_register, on_date=None),
    "plan": lambda a, s: reports.power_plan(
        s, on_date=a.on_date, horizon_days=a.horizon_days or 90
    ),
    "snapshot": call(reports.snapshot, on_date=None),
    "condition-profile": call(reports.condition_profile, on_date=None),
    "report": range_report(reports.power_report),
    "event-profile": range_report(reports.event_profile),
    "handbook": handbook_handler(reference),
    "glossary": glossary_handler(reference),
    "standards": reference_handler(
        reference.standard_search, reference.standard, reference.standards, "standard"
    ),
}
