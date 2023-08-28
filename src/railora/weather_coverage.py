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


def reading_coverage(store: Store, on_date: str) -> dict[str, object]:
    """Sections and stations an active reading covers on the coverage_day."""
    coverage_day = values.parse_date(on_date, field="on").isoformat()
    active = weather.list_readings(store, status="active", on_date=coverage_day)
    covered_sections: set[int] = set()
    covered_stations: set[str] = set()
    phenomena: Counter[str] = Counter()
    for reading in active:
        phenomena[reading.phenomenon] += 1
        if reading.section_id is not None:
            covered_sections.add(reading.section_id)
        if reading.station_code is not None:
            covered_stations.add(reading.station_code)
    sections = network.list_sections(store)
    for section in sections:
        if section.from_code in covered_stations or section.to_code in covered_stations:
            covered_sections.add(section.id)
    uncovered = [
        f"{section.from_code}-{section.to_code}"
        for section in sections
        if section.id not in covered_sections
    ]
    stations = network.list_stations(store)
    return {
        "on_date": coverage_day,
        "active_readings": len(active),
        "phenomena": records.ranked_counter(dict(phenomena), key="phenomenon"),
        "sections_total": len(sections),
        "sections_covered": len(sections) - len(uncovered),
        "uncovered_sections": uncovered,
        "stations_total": len(stations),
        "stations_covered": len(covered_stations),
        "coverage_percent": values.ratio_percent(len(sections) - len(uncovered), len(sections)),
        "partial": bool(uncovered) and bool(active),
    }


def threshold_exceedances(store: Store, from_date: str, to_date: str) -> dict[str, object]:
    """Readings that warranted a hard limit or closure, by phenomenon."""
    exceedance_from, exceedance_to = values.parse_date_range(from_date, to_date, max_days=366)
    hard: list[dict[str, object]] = []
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


def seasonal_coverage(store: Store, on_date: str) -> dict[str, object]:
    """Plans covering the seasonal_day by kind, readiness and live activation."""
    seasonal_day = values.parse_date(on_date, field="on")
    covering = [plan for plan in seasons.list_plans(store) if plan.covers(seasonal_day)]
    entries = []
    for plan in covering:
        items = seasons.list_checklist(store, plan_code=plan.code)
        open_items = sum(1 for item in items if item.status == "open")
        entries.append(
            {
                "plan": plan.code,
                "kind": plan.kind,
                "status": plan.status,
                "checklist_total": len(items),
                "checklist_open": open_items,
                "ready": bool(items) and open_items == 0,
                "live_activation": plan.live_activations > 0,
                "speed_cap_kmh": plan.speed_cap_kmh,
                "extra_minutes_per_leg": plan.extra_minutes_per_leg,
            }
        )
    kinds = {str(entry["kind"]) for entry in entries if entry["status"] == "active"}
    return {
        "on_date": seasonal_day.isoformat(),
        "plans": entries,
        "kinds_covered": sorted(kinds),
        "kinds_missing": [kind for kind in seasons.PLAN_KINDS if kind not in kinds],
        "live_activations": sum(1 for entry in entries if entry["live_activation"]),
        "partial": any(entry["status"] == "active" and not entry["ready"] for entry in entries),
    }


def treatment_coverage(store: Store, on_date: str) -> dict[str, object]:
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


def forecast_coverage(store: Store, from_date: str, to_date: str) -> dict[str, object]:
    """Forecasts against observations, phenomenon by phenomenon."""
    forecast_from, forecast_to = values.parse_date_range(from_date, to_date, max_days=366)
    forecasts: Counter[str] = Counter()
    observations: Counter[str] = Counter()
    for reading in weather.list_readings(store):
        if not forecast_from.isoformat() <= reading.valid_on <= forecast_to.isoformat():
            continue
        if reading.status == "withdrawn":
            continue
        if reading.kind == "forecast":
            forecasts[reading.phenomenon] += 1
        else:
            observations[reading.phenomenon] += 1
    entries = []
    for phenomenon in sorted(set(forecasts) | set(observations)):
        entries.append(
            {
                "phenomenon": phenomenon,
                "forecasts": forecasts[phenomenon],
                "observations": observations[phenomenon],
                "forecast_ratio_percent": values.ratio_percent(
                    forecasts[phenomenon], observations[phenomenon]
                ),
                "unforecast_observations": max(0, observations[phenomenon] - forecasts[phenomenon]),
            }
        )
    return {
        **values.range_fields(forecast_from, forecast_to),
        "phenomena": entries,
        "forecasts": sum(forecasts.values()),
        "observations": sum(observations.values()),
        "partial": any(records.as_int(entry["unforecast_observations"]) > 0 for entry in entries),
    }


def coverage_report(store: Store, on_date: str) -> dict[str, object]:
    """Reading, seasonal and treatment coverage in one dated headline."""
    headline_day = values.parse_date(on_date, field="on").isoformat()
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


def expiry_digest(store: Store, on_date: str, *, horizon_days: int = 7) -> dict[str, object]:
    """Restrictions and activations expiring inside the horizon.

    Control plans lifts and season ends ahead: every active
    restriction expiring within the horizon, and every live
    activation whose plan validity ends inside it, soonest first.
    """
    digest_day = values.parse_date(on_date, field="on")
    horizon = values.int_range(horizon_days, "horizon_days", 1, 90)
    horizon_end = (digest_day + timedelta(days=horizon)).isoformat()
    expiring: list[dict[str, object]] = []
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
    ending: list[dict[str, object]] = []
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
