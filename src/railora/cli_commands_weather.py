"""Weather dispatch: reading, restriction, treatment and season handlers.

Split from :mod:`railora.cli_commands_operations` at the weather
seam, following the signal dispatch split. Handlers remain one
expression each -- translation only.
"""

from __future__ import annotations

import argparse

from railora import (
    interchange,
    values,
    weather,
    weather_activations,
    weather_analytics,
    weather_assets,
    weather_audit,
    weather_climate,
    weather_coverage,
    weather_crew,
    weather_diary,
    weather_drills,
    weather_energy,
    weather_equipment,
    weather_notices,
    weather_outlook,
    weather_passengers,
    weather_planning,
    weather_reports,
    weather_review,
    weather_sand,
    weather_scenarios,
    weather_seasons,
    weather_verification,
)
from railora import weather_impact as impact
from railora import weather_restrictions as restrictions
from railora import weather_treatment as treatment
from railora.cli_handlers import (
    Handler,
    clock_or_none,
    clock_window,
    dated,
    dated_report,
    listed,
    range_report,
    section_pair,
    transitions,
)
from railora.store import Store
from railora.values import parse_clock


def _at(args: argparse.Namespace) -> int:
    """The --at clock option as minutes, stated once for every leaf."""
    return parse_clock(args.at, field="at")


def _measure_kwargs(args: argparse.Namespace) -> dict[str, int | None]:
    """The seven measure options, named once for forecast and stress."""
    return {
        "temp_tenths_c": args.temp_tenths_c,
        "wind_kmh": args.wind_kmh,
        "gust_kmh": args.gust_kmh,
        "precip_tenths_mm": args.precip_tenths_mm,
        "snow_cm": args.snow_cm,
        "visibility_m": args.visibility_m,
        "adhesion_risk": args.adhesion_risk,
    }


def _reading(kind: str) -> Handler:
    """A forecast/observe handler, the kind fixed by the leaf name."""
    return lambda a, s: weather.record_reading(
        s,
        a.actor,
        kind=kind,
        phenomenon=a.phenomenon,
        severity=a.severity,
        valid_on=a.on_date,
        **clock_window(a),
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


def _assess(store: Store, reference: str) -> values.Report:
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
    "reading-show": lambda a, s: weather_reports.reading_detail(s, a.reference),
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
        **clock_window(a),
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
        **clock_window(a),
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
    "season-impact": dated_report(weather_activations.seasonal_impact),
    "report": range_report(weather_reports.weather_report),
    "accuracy": range_report(weather_reports.forecast_accuracy),
    "delay-attribution": range_report(weather_reports.delay_attribution),
    "adhesion": lambda a, s: weather_reports.adhesion_report(
        s, a.on_date, at_min=clock_or_none(a.at, field="at") or 0
    ),
    "heat-watch": dated_report(weather_reports.heat_watch),
    "readiness": dated_report(weather_reports.seasonal_readiness),
    "pareto": range_report(weather_analytics.phenomenon_pareto),
    "monthly-trend": range_report(weather_analytics.monthly_trend),
    "place-summary": range_report(weather_analytics.place_summary),
    "restriction-summary": range_report(weather_analytics.restriction_summary),
    "treatment-summary": range_report(weather_analytics.treatment_summary),
    "activation-summary": range_report(weather_analytics.activation_summary),
    "exceedances": range_report(weather_coverage.threshold_exceedances),
    "forecast-coverage": range_report(weather_coverage.forecast_coverage),
    "coverage": dated_report(weather_coverage.reading_coverage),
    "seasonal-coverage": dated_report(weather_coverage.seasonal_coverage),
    "treatment-coverage": dated_report(weather_coverage.treatment_coverage),
    "coverage-report": dated_report(weather_coverage.coverage_report),
    "stress-test": lambda a, s: weather_scenarios.stress_test(
        s,
        a.on_date,
        phenomenon=a.phenomenon,
        severity=a.severity,
        measures=_measure_kwargs(a),
    ),
    "briefing": dated_report(weather_scenarios.morning_briefing),
    "recovery": lambda a, s: weather_scenarios.recovery_judging(
        s, a.on_date, at_min=clock_or_none(a.at, field="at") or 0
    ),
    "treatment-gap": dated_report(weather_scenarios.treatment_gap),
    "seasonal-variant": dated_report(weather_scenarios.seasonal_variant),
    "treatment-proposal": dated_report(weather_scenarios.treatment_proposal),
    "alerts": dated_report(weather_outlook.alert_digest),
    "checklist-template": lambda a, s: weather_planning.apply_checklist_template(
        s, a.actor, a.code, owner=a.owner
    ),
    "station-digest": dated_report(weather_outlook.station_digest),
    "export-csv": lambda a, s: {
        "kind": a.kind,
        "csv": weather_sand.export_csv(s)
        if a.kind == "sand"
        else interchange.export_weather_csv(s, a.kind),
    },
    "season-clone": lambda a, s: weather_seasons.clone_plan(
        s, a.actor, a.code, a.new_code, valid_from=a.valid_from, valid_to=a.valid_to
    ),
    "reading-chain": lambda a, s: weather_reports.reading_chain(s, a.reference),
    "expiry": lambda a, s: weather_coverage.expiry_digest(
        s, a.on_date, horizon_days=a.horizon_days or 7
    ),
    "diary": dated_report(weather_diary.daily_diary),
    "weekly": dated_report(weather_diary.weekly_summary),
    "season-review": lambda a, s: weather_diary.season_review(s, a.code),
    "section-history": lambda a, s: weather_diary.section_history(
        s, a.from_code, a.to_code, from_date=a.from_date, to_date=a.to_date
    ),
    "station-history": lambda a, s: weather_diary.station_history(
        s, a.station, from_date=a.from_date, to_date=a.to_date
    ),
    "sand-store": lambda a, s: weather_sand.register_store(
        s, a.actor, a.station, capacity_kg=a.capacity_kg, reorder_kg=a.reorder_kg
    ).to_dict(),
    "sand-deliver": lambda a, s: weather_sand.deliver(
        s,
        a.actor,
        a.station,
        quantity_kg=a.quantity_kg,
        moved_on=a.on_date,
        note=a.note or "",
    ).to_dict(),
    "sand-issue": lambda a, s: weather_sand.issue(
        s,
        a.actor,
        a.station,
        quantity_kg=a.quantity_kg,
        moved_on=a.on_date,
        run_reference=a.run,
        note=a.note or "",
    ).to_dict(),
    "sand-adjust": lambda a, s: weather_sand.adjust(
        s, a.actor, a.station, quantity_kg=a.quantity_kg, moved_on=a.on_date, note=a.note
    ).to_dict(),
    "sand-stores": lambda _a, s: {"stores": weather_sand.list_stores(s)},
    "sand-movements": listed(
        lambda a, s: weather_sand.list_movements(s, station_code=a.station, kind=a.kind)
    ),
    "sand-report": dated_report(weather_sand.stock_report),
    "outlook": dated_report(weather_outlook.weekly_outlook),
    "risk-register": dated_report(weather_outlook.section_risk_register),
    "sand-cover": dated_report(weather_outlook.sand_cover_outlook),
    "restriction-effectiveness": range_report(weather_review.restriction_effectiveness),
    "treatment-effectiveness": range_report(weather_review.treatment_effectiveness),
    "phenomenon-profile": lambda a, s: weather_review.phenomenon_profile(
        s, a.phenomenon, from_date=a.from_date, to_date=a.to_date
    ),
    "annual-review": lambda a, s: weather_review.annual_review(s, a.year),
    "treatment-rota": lambda a, s: weather_planning.treatment_rota(s, a.on_date, days=a.days or 3),
    "restriction-calendar": lambda a, s: weather_planning.restriction_calendar(
        s, a.on_date, days=a.days or 14
    ),
    "readiness-gate": lambda a, s: weather_planning.readiness_gate(s, a.code, a.on_date),
    "planning": dated_report(weather_planning.planning_digest),
    "audit-unanswered": range_report(weather_audit.unanswered_critical),
    "audit-untreated": range_report(weather_audit.restrictions_without_treatment),
    "audit-closures": range_report(weather_audit.closures_without_inspection),
    "audit-unjustified": range_report(weather_audit.unjustified_treatment),
    "audit-sand": range_report(weather_audit.sand_reconciliation),
    "audit": range_report(weather_audit.audit_digest),
    "audit-withdrawn": lambda _a, s: weather_audit.withdrawn_triggers(s),
    "notice-draft": lambda a, s: weather_notices.draft_notice(
        s,
        a.actor,
        headline=a.headline,
        body=a.body,
        channel=a.channel,
        valid_from=a.valid_from,
        valid_to=a.valid_to,
        station_code=a.station,
        reading_reference=a.reading,
        restriction_reference=a.restriction,
    ).to_dict(),
    "notice-publish": lambda a, s: weather_notices.publish_notice(
        s, a.actor, a.reference, on_date=a.on_date
    ).to_dict(),
    "notice-withdraw": lambda a, s: weather_notices.withdraw_notice(
        s, a.actor, a.reference, reason=a.reason
    ).to_dict(),
    "notices": listed(
        lambda a, s: weather_notices.list_notices(
            s, status=a.status, channel=a.channel, station_code=a.station, on_date=a.on_date
        )
    ),
    "notice-expire": lambda a, s: weather_notices.expire_notices(s, a.actor, on_date=a.on_date),
    "notice-digest": dated_report(weather_notices.notice_digest),
    "drill-schedule": lambda a, s: weather_drills.schedule_drill(
        s,
        a.actor,
        title=a.title,
        scenario=a.scenario,
        kind=a.kind,
        scheduled_on=a.on_date,
        lead=a.lead,
    ).to_dict(),
    "drill-complete": lambda a, s: weather_drills.complete_drill(
        s,
        a.actor,
        a.reference,
        on_date=a.on_date,
        participants=a.participants,
        findings=a.findings,
    ).to_dict(),
    "drill-cancel": lambda a, s: weather_drills.cancel_drill(s, a.actor, a.reference).to_dict(),
    "drills": listed(
        lambda a, s: weather_drills.list_drills(s, status=a.status, scenario=a.scenario)
    ),
    "drill-coverage": dated_report(weather_drills.drill_coverage),
    "equipment-check": lambda a, s: weather_equipment.record_check(
        s,
        a.actor,
        a.unit,
        kind=a.kind,
        result=a.result,
        checked_on=a.on_date,
        valid_days=a.valid_days or 90,
        defect=a.defect or "",
    ).to_dict(),
    "equipment-list": listed(
        lambda a, s: weather_equipment.list_checks(
            s, unit_code=a.unit, kind=a.kind, result=a.result
        )
    ),
    "fleet-readiness": dated_report(weather_equipment.fleet_readiness),
    "unit-readiness": lambda a, s: weather_equipment.unit_readiness(s, a.unit, a.on_date),
    "equipment-expiry": lambda a, s: weather_equipment.equipment_expiry(
        s, a.on_date, horizon_days=a.horizon_days or 30
    ),
    "calibration": range_report(weather_verification.calibration),
    "measure-bias": range_report(weather_verification.measure_bias),
    "phenomenon-skill": range_report(weather_verification.phenomenon_skill),
    "place-skill": range_report(weather_verification.place_skill),
    "source-skill": range_report(weather_verification.source_skill),
    "verification": range_report(weather_verification.verification_digest),
    "degree-days": range_report(weather_climate.degree_days),
    "precipitation": range_report(weather_climate.precipitation_totals),
    "climate-extremes": range_report(weather_climate.climate_extremes),
    "place-climate": range_report(weather_climate.place_climate),
    "monthly-climate": lambda a, s: weather_climate.monthly_climate(s, a.year),
    "passenger-impact": dated_report(weather_passengers.passenger_impact),
    "station-exposure": dated_report(weather_passengers.station_passenger_exposure),
    "compensation-exposure": range_report(weather_passengers.compensation_exposure),
    "asset-watch": dated_report(weather_assets.asset_weather_watch),
    "frost-watch": dated_report(weather_assets.frost_watch),
    "flood-watch": dated_report(weather_assets.flood_watch),
    "wind-watch": dated_report(weather_assets.wind_watch),
    "phenomenon-watch": lambda a, s: weather_assets.phenomenon_watch(s, a.phenomenon, a.on_date),
    "consumption-variance": range_report(weather_energy.consumption_variance),
    "degree-day-energy": range_report(weather_energy.degree_day_energy),
    "slip-energy": range_report(weather_energy.slip_energy),
    "preheat-plan": dated_report(weather_energy.preheat_plan),
    "crew-exposure": dated_report(weather_crew.crew_exposure),
    "relief-watch": dated_report(weather_crew.relief_watch),
    "season-exposure": range_report(weather_crew.season_exposure),
    "phenomenon-crew": range_report(weather_crew.phenomenon_crew),
    "patrol-plan": dated_report(weather_assets.patrol_plan),
}
