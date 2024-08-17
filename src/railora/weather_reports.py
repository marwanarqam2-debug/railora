"""Weather reporting: what the sky did, what it cost, how ready we are.

Range answers count readings, restrictions, closures, treatment
and activations, and attribute delay honestly: weather incidents
against all incident delay, so a bad month cannot hide behind a
good average. Forecast accuracy matches every forecast to the
observation that followed it at the same place -- hits, false
alarms, misses and measured error -- because a forecast nobody
scores is a forecast nobody improves. Dated answers judge the day
in front of control: adhesion by section with treatment decayed,
heat buckling watch over the rail assets a hot reading touches,
and seasonal readiness against the checklist clock. Anything
needing attention marks the answer partial, exit 1, like every
other report in the product.
"""

from __future__ import annotations

from datetime import date, timedelta

from railora import assets, network, records, values, weather
from railora import weather_activations as activations
from railora import weather_restrictions as restrictions
from railora import weather_seasons as seasons
from railora import weather_treatment as treatment
from railora.store import Store

_HEAT_ASSET_KINDS = ("rail", "sleeper", "ballast", "points")


def delay_attribution(store: Store, from_date: str, to_date: str) -> values.Report:
    """Weather delay against all delay, by severity and worst service."""
    delay_from, delay_to = values.year_range_text(from_date, to_date)
    totals = store.fetchone(
        "SELECT COALESCE(SUM(i.delay_min), 0) AS total_delay, "
        "COALESCE(SUM(CASE WHEN i.category = 'weather' THEN i.delay_min END), 0) "
        "AS weather_delay, "
        "SUM(CASE WHEN i.category = 'weather' THEN 1 ELSE 0 END) AS weather_incidents, "
        "SUM(CASE WHEN i.category = 'weather' AND i.status <> 'resolved' "
        "THEN 1 ELSE 0 END) AS open_weather_incidents, COUNT(*) AS incidents "
        "FROM incidents i JOIN services s ON s.id = i.service_id "
        "WHERE s.service_date BETWEEN ? AND ?",
        (delay_from, delay_to),
    )
    by_severity = records.dict_rows(
        store,
        "SELECT i.severity AS severity, COUNT(*) AS incidents, "
        "COALESCE(SUM(i.delay_min), 0) AS delay_minutes "
        "FROM incidents i JOIN services s ON s.id = i.service_id "
        "WHERE i.category = 'weather' AND s.service_date BETWEEN ? AND ? "
        "GROUP BY i.severity ORDER BY delay_minutes DESC, i.severity",
        (delay_from, delay_to),
    )
    worst_services = records.dict_rows(
        store,
        "SELECT s.code AS service, s.service_date AS date, COUNT(*) AS incidents, "
        "COALESCE(SUM(i.delay_min), 0) AS delay_minutes "
        "FROM incidents i JOIN services s ON s.id = i.service_id "
        "WHERE i.category = 'weather' AND s.service_date BETWEEN ? AND ? "
        "GROUP BY s.code, s.service_date ORDER BY delay_minutes DESC, s.code LIMIT 10",
        (delay_from, delay_to),
    )
    disruptions_row = store.fetchone(
        "SELECT COUNT(*) AS declared, "
        "SUM(CASE WHEN status IN ('declared', 'active') THEN 1 ELSE 0 END) AS live "
        "FROM disruptions WHERE cause = 'weather' AND declared_on BETWEEN ? AND ?",
        (delay_from, delay_to),
    )
    total_delay = int(totals["total_delay"]) if totals else 0
    weather_delay = int(totals["weather_delay"]) if totals else 0
    open_weather = int(totals["open_weather_incidents"] or 0) if totals else 0
    return {
        **values.range_fields(delay_from, delay_to),
        "incidents": int(totals["incidents"]) if totals else 0,
        "total_delay_minutes": total_delay,
        "weather_incidents": int(totals["weather_incidents"] or 0) if totals else 0,
        "weather_delay_minutes": weather_delay,
        "weather_share_percent": values.ratio_percent(weather_delay, total_delay),
        "open_weather_incidents": open_weather,
        "by_severity": by_severity,
        "worst_services": worst_services,
        "weather_disruptions_declared": int(disruptions_row["declared"])
        if disruptions_row
        else 0,
        "weather_disruptions_live": int(disruptions_row["live"] or 0)
        if disruptions_row
        else 0,
        "partial": open_weather > 0,
    }


def weather_report(store: Store, from_date: str, to_date: str) -> values.Report:
    """The range in one answer: readings, restrictions, treatment, delay."""
    report_from, report_to = values.year_range_text(from_date, to_date)
    by_phenomenon = records.dict_rows(
        store,
        "SELECT phenomenon, kind, COUNT(*) AS readings, "
        "SUM(CASE WHEN severity = 'critical' THEN 1 ELSE 0 END) AS critical "
        "FROM weather_readings WHERE valid_on BETWEEN ? AND ? AND status <> 'withdrawn' "
        "GROUP BY phenomenon, kind ORDER BY phenomenon, kind",
        (report_from, report_to),
    )
    imposed = [
        reports_row
        for reports_row in restrictions.list_restrictions(store)
        if report_from <= reports_row.imposed_on <= report_to
    ]
    reports_runs = [
        reports_row
        for reports_row in treatment.list_runs(store)
        if report_from <= reports_row.run_on <= report_to
    ]
    started = [
        reports_row
        for reports_row in activations.list_activations(store)
        if report_from <= reports_row.activated_on <= report_to
    ]
    critical_active = store.scalar_int(
        "SELECT COUNT(*) AS n FROM weather_readings WHERE valid_on BETWEEN ? AND ? "
        "AND status = 'active' AND severity = 'critical'",
        (report_from, report_to),
        "n",
    )
    closures = [reports_row for reports_row in imposed if reports_row.kind == "closure"]
    attribution = delay_attribution(store, report_from, report_to)
    return {
        **values.range_fields(report_from, report_to),
        "readings_by_phenomenon": by_phenomenon,
        "readings": sum(
            records.as_int(reports_row["readings"]) for reports_row in by_phenomenon
        ),
        "critical_active_readings": critical_active,
        "restrictions_imposed": len(imposed) - len(closures),
        "closures_imposed": len(closures),
        "closure_minutes": sum(
            reports_row.ends_at - reports_row.starts_at for reports_row in closures
        ),
        "restrictions_lifted": sum(
            1 for reports_row in imposed if reports_row.status == "lifted"
        ),
        "treatment_runs": len(reports_runs),
        "treatment_completed": sum(
            1 for reports_row in reports_runs if reports_row.status == "completed"
        ),
        "treatment_cancelled": sum(
            1 for reports_row in reports_runs if reports_row.status == "cancelled"
        ),
        "sand_kg": sum(
            reports_row.sand_kg
            for reports_row in reports_runs
            if reports_row.status == "completed"
        ),
        "seasonal_activations": len(started),
        "manual_activations": sum(
            1 for reports_row in started if reports_row.reading_id is None
        ),
        "delay": attribution,
        "partial": critical_active > 0 or bool(attribution["partial"]),
    }


def _same_place(first: weather.WeatherReading, second: weather.WeatherReading) -> bool:
    return (first.section_id, first.station_code) == (
        second.section_id,
        second.station_code,
    )


def _mean_error(pairs: list[tuple[int, int]]) -> float | None:
    if not pairs:
        return None
    return round(
        sum(
            abs(reports_forecast - reports_observed)
            for reports_forecast, reports_observed in pairs
        )
        / len(pairs),
        1,
    )


def forecast_accuracy(store: Store, from_date: str, to_date: str) -> values.Report:
    """Forecasts scored against the observations that followed them.

    A forecast hits when an observation of the same phenomenon at
    the same place overlaps its window; severity is then exact,
    under- or over-forecast. A major-or-worse forecast with no
    observation is a false alarm, and a major-or-worse observation
    nobody forecast is a miss -- the two errors a railway feels
    differently, counted separately.
    """
    accuracy_from, accuracy_to = values.year_range_text(from_date, to_date)
    reports_readings = [
        reports_row
        for reports_row in weather.list_readings(store)
        if accuracy_from <= reports_row.valid_on <= accuracy_to
    ]
    reports_forecasts = [
        reports_row
        for reports_row in reports_readings
        if reports_row.kind == "forecast" and reports_row.status != "withdrawn"
    ]
    reports_observed = [
        reports_row
        for reports_row in reports_readings
        if reports_row.kind == "observed" and reports_row.status == "active"
    ]

    def matches(forecast: weather.WeatherReading) -> list[weather.WeatherReading]:
        return [
            reports_row
            for reports_row in reports_observed
            if reports_row.phenomenon == forecast.phenomenon
            and reports_row.valid_on == forecast.valid_on
            and _same_place(reports_row, forecast)
            and weather.windows_overlap(
                (reports_row.start_min, reports_row.end_min),
                (forecast.start_min, forecast.end_min),
            )
        ]

    reports_exact = reports_under = reports_over = false_alarms = 0
    temp_pairs: list[tuple[int, int]] = []
    gust_pairs: list[tuple[int, int]] = []
    precip_pairs: list[tuple[int, int]] = []
    matched_observed: set[int] = set()
    for reports_forecast in reports_forecasts:
        found = matches(reports_forecast)
        if not found:
            if weather.severity_rank(reports_forecast.severity) >= 1:
                false_alarms += 1
            continue
        reports_worst = max(found, key=lambda row: weather.severity_rank(row.severity))
        matched_observed.update(reports_row.id for reports_row in found)
        forecast_rank = weather.severity_rank(reports_forecast.severity)
        observed_rank = weather.severity_rank(reports_worst.severity)
        if observed_rank == forecast_rank:
            reports_exact += 1
        elif observed_rank > forecast_rank:
            reports_under += 1
        else:
            reports_over += 1
        for reports_pairs, forecast_value, observed_value in (
            (temp_pairs, reports_forecast.temp_tenths_c, reports_worst.temp_tenths_c),
            (gust_pairs, reports_forecast.gust_kmh, reports_worst.gust_kmh),
            (
                precip_pairs,
                reports_forecast.precip_tenths_mm,
                reports_worst.precip_tenths_mm,
            ),
        ):
            if forecast_value is not None and observed_value is not None:
                reports_pairs.append((forecast_value, observed_value))
    misses = [
        reports_row
        for reports_row in reports_observed
        if reports_row.id not in matched_observed
        and weather.severity_rank(reports_row.severity) >= 1
    ]
    hits = reports_exact + reports_under + reports_over
    return {
        **values.range_fields(accuracy_from, accuracy_to),
        "forecasts": len(reports_forecasts),
        "observations": len(reports_observed),
        "hits": hits,
        "hit_rate_percent": values.ratio_percent(hits, len(reports_forecasts)),
        "severity_exact": reports_exact,
        "under_forecast": reports_under,
        "over_forecast": reports_over,
        "false_alarms": false_alarms,
        "misses": len(misses),
        "missed_readings": [reports_row.reference for reports_row in misses],
        "mean_temp_error_tenths_c": _mean_error(temp_pairs),
        "mean_gust_error_kmh": _mean_error(gust_pairs),
        "mean_precip_error_tenths_mm": _mean_error(precip_pairs),
        "partial": bool(misses) or reports_under > 0,
    }


def adhesion_report(store: Store, on_date: str, *, at_min: int = 0) -> values.Report:
    """Every section's adhesion risk, treated or merely hoped for."""
    adhesion_day = values.judged_day(on_date)
    minute = values.int_range(at_min, "at_min", 0, 1439)
    reports_states = [
        treatment.adhesion_state(
            store,
            reports_section.from_code,
            reports_section.to_code,
            on_date=adhesion_day,
            at_min=minute,
        )
        for reports_section in network.list_sections(store)
    ]
    reports_states.sort(
        key=lambda entry: (
            entry["residual_risk"] is None,
            -(entry["residual_risk"] if isinstance(entry["residual_risk"], int) else 0),
            str(entry["section"]),
        )
    )
    untreated_high = [
        reports_entry
        for reports_entry in reports_states
        if isinstance(reports_entry["residual_risk"], int)
        and reports_entry["residual_risk"] >= 55
        and not reports_entry["treated"]
    ]
    return {
        "on_date": adhesion_day,
        "at": values.format_clock(minute),
        "sections": reports_states,
        "untreated_high_risk": [
            reports_entry["section"] for reports_entry in untreated_high
        ],
        "treated_sections": sum(
            1 for reports_entry in reports_states if reports_entry["treated"]
        ),
        "partial": bool(untreated_high)
        or any(
            isinstance(reports_entry["residual_risk"], int)
            and reports_entry["residual_risk"] >= 70
            for reports_entry in reports_states
        ),
    }


def heat_watch(store: Store, on_date: str) -> values.Report:
    """Rail assets a hot heat_day threatens, buckling risk scored and ranked.

    Score is temperature band plus condition risk plus overdue
    inspection: hot, poor and unexamined rail is the combination
    that buckles, and it sorts to the top for inspection first.
    """
    heat_day = values.parse_date(on_date, field="on")
    heat = weather.list_readings(
        store, phenomenon="heat", status="active", on_date=heat_day.isoformat()
    )
    hottest = max(
        (reports_row.temp_tenths_c or 0 for reports_row in heat), default=None
    )
    touched_sections, touched_stations = weather.touched_places(store, heat)
    reports_entries: list[values.Report] = []
    for reports_asset in assets.list_assets(store, status="active"):
        if reports_asset.kind not in _HEAT_ASSET_KINDS:
            continue
        if (
            reports_asset.section_id not in touched_sections
            and reports_asset.station_code not in touched_stations
        ):
            continue
        temp_points = 0
        if hottest is not None:
            temp_points = (
                4
                if hottest >= 400
                else 3
                if hottest >= 350
                else 2
                if hottest >= 320
                else 1
            )
        reports_overdue = reports_asset.next_inspection_due_on < heat_day
        reports_score = (
            temp_points
            + assets.CONDITION_RISK[reports_asset.condition_grade]
            + (3 if reports_overdue else 0)
        )
        reports_entries.append(
            {
                "asset": reports_asset.code,
                "kind": reports_asset.kind,
                "place": reports_asset.section or reports_asset.station_code,
                "condition": reports_asset.condition_grade,
                "inspection_due_on": reports_asset.next_inspection_due_on.isoformat(),
                "inspection_overdue": reports_overdue,
                "buckling_risk_score": reports_score,
                "inspect_first": reports_score >= 7,
            }
        )
    reports_entries.sort(
        key=lambda entry: (
            -records.as_int(entry["buckling_risk_score"]),
            str(entry["asset"]),
        )
    )
    return {
        "on_date": heat_day.isoformat(),
        "heat_readings": [reports_row.to_dict() for reports_row in heat],
        "hottest_tenths_c": hottest,
        "assets_at_risk": reports_entries,
        "inspect_first": [
            reports_entry["asset"]
            for reports_entry in reports_entries
            if reports_entry["inspect_first"]
        ],
        "partial": any(
            reports_entry["inspect_first"] for reports_entry in reports_entries
        ),
    }


def seasonal_readiness(store: Store, on_date: str) -> values.Report:
    """Plans approaching or in season, judged against their checklists."""
    readiness_day = values.parse_date(on_date, field="on")
    horizon = readiness_day + timedelta(days=90)
    plan_entries: list[values.Report] = []
    for reports_plan in seasons.list_plans(store):
        if (
            reports_plan.status == "retired"
            or reports_plan.valid_to < readiness_day.isoformat()
        ):
            continue
        if reports_plan.valid_from > horizon.isoformat():
            continue
        reports_counts = seasons.checklist_counts(
            store, reports_plan.code, on_date=readiness_day.isoformat()
        )
        days_to_start = (
            date.fromisoformat(reports_plan.valid_from) - readiness_day
        ).days
        ready = bool(reports_counts["ready"])
        plan_entries.append(
            {
                "plan": reports_plan.code,
                "kind": reports_plan.kind,
                "status": reports_plan.status,
                "valid_from": reports_plan.valid_from,
                "valid_to": reports_plan.valid_to,
                "days_to_start": days_to_start,
                "checklist_total": reports_counts["checklist_total"],
                "checklist_done": reports_counts["checklist_settled"],
                "checklist_open": reports_counts["checklist_open"],
                "checklist_overdue": reports_counts["checklist_overdue"],
                "overdue_items": reports_counts["overdue_items"],
                "readiness_percent": reports_counts["readiness_percent"],
                "live_activation": reports_plan.live_activations > 0,
                "ready": ready,
                "needs_attention": bool(reports_counts["checklist_overdue"])
                or (days_to_start <= 30 and not ready),
            }
        )
    plan_entries.sort(
        key=lambda entry: (records.as_int(entry["days_to_start"]), str(entry["plan"]))
    )
    return {
        "on_date": readiness_day.isoformat(),
        "plans": plan_entries,
        "ready_plans": sum(
            1 for reports_entry in plan_entries if reports_entry["ready"]
        ),
        "partial": any(
            reports_entry["needs_attention"] for reports_entry in plan_entries
        ),
    }


def reading_chain(store: Store, reference: str) -> values.Report:
    """A forecast's supersede chain, oldest first, current last.

    Forecasts revise: each superseding forecast names the one it
    replaces, and the replaced forecast stays as history. The chain
    walks both ways from any link so control can see how the
    forecast evolved and what finally stood.
    """
    start = weather.get_reading(store, reference)
    ancestors: list[weather.WeatherReading] = []
    cursor = start
    while cursor.supersedes_id is not None:
        reports_row = store.fetchone(
            "SELECT reference FROM weather_readings WHERE id = ?",
            (cursor.supersedes_id,),
        )
        if reports_row is None:
            break
        cursor = weather.get_reading(store, str(reports_row["reference"]))
        ancestors.append(cursor)
    descendants: list[weather.WeatherReading] = []
    cursor = start
    while True:
        reports_row = store.fetchone(
            "SELECT reference FROM weather_readings WHERE supersedes_id = ?",
            (cursor.id,),
        )
        if reports_row is None:
            break
        cursor = weather.get_reading(store, str(reports_row["reference"]))
        descendants.append(cursor)
    chain = [*reversed(ancestors), start, *descendants]
    return {
        "reference": start.reference,
        "phenomenon": start.phenomenon,
        "place": start.place,
        "chain": [
            {**reports_reading.summary(), "status": reports_reading.status}
            for reports_reading in chain
        ],
        "links": len(chain),
        "current": chain[-1].reference,
        "partial": chain[-1].status != "active",
    }


def reading_detail(store: Store, reference: str) -> values.Report:
    """One reading with the restrictions and treatment runs it triggered."""
    detailed_reading = weather.get_reading(store, reference)
    restrictions = records.dict_rows(
        store,
        "SELECT r.reference AS reference, r.kind AS kind, r.limit_kmh AS limit_kmh, "
        "r.status AS status, s.from_code || '-' || s.to_code AS section "
        "FROM weather_restrictions r JOIN sections s ON s.id = r.section_id "
        "WHERE r.reading_id = ? ORDER BY r.imposed_on, r.imposed_min, r.reference",
        (detailed_reading.id,),
    )
    treatments = records.dict_rows(
        store,
        "SELECT reference, kind, status, run_on FROM treatment_runs "
        "WHERE reading_id = ? ORDER BY run_on, start_min, reference",
        (detailed_reading.id,),
    )
    return {
        "detailed_reading": detailed_reading.to_dict(),
        "restrictions": restrictions,
        "treatments": treatments,
    }
