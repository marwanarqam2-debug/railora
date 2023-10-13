"""Weather coverage: whether the railway is watched, treated, ready.

Analytics over a range say where weather bites; coverage on a judged_day
says whether anyone is looking. Reading coverage names the sections
no active reading covers, threshold exceedances count the readings
that warranted a hard limit or closure, seasonal coverage judges
the plans in force against their checklists, treatment coverage
sets recent and planned treatment against the sections at risk, and
forecast coverage sets forecasts against observations phenomenon by
phenomenon. The coverage report headlines them in one dated answer,
partial while any section stands unwatched at high risk or a season
runs unready.
"""

from __future__ import annotations

from collections import Counter
from datetime import date, timedelta

from railora import network, records, values, weather
from railora import weather_activations as activations
from railora import weather_reports as reports
from railora import weather_restrictions as restrictions
from railora import weather_seasons as seasons
from railora import weather_treatment as treatment
from railora.store import Store


def reading_coverage(store: Store, on_date: str) -> values.Report:
    """Sections and stations an active reading covers on the coverage_day."""
    coverage_day = values.judged_day(on_date)
    active = weather.list_readings(store, status="active", on_date=coverage_day)
    covered_sections: set[int] = set()
    covered_stations: set[str] = set()
    coverage_phenomena: Counter[str] = Counter()
    for reading in active:
        coverage_phenomena[reading.phenomenon] += 1
        if reading.section_id is not None:
            covered_sections.add(reading.section_id)
        if reading.station_code is not None:
            covered_stations.add(reading.station_code)
    sections = network.list_sections(store)
    for section in sections:
        if section.from_code in covered_stations or section.to_code in covered_stations:
            covered_sections.add(section.id)
    uncovered = [section.label for section in sections if section.id not in covered_sections]
    coverage_stations = network.list_stations(store)
    return {
        "on_date": coverage_day,
        "active_readings": len(active),
        "phenomena": records.ranked_counter(dict(coverage_phenomena), key="phenomenon"),
        "sections_total": len(sections),
        "sections_covered": len(sections) - len(uncovered),
        "uncovered_sections": uncovered,
        "stations_total": len(coverage_stations),
        "stations_covered": len(covered_stations),
        "coverage_percent": values.ratio_percent(len(sections) - len(uncovered), len(sections)),
        "partial": bool(uncovered) and bool(active),
    }


def threshold_exceedances(store: Store, from_date: str, to_date: str) -> values.Report:
    """Readings that warranted a hard limit or closure, by phenomenon."""
    exceedance_from, exceedance_to = values.year_range(from_date, to_date)
    hard: list[values.Report] = []
    by_phenomenon: Counter[str] = Counter()
    for reading in weather.list_readings(store):
        if not exceedance_from.isoformat() <= reading.valid_on <= exceedance_to.isoformat():
            continue
        if reading.status == "withdrawn":
            continue
        assessed = reading.assessment
        if assessed.closure or (assessed.limit_kmh is not None and assessed.limit_kmh <= 60):
            by_phenomenon[reading.phenomenon] += 1
            hard.append(
                {
                    "reference": reading.reference,
                    "phenomenon": reading.phenomenon,
                    "place": reading.place,
                    "valid_on": reading.valid_on,
                    "severity": reading.severity,
                    "recommended_limit_kmh": assessed.limit_kmh,
                    "closure_recommended": assessed.closure,
                }
            )
    hard.sort(key=lambda entry: (str(entry["valid_on"]), str(entry["reference"])))
    return {
        **values.range_fields(exceedance_from, exceedance_to),
        "exceedances": len(hard),
        "closures_warranted": sum(1 for entry in hard if entry["closure_recommended"]),
        "by_phenomenon": records.ranked_counter(dict(by_phenomenon), key="phenomenon"),
        "readings": hard,
        "partial": any(entry["closure_recommended"] for entry in hard),
    }


def seasonal_coverage(store: Store, on_date: str) -> values.Report:
    """Plans covering the seasonal_day by kind, readiness and live activation."""
    seasonal_day = values.parse_date(on_date, field="on")
    covering = [plan for plan in seasons.list_plans(store) if plan.covers(seasonal_day)]
    coverage_entries = []
    for plan in covering:
        counts = seasons.checklist_counts(store, plan.code)
        coverage_entries.append(
            {
                "plan": plan.code,
                "kind": plan.kind,
                "status": plan.status,
                "checklist_total": counts["checklist_total"],
                "checklist_open": counts["checklist_open"],
                "ready": counts["ready"],
                "live_activation": plan.live_activations > 0,
                "speed_cap_kmh": plan.speed_cap_kmh,
                "extra_minutes_per_leg": plan.extra_minutes_per_leg,
            }
        )
    kinds = {str(entry["kind"]) for entry in coverage_entries if entry["status"] == "active"}
    return {
        "on_date": seasonal_day.isoformat(),
        "plans": coverage_entries,
        "kinds_covered": sorted(kinds),
        "kinds_missing": [kind for kind in seasons.PLAN_KINDS if kind not in kinds],
        "live_activations": sum(1 for entry in coverage_entries if entry["live_activation"]),
        "partial": any(
            entry["status"] == "active" and not entry["ready"] for entry in coverage_entries
        ),
    }


def treatment_coverage(store: Store, on_date: str) -> values.Report:
    """Recent and planned treatment set against sections at risk."""
    treatment_day = values.parse_date(on_date, field="on")
    recent_from = (treatment_day - timedelta(days=7)).isoformat()
    planned_to = (treatment_day + timedelta(days=7)).isoformat()
    recent = [
        run
        for run in treatment.list_runs(store, status="completed")
        if recent_from <= run.run_on <= treatment_day.isoformat()
    ]
    upcoming = [
        run
        for run in treatment.list_runs(store)
        if run.status in ("planned", "authorised")
        and treatment_day.isoformat() <= run.run_on <= planned_to
    ]
    adhesion = reports.adhesion_report(store, treatment_day.isoformat(), at_min=12 * 60)
    untreated = adhesion["untreated_high_risk"]
    return {
        "on_date": treatment_day.isoformat(),
        "completed_last_7_days": len(recent),
        "sections_treated_recently": sorted({run.section for run in recent}),
        "planned_next_7_days": len(upcoming),
        "sections_planned": sorted({run.section for run in upcoming}),
        "untreated_high_risk": untreated,
        "sand_kg_last_7_days": sum(run.sand_kg for run in recent),
        "partial": bool(untreated),
    }


def forecast_coverage(store: Store, from_date: str, to_date: str) -> values.Report:
    """Forecasts against observations, phenomenon by phenomenon."""
    forecast_from, forecast_to = values.year_range(from_date, to_date)
    coverage_forecasts: Counter[str] = Counter()
    observations: Counter[str] = Counter()
    for reading in weather.list_readings(store):
        if not forecast_from.isoformat() <= reading.valid_on <= forecast_to.isoformat():
            continue
        if reading.status == "withdrawn":
            continue
        if reading.kind == "forecast":
            coverage_forecasts[reading.phenomenon] += 1
        else:
            observations[reading.phenomenon] += 1
    coverage_entries = []
    for phenomenon in sorted(set(coverage_forecasts) | set(observations)):
        coverage_entries.append(
            {
                "phenomenon": phenomenon,
                "forecasts": coverage_forecasts[phenomenon],
                "observations": observations[phenomenon],
                "forecast_ratio_percent": values.ratio_percent(
                    coverage_forecasts[phenomenon], observations[phenomenon]
                ),
                "unforecast_observations": max(
                    0, observations[phenomenon] - coverage_forecasts[phenomenon]
                ),
            }
        )
    return {
        **values.range_fields(forecast_from, forecast_to),
        "phenomena": coverage_entries,
        "forecasts": sum(coverage_forecasts.values()),
        "observations": sum(observations.values()),
        "partial": any(
            records.as_int(entry["unforecast_observations"]) > 0 for entry in coverage_entries
        ),
    }


def coverage_report(store: Store, on_date: str) -> values.Report:
    """Reading, seasonal and treatment coverage in one dated headline."""
    headline_day = values.judged_day(on_date)
    reading = reading_coverage(store, headline_day)
    seasonal = seasonal_coverage(store, headline_day)
    treated = treatment_coverage(store, headline_day)
    running = activations.covering_activations(store, headline_day)
    return {
        "on_date": headline_day,
        "reading_coverage_percent": reading["coverage_percent"],
        "uncovered_sections": reading["uncovered_sections"],
        "seasonal_kinds_covered": seasonal["kinds_covered"],
        "seasonal_kinds_missing": seasonal["kinds_missing"],
        "live_activations": [row.reference for row in running],
        "untreated_high_risk": treated["untreated_high_risk"],
        "planned_treatment_next_7_days": treated["planned_next_7_days"],
        "partial": bool(reading["partial"] or seasonal["partial"] or treated["partial"]),
    }


def expiry_digest(store: Store, on_date: str, *, horizon_days: int = 7) -> values.Report:
    """Restrictions and activations expiring inside the horizon.

    Control plans lifts and season ends ahead: every active
    restriction expiring within the horizon, and every live
    activation whose plan validity ends inside it, soonest first.
    """
    digest_day = values.parse_date(on_date, field="on")
    horizon = values.int_range(horizon_days, "horizon_days", 1, 90)
    horizon_end = (digest_day + timedelta(days=horizon)).isoformat()
    expiring: list[values.Report] = []
    for row in restrictions.list_restrictions(store, status="active"):
        if digest_day.isoformat() <= row.expires_on <= horizon_end:
            expiring.append(
                {
                    "reference": row.reference,
                    "kind": row.kind,
                    "section": row.section,
                    "phenomenon": row.phenomenon,
                    "expires_on": row.expires_on,
                    "expires_at": values.format_clock(row.expires_min),
                    "days_left": (date.fromisoformat(row.expires_on) - digest_day).days,
                }
            )
    expiring.sort(key=lambda entry: (str(entry["expires_on"]), str(entry["reference"])))
    ending: list[values.Report] = []
    for activation in activations.list_activations(store, status="active"):
        plan = seasons.get_plan(store, activation.plan_code)
        if digest_day.isoformat() <= plan.valid_to <= horizon_end:
            ending.append(
                {
                    "reference": activation.reference,
                    "plan": activation.plan_code,
                    "kind": activation.plan_kind,
                    "plan_valid_to": plan.valid_to,
                    "days_left": (date.fromisoformat(plan.valid_to) - digest_day).days,
                }
            )
    ending.sort(key=lambda entry: (str(entry["plan_valid_to"]), str(entry["reference"])))
    return {
        "on_date": digest_day.isoformat(),
        "horizon_days": horizon,
        "horizon_end": horizon_end,
        "expiring_restrictions": expiring,
        "ending_activations": ending,
        "partial": bool(expiring or ending),
    }
