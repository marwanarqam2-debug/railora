"""Revenue-protection dispatch: inspection shifts, checks and faults.

Split from :mod:`railora.cli_commands_commercial` at the inspection
seam, following the freight and depot dispatch splits, so the
commercial file keeps to fares, tickets, passes and inventory.
Handlers remain one expression each -- translation only.
"""

from __future__ import annotations

from railora import inspection_checks, inspection_faults, inspection_reports, inspections
from railora.cli_handlers import Handler, listed
from railora.values import parse_clock


def _shift_transition(target: str) -> Handler:
    return lambda a, s: inspections.transition_shift(s, a.actor, a.reference, target).to_dict()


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
    "shift-list": listed(
        lambda a, s: inspections.list_shifts(
            s,
            status=a.status,
            inspector_code=a.inspector,
            on_date=a.on_date,
            station_code=a.station,
            service_code=a.service,
        )
    ),
    "shift-show": lambda a, s: inspection_checks.shift_detail(s, a.reference),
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
    "check-list": listed(
        lambda a, s: inspection_checks.list_checks(
            s,
            shift_reference=a.shift,
            passenger_name=a.passenger,
            result=a.result,
            outcome=a.outcome,
        )
    ),
    "check-show": lambda a, s: inspection_checks.get_check(s, a.reference).to_dict(),
    "repeat": lambda a, s: inspection_reports.repeat_offenders(
        s, a.from_date, a.to_date, min_offences=a.min_offences
    ),
    "fault-report": lambda a, s: inspection_faults.report_fault(
        s,
        a.actor,
        a.station,
        a.device,
        kind=a.kind,
        fault=a.fault,
        reported_on=a.on_date,
        shift_reference=a.shift,
    ).to_dict(),
    "fault-list": listed(
        lambda a, s: inspection_faults.list_faults(s, status=a.status, station_code=a.station)
    ),
    "fault-repair": lambda a, s: inspection_faults.repair_fault(
        s, a.actor, a.reference, on_date=a.on_date, note=a.note or ""
    ).to_dict(),
    "report": lambda a, s: inspection_reports.coverage_report(s, a.from_date, a.to_date),
    "board": lambda a, s: inspection_reports.daily_board(s, a.on_date),
}
