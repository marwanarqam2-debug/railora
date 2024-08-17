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
    for coverage_reading in active:
        coverage_phenomena[coverage_reading.phenomenon] += 1
        if coverage_reading.section_id is not None:
            covered_sections.add(coverage_reading.section_id)
        if coverage_reading.station_code is not None:
            covered_stations.add(coverage_reading.station_code)
    sections = network.list_sections(store)
    for coverage_section in sections:
        if (
            coverage_section.from_code in covered_stations
            or coverage_section.to_code in covered_stations
        ):
            covered_sections.add(coverage_section.id)
    uncovered = [
        coverage_section.label
        for coverage_section in sections
        if coverage_section.id not in covered_sections
    ]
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
        "coverage_percent": values.ratio_percent(
            len(sections) - len(uncovered), len(sections)
        ),
        "partial": bool(uncovered) and bool(active),
    }


def threshold_exceedances(store: Store, from_date: str, to_date: str) -> values.Report:
    """Readings that warranted a hard limit or closure, by phenomenon."""
    exceedance_from, exceedance_to = values.year_range(from_date, to_date)
    hard: list[values.Report] = []
    by_phenomenon: Counter[str] = Counter()
    for coverage_reading in weather.list_readings(store):
        if (
            not exceedance_from.isoformat()
            <= coverage_reading.valid_on
            <= exceedance_to.isoformat()
        ):
            continue
        if coverage_reading.status == "withdrawn":
            continue
        assessed = coverage_reading.assessment
        if assessed.closure or (
            assessed.limit_kmh is not None and assessed.limit_kmh <= 60
        ):
            by_phenomenon[coverage_reading.phenomenon] += 1
            hard.append(
                {
                    "reference": coverage_reading.reference,
                    "phenomenon": coverage_reading.phenomenon,
                    "place": coverage_reading.place,
                    "valid_on": coverage_reading.valid_on,
                    "severity": coverage_reading.severity,
                    "recommended_limit_kmh": assessed.limit_kmh,
                    "closure_recommended": assessed.closure,
                }
            )
    hard.sort(key=lambda entry: (str(entry["valid_on"]), str(entry["reference"])))
    return {
        **values.range_fields(exceedance_from, exceedance_to),
        "exceedances": len(hard),
        "closures_warranted": sum(
            1 for coverage_entry in hard if coverage_entry["closure_recommended"]
        ),
        "by_phenomenon": records.ranked_counter(dict(by_phenomenon), key="phenomenon"),
        "readings": hard,
        "partial": any(
            coverage_entry["closure_recommended"] for coverage_entry in hard
        ),
    }


def seasonal_coverage(store: Store, on_date: str) -> values.Report:
    """Plans covering the seasonal_day by kind, readiness and live activation."""
    seasonal_day = values.parse_date(on_date, field="on")
    covering = [
        coverage_plan
        for coverage_plan in seasons.list_plans(store)
        if coverage_plan.covers(seasonal_day)
    ]
    coverage_entries = []
    for coverage_plan in covering:
        coverage_counts = seasons.checklist_counts(store, coverage_plan.code)
        coverage_entries.append(
            {
                "plan": coverage_plan.code,
                "kind": coverage_plan.kind,
                "status": coverage_plan.status,
                "checklist_total": coverage_counts["checklist_total"],
                "checklist_open": coverage_counts["checklist_open"],
                "ready": coverage_counts["ready"],
                "live_activation": coverage_plan.live_activations > 0,
                "speed_cap_kmh": coverage_plan.speed_cap_kmh,
                "extra_minutes_per_leg": coverage_plan.extra_minutes_per_leg,
            }
        )
    kinds = {
        str(coverage_entry["kind"])
        for coverage_entry in coverage_entries
        if coverage_entry["status"] == "active"
    }
    return {
        "on_date": seasonal_day.isoformat(),
        "plans": coverage_entries,
        "kinds_covered": sorted(kinds),
        "kinds_missing": [kind for kind in seasons.PLAN_KINDS if kind not in kinds],
        "live_activations": sum(
            1
            for coverage_entry in coverage_entries
            if coverage_entry["live_activation"]
        ),
        "partial": any(
            coverage_entry["status"] == "active" and not coverage_entry["ready"]
            for coverage_entry in coverage_entries
        ),
    }


def treatment_coverage(store: Store, on_date: str) -> values.Report:
    """Recent and planned treatment set against sections at risk."""
    treatment_day = values.parse_date(on_date, field="on")
    recent_from = (treatment_day - timedelta(days=7)).isoformat()
    planned_to = (treatment_day + timedelta(days=7)).isoformat()
    recent = [
        coverage_run
        for coverage_run in treatment.list_runs(store, status="completed")
        if recent_from <= coverage_run.run_on <= treatment_day.isoformat()
    ]
    upcoming = [
        coverage_run
        for coverage_run in treatment.list_runs(store)
        if coverage_run.status in ("planned", "authorised")
        and treatment_day.isoformat() <= coverage_run.run_on <= planned_to
    ]
    adhesion = reports.adhesion_report(store, treatment_day.isoformat(), at_min=12 * 60)
    untreated = adhesion["untreated_high_risk"]
    return {
        "on_date": treatment_day.isoformat(),
        "completed_last_7_days": len(recent),
        "sections_treated_recently": sorted(
            {coverage_run.section for coverage_run in recent}
        ),
        "planned_next_7_days": len(upcoming),
        "sections_planned": sorted({coverage_run.section for coverage_run in upcoming}),
        "untreated_high_risk": untreated,
        "sand_kg_last_7_days": sum(coverage_run.sand_kg for coverage_run in recent),
        "partial": bool(untreated),
    }


def forecast_coverage(store: Store, from_date: str, to_date: str) -> values.Report:
    """Forecasts against observations, phenomenon by phenomenon."""
    forecast_from, forecast_to = values.year_range(from_date, to_date)
    coverage_forecasts: Counter[str] = Counter()
    observations: Counter[str] = Counter()
    for coverage_reading in weather.list_readings(store):
        if (
            not forecast_from.isoformat()
            <= coverage_reading.valid_on
            <= forecast_to.isoformat()
        ):
            continue
        if coverage_reading.status == "withdrawn":
            continue
        if coverage_reading.kind == "forecast":
            coverage_forecasts[coverage_reading.phenomenon] += 1
        else:
            observations[coverage_reading.phenomenon] += 1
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
            records.as_int(coverage_entry["unforecast_observations"]) > 0
            for coverage_entry in coverage_entries
        ),
    }


def coverage_report(store: Store, on_date: str) -> values.Report:
    """Reading, seasonal and treatment coverage in one dated headline."""
    headline_day = values.judged_day(on_date)
    coverage_reading = reading_coverage(store, headline_day)
    coverage_seasonal = seasonal_coverage(store, headline_day)
    coverage_treated = treatment_coverage(store, headline_day)
    running = activations.covering_activations(store, headline_day)
    return {
        "on_date": headline_day,
        "reading_coverage_percent": coverage_reading["coverage_percent"],
        "uncovered_sections": coverage_reading["uncovered_sections"],
        "seasonal_kinds_covered": coverage_seasonal["kinds_covered"],
        "seasonal_kinds_missing": coverage_seasonal["kinds_missing"],
        "live_activations": [coverage_row.reference for coverage_row in running],
        "untreated_high_risk": coverage_treated["untreated_high_risk"],
        "planned_treatment_next_7_days": coverage_treated["planned_next_7_days"],
        "partial": bool(
            coverage_reading["partial"]
            or coverage_seasonal["partial"]
            or coverage_treated["partial"]
        ),
    }


def expiry_digest(
    store: Store, on_date: str, *, horizon_days: int = 7
) -> values.Report:
    """Restrictions and activations expiring inside the horizon.

    Control plans lifts and season ends ahead: every active
    restriction expiring within the horizon, and every live
    activation whose plan validity ends inside it, soonest first.
    """
    digest_day = values.parse_date(on_date, field="on")
    horizon = values.int_range(horizon_days, "horizon_days", 1, 90)
    horizon_end = (digest_day + timedelta(days=horizon)).isoformat()
    coverage_expiring: list[values.Report] = []
    for coverage_row in restrictions.list_restrictions(store, status="active"):
        if digest_day.isoformat() <= coverage_row.expires_on <= horizon_end:
            coverage_expiring.append(
                {
                    "reference": coverage_row.reference,
                    "kind": coverage_row.kind,
                    "section": coverage_row.section,
                    "phenomenon": coverage_row.phenomenon,
                    "expires_on": coverage_row.expires_on,
                    "expires_at": values.format_clock(coverage_row.expires_min),
                    "days_left": (
                        date.fromisoformat(coverage_row.expires_on) - digest_day
                    ).days,
                }
            )
    coverage_expiring.sort(
        key=lambda entry: (str(entry["expires_on"]), str(entry["reference"]))
    )
    ending: list[values.Report] = []
    for activation in activations.list_activations(store, status="active"):
        coverage_plan = seasons.get_plan(store, activation.plan_code)
        if digest_day.isoformat() <= coverage_plan.valid_to <= horizon_end:
            ending.append(
                {
                    "reference": activation.reference,
                    "plan": activation.plan_code,
                    "kind": activation.plan_kind,
                    "plan_valid_to": coverage_plan.valid_to,
                    "days_left": (
                        date.fromisoformat(coverage_plan.valid_to) - digest_day
                    ).days,
                }
            )
    ending.sort(
        key=lambda entry: (str(entry["plan_valid_to"]), str(entry["reference"]))
    )
    return {
        "on_date": digest_day.isoformat(),
        "horizon_days": horizon,
        "horizon_end": horizon_end,
        "expiring_restrictions": coverage_expiring,
        "ending_activations": ending,
        "partial": bool(coverage_expiring or ending),
    }
