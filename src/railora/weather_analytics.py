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

_SEVERITY_WEIGHT = {"minor": 1, "major": 3, "critical": 9}
_PLACE_LABEL = (
    "CASE WHEN sec.id IS NULL THEN w.station_code ELSE sec.from_code || '-' || sec.to_code END"
)


def _range(from_date: str, to_date: str) -> tuple[date, date]:
    """An analytics range, capped at a year like the range report."""
    return values.parse_date_range(from_date, to_date, max_days=366)


def _mean(total: int, count: int) -> float | None:
    """A one-decimal mean, or None when there is nothing to average."""
    return round(total / count, 1) if count else None


def phenomenon_pareto(store: Store, from_date: str, to_date: str) -> dict[str, object]:
    """Readings by phenomenon, weighted, with cumulative share."""
    pareto_from, pareto_to = _range(from_date, to_date)
    rows = records.dict_rows(
        store,
        "SELECT phenomenon, severity, COUNT(*) AS readings FROM weather_readings "
        "WHERE valid_on BETWEEN ? AND ? AND status <> 'withdrawn' "
        "GROUP BY phenomenon, severity",
        (pareto_from.isoformat(), pareto_to.isoformat()),
    )
    counts: Counter[str] = Counter()
    weighted: Counter[str] = Counter()
    critical: Counter[str] = Counter()
    for row in rows:
        phenomenon = str(row["phenomenon"])
        readings = records.as_int(row["readings"])
        counts[phenomenon] += readings
        weighted[phenomenon] += readings * _SEVERITY_WEIGHT[str(row["severity"])]
        if row["severity"] == "critical":
            critical[phenomenon] += readings
    total = sum(counts.values())
    phenomenon_entries: list[dict[str, object]] = []
    cumulative = 0
    for phenomenon, readings in counts.most_common():
        cumulative += readings
        phenomenon_entries.append(
            {
                "phenomenon": phenomenon,
                "readings": readings,
                "critical": critical[phenomenon],
                "weighted_score": weighted[phenomenon],
                "share_percent": values.ratio_percent(readings, total),
                "cumulative_share_percent": values.ratio_percent(cumulative, total),
            }
        )
    phenomenon_entries.sort(
        key=lambda entry: (-records.as_int(entry["weighted_score"]), str(entry["phenomenon"]))
    )
    return {
        **values.range_fields(pareto_from, pareto_to),
        "phenomena": phenomenon_entries,
        "readings": total,
        "dominant_phenomenon": phenomenon_entries[0]["phenomenon"] if phenomenon_entries else None,
        "partial": any(records.as_int(entry["critical"]) > 0 for entry in phenomenon_entries),
    }


def monthly_trend(store: Store, from_date: str, to_date: str) -> dict[str, object]:
    """Month by month: readings, closures, treatment and weather delay."""
    trend_from, trend_to = _range(from_date, to_date)
    months: dict[str, dict[str, object]] = {}
    cursor = trend_from.replace(day=1)
    while cursor <= trend_to:
        key = cursor.isoformat()[:7]
        months[key] = {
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
        entry = months.get(day[:7])
        if entry is not None:
            entry[field] = records.as_int(entry[field]) + amount

    for reading in weather.list_readings(store):
        if (
            trend_from.isoformat() <= reading.valid_on <= trend_to.isoformat()
            and reading.status != "withdrawn"
        ):
            bump(reading.valid_on, "readings")
            if reading.severity == "critical":
                bump(reading.valid_on, "critical_readings")
    for row in restrictions.list_restrictions(store):
        if trend_from.isoformat() <= row.imposed_on <= trend_to.isoformat():
            bump(row.imposed_on, "closures" if row.kind == "closure" else "restrictions")
    for run in treatment.list_runs(store, status="completed"):
        if trend_from.isoformat() <= run.run_on <= trend_to.isoformat():
            bump(run.run_on, "treatment_completed")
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
    monthly_entries = [months[key] for key in sorted(months)]
    worst = max(
        monthly_entries,
        key=lambda entry: records.as_int(entry["weather_delay_minutes"]),
        default=None,
    )
    return {
        **values.range_fields(trend_from, trend_to),
        "months": monthly_entries,
        "worst_delay_month": worst["month"]
        if worst and records.as_int(worst["weather_delay_minutes"])
        else None,
        "partial": any(records.as_int(entry["critical_readings"]) > 0 for entry in monthly_entries),
    }


def place_summary(store: Store, from_date: str, to_date: str) -> dict[str, object]:
    """Readings, restrictions and closure minutes collected by place."""
    place_from, place_to = _range(from_date, to_date)
    reading_rows = records.dict_rows(
        store,
        "SELECT CASE WHEN sec.id IS NULL THEN w.station_code "
        "ELSE sec.from_code || '-' || sec.to_code END AS place, COUNT(*) AS readings, "
        "SUM(CASE WHEN w.severity = 'critical' THEN 1 ELSE 0 END) AS critical "
        "FROM weather_readings w LEFT JOIN sections sec ON sec.id = w.section_id "
        "WHERE w.valid_on BETWEEN ? AND ? AND w.status <> 'withdrawn' GROUP BY place",
        (place_from.isoformat(), place_to.isoformat()),
    )
    places: dict[str, dict[str, object]] = {}
    for row in reading_rows:
        places[str(row["place"])] = {
            "place": row["place"],
            "readings": records.as_int(row["readings"]),
            "critical_readings": records.as_int(row["critical"]),
            "restrictions": 0,
            "closures": 0,
            "closure_minutes": 0,
        }
    for imposed in restrictions.list_restrictions(store):
        if not place_from.isoformat() <= imposed.imposed_on <= place_to.isoformat():
            continue
        entry = places.setdefault(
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
            entry["closures"] = records.as_int(entry["closures"]) + 1
            entry["closure_minutes"] = records.as_int(entry["closure_minutes"]) + (
                imposed.ends_at - imposed.starts_at
            )
        else:
            entry["restrictions"] = records.as_int(entry["restrictions"]) + 1
    place_entries = sorted(
        places.values(),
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
        "partial": any(records.as_int(entry["closures"]) > 0 for entry in place_entries),
    }


def restriction_summary(store: Store, from_date: str, to_date: str) -> dict[str, object]:
    """Restrictions by kind and phenomenon, durations and the longest."""
    restriction_from, restriction_to = _range(from_date, to_date)
    imposed = [
        row
        for row in restrictions.list_restrictions(store)
        if restriction_from.isoformat() <= row.imposed_on <= restriction_to.isoformat()
    ]
    range_end = weather.moment(restriction_to.isoformat(), 1440)
    by_phenomenon: Counter[str] = Counter()
    durations: list[int] = []
    longest: restrictions.WeatherRestriction | None = None
    for row in imposed:
        by_phenomenon[row.phenomenon] += 1
        duration = min(row.ends_at, range_end) - row.starts_at
        durations.append(max(0, duration))
        if longest is None or duration > min(longest.ends_at, range_end) - longest.starts_at:
            longest = row
    closures = [row for row in imposed if row.kind == "closure"]
    return {
        **values.range_fields(restriction_from, restriction_to),
        "imposed": len(imposed),
        "closures": len(closures),
        "lifted": sum(1 for row in imposed if row.status == "lifted"),
        "still_active": sum(1 for row in imposed if row.status == "active"),
        "by_phenomenon": records.ranked_counter(dict(by_phenomenon), key="phenomenon"),
        "mean_duration_minutes": _mean(sum(durations), len(durations)),
        "longest_reference": longest.reference if longest else None,
        "longest_kind": longest.kind if longest else None,
        "closure_minutes": sum(
            max(0, min(row.ends_at, range_end) - row.starts_at) for row in closures
        ),
        "partial": any(row.status == "active" and row.kind == "closure" for row in imposed),
    }


def treatment_summary(store: Store, from_date: str, to_date: str) -> dict[str, object]:
    """Treatment runs by kind: planned against completed, sand laid."""
    treatment_from, treatment_to = _range(from_date, to_date)
    runs = [
        row
        for row in treatment.list_runs(store)
        if treatment_from.isoformat() <= row.run_on <= treatment_to.isoformat()
    ]
    treatment_kinds: dict[str, dict[str, object]] = {}
    for run in runs:
        entry = treatment_kinds.setdefault(
            run.kind,
            {
                "kind": run.kind,
                "planned": 0,
                "authorised": 0,
                "completed": 0,
                "cancelled": 0,
                "sand_kg": 0,
                "minutes": 0,
            },
        )
        entry[run.status] = records.as_int(entry[run.status]) + 1
        if run.status == "completed":
            entry["sand_kg"] = records.as_int(entry["sand_kg"]) + run.sand_kg
            entry["minutes"] = records.as_int(entry["minutes"]) + (run.ends_at - run.starts_at)
    treatment_entries = []
    for entry in treatment_kinds.values():
        settled = records.as_int(entry["completed"]) + records.as_int(entry["cancelled"])
        entry["completion_rate_percent"] = values.ratio_percent(
            records.as_int(entry["completed"]), settled
        )
        entry["mean_minutes"] = _mean(
            records.as_int(entry["minutes"]), records.as_int(entry["completed"])
        )
        treatment_entries.append(entry)
    treatment_entries.sort(key=lambda entry: str(entry["kind"]))
    return {
        **values.range_fields(treatment_from, treatment_to),
        "treatment_kinds": treatment_entries,
        "runs": len(runs),
        "completed": sum(1 for row in runs if row.status == "completed"),
        "cancelled": sum(1 for row in runs if row.status == "cancelled"),
        "sand_kg": sum(row.sand_kg for row in runs if row.status == "completed"),
        "partial": any(row.status == "planned" for row in runs),
    }


def activation_summary(store: Store, from_date: str, to_date: str) -> dict[str, object]:
    """Seasonal activations by kind, triggered against manual, durations."""
    activation_from, activation_to = _range(from_date, to_date)
    started = [
        row
        for row in activations.list_activations(store)
        if activation_from.isoformat() <= row.activated_on <= activation_to.isoformat()
    ]
    activation_kinds: dict[str, dict[str, object]] = {}
    for row in started:
        entry = activation_kinds.setdefault(
            row.plan_kind,
            {
                "kind": row.plan_kind,
                "activations": 0,
                "triggered": 0,
                "manual": 0,
                "still_active": 0,
                "days": 0,
            },
        )
        entry["activations"] = records.as_int(entry["activations"]) + 1
        entry["manual" if row.reading_id is None else "triggered"] = (
            records.as_int(entry["manual" if row.reading_id is None else "triggered"]) + 1
        )
        if row.status == "active":
            entry["still_active"] = records.as_int(entry["still_active"]) + 1
        ended = date.fromisoformat(row.ended_on) if row.ended_on else activation_to
        entry["days"] = records.as_int(entry["days"]) + max(
            0, (ended - date.fromisoformat(row.activated_on)).days
        )
    activation_entries = []
    for entry in activation_kinds.values():
        entry["mean_days"] = _mean(
            records.as_int(entry["days"]), records.as_int(entry["activations"])
        )
        activation_entries.append(entry)
    activation_entries.sort(key=lambda entry: str(entry["kind"]))
    return {
        **values.range_fields(activation_from, activation_to),
        "activation_kinds": activation_entries,
        "activations": len(started),
        "manual": sum(1 for row in started if row.reading_id is None),
        "triggered": sum(1 for row in started if row.reading_id is not None),
        "partial": any(row.status == "active" for row in started),
    }
