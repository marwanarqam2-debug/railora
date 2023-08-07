"""Weather dispatch: reading, restriction, treatment and season handlers.

Split from :mod:`railora.cli_commands_operations` at the weather
seam, following the signal dispatch split. Handlers remain one
expression each -- translation only.
"""

from __future__ import annotations

import argparse

from railora import (
    weather,
    weather_activations,
    weather_analytics,
    weather_coverage,
    weather_reports,
    weather_scenarios,
    weather_seasons,
)
from railora import weather_impact as impact
from railora import weather_restrictions as restrictions
from railora import weather_treatment as treatment
from railora.cli_handlers import Handler, clock_or_none, dated, listed, section_pair, transitions
from railora.store import Store
from railora.values import parse_clock


def _at(args: argparse.Namespace) -> int:
    """The --at clock option as minutes, stated once for every leaf."""
    return parse_clock(args.at, field="at")


def _reading(kind: str) -> Handler:
    """A forecast/observe handler, the kind fixed by the leaf name."""
    return lambda a, s: weather.record_reading(
        s,
        a.actor,
        kind=kind,
        phenomenon=a.phenomenon,
        severity=a.severity,
        valid_on=a.on_date,
        start_min=parse_clock(a.start, field="start"),
        end_min=parse_clock(a.end, field="end"),
        station_code=a.station,
        source=a.source or "",
        supersedes=getattr(a, "supersedes", None),
        temp_tenths_c=a.temp_tenths_c,
        wind_kmh=a.wind_kmh,
        gust_kmh=a.gust_kmh,
        precip_tenths_mm=a.precip_tenths_mm,
        snow_cm=a.snow_cm,
        visibility_m=a.visibility_m,
        adhesion_risk=a.adhesion_risk,
        **section_pair(a),
    ).to_dict()


def _assess(store: Store, reference: str) -> dict[str, object]:
    """One reading's threshold assessment alone, closure partial."""
    reading = weather.get_reading(store, reference)
    judged = reading.assessment
    return {
        "reference": reading.reference,
        "phenomenon": reading.phenomenon,
        "severity": reading.severity,
        "place": reading.place,
        "recommended_limit_kmh": judged.limit_kmh,
        "closure_recommended": judged.closure,
        "rationale": judged.rationale,
        "partial": judged.closure,
    }


WEATHER_COMMANDS: dict[str, Handler] = {
    "forecast": _reading("forecast"),
    "observe": _reading("observed"),
    "readings": listed(
        lambda a, s: weather.list_readings(
            s,
            kind=a.kind,
            phenomenon=a.phenomenon,
            severity=a.severity,
            status=a.status,
            on_date=a.on_date,
            station_code=a.station,
            **section_pair(a),
        )
    ),
    "reading-show": lambda a, s: weather.reading_detail(s, a.reference),
    "assess": lambda a, s: _assess(s, a.reference),
    "reading-withdraw": lambda a, s: weather.withdraw_reading(
        s, a.actor, a.reference, note=a.note
    ).to_dict(),
    "restrict": lambda a, s: restrictions.impose_restriction(
        s,
        a.actor,
        a.reference,
        imposed_on=a.on_date,
        imposed_min=_at(a),
        expires_on=a.expires_on,
        expires_min=parse_clock(a.expires_at, field="expires-at"),
        reason=a.reason,
        limit_kmh=a.limit_kmh,
        closure=a.closure,
        declare_disruption=a.declare_disruption,
        propose_possession=a.propose_possession,
        **section_pair(a),
    ).to_dict(),
    "lift": lambda a, s: restrictions.lift_restriction(
        s,
        a.actor,
        a.reference,
        on_date=a.on_date,
        at_min=_at(a),
        note=a.note or "",
        resolve_disruption=a.resolve_disruption,
    ).to_dict(),
    "restrictions": listed(
        lambda a, s: restrictions.list_restrictions(
            s,
            status=a.status,
            kind=a.kind,
            phenomenon=a.phenomenon,
            on_date=a.on_date,
            at_min=clock_or_none(a.at, field="at"),
            **section_pair(a),
        )
    ),
    "effective": lambda a, s: impact.effective_limit(
        s, a.from_code, a.to_code, on_date=a.on_date, at_min=clock_or_none(a.at, field="at") or 0
    ),
    "impact": lambda a, s: impact.service_impact(
        s,
        a.from_code,
        a.to_code,
        on_date=a.on_date,
        start_min=parse_clock(a.start, field="start"),
        end_min=parse_clock(a.end, field="end"),
        limit_kmh=a.limit_kmh,
        closure=a.closure,
    ),
    "treatment-plan": lambda a, s: treatment.plan_run(
        s,
        a.actor,
        a.from_code,
        a.to_code,
        kind=a.kind,
        run_on=a.on_date,
        start_min=parse_clock(a.start, field="start"),
        end_min=parse_clock(a.end, field="end"),
        unit_code=a.unit,
        driver_code=a.driver,
        reading_reference=a.reading,
        note=a.note or "",
    ).to_dict(),
    **transitions(
        lambda a, s, target: treatment.transition_run(s, a.actor, a.reference, target).to_dict(),
        (("treatment-authorise", "authorised"), ("treatment-cancel", "cancelled")),
    ),
    "treatment-complete": lambda a, s: treatment.transition_run(
        s,
        a.actor,
        a.reference,
        "completed",
        completed_end_min=parse_clock(a.end, field="end"),
        sand_kg=a.sand_kg or 0,
        note=a.note or "",
    ).to_dict(),
    "treatments": listed(
        lambda a, s: treatment.list_runs(
            s,
            status=a.status,
            kind=a.kind,
            on_date=a.on_date,
            unit_code=a.unit,
            driver_code=a.driver,
            **section_pair(a),
        )
    ),
    "adhesion-state": lambda a, s: treatment.adhesion_state(
        s, a.from_code, a.to_code, on_date=a.on_date, at_min=clock_or_none(a.at, field="at") or 0
    ),
    "season-add": lambda a, s: weather_seasons.create_plan(
        s,
        a.actor,
        a.code,
        kind=a.kind,
        name=a.name,
        valid_from=a.valid_from,
        valid_to=a.valid_to,
        trigger_phenomenon=a.trigger,
        trigger_severity=a.trigger_severity or "major",
        adhesion_risk_at_least=a.adhesion_risk_at_least,
        temp_at_least_tenths=a.temp_at_least_tenths,
        temp_at_most_tenths=a.temp_at_most_tenths,
        gust_at_least_kmh=a.gust_at_least_kmh,
        precip_at_least_tenths_mm=a.precip_at_least_tenths_mm,
        speed_cap_kmh=a.speed_cap_kmh,
        extra_minutes_per_leg=a.extra_minutes_per_leg or 0,
        treatment_interval_days=a.treatment_interval_days,
    ).to_dict(),
    **transitions(
        lambda a, s, target: weather_seasons.transition_plan(s, a.actor, a.code, target).to_dict(),
        (("season-approve", "active"), ("season-retire", "retired")),
    ),
    "seasons": listed(
        lambda a, s: weather_seasons.list_plans(s, kind=a.kind, status=a.status, on_date=a.on_date)
    ),
    "checklist-add": lambda a, s: weather_seasons.add_checklist_item(
        s, a.actor, a.code, title=a.title, owner=a.owner, due_on=a.due
    ).to_dict(),
    **transitions(
        lambda a, s, target: weather_seasons.settle_checklist_item(
            s, a.actor, a.reference, target, on_date=a.on_date, note=a.note or ""
        ).to_dict(),
        (("checklist-done", "done"), ("checklist-waive", "waived")),
    ),
    "checklist": lambda a, s: [
        item.dated_dict(dated(a))
        for item in weather_seasons.list_checklist(s, plan_code=a.plan, status=a.status)
    ],
    "season-activate": lambda a, s: weather_activations.activate_plan(
        s,
        a.actor,
        a.code,
        activated_on=a.on_date,
        activated_min=_at(a),
        reading_reference=a.reading,
        authorised_by=a.authorised_by,
        reason=a.reason or "",
    ).to_dict(),
    "season-end": lambda a, s: weather_activations.end_activation(
        s,
        a.actor,
        a.reference,
        ended_on=a.on_date,
        ended_min=_at(a),
        note=a.note or "",
    ).to_dict(),
    "activations": listed(
        lambda a, s: weather_activations.list_activations(s, plan_code=a.plan, status=a.status)
    ),
    "season-impact": lambda a, s: weather_activations.seasonal_impact(s, a.on_date),
    "report": lambda a, s: weather_reports.weather_report(s, a.from_date, a.to_date),
    "accuracy": lambda a, s: weather_reports.forecast_accuracy(s, a.from_date, a.to_date),
    "delay-attribution": lambda a, s: weather_reports.delay_attribution(s, a.from_date, a.to_date),
    "adhesion": lambda a, s: weather_reports.adhesion_report(
        s, a.on_date, at_min=clock_or_none(a.at, field="at") or 0
    ),
    "heat-watch": lambda a, s: weather_reports.heat_watch(s, a.on_date),
    "readiness": lambda a, s: weather_reports.seasonal_readiness(s, a.on_date),
    "pareto": lambda a, s: weather_analytics.phenomenon_pareto(s, a.from_date, a.to_date),
    "monthly-trend": lambda a, s: weather_analytics.monthly_trend(s, a.from_date, a.to_date),
    "place-summary": lambda a, s: weather_analytics.place_summary(s, a.from_date, a.to_date),
    "restriction-summary": lambda a, s: weather_analytics.restriction_summary(
        s, a.from_date, a.to_date
    ),
    "treatment-summary": lambda a, s: weather_analytics.treatment_summary(
        s, a.from_date, a.to_date
    ),
    "activation-summary": lambda a, s: weather_analytics.activation_summary(
        s, a.from_date, a.to_date
    ),
    "exceedances": lambda a, s: weather_coverage.threshold_exceedances(s, a.from_date, a.to_date),
    "forecast-coverage": lambda a, s: weather_coverage.forecast_coverage(s, a.from_date, a.to_date),
    "coverage": lambda a, s: weather_coverage.reading_coverage(s, a.on_date),
    "seasonal-coverage": lambda a, s: weather_coverage.seasonal_coverage(s, a.on_date),
    "treatment-coverage": lambda a, s: weather_coverage.treatment_coverage(s, a.on_date),
    "coverage-report": lambda a, s: weather_coverage.coverage_report(s, a.on_date),
    "stress-test": lambda a, s: weather_scenarios.stress_test(
        s,
        a.on_date,
        phenomenon=a.phenomenon,
        severity=a.severity,
        measures={
            "temp_tenths_c": a.temp_tenths_c,
            "wind_kmh": a.wind_kmh,
            "gust_kmh": a.gust_kmh,
            "precip_tenths_mm": a.precip_tenths_mm,
            "snow_cm": a.snow_cm,
            "visibility_m": a.visibility_m,
            "adhesion_risk": a.adhesion_risk,
        },
    ),
    "briefing": lambda a, s: weather_scenarios.morning_briefing(s, a.on_date),
    "recovery": lambda a, s: weather_scenarios.recovery_judging(
        s, a.on_date, at_min=clock_or_none(a.at, field="at") or 0
    ),
    "treatment-gap": lambda a, s: weather_scenarios.treatment_gap(s, a.on_date),
}
