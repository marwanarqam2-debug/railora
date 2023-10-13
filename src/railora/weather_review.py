"""Weather review: did the response work, judged after the fact.

Imposing a restriction is easy; knowing whether it helped is the
review. This module judges restriction effectiveness from delay on
the section before and after imposition, treatment effectiveness
from adhesion residual and delay after completed runs, a phenomenon
profile across a range, and an annual review that closes the year
with the numbers the next season plan is written from.
"""

from __future__ import annotations

from datetime import timedelta

from railora import records, values, weather
from railora import weather_analytics as analytics
from railora import weather_reports as reports
from railora import weather_restrictions as restrictions
from railora import weather_sand as sand
from railora import weather_seasons as seasons
from railora import weather_treatment as treatment
from railora.errors import ValidationError
from railora.store import Store


def _weather_delay_between(store: Store, start: str, end: str) -> int:
    if start > end:
        return 0
    delay = reports.delay_attribution(store, start, end)
    return records.as_int(delay["weather_delay_minutes"])


def restriction_effectiveness(store: Store, from_date: str, to_date: str) -> values.Report:
    """Weather delay in the days before and after each restriction."""
    review_from, review_to = values.year_range(from_date, to_date)
    judged: list[values.Report] = []
    for row in restrictions.list_restrictions(store):
        if not review_from.isoformat() <= row.imposed_on <= review_to.isoformat():
            continue
        imposed = values.parse_date(row.imposed_on)
        before_start = (imposed + timedelta(days=-3)).isoformat()
        before_end = (imposed + timedelta(days=-1)).isoformat()
        after_start = row.imposed_on
        after_end = (imposed + timedelta(days=2)).isoformat()
        before = _weather_delay_between(store, before_start, before_end)
        after = _weather_delay_between(store, after_start, after_end)
        judged.append(
            {
                "reference": row.reference,
                "kind": row.kind,
                "phenomenon": row.phenomenon,
                "section": row.section,
                "imposed_on": row.imposed_on,
                "limit_kmh": row.limit_kmh,
                "weather_delay_before_3_days": before,
                "weather_delay_after_3_days": after,
                "delay_change": after - before,
                "verdict": "improved"
                if after < before
                else "held"
                if after == before
                else "worsened",
            }
        )
    improved = [entry for entry in judged if entry["verdict"] == "improved"]
    worsened = [entry for entry in judged if entry["verdict"] == "worsened"]
    return {
        **values.range_fields(review_from, review_to),
        "restrictions_judged": len(judged),
        "improved": len(improved),
        "worsened": len(worsened),
        "entries": judged,
        "partial": bool(worsened),
    }


def treatment_effectiveness(store: Store, from_date: str, to_date: str) -> values.Report:
    """Completed treatment judged by delay in the days that followed."""
    review_from, review_to = values.year_range(from_date, to_date)
    judged: list[values.Report] = []
    for run in treatment.list_runs(store, status="completed"):
        if not review_from.isoformat() <= run.run_on <= review_to.isoformat():
            continue
        run_day = values.parse_date(run.run_on)
        before = _weather_delay_between(
            store,
            (run_day + timedelta(days=-2)).isoformat(),
            (run_day + timedelta(days=-1)).isoformat(),
        )
        after = _weather_delay_between(store, run.run_on, (run_day + timedelta(days=1)).isoformat())
        judged.append(
            {
                "reference": run.reference,
                "kind": run.kind,
                "section": run.section,
                "run_on": run.run_on,
                "sand_kg": run.sand_kg,
                "weather_delay_before_2_days": before,
                "weather_delay_after_2_days": after,
                "delay_change": after - before,
            }
        )
    by_kind: dict[str, values.Report] = {}
    for entry in judged:
        bucket = by_kind.setdefault(
            str(entry["kind"]), {"runs": 0, "sand_kg": 0, "delay_change": 0}
        )
        bucket["runs"] = records.as_int(bucket["runs"]) + 1
        bucket["sand_kg"] = records.as_int(bucket["sand_kg"]) + records.as_int(entry["sand_kg"])
        bucket["delay_change"] = records.as_int(bucket["delay_change"]) + records.as_int(
            entry["delay_change"]
        )
    return {
        **values.range_fields(review_from, review_to),
        "runs_judged": len(judged),
        "by_kind": by_kind,
        "entries": judged,
        "partial": any(records.as_int(entry["delay_change"]) > 0 for entry in judged),
    }


def phenomenon_profile(
    store: Store, phenomenon: str, *, from_date: str, to_date: str
) -> values.Report:
    """One phenomenon across a range: readings, response, delay."""
    profile_from, profile_to = values.year_range(from_date, to_date)
    if phenomenon not in weather.PHENOMENA:
        raise ValidationError(
            f"phenomenon must be one of {', '.join(weather.PHENOMENA)}",
            code="weather_phenomenon",
        )
    review_readings = [
        reading
        for reading in weather.list_readings(store, phenomenon=phenomenon)
        if profile_from.isoformat() <= reading.valid_on <= profile_to.isoformat()
        and reading.status != "withdrawn"
    ]
    imposed = [
        row
        for row in restrictions.list_restrictions(store, phenomenon=phenomenon)
        if profile_from.isoformat() <= row.imposed_on <= profile_to.isoformat()
    ]
    review_places = sorted({reading.place for reading in review_readings})
    return {
        **values.range_fields(profile_from, profile_to),
        "phenomenon": phenomenon,
        "readings": len(review_readings),
        "forecasts": sum(1 for reading in review_readings if reading.kind == "forecast"),
        "observations": sum(1 for reading in review_readings if reading.kind == "observed"),
        "critical": sum(1 for reading in review_readings if reading.severity == "critical"),
        "places_affected": review_places,
        "restrictions": sum(1 for row in imposed if row.kind == "restriction"),
        "closures": sum(1 for row in imposed if row.kind == "closure"),
        "closure_minutes": sum(
            row.ends_at - row.starts_at for row in imposed if row.kind == "closure"
        ),
        "lowest_limit_kmh": min(
            (row.limit_kmh for row in imposed if row.limit_kmh is not None),
            default=None,
        ),
        "partial": any(row.kind == "closure" for row in imposed),
    }


def annual_review(store: Store, year: int) -> values.Report:
    """The weather year closed: pareto, trend, sand, seasons, delay."""
    if not 2000 <= year <= 2100:
        raise ValidationError("year must be between 2000 and 2100", code="review_year")
    start = f"{year}-01-01"
    end = f"{year}-12-31"
    pareto = analytics.phenomenon_pareto(store, start, end)
    trend = analytics.monthly_trend(store, start, end)
    delay = reports.delay_attribution(store, start, end)
    stock = sand.stock_report(store, end)
    review_plans = [
        plan
        for plan in seasons.list_plans(store)
        if plan.valid_from <= end and plan.valid_to >= start
    ]
    completed = [
        run for run in treatment.list_runs(store, status="completed") if start <= run.run_on <= end
    ]
    pareto_phenomena = pareto["phenomena"]
    phenomena_entries = pareto_phenomena if isinstance(pareto_phenomena, list) else []
    return {
        "year": year,
        "dominant_phenomenon": pareto["dominant_phenomenon"],
        "readings": pareto["readings"],
        "critical_readings": sum(
            records.as_int(entry["critical"])
            for entry in phenomena_entries
            if isinstance(entry, dict)
        ),
        "worst_delay_month": trend["worst_delay_month"],
        "weather_delay_minutes": delay["weather_delay_minutes"],
        "weather_share_percent": delay["weather_share_percent"],
        "seasonal_plans": [plan.code for plan in review_plans],
        "treatment_completed": len(completed),
        "sand_laid_kg": sum(run.sand_kg for run in completed),
        "sand_balance_kg": stock["total_balance_kg"],
        "sand_stores_below_reorder": stock["stores_below_reorder"],
        "partial": bool(delay["partial"] or stock["partial"]),
    }
