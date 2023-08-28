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


def _range(from_date: str, to_date: str) -> tuple[str, str]:
    first_day, last_day = values.year_range(from_date, to_date)
    return first_day.isoformat(), last_day.isoformat()


def delay_attribution(store: Store, from_date: str, to_date: str) -> dict[str, object]:
    """Weather delay against all delay, by severity and worst service."""
    delay_from, delay_to = _range(from_date, to_date)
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
        "weather_disruptions_declared": int(disruptions_row["declared"]) if disruptions_row else 0,
        "weather_disruptions_live": int(disruptions_row["live"] or 0) if disruptions_row else 0,
        "partial": open_weather > 0,
    }


def weather_report(store: Store, from_date: str, to_date: str) -> dict[str, object]:
    """The range in one answer: readings, restrictions, treatment, delay."""
    report_from, report_to = _range(from_date, to_date)
    by_phenomenon = records.dict_rows(
        store,
        "SELECT phenomenon, kind, COUNT(*) AS readings, "
        "SUM(CASE WHEN severity = 'critical' THEN 1 ELSE 0 END) AS critical "
        "FROM weather_readings WHERE valid_on BETWEEN ? AND ? AND status <> 'withdrawn' "
        "GROUP BY phenomenon, kind ORDER BY phenomenon, kind",
        (report_from, report_to),
    )
    imposed = [
        row
        for row in restrictions.list_restrictions(store)
        if report_from <= row.imposed_on <= report_to
    ]
    runs = [row for row in treatment.list_runs(store) if report_from <= row.run_on <= report_to]
    started = [
        row
        for row in activations.list_activations(store)
        if report_from <= row.activated_on <= report_to
    ]
    critical_active = store.scalar_int(
        "SELECT COUNT(*) AS n FROM weather_readings WHERE valid_on BETWEEN ? AND ? "
        "AND status = 'active' AND severity = 'critical'",
        (report_from, report_to),
        "n",
    )
    closures = [row for row in imposed if row.kind == "closure"]
    attribution = delay_attribution(store, report_from, report_to)
    return {
        **values.range_fields(report_from, report_to),
        "readings_by_phenomenon": by_phenomenon,
        "readings": sum(records.as_int(row["readings"]) for row in by_phenomenon),
        "critical_active_readings": critical_active,
        "restrictions_imposed": len(imposed) - len(closures),
        "closures_imposed": len(closures),
        "closure_minutes": sum(row.ends_at - row.starts_at for row in closures),
        "restrictions_lifted": sum(1 for row in imposed if row.status == "lifted"),
        "treatment_runs": len(runs),
        "treatment_completed": sum(1 for row in runs if row.status == "completed"),
        "treatment_cancelled": sum(1 for row in runs if row.status == "cancelled"),
        "sand_kg": sum(row.sand_kg for row in runs if row.status == "completed"),
        "seasonal_activations": len(started),
        "manual_activations": sum(1 for row in started if row.reading_id is None),
        "delay": attribution,
        "partial": critical_active > 0 or bool(attribution["partial"]),
    }


def _same_place(first: weather.WeatherReading, second: weather.WeatherReading) -> bool:
    return (first.section_id, first.station_code) == (second.section_id, second.station_code)


def _mean_error(pairs: list[tuple[int, int]]) -> float | None:
    if not pairs:
        return None
    return round(sum(abs(forecast - observed) for forecast, observed in pairs) / len(pairs), 1)


def forecast_accuracy(store: Store, from_date: str, to_date: str) -> dict[str, object]:
    """Forecasts scored against the observations that followed them.

    A forecast hits when an observation of the same phenomenon at
    the same place overlaps its window; severity is then exact,
    under- or over-forecast. A major-or-worse forecast with no
    observation is a false alarm, and a major-or-worse observation
    nobody forecast is a miss -- the two errors a railway feels
    differently, counted separately.
    """
    accuracy_from, accuracy_to = _range(from_date, to_date)
    readings = [
        row for row in weather.list_readings(store) if accuracy_from <= row.valid_on <= accuracy_to
    ]
    forecasts = [row for row in readings if row.kind == "forecast" and row.status != "withdrawn"]
    observed = [row for row in readings if row.kind == "observed" and row.status == "active"]

    def matches(forecast: weather.WeatherReading) -> list[weather.WeatherReading]:
        return [
            row
            for row in observed
            if row.phenomenon == forecast.phenomenon
            and row.valid_on == forecast.valid_on
            and _same_place(row, forecast)
            and weather.windows_overlap(
                (row.start_min, row.end_min), (forecast.start_min, forecast.end_min)
            )
        ]

    exact = under = over = false_alarms = 0
    temp_pairs: list[tuple[int, int]] = []
    gust_pairs: list[tuple[int, int]] = []
    precip_pairs: list[tuple[int, int]] = []
    matched_observed: set[int] = set()
    for forecast in forecasts:
        found = matches(forecast)
        if not found:
            if weather.severity_rank(forecast.severity) >= 1:
                false_alarms += 1
            continue
        worst = max(found, key=lambda row: weather.severity_rank(row.severity))
        matched_observed.update(row.id for row in found)
        forecast_rank = weather.severity_rank(forecast.severity)
        observed_rank = weather.severity_rank(worst.severity)
        if observed_rank == forecast_rank:
            exact += 1
        elif observed_rank > forecast_rank:
            under += 1
        else:
            over += 1
        for pairs, forecast_value, observed_value in (
            (temp_pairs, forecast.temp_tenths_c, worst.temp_tenths_c),
            (gust_pairs, forecast.gust_kmh, worst.gust_kmh),
            (precip_pairs, forecast.precip_tenths_mm, worst.precip_tenths_mm),
        ):
            if forecast_value is not None and observed_value is not None:
                pairs.append((forecast_value, observed_value))
    misses = [
        row
        for row in observed
        if row.id not in matched_observed and weather.severity_rank(row.severity) >= 1
    ]
    hits = exact + under + over
    return {
        **values.range_fields(accuracy_from, accuracy_to),
        "forecasts": len(forecasts),
        "observations": len(observed),
        "hits": hits,
        "hit_rate_percent": values.ratio_percent(hits, len(forecasts)),
        "severity_exact": exact,
        "under_forecast": under,
        "over_forecast": over,
        "false_alarms": false_alarms,
        "misses": len(misses),
        "missed_readings": [row.reference for row in misses],
        "mean_temp_error_tenths_c": _mean_error(temp_pairs),
        "mean_gust_error_kmh": _mean_error(gust_pairs),
        "mean_precip_error_tenths_mm": _mean_error(precip_pairs),
        "partial": bool(misses) or under > 0,
    }


def adhesion_report(store: Store, on_date: str, *, at_min: int = 0) -> dict[str, object]:
    """Every section's adhesion risk, treated or merely hoped for."""
    adhesion_day = values.parse_date(on_date, field="on").isoformat()
    minute = values.int_range(at_min, "at_min", 0, 1439)
    states = [
        treatment.adhesion_state(
            store, section.from_code, section.to_code, on_date=adhesion_day, at_min=minute
        )
        for section in network.list_sections(store)
    ]
    states.sort(
        key=lambda entry: (
            entry["residual_risk"] is None,
            -(entry["residual_risk"] if isinstance(entry["residual_risk"], int) else 0),
            str(entry["section"]),
        )
    )
    untreated_high = [
        entry
        for entry in states
        if isinstance(entry["residual_risk"], int)
        and entry["residual_risk"] >= 55
        and not entry["treated"]
    ]
    return {
        "on_date": adhesion_day,
        "at": values.format_clock(minute),
        "sections": states,
        "untreated_high_risk": [entry["section"] for entry in untreated_high],
        "treated_sections": sum(1 for entry in states if entry["treated"]),
        "partial": bool(untreated_high)
        or any(
            isinstance(entry["residual_risk"], int) and entry["residual_risk"] >= 70
            for entry in states
        ),
    }


def heat_watch(store: Store, on_date: str) -> dict[str, object]:
    """Rail assets a hot heat_day threatens, buckling risk scored and ranked.

    Score is temperature band plus condition risk plus overdue
    inspection: hot, poor and unexamined rail is the combination
    that buckles, and it sorts to the top for inspection first.
    """
    heat_day = values.parse_date(on_date, field="on")
    heat = weather.list_readings(
        store, phenomenon="heat", status="active", on_date=heat_day.isoformat()
    )
    hottest = max((row.temp_tenths_c or 0 for row in heat), default=None)
    sections = network.list_sections(store)
    touched_sections: set[int] = set()
    touched_stations: set[str] = set()
    for reading in heat:
        if reading.section_id is not None:
            touched_sections.add(reading.section_id)
        if reading.station_code is not None:
            touched_stations.add(reading.station_code)
            touched_sections.update(
                section.id
                for section in sections
                if reading.station_code in (section.from_code, section.to_code)
            )
    entries: list[dict[str, object]] = []
    for asset in assets.list_assets(store, status="active"):
        if asset.kind not in _HEAT_ASSET_KINDS:
            continue
        if asset.section_id not in touched_sections and asset.station_code not in touched_stations:
            continue
        temp_points = 0
        if hottest is not None:
            temp_points = (
                4 if hottest >= 400 else 3 if hottest >= 350 else 2 if hottest >= 320 else 1
            )
        overdue = asset.next_inspection_due_on < heat_day
        score = temp_points + assets.CONDITION_RISK[asset.condition_grade] + (3 if overdue else 0)
        entries.append(
            {
                "asset": asset.code,
                "kind": asset.kind,
                "place": asset.section or asset.station_code,
                "condition": asset.condition_grade,
                "inspection_due_on": asset.next_inspection_due_on.isoformat(),
                "inspection_overdue": overdue,
                "buckling_risk_score": score,
                "inspect_first": score >= 7,
            }
        )
    entries.sort(
        key=lambda entry: (-records.as_int(entry["buckling_risk_score"]), str(entry["asset"]))
    )
    return {
        "on_date": heat_day.isoformat(),
        "heat_readings": [row.to_dict() for row in heat],
        "hottest_tenths_c": hottest,
        "assets_at_risk": entries,
        "inspect_first": [entry["asset"] for entry in entries if entry["inspect_first"]],
        "partial": any(entry["inspect_first"] for entry in entries),
    }


def seasonal_readiness(store: Store, on_date: str) -> dict[str, object]:
    """Plans approaching or in season, judged against their checklists."""
    readiness_day = values.parse_date(on_date, field="on")
    horizon = readiness_day + timedelta(days=90)
    plan_entries: list[dict[str, object]] = []
    for plan in seasons.list_plans(store):
        if plan.status == "retired" or plan.valid_to < readiness_day.isoformat():
            continue
        if plan.valid_from > horizon.isoformat():
            continue
        items = seasons.list_checklist(store, plan_code=plan.code)
        open_items = [item for item in items if item.status == "open"]
        overdue = [item for item in open_items if item.due_on < readiness_day.isoformat()]
        done = sum(1 for item in items if item.status in ("done", "waived"))
        days_to_start = (date.fromisoformat(plan.valid_from) - readiness_day).days
        ready = bool(items) and not open_items
        plan_entries.append(
            {
                "plan": plan.code,
                "kind": plan.kind,
                "status": plan.status,
                "valid_from": plan.valid_from,
                "valid_to": plan.valid_to,
                "days_to_start": days_to_start,
                "checklist_total": len(items),
                "checklist_done": done,
                "checklist_open": len(open_items),
                "checklist_overdue": len(overdue),
                "overdue_items": [item.reference for item in overdue],
                "readiness_percent": values.ratio_percent(done, len(items)),
                "live_activation": plan.live_activations > 0,
                "ready": ready,
                "needs_attention": bool(overdue) or (days_to_start <= 30 and not ready),
            }
        )
    plan_entries.sort(
        key=lambda entry: (records.as_int(entry["days_to_start"]), str(entry["plan"]))
    )
    return {
        "on_date": readiness_day.isoformat(),
        "plans": plan_entries,
        "ready_plans": sum(1 for entry in plan_entries if entry["ready"]),
        "partial": any(entry["needs_attention"] for entry in plan_entries),
    }


def reading_chain(store: Store, reference: str) -> dict[str, object]:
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
        row = store.fetchone(
            "SELECT reference FROM weather_readings WHERE id = ?", (cursor.supersedes_id,)
        )
        if row is None:
            break
        cursor = weather.get_reading(store, str(row["reference"]))
        ancestors.append(cursor)
    descendants: list[weather.WeatherReading] = []
    cursor = start
    while True:
        row = store.fetchone(
            "SELECT reference FROM weather_readings WHERE supersedes_id = ?", (cursor.id,)
        )
        if row is None:
            break
        cursor = weather.get_reading(store, str(row["reference"]))
        descendants.append(cursor)
    chain = [*reversed(ancestors), start, *descendants]
    return {
        "reference": start.reference,
        "phenomenon": start.phenomenon,
        "place": start.place,
        "chain": [
            {
                "reference": reading.reference,
                "kind": reading.kind,
                "severity": reading.severity,
                "status": reading.status,
                "valid_on": reading.valid_on,
                "window": values.clock_window(reading.start_min, reading.end_min),
                "recommended_limit_kmh": reading.assessment.limit_kmh,
                "closure_recommended": reading.assessment.closure,
            }
            for reading in chain
        ],
        "links": len(chain),
        "current": chain[-1].reference,
        "partial": chain[-1].status != "active",
    }
