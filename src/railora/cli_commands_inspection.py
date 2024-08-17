"""Revenue-protection dispatch: inspection shifts, checks and faults.

Split from :mod:`railora.cli_commands_commercial` at the inspection
seam, following the freight and depot dispatch splits, so the
commercial file keeps to fares, tickets, passes and inventory.
Handlers remain one expression each -- translation only.
"""

from __future__ import annotations

from railora import (
    inspection_checks,
    inspection_faults,
    inspection_reports,
    inspections,
)
from railora.cli_handlers import Handler, call, listed_kwargs, presented
from railora.values import parse_clock


def _shift_transition(target: str) -> Handler:
    return lambda a, s: inspections.transition_shift(
        s, a.actor, a.reference, target
    ).to_dict()


INSPECTION_COMMANDS: dict[str, Handler] = {
    "shift-plan": lambda a, s: inspections.plan_shift(
        s,
        a.actor,
        a.inspector,
        starts_min=parse_clock(a.start, field="start"),
        ends_min=parse_clock(a.end, field="end"),
        service_code=a.service,
        service_date=a.date,
        station_code=a.station,
        shift_date=a.on_date,
        kind=a.kind,
        note=a.note or "",
    ).to_dict(),
    "shift-list": listed_kwargs(
        inspections.list_shifts,
        status=None,
        inspector_code="inspector",
        on_date=None,
        station_code="station",
        service_code="service",
    ),
    "shift-show": call(inspection_checks.shift_detail, "reference"),
    "shift-start": _shift_transition("active"),
    "shift-complete": _shift_transition("completed"),
    "shift-cancel": _shift_transition("cancelled"),
    "check-record": lambda a, s: inspection_checks.record_check(
        s,
        a.actor,
        a.shift,
        passenger_name=a.passenger,
        result=a.result,
        outcome=a.outcome,
        reason=a.reason,
        ticket_reference=a.ticket,
        pass_reference=a.pass_reference,
        station_code=a.station,
        fare_code=a.fare,
        origin=a.origin,
        destination=a.destination,
        travel_class=a.travel_class,
        service_code=a.service,
        service_date=a.date,
        detail=a.detail or "",
    ).to_dict(),
    "check-list": listed_kwargs(
        inspection_checks.list_checks,
        shift_reference="shift",
        passenger_name="passenger",
        result=None,
        outcome=None,
    ),
    "check-show": presented(inspection_checks.get_check, "reference"),
    "repeat": call(
        inspection_reports.repeat_offenders, "from_date", "to_date", min_offences=None
    ),
    "fault-report": presented(
        inspection_faults.report_fault,
        "actor",
        "station",
        "device",
        kind=None,
        fault=None,
        reported_on="on_date",
        shift_reference="shift",
    ),
    "fault-list": listed_kwargs(
        inspection_faults.list_faults, status=None, station_code="station"
    ),
    "fault-repair": lambda a, s: inspection_faults.repair_fault(
        s, a.actor, a.reference, on_date=a.on_date, note=a.note or ""
    ).to_dict(),
    "report": call(inspection_reports.coverage_report, "from_date", "to_date"),
    "board": call(inspection_reports.daily_board, "on_date"),
}
