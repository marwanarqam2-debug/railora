"""Weather analytics over a dated range: where the sky bites hardest.

The range report in :mod:`railora.weather_reports` answers what
happened; this module answers where to spend money and attention.
Phenomena are laid out as a Pareto so the vital few are visible,
places collect readings, restrictions and closure minutes together,
months show whether the picture is improving, and restrictions,
treatment and seasonal activations each get a summary of their own
shape: how long closures lasted, whether treatment trains ran when
planned, and how often a season was switched on by a reading rather
than by hand. Durations still running at the range last_day are counted
to that last_day, so every answer is reproducible for a stated range.
"""

from __future__ import annotations

from collections import Counter
from datetime import date, timedelta

from railora import records, values, weather
from railora import weather_activations as activations
from railora import weather_restrictions as restrictions
from railora import weather_treatment as treatment
from railora.store import Store

_PLACE_LABEL = "CASE WHEN sec.id IS NULL THEN w.station_code ELSE sec.from_code || '-' || sec.to_code END"


def phenomenon_pareto(store: Store, from_date: str, to_date: str) -> values.Report:
    """Readings by phenomenon, weighted, with cumulative share."""
    pareto_from, pareto_to = values.year_range(from_date, to_date)
    analytics_rows = records.dict_rows(
        store,
        "SELECT phenomenon, severity, COUNT(*) AS readings FROM weather_readings "
        "WHERE valid_on BETWEEN ? AND ? AND status <> 'withdrawn' "
        "GROUP BY phenomenon, severity",
        (pareto_from.isoformat(), pareto_to.isoformat()),
    )
    analytics_counts: Counter[str] = Counter()
    weighted: Counter[str] = Counter()
    critical: Counter[str] = Counter()
    for analytics_row in analytics_rows:
        phenomenon = str(analytics_row["phenomenon"])
        analytics_readings = records.as_int(analytics_row["readings"])
        analytics_counts[phenomenon] += analytics_readings
        weighted[phenomenon] += analytics_readings * values.severity_weight(
            str(analytics_row["severity"])
        )
        if analytics_row["severity"] == "critical":
            critical[phenomenon] += analytics_readings
    total = sum(analytics_counts.values())
    phenomenon_entries: list[values.Report] = []
    cumulative = 0
    for phenomenon, analytics_readings in analytics_counts.most_common():
        cumulative += analytics_readings
        phenomenon_entries.append(
            {
                "phenomenon": phenomenon,
                "readings": analytics_readings,
                "critical": critical[phenomenon],
                "weighted_score": weighted[phenomenon],
                "share_percent": values.ratio_percent(analytics_readings, total),
                "cumulative_share_percent": values.ratio_percent(cumulative, total),
            }
        )
    phenomenon_entries.sort(
        key=lambda entry: (
            -records.as_int(entry["weighted_score"]),
            str(entry["phenomenon"]),
        )
    )
    return {
        **values.range_fields(pareto_from, pareto_to),
        "phenomena": phenomenon_entries,
        "readings": total,
        "dominant_phenomenon": phenomenon_entries[0]["phenomenon"]
        if phenomenon_entries
        else None,
        "partial": any(
            records.as_int(analytics_entry["critical"]) > 0
            for analytics_entry in phenomenon_entries
        ),
    }


def monthly_trend(store: Store, from_date: str, to_date: str) -> values.Report:
    """Month by month: readings, closures, treatment and weather delay."""
    trend_from, trend_to = values.year_range(from_date, to_date)
    analytics_months: dict[str, values.Report] = {}
    cursor = trend_from.replace(day=1)
    while cursor <= trend_to:
        key = cursor.isoformat()[:7]
        analytics_months[key] = {
            "month": key,
            "readings": 0,
            "critical_readings": 0,
            "restrictions": 0,
            "closures": 0,
            "treatment_completed": 0,
            "weather_delay_minutes": 0,
        }
        cursor = (cursor + timedelta(days=32)).replace(day=1)

    def bump(day: str, field: str, amount: int = 1) -> None:
        analytics_entry = analytics_months.get(day[:7])
        if analytics_entry is not None:
            analytics_entry[field] = records.as_int(analytics_entry[field]) + amount

    for analytics_reading in weather.list_readings(store):
        if (
            trend_from.isoformat() <= analytics_reading.valid_on <= trend_to.isoformat()
            and analytics_reading.status != "withdrawn"
        ):
            bump(analytics_reading.valid_on, "readings")
            if analytics_reading.severity == "critical":
                bump(analytics_reading.valid_on, "critical_readings")
    for analytics_row in restrictions.list_restrictions(store):
        if trend_from.isoformat() <= analytics_row.imposed_on <= trend_to.isoformat():
            bump(
                analytics_row.imposed_on,
                "closures" if analytics_row.kind == "closure" else "restrictions",
            )
    for analytics_run in treatment.list_runs(store, status="completed"):
        if trend_from.isoformat() <= analytics_run.run_on <= trend_to.isoformat():
            bump(analytics_run.run_on, "treatment_completed")
    delay_rows = records.dict_rows(
        store,
        "SELECT substr(s.service_date, 1, 7) AS month, "
        "COALESCE(SUM(i.delay_min), 0) AS delay_minutes FROM incidents i "
        "JOIN services s ON s.id = i.service_id WHERE i.category = 'weather' "
        "AND s.service_date BETWEEN ? AND ? GROUP BY month",
        (trend_from.isoformat(), trend_to.isoformat()),
    )
    for delay_row in delay_rows:
        bump(
            str(delay_row["month"]) + "-01",
            "weather_delay_minutes",
            records.as_int(delay_row["delay_minutes"]),
        )
    monthly_entries = [analytics_months[key] for key in sorted(analytics_months)]
    analytics_worst = max(
        monthly_entries,
        key=lambda entry: records.as_int(entry["weather_delay_minutes"]),
        default=None,
    )
    return {
        **values.range_fields(trend_from, trend_to),
        "months": monthly_entries,
        "worst_delay_month": analytics_worst["month"]
        if analytics_worst and records.as_int(analytics_worst["weather_delay_minutes"])
        else None,
        "partial": any(
            records.as_int(analytics_entry["critical_readings"]) > 0
            for analytics_entry in monthly_entries
        ),
    }


def place_summary(store: Store, from_date: str, to_date: str) -> values.Report:
    """Readings, restrictions and closure minutes collected by place."""
    place_from, place_to = values.year_range(from_date, to_date)
    reading_rows = records.dict_rows(
        store,
        "SELECT CASE WHEN sec.id IS NULL THEN w.station_code "
        "ELSE sec.from_code || '-' || sec.to_code END AS place, COUNT(*) AS readings, "
        "SUM(CASE WHEN w.severity = 'critical' THEN 1 ELSE 0 END) AS critical "
        "FROM weather_readings w LEFT JOIN sections sec ON sec.id = w.section_id "
        "WHERE w.valid_on BETWEEN ? AND ? AND w.status <> 'withdrawn' GROUP BY place",
        (place_from.isoformat(), place_to.isoformat()),
    )
    analytics_places: dict[str, values.Report] = {}
    for analytics_row in reading_rows:
        analytics_places[str(analytics_row["place"])] = {
            "place": analytics_row["place"],
            "readings": records.as_int(analytics_row["readings"]),
            "critical_readings": records.as_int(analytics_row["critical"]),
            "restrictions": 0,
            "closures": 0,
            "closure_minutes": 0,
        }
    for imposed in restrictions.list_restrictions(store):
        if not place_from.isoformat() <= imposed.imposed_on <= place_to.isoformat():
            continue
        analytics_entry = analytics_places.setdefault(
            imposed.section,
            {
                "place": imposed.section,
                "readings": 0,
                "critical_readings": 0,
                "restrictions": 0,
                "closures": 0,
                "closure_minutes": 0,
            },
        )
        if imposed.kind == "closure":
            analytics_entry["closures"] = (
                records.as_int(analytics_entry["closures"]) + 1
            )
            analytics_entry["closure_minutes"] = records.as_int(
                analytics_entry["closure_minutes"]
            ) + (imposed.ends_at - imposed.starts_at)
        else:
            analytics_entry["restrictions"] = (
                records.as_int(analytics_entry["restrictions"]) + 1
            )
    place_entries = sorted(
        analytics_places.values(),
        key=lambda entry: (
            -records.as_int(entry["closure_minutes"]),
            -records.as_int(entry["critical_readings"]),
            str(entry["place"]),
        ),
    )
    return {
        **values.range_fields(place_from, place_to),
        "places": place_entries,
        "places_affected": len(place_entries),
        "partial": any(
            records.as_int(analytics_entry["closures"]) > 0
            for analytics_entry in place_entries
        ),
    }


def restriction_summary(store: Store, from_date: str, to_date: str) -> values.Report:
    """Restrictions by kind and phenomenon, durations and the longest."""
    restriction_from, restriction_to = values.year_range(from_date, to_date)
    imposed = [
        analytics_row
        for analytics_row in restrictions.list_restrictions(store)
        if restriction_from.isoformat()
        <= analytics_row.imposed_on
        <= restriction_to.isoformat()
    ]
    range_end = weather.moment(restriction_to.isoformat(), 1440)
    by_phenomenon: Counter[str] = Counter()
    durations: list[int] = []
    longest: restrictions.WeatherRestriction | None = None
    for analytics_row in imposed:
        by_phenomenon[analytics_row.phenomenon] += 1
        duration = min(analytics_row.ends_at, range_end) - analytics_row.starts_at
        durations.append(max(0, duration))
        if (
            longest is None
            or duration > min(longest.ends_at, range_end) - longest.starts_at
        ):
            longest = analytics_row
    closures = [
        analytics_row for analytics_row in imposed if analytics_row.kind == "closure"
    ]
    return {
        **values.range_fields(restriction_from, restriction_to),
        "imposed": len(imposed),
        "closures": len(closures),
        "lifted": sum(
            1 for analytics_row in imposed if analytics_row.status == "lifted"
        ),
        "still_active": sum(
            1 for analytics_row in imposed if analytics_row.status == "active"
        ),
        "by_phenomenon": records.ranked_counter(dict(by_phenomenon), key="phenomenon"),
        "mean_duration_minutes": values.mean_or_none(sum(durations), len(durations)),
        "longest_reference": longest.reference if longest else None,
        "longest_kind": longest.kind if longest else None,
        "closure_minutes": sum(
            max(0, min(analytics_row.ends_at, range_end) - analytics_row.starts_at)
            for analytics_row in closures
        ),
        "partial": any(
            analytics_row.status == "active" and analytics_row.kind == "closure"
            for analytics_row in imposed
        ),
    }


def treatment_summary(store: Store, from_date: str, to_date: str) -> values.Report:
    """Treatment runs by kind: planned against completed, sand laid."""
    treatment_from, treatment_to = values.year_range(from_date, to_date)
    analytics_runs = [
        analytics_row
        for analytics_row in treatment.list_runs(store)
        if treatment_from.isoformat()
        <= analytics_row.run_on
        <= treatment_to.isoformat()
    ]
    treatment_kinds: dict[str, values.Report] = {}
    for analytics_run in analytics_runs:
        analytics_entry = treatment_kinds.setdefault(
            analytics_run.kind,
            {
                "kind": analytics_run.kind,
                "planned": 0,
                "authorised": 0,
                "completed": 0,
                "cancelled": 0,
                "sand_kg": 0,
                "minutes": 0,
            },
        )
        analytics_entry[analytics_run.status] = (
            records.as_int(analytics_entry[analytics_run.status]) + 1
        )
        if analytics_run.status == "completed":
            analytics_entry["sand_kg"] = (
                records.as_int(analytics_entry["sand_kg"]) + analytics_run.sand_kg
            )
            analytics_entry["minutes"] = records.as_int(analytics_entry["minutes"]) + (
                analytics_run.ends_at - analytics_run.starts_at
            )
    treatment_entries = []
    for analytics_entry in treatment_kinds.values():
        settled = records.as_int(analytics_entry["completed"]) + records.as_int(
            analytics_entry["cancelled"]
        )
        analytics_entry["completion_rate_percent"] = values.ratio_percent(
            records.as_int(analytics_entry["completed"]), settled
        )
        analytics_entry["mean_minutes"] = values.mean_or_none(
            records.as_int(analytics_entry["minutes"]),
            records.as_int(analytics_entry["completed"]),
        )
        treatment_entries.append(analytics_entry)
    treatment_entries.sort(key=lambda entry: str(entry["kind"]))
    return {
        **values.range_fields(treatment_from, treatment_to),
        "treatment_kinds": treatment_entries,
        "runs": len(analytics_runs),
        "completed": sum(
            1 for analytics_row in analytics_runs if analytics_row.status == "completed"
        ),
        "cancelled": sum(
            1 for analytics_row in analytics_runs if analytics_row.status == "cancelled"
        ),
        "sand_kg": sum(
            analytics_row.sand_kg
            for analytics_row in analytics_runs
            if analytics_row.status == "completed"
        ),
        "partial": any(
            analytics_row.status == "planned" for analytics_row in analytics_runs
        ),
    }


def activation_summary(store: Store, from_date: str, to_date: str) -> values.Report:
    """Seasonal activations by kind, triggered against manual, durations."""
    activation_from, activation_to = values.year_range(from_date, to_date)
    started = [
        analytics_row
        for analytics_row in activations.list_activations(store)
        if activation_from.isoformat()
        <= analytics_row.activated_on
        <= activation_to.isoformat()
    ]
    activation_kinds: dict[str, values.Report] = {}
    for analytics_row in started:
        analytics_entry = activation_kinds.setdefault(
            analytics_row.plan_kind,
            {
                "kind": analytics_row.plan_kind,
                "activations": 0,
                "triggered": 0,
                "manual": 0,
                "still_active": 0,
                "days": 0,
            },
        )
        analytics_entry["activations"] = (
            records.as_int(analytics_entry["activations"]) + 1
        )
        analytics_entry[
            "manual" if analytics_row.reading_id is None else "triggered"
        ] = (
            records.as_int(
                analytics_entry[
                    "manual" if analytics_row.reading_id is None else "triggered"
                ]
            )
            + 1
        )
        if analytics_row.status == "active":
            analytics_entry["still_active"] = (
                records.as_int(analytics_entry["still_active"]) + 1
            )
        ended = (
            date.fromisoformat(analytics_row.ended_on)
            if analytics_row.ended_on
            else activation_to
        )
        analytics_entry["days"] = records.as_int(analytics_entry["days"]) + max(
            0, (ended - date.fromisoformat(analytics_row.activated_on)).days
        )
    activation_entries = []
    for analytics_entry in activation_kinds.values():
        analytics_entry["mean_days"] = values.mean_or_none(
            records.as_int(analytics_entry["days"]),
            records.as_int(analytics_entry["activations"]),
        )
        activation_entries.append(analytics_entry)
    activation_entries.sort(key=lambda entry: str(entry["kind"]))
    return {
        **values.range_fields(activation_from, activation_to),
        "activation_kinds": activation_entries,
        "activations": len(started),
        "manual": sum(
            1 for analytics_row in started if analytics_row.reading_id is None
        ),
        "triggered": sum(
            1 for analytics_row in started if analytics_row.reading_id is not None
        ),
        "partial": any(analytics_row.status == "active" for analytics_row in started),
    }
