"""Signal dispatch: register, route, degraded and protection handlers.

Split from :mod:`railora.cli_commands_operations` at the signalling
seam, following the asset and depot dispatch splits. Handlers remain
one expression each -- translation only.
"""

from __future__ import annotations

from railora import signalling, timetable
from railora import signalling_analytics as analytics
from railora import signalling_coverage as coverage
from railora import signalling_degraded as degraded
from railora import signalling_failures as failures
from railora import signalling_protection as protection
from railora import signalling_reliability as reliability
from railora import signalling_reports as reports
from railora import signalling_routes as routes
from railora.cli_handlers import (
    Handler,
    call,
    clock_window,
    dated,
    horizon_plan,
    inspection_kwargs,
    listed,
    listed_kwargs,
    presented,
    register_kwargs,
    section_pair,
    transitions,
)
from railora.values import parse_clock

SIGNAL_COMMANDS: dict[str, Handler] = {
    "add": lambda a, s: signalling.register_signal(
        s,
        a.actor,
        a.code,
        asset_code=a.asset,
        direction=a.direction or "bidirectional",
        position_m=a.position_m,
        aspects=a.aspects,
        sighting_m=a.sighting_m,
        overlap_m=a.overlap_m,
        protection_level=a.protection_level or 0,
        **register_kwargs(a),
        **section_pair(a),
    ).to_dict(),
    "list": lambda a, s: [
        signal.dated_dict(dated(a))
        for signal in signalling.list_signals(
            s, kind=a.kind, status=a.status, station_code=a.station, **section_pair(a)
        )
    ],
    "show": call(failures.signal_detail, "code", on_date=None),
    "inspect": lambda a, s: signalling.inspect_signal(
        s, a.actor, a.code, **inspection_kwargs(a, condition_default="good")
    ),
    "retire": presented(signalling.retire_signal, "actor", "code"),
    "failure-report": lambda a, s: failures.report_failure(
        s,
        a.actor,
        a.code,
        mode=a.mode,
        severity=a.severity,
        description=a.description,
        reported_on=a.on_date,
        reported_min=parse_clock(a.at, field="at"),
    ).to_dict(),
    "failure-restore": lambda a, s: failures.restore_failure(
        s,
        a.actor,
        a.reference,
        restored_on=a.on_date,
        restored_min=parse_clock(a.at, field="at"),
        note=a.note or "",
    ).to_dict(),
    "failures": listed_kwargs(
        failures.list_failures, signal_code="signal", status=None, mode=None
    ),
    "route-set": lambda a, s: routes.set_route(
        s,
        a.actor,
        a.from_signal,
        a.to_signal,
        route_date=a.on_date,
        service_code=a.service,
        service_date=a.service_date,
        **clock_window(a),
    ).to_dict(),
    **transitions(
        lambda a, s, target: routes.transition_route(
            s, a.actor, a.reference, target
        ).to_dict(),
        (("route-release", "released"), ("route-cancel", "cancelled")),
    ),
    "routes": listed(
        lambda a, s: routes.list_routes(
            s, status=a.status, on_date=a.on_date, **section_pair(a)
        )
    ),
    "degraded-authorise": lambda a, s: degraded.authorise_degraded(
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
        **clock_window(a),
    ).to_dict(),
    "degraded-complete": lambda a, s: degraded.transition_degraded(
        s,
        a.actor,
        a.reference,
        "completed",
        completed_end_min=parse_clock(a.end, field="end") if a.end else None,
    ).to_dict(),
    "degraded-cancel": lambda a, s: degraded.transition_degraded(
        s, a.actor, a.reference, "cancelled"
    ).to_dict(),
    "degraded-list": listed(
        lambda a, s: degraded.list_degraded(
            s, status=a.status, on_date=a.on_date, **section_pair(a)
        )
    ),
    "protection-fit": presented(
        protection.fit_unit,
        "actor",
        "unit",
        system=None,
        fitted_on="fitted",
        expires_on="expires",
    ),
    "protection-list": listed_kwargs(protection.list_fitments, system=None),
    "protection-show": presented(protection.get_fitment, "unit"),
    "protection-check": lambda a, s: protection.check_unit(
        s, timetable.get_service(s, a.service, a.date), a.unit
    ),
    "spad-record": lambda a, s: protection.record_spad(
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
    "spad-list": listed_kwargs(
        protection.list_spads, signal_code="signal", from_date=None, to_date=None
    ),
    "report": call(reports.signalling_report, "from_date", "to_date"),
    "inspection-plan": horizon_plan(reports.inspection_plan, default_days=30),
    "route-conflicts": lambda a, s: routes.route_preview(
        s, a.from_signal, a.to_signal, route_date=a.on_date, **clock_window(a)
    ),
    "protection-expiry": horizon_plan(protection.expiry_plan, default_days=90),
    "failure-history": call(failures.failure_history, "code"),
    "reliability": call(reliability.reliability_report, "from_date", "to_date"),
    "mode-pareto": call(reliability.mode_pareto, "from_date", "to_date"),
    "place-reliability": call(reliability.place_reliability, "from_date", "to_date"),
    "degraded-summary": call(reliability.degraded_summary, "from_date", "to_date"),
    "spad-summary": call(reliability.spad_summary, "from_date", "to_date"),
    "monthly-trend": call(reliability.monthly_trend, "from_date", "to_date"),
    "inventory": call(coverage.signal_inventory, on_date=None),
    "inspection-forecast": horizon_plan(coverage.inspection_forecast, default_days=90),
    "protection-coverage": call(coverage.protection_coverage, on_date=None),
    "expiry-forecast": call(coverage.expiry_forecast, on_date=None),
    "service-coverage": call(coverage.service_coverage, on_date=None),
    "route-utilisation": call(coverage.route_utilisation, "from_date", "to_date"),
    "coverage-report": call(coverage.coverage_report, on_date=None),
    "severity-summary": call(analytics.severity_summary, "from_date", "to_date"),
    "restoration-summary": call(analytics.restoration_summary, "from_date", "to_date"),
    "demand-map": call(analytics.demand_map, on_date=None),
    "level-matrix": call(analytics.level_matrix, on_date=None),
}
