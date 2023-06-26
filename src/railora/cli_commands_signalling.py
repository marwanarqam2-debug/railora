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
    clock_window,
    dated,
    horizon_plan,
    inspection_kwargs,
    listed,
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
    "show": lambda a, s: failures.signal_detail(s, a.code, on_date=a.on_date),
    "inspect": lambda a, s: signalling.inspect_signal(
        s, a.actor, a.code, **inspection_kwargs(a, condition_default="good")
    ),
    "retire": lambda a, s: signalling.retire_signal(s, a.actor, a.code).to_dict(),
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
    "failures": listed(
        lambda a, s: failures.list_failures(s, signal_code=a.signal, status=a.status, mode=a.mode)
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
        lambda a, s, target: routes.transition_route(s, a.actor, a.reference, target).to_dict(),
        (("route-release", "released"), ("route-cancel", "cancelled")),
    ),
    "routes": listed(
        lambda a, s: routes.list_routes(s, status=a.status, on_date=a.on_date, **section_pair(a))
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
    "protection-fit": lambda a, s: protection.fit_unit(
        s,
        a.actor,
        a.unit,
        system=a.system,
        fitted_on=a.fitted,
        expires_on=a.expires,
    ).to_dict(),
    "protection-list": listed(lambda a, s: protection.list_fitments(s, system=a.system)),
    "protection-show": lambda a, s: protection.get_fitment(s, a.unit).to_dict(),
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
    "spad-list": listed(
        lambda a, s: protection.list_spads(
            s, signal_code=a.signal, from_date=a.from_date, to_date=a.to_date
        )
    ),
    "report": lambda a, s: reports.signalling_report(s, a.from_date, a.to_date),
    "inspection-plan": horizon_plan(reports.inspection_plan, default_days=30),
    "route-conflicts": lambda a, s: routes.route_preview(
        s, a.from_signal, a.to_signal, route_date=a.on_date, **clock_window(a)
    ),
    "protection-expiry": horizon_plan(protection.expiry_plan, default_days=90),
    "failure-history": lambda a, s: failures.failure_history(s, a.code),
    "reliability": lambda a, s: reliability.reliability_report(s, a.from_date, a.to_date),
    "mode-pareto": lambda a, s: reliability.mode_pareto(s, a.from_date, a.to_date),
    "place-reliability": lambda a, s: reliability.place_reliability(s, a.from_date, a.to_date),
    "degraded-summary": lambda a, s: reliability.degraded_summary(s, a.from_date, a.to_date),
    "spad-summary": lambda a, s: reliability.spad_summary(s, a.from_date, a.to_date),
    "monthly-trend": lambda a, s: reliability.monthly_trend(s, a.from_date, a.to_date),
    "inventory": lambda a, s: coverage.signal_inventory(s, on_date=a.on_date),
    "inspection-forecast": horizon_plan(coverage.inspection_forecast, default_days=90),
    "protection-coverage": lambda a, s: coverage.protection_coverage(s, on_date=a.on_date),
    "expiry-forecast": lambda a, s: coverage.expiry_forecast(s, on_date=a.on_date),
    "service-coverage": lambda a, s: coverage.service_coverage(s, on_date=a.on_date),
    "route-utilisation": lambda a, s: coverage.route_utilisation(s, a.from_date, a.to_date),
    "coverage-report": lambda a, s: coverage.coverage_report(s, on_date=a.on_date),
    "severity-summary": lambda a, s: analytics.severity_summary(s, a.from_date, a.to_date),
    "restoration-summary": lambda a, s: analytics.restoration_summary(s, a.from_date, a.to_date),
    "demand-map": lambda a, s: analytics.demand_map(s, on_date=a.on_date),
    "level-matrix": lambda a, s: analytics.level_matrix(s, on_date=a.on_date),
}
