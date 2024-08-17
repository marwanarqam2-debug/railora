"""Weather diary: the day, week and season as a written record.

Reports count; the diary narrates. A daily diary gathers everything
the weather did on one date -- readings in window order,
restrictions imposed and lifted, treatment completed, activations
started and ended, weather delay -- into one dated record control
can file. A weekly summary rolls seven diaries into totals with the
worst day named. A season review closes a seasonal plan's story:
activations, checklist outcome, treatment during its validity and
the delay its phenomenon caused. Section and station histories give
one place its whole weather past.
"""

from __future__ import annotations

from datetime import timedelta

from railora import network, values, weather
from railora import records as diary_records
from railora import weather_activations as activations
from railora import weather_reports as reports
from railora import weather_restrictions as restrictions
from railora import weather_seasons as seasonal_plans
from railora import weather_treatment as treatment
from railora.store import Store


def daily_diary(store: Store, on_date: str) -> values.Report:
    """Everything the weather did on one date, in window order."""
    diary_day = values.judged_day(on_date)
    diary_readings = [
        diary_reading
        for diary_reading in weather.list_readings(store, on_date=diary_day)
        if diary_reading.status != "withdrawn"
    ]
    diary_readings.sort(key=lambda reading: (reading.start_min, reading.reference))
    imposed = [
        diary_row
        for diary_row in restrictions.list_restrictions(store)
        if diary_row.imposed_on == diary_day
    ]
    lifted = [
        diary_row
        for diary_row in restrictions.list_restrictions(store)
        if diary_row.lifted_on == diary_day
    ]
    completed = [
        diary_run
        for diary_run in treatment.list_runs(store, status="completed")
        if diary_run.run_on == diary_day
    ]
    started = [
        diary_row
        for diary_row in activations.list_activations(store)
        if diary_row.activated_on == diary_day
    ]
    ended = [
        diary_row
        for diary_row in activations.list_activations(store)
        if diary_row.ended_on == diary_day
    ]
    delay = reports.delay_attribution(store, diary_day, diary_day)
    return {
        "on_date": diary_day,
        "readings": [diary_reading.summary() for diary_reading in diary_readings],
        "restrictions_imposed": [imposed_row.reference for imposed_row in imposed],
        "closures_imposed": [
            diary_row.reference for diary_row in imposed if diary_row.kind == "closure"
        ],
        "restrictions_lifted": [lifted_row.reference for lifted_row in lifted],
        "treatment_completed": [completed_run.reference for completed_run in completed],
        "sand_kg_laid": sum(diary_run.sand_kg for diary_run in completed),
        "activations_started": [started_row.reference for started_row in started],
        "activations_ended": [ended_row.reference for ended_row in ended],
        "weather_delay_minutes": delay["weather_delay_minutes"],
        "total_delay_minutes": delay["total_delay_minutes"],
        "partial": bool(delay["partial"])
        or any(diary_row.kind == "closure" for diary_row in imposed),
    }


def _diary_count(diary: values.Report, key: str) -> int:
    """Length of one list field in a daily diary entry."""
    value = diary[key]
    return len(value) if isinstance(value, list) else 0


def weekly_summary(store: Store, on_date: str) -> values.Report:
    """Seven diaries rolled into totals, worst day named."""
    week_end = values.parse_date(on_date, field="on")
    week_start = week_end - timedelta(days=6)
    diaries = [
        daily_diary(store, (week_start + timedelta(days=offset)).isoformat())
        for offset in range(7)
    ]
    diary_worst = max(
        diaries,
        key=lambda diary: diary_records.as_int(diary["weather_delay_minutes"]),
        default=None,
    )
    return {
        "from": week_start.isoformat(),
        "to": week_end.isoformat(),
        "days": [
            {
                "on_date": diary["on_date"],
                "readings": _diary_count(diary, "readings"),
                "closures_imposed": _diary_count(diary, "closures_imposed"),
                "treatment_completed": _diary_count(diary, "treatment_completed"),
                "sand_kg_laid": diary["sand_kg_laid"],
                "weather_delay_minutes": diary["weather_delay_minutes"],
            }
            for diary in diaries
        ],
        "readings_total": sum(_diary_count(diary, "readings") for diary in diaries),
        "closures_total": sum(
            _diary_count(diary, "closures_imposed") for diary in diaries
        ),
        "treatment_total": sum(
            _diary_count(diary, "treatment_completed") for diary in diaries
        ),
        "sand_kg_total": sum(
            diary_records.as_int(diary["sand_kg_laid"]) for diary in diaries
        ),
        "weather_delay_total": sum(
            diary_records.as_int(diary["weather_delay_minutes"]) for diary in diaries
        ),
        "worst_day": diary_worst["on_date"]
        if diary_worst and diary_records.as_int(diary_worst["weather_delay_minutes"])
        else None,
        "partial": any(diary["partial"] for diary in diaries),
    }


def season_review(store: Store, plan_code: str) -> values.Report:
    """One seasonal plan's whole story, for the end-of-season review."""
    diary_plan = seasonal_plans.get_plan(store, plan_code)
    plan_activations = activations.list_activations(store, plan_code=diary_plan.code)
    diary_counts = seasonal_plans.checklist_counts(store, diary_plan.code)
    completed = [
        diary_run
        for diary_run in treatment.list_runs(store, status="completed")
        if diary_plan.valid_from <= diary_run.run_on <= diary_plan.valid_to
    ]
    delay = reports.delay_attribution(store, diary_plan.valid_from, diary_plan.valid_to)
    triggered = [
        diary_row for diary_row in plan_activations if diary_row.reading_id is not None
    ]
    manual = [
        diary_row for diary_row in plan_activations if diary_row.reading_id is None
    ]
    return {
        "plan": diary_plan.code,
        "kind": diary_plan.kind,
        "status": diary_plan.status,
        "valid_from": diary_plan.valid_from,
        "valid_to": diary_plan.valid_to,
        "activations": len(plan_activations),
        "triggered_activations": len(triggered),
        "manual_activations": len(manual),
        "checklist_total": diary_counts["checklist_total"],
        "checklist_done": diary_counts["checklist_done"],
        "checklist_waived": diary_counts["checklist_waived"],
        "checklist_open": diary_counts["checklist_open"],
        "readiness_percent": diary_counts["readiness_percent"],
        "treatment_completed_in_season": len(completed),
        "sand_kg_in_season": sum(diary_run.sand_kg for diary_run in completed),
        "weather_delay_minutes": delay["weather_delay_minutes"],
        "weather_share_percent": delay["weather_share_percent"],
        "partial": bool(diary_counts["checklist_open"]),
    }


def section_history(
    store: Store, section_from: str, section_to: str, *, from_date: str, to_date: str
) -> values.Report:
    """One section's weather past over a range."""
    history_from, history_to = values.year_range(from_date, to_date)
    diary_section = network.require_section(store, section_from, section_to)
    label = diary_section.label
    diary_readings = [
        diary_reading
        for diary_reading in weather.list_readings(
            store,
            section_from=diary_section.from_code,
            section_to=diary_section.to_code,
        )
        if history_from.isoformat() <= diary_reading.valid_on <= history_to.isoformat()
        and diary_reading.status != "withdrawn"
    ]
    imposed = [
        diary_row
        for diary_row in restrictions.list_restrictions(
            store,
            section_from=diary_section.from_code,
            section_to=diary_section.to_code,
        )
        if history_from.isoformat() <= diary_row.imposed_on <= history_to.isoformat()
    ]
    closures = [diary_row for diary_row in imposed if diary_row.kind == "closure"]
    completed = [
        diary_run
        for diary_run in treatment.list_runs(
            store,
            status="completed",
            section_from=diary_section.from_code,
            section_to=diary_section.to_code,
        )
        if history_from.isoformat() <= diary_run.run_on <= history_to.isoformat()
    ]
    return {
        **values.range_fields(history_from, history_to),
        "section": label,
        "line_speed_kmh": diary_section.max_speed_kmh,
        "readings": len(diary_readings),
        "critical_readings": sum(
            1
            for diary_reading in diary_readings
            if diary_reading.severity == "critical"
        ),
        "phenomena": sorted(
            {diary_reading.phenomenon for diary_reading in diary_readings}
        ),
        "restrictions": len(imposed) - len(closures),
        "closures": len(closures),
        "closure_minutes": sum(
            diary_row.ends_at - diary_row.starts_at for diary_row in closures
        ),
        "treatment_completed": len(completed),
        "sand_kg": sum(diary_run.sand_kg for diary_run in completed),
        "partial": bool(closures),
    }


def station_history(
    store: Store, station_code: str, *, from_date: str, to_date: str
) -> values.Report:
    """One station's weather past over a range."""
    history_from, history_to = values.year_range(from_date, to_date)
    station_code_checked = network.require_station_code(store, station_code)
    station = next(
        candidate
        for candidate in network.list_stations(store)
        if candidate.code == station_code_checked
    )
    diary_readings = [
        diary_reading
        for diary_reading in weather.list_readings(store, station_code=station.code)
        if history_from.isoformat() <= diary_reading.valid_on <= history_to.isoformat()
        and diary_reading.status != "withdrawn"
    ]
    touching = [
        diary_row
        for diary_row in restrictions.list_restrictions(store)
        if station.code in diary_row.section.split("-")
        and history_from.isoformat() <= diary_row.imposed_on <= history_to.isoformat()
    ]
    return {
        **values.range_fields(history_from, history_to),
        "station": station.code,
        "name": station.name,
        "readings": len(diary_readings),
        "critical_readings": sum(
            1
            for diary_reading in diary_readings
            if diary_reading.severity == "critical"
        ),
        "phenomena": sorted(
            {diary_reading.phenomenon for diary_reading in diary_readings}
        ),
        "restrictions_touching": len(touching),
        "closures_touching": sum(
            1 for diary_row in touching if diary_row.kind == "closure"
        ),
        "partial": any(diary_row.kind == "closure" for diary_row in touching),
    }
