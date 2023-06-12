"""Signal dispatch: register, route, degraded and protection handlers.

Split from :mod:`railora.cli_commands_operations` at the signalling
seam, following the asset and depot dispatch splits. Handlers remain
one expression each -- translation only.
"""

from __future__ import annotations

import argparse
from datetime import date
from typing import TypedDict

from railora import (
    signalling,
    signalling_degraded,
    signalling_failures,
    signalling_protection,
    signalling_reports,
    signalling_routes,
    timetable,
)
from railora.cli_handlers import Handler, listed, transitions
from railora.values import date_or_today, parse_clock


class _SectionPair(TypedDict):
    section_from: str | None
    section_to: str | None


def _section_pair(args: argparse.Namespace) -> _SectionPair:
    return {"section_from": args.section_from, "section_to": args.section_to}


def _dated(args: argparse.Namespace) -> date:
    return date_or_today(args.on_date, field="on")


def _window(args: argparse.Namespace) -> dict[str, int]:
    return {
        "start_min": parse_clock(args.start, field="start"),
        "end_min": parse_clock(args.end, field="end"),
    }


SIGNAL_COMMANDS: dict[str, Handler] = {
    "add": lambda a, s: signalling.register_signal(
        s,
        a.actor,
        a.code,
        kind=a.kind,
        name=a.name,
        station_code=a.station,
        asset_code=a.asset,
        direction=a.direction or "bidirectional",
        position_m=a.position_m,
        aspects=a.aspects,
        sighting_m=a.sighting_m,
        overlap_m=a.overlap_m,
        protection_level=a.protection_level or 0,
        installed_on=a.installed,
        inspection_interval_days=a.interval_days,
        **_section_pair(a),
    ).to_dict(),
    "list": lambda a, s: [
        signal.dated_dict(_dated(a))
        for signal in signalling.list_signals(
            s,
            kind=a.kind,
            status=a.status,
            station_code=a.station,
            **_section_pair(a),
        )
    ],
    "show": lambda a, s: signalling_failures.signal_detail(s, a.code, on_date=a.on_date),
    "inspect": lambda a, s: signalling.inspect_signal(
        s,
        a.actor,
        a.code,
        inspected_on=a.on_date,
        inspector=a.inspector,
        condition_grade=a.condition or "good",
        severity=a.severity or "none",
        findings=a.findings or "",
    ),
    "retire": lambda a, s: signalling.retire_signal(s, a.actor, a.code).to_dict(),
    "failure-report": lambda a, s: signalling_failures.report_failure(
        s,
        a.actor,
        a.code,
        mode=a.mode,
        severity=a.severity,
        description=a.description,
        reported_on=a.on_date,
        reported_min=parse_clock(a.at, field="at"),
    ).to_dict(),
    "failure-restore": lambda a, s: signalling_failures.restore_failure(
        s,
        a.actor,
        a.reference,
        restored_on=a.on_date,
        restored_min=parse_clock(a.at, field="at"),
        note=a.note or "",
    ).to_dict(),
    "failures": listed(
        lambda a, s: signalling_failures.list_failures(
            s, signal_code=a.signal, status=a.status, mode=a.mode
        )
    ),
    "route-set": lambda a, s: signalling_routes.set_route(
        s,
        a.actor,
        a.from_signal,
        a.to_signal,
        route_date=a.on_date,
        service_code=a.service,
        service_date=a.service_date,
        **_window(a),
    ).to_dict(),
    **transitions(
        lambda a, s, target: signalling_routes.transition_route(
            s, a.actor, a.reference, target
        ).to_dict(),
        (("route-release", "released"), ("route-cancel", "cancelled")),
    ),
    "routes": listed(
        lambda a, s: signalling_routes.list_routes(
            s, status=a.status, on_date=a.on_date, **_section_pair(a)
        )
    ),
    "degraded-authorise": lambda a, s: signalling_degraded.authorise_degraded(
        s,
        a.actor,
        a.from_code,
        a.to_code,
        kind=a.kind,
        auth_date=a.on_date,
        pilotman=a.pilotman,
        requested_by=a.requested_by,
        reason=a.reason,
        failure_reference=a.failure,
        **_window(a),
    ).to_dict(),
    "degraded-complete": lambda a, s: signalling_degraded.transition_degraded(
        s,
        a.actor,
        a.reference,
        "completed",
        completed_end_min=parse_clock(a.end, field="end") if a.end else None,
    ).to_dict(),
    "degraded-cancel": lambda a, s: signalling_degraded.transition_degraded(
        s, a.actor, a.reference, "cancelled"
    ).to_dict(),
    "degraded-list": listed(
        lambda a, s: signalling_degraded.list_degraded(
            s, status=a.status, on_date=a.on_date, **_section_pair(a)
        )
    ),
    "protection-fit": lambda a, s: signalling_protection.fit_unit(
        s,
        a.actor,
        a.unit,
        system=a.system,
        fitted_on=a.fitted,
        expires_on=a.expires,
    ).to_dict(),
    "protection-list": listed(lambda a, s: signalling_protection.list_fitments(s, system=a.system)),
    "protection-show": lambda a, s: signalling_protection.get_fitment(s, a.unit).to_dict(),
    "protection-check": lambda a, s: signalling_protection.check_unit(
        s, timetable.get_service(s, a.service, a.date), a.unit
    ),
    "spad-record": lambda a, s: signalling_protection.record_spad(
        s,
        a.actor,
        a.code,
        a.service,
        a.date,
        occurred_min=parse_clock(a.at, field="at"),
        description=a.description,
        overshoot_m=a.overshoot_m or 0,
        driver_code=a.driver,
        incident_id=a.incident,
    ).to_dict(),
    "spad-list": listed(
        lambda a, s: signalling_protection.list_spads(
            s, signal_code=a.signal, from_date=a.from_date, to_date=a.to_date
        )
    ),
    "report": lambda a, s: signalling_reports.signalling_report(s, a.from_date, a.to_date),
}
