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
from railora import weather_seasons as seasons
from railora import weather_treatment as treatment
from railora.store import Store


def daily_diary(store: Store, on_date: str) -> dict[str, object]:
    """Everything the weather did on one date, in window order."""
    diary_day = values.parse_date(on_date, field="on").isoformat()
    readings = [
        reading
        for reading in weather.list_readings(store, on_date=diary_day)
        if reading.status != "withdrawn"
    ]
    readings.sort(key=lambda reading: (reading.start_min, reading.reference))
    imposed = [row for row in restrictions.list_restrictions(store) if row.imposed_on == diary_day]
    lifted = [row for row in restrictions.list_restrictions(store) if row.lifted_on == diary_day]
    completed = [
        run for run in treatment.list_runs(store, status="completed") if run.run_on == diary_day
    ]
    started = [row for row in activations.list_activations(store) if row.activated_on == diary_day]
    ended = [row for row in activations.list_activations(store) if row.ended_on == diary_day]
    delay = reports.delay_attribution(store, diary_day, diary_day)
    return {
        "on_date": diary_day,
        "readings": [
            {
                "reference": reading.reference,
                "kind": reading.kind,
                "phenomenon": reading.phenomenon,
                "severity": reading.severity,
                "place": reading.place,
                "window": values.clock_window(reading.start_min, reading.end_min),
                "recommended_limit_kmh": reading.assessment.limit_kmh,
                "closure_recommended": reading.assessment.closure,
            }
            for reading in readings
        ],
        "restrictions_imposed": [imposed_row.reference for imposed_row in imposed],
        "closures_imposed": [row.reference for row in imposed if row.kind == "closure"],
        "restrictions_lifted": [lifted_row.reference for lifted_row in lifted],
        "treatment_completed": [completed_run.reference for completed_run in completed],
        "sand_kg_laid": sum(run.sand_kg for run in completed),
        "activations_started": [started_row.reference for started_row in started],
        "activations_ended": [ended_row.reference for ended_row in ended],
        "weather_delay_minutes": delay["weather_delay_minutes"],
        "total_delay_minutes": delay["total_delay_minutes"],
        "partial": bool(delay["partial"]) or any(row.kind == "closure" for row in imposed),
    }


def _diary_count(diary: dict[str, object], key: str) -> int:
    """Length of one list field in a daily diary entry."""
    value = diary[key]
    return len(value) if isinstance(value, list) else 0


def weekly_summary(store: Store, on_date: str) -> dict[str, object]:
    """Seven diaries rolled into totals, worst day named."""
    week_end = values.parse_date(on_date, field="on")
    week_start = week_end - timedelta(days=6)
    diaries = [
        daily_diary(store, (week_start + timedelta(days=offset)).isoformat()) for offset in range(7)
    ]
    worst = max(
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
        "closures_total": sum(_diary_count(diary, "closures_imposed") for diary in diaries),
        "treatment_total": sum(_diary_count(diary, "treatment_completed") for diary in diaries),
        "sand_kg_total": sum(diary_records.as_int(diary["sand_kg_laid"]) for diary in diaries),
        "weather_delay_total": sum(
            diary_records.as_int(diary["weather_delay_minutes"]) for diary in diaries
        ),
        "worst_day": worst["on_date"]
        if worst and diary_records.as_int(worst["weather_delay_minutes"])
        else None,
        "partial": any(diary["partial"] for diary in diaries),
    }


def season_review(store: Store, plan_code: str) -> dict[str, object]:
    """One seasonal plan's whole story, for the end-of-season review."""
    plan = seasons.get_plan(store, plan_code)
    plan_activations = activations.list_activations(store, plan_code=plan.code)
    items = seasons.list_checklist(store, plan_code=plan.code)
    done = [item for item in items if item.status == "done"]
    waived = [item for item in items if item.status == "waived"]
    open_items = [item for item in items if item.status == "open"]
    completed = [
        run
        for run in treatment.list_runs(store, status="completed")
        if plan.valid_from <= run.run_on <= plan.valid_to
    ]
    delay = reports.delay_attribution(store, plan.valid_from, plan.valid_to)
    triggered = [row for row in plan_activations if row.reading_id is not None]
    manual = [row for row in plan_activations if row.reading_id is None]
    return {
        "plan": plan.code,
        "kind": plan.kind,
        "status": plan.status,
        "valid_from": plan.valid_from,
        "valid_to": plan.valid_to,
        "activations": len(plan_activations),
        "triggered_activations": len(triggered),
        "manual_activations": len(manual),
        "checklist_total": len(items),
        "checklist_done": len(done),
        "checklist_waived": len(waived),
        "checklist_open": len(open_items),
        "readiness_percent": values.ratio_percent(len(done) + len(waived), len(items)),
        "treatment_completed_in_season": len(completed),
        "sand_kg_in_season": sum(run.sand_kg for run in completed),
        "weather_delay_minutes": delay["weather_delay_minutes"],
        "weather_share_percent": delay["weather_share_percent"],
        "partial": bool(open_items),
    }


def section_history(
    store: Store, section_from: str, section_to: str, *, from_date: str, to_date: str
) -> dict[str, object]:
    """One section's weather past over a range."""
    history_from, history_to = values.year_range(from_date, to_date)
    section = network.require_section(store, section_from, section_to)
    label = f"{section.from_code}-{section.to_code}"
    readings = [
        reading
        for reading in weather.list_readings(
            store, section_from=section.from_code, section_to=section.to_code
        )
        if history_from.isoformat() <= reading.valid_on <= history_to.isoformat()
        and reading.status != "withdrawn"
    ]
    imposed = [
        row
        for row in restrictions.list_restrictions(
            store, section_from=section.from_code, section_to=section.to_code
        )
        if history_from.isoformat() <= row.imposed_on <= history_to.isoformat()
    ]
    closures = [row for row in imposed if row.kind == "closure"]
    completed = [
        run
        for run in treatment.list_runs(
            store,
            status="completed",
            section_from=section.from_code,
            section_to=section.to_code,
        )
        if history_from.isoformat() <= run.run_on <= history_to.isoformat()
    ]
    return {
        **values.range_fields(history_from, history_to),
        "section": label,
        "line_speed_kmh": section.max_speed_kmh,
        "readings": len(readings),
        "critical_readings": sum(1 for reading in readings if reading.severity == "critical"),
        "phenomena": sorted({reading.phenomenon for reading in readings}),
        "restrictions": len(imposed) - len(closures),
        "closures": len(closures),
        "closure_minutes": sum(row.ends_at - row.starts_at for row in closures),
        "treatment_completed": len(completed),
        "sand_kg": sum(run.sand_kg for run in completed),
        "partial": bool(closures),
    }


def station_history(
    store: Store, station_code: str, *, from_date: str, to_date: str
) -> dict[str, object]:
    """One station's weather past over a range."""
    history_from, history_to = values.year_range(from_date, to_date)
    station_code_checked = network.require_station_code(store, station_code)
    station = next(
        candidate
        for candidate in network.list_stations(store)
        if candidate.code == station_code_checked
    )
    readings = [
        reading
        for reading in weather.list_readings(store, station_code=station.code)
        if history_from.isoformat() <= reading.valid_on <= history_to.isoformat()
        and reading.status != "withdrawn"
    ]
    touching = [
        row
        for row in restrictions.list_restrictions(store)
        if station.code in row.section.split("-")
        and history_from.isoformat() <= row.imposed_on <= history_to.isoformat()
    ]
    return {
        **values.range_fields(history_from, history_to),
        "station": station.code,
        "name": station.name,
        "readings": len(readings),
        "critical_readings": sum(1 for reading in readings if reading.severity == "critical"),
        "phenomena": sorted({reading.phenomenon for reading in readings}),
        "restrictions_touching": len(touching),
        "closures_touching": sum(1 for row in touching if row.kind == "closure"),
        "partial": any(row.kind == "closure" for row in touching),
    }
