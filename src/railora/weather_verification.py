"""Forecast verification: whether the forecasts deserve their authority.

Accuracy counts hits; verification asks the harder questions a
season review needs. When a forecast says critical, how often is the
observation critical, major, or merely minor -- the calibration
matrix. Do temperature, gust and precipitation forecasts run hot,
gusty or wet against what arrived -- the signed bias, where accuracy
only ever showed the unsigned error. Which phenomena and which
places verify worst, and which forecast source has earned the right
to trigger a seasonal activation. A forecast that always cries
critical is safe and useless; one that never does is the opposite.
Verification names both.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Callable

from railora import values, weather
from railora.store import Store

_SEVERITIES = ("minor", "major", "critical")
_MEASURES = ("temp_tenths_c", "gust_kmh", "precip_tenths_mm", "snow_cm", "visibility_m")


def _paired(
    store: Store, from_date: str, to_date: str
) -> tuple[str, str, list[tuple[weather.WeatherReading, weather.WeatherReading | None]]]:
    """Each forecast in range with its worst matching observation."""
    verify_from, verify_to = values.year_range_text(from_date, to_date)
    readings = [
        row
        for row in weather.list_readings(store)
        if verify_from <= row.valid_on <= verify_to and row.status != "withdrawn"
    ]
    forecasts = [row for row in readings if row.kind == "forecast"]
    observed = [row for row in readings if row.kind == "observed" and row.status == "active"]
    pairs: list[tuple[weather.WeatherReading, weather.WeatherReading | None]] = []
    for forecast in forecasts:
        matching = [
            row
            for row in observed
            if row.phenomenon == forecast.phenomenon
            and row.valid_on == forecast.valid_on
            and (row.section_id, row.station_code) == (forecast.section_id, forecast.station_code)
            and weather.windows_overlap(
                (row.start_min, row.end_min), (forecast.start_min, forecast.end_min)
            )
        ]
        worst = (
            max(matching, key=lambda row: weather.severity_rank(row.severity)) if matching else None
        )
        pairs.append((forecast, worst))
    return verify_from, verify_to, pairs


def calibration(store: Store, from_date: str, to_date: str) -> values.Report:
    """Forecast severity against observed severity, cell by cell."""
    verify_from, verify_to, pairs = _paired(store, from_date, to_date)
    matrix: dict[str, Counter[str]] = {severity: Counter() for severity in _SEVERITIES}
    unmatched: Counter[str] = Counter()
    for forecast, observed in pairs:
        if observed is None:
            unmatched[forecast.severity] += 1
        else:
            matrix[forecast.severity][observed.severity] += 1
    rows: list[values.Report] = []
    for severity in _SEVERITIES:
        matched = sum(matrix[severity].values())
        rows.append(
            {
                "forecast_severity": severity,
                "matched": matched,
                "unmatched": unmatched[severity],
                "observed": {name: matrix[severity][name] for name in _SEVERITIES},
                "exact_percent": values.ratio_percent(matrix[severity][severity], matched),
            }
        )
    critical_row = rows[-1]
    critical_exact = critical_row["exact_percent"]
    return {
        **values.range_fields(verify_from, verify_to),
        "forecasts": len(pairs),
        "calibration": rows,
        "critical_reliability_percent": critical_exact,
        "partial": bool(unmatched["critical"])
        or (isinstance(critical_exact, float) and critical_exact < 50.0),
    }


def measure_bias(store: Store, from_date: str, to_date: str) -> values.Report:
    """Signed forecast error by measure: hot, gusty, wet, or honest."""
    verify_from, verify_to, pairs = _paired(store, from_date, to_date)
    signed: dict[str, list[int]] = defaultdict(list)
    for forecast, observed in pairs:
        if observed is None:
            continue
        for measure in _MEASURES:
            forecast_value = getattr(forecast, measure)
            observed_value = getattr(observed, measure)
            if forecast_value is not None and observed_value is not None:
                signed[measure].append(forecast_value - observed_value)
    measures: list[values.Report] = []
    for measure in _MEASURES:
        errors = signed[measure]
        measures.append(
            {
                "measure": measure,
                "pairs": len(errors),
                "mean_bias": round(sum(errors) / len(errors), 1) if errors else None,
                "mean_absolute_error": (
                    round(sum(abs(error) for error in errors) / len(errors), 1) if errors else None
                ),
                "forecast_high": sum(1 for error in errors if error > 0),
                "forecast_low": sum(1 for error in errors if error < 0),
                "exact": sum(1 for error in errors if error == 0),
            }
        )
    return {
        **values.range_fields(verify_from, verify_to),
        "measures": measures,
        "partial": any(
            isinstance(entry["mean_bias"], float)
            and isinstance(entry["mean_absolute_error"], float)
            and entry["mean_absolute_error"] > 0
            and abs(entry["mean_bias"]) >= entry["mean_absolute_error"] * 0.8
            and entry["pairs"] >= 3  # type: ignore[operator]
            for entry in measures
        ),
    }


def _skill_rows(
    pairs: list[tuple[weather.WeatherReading, weather.WeatherReading | None]],
    key_name: str,
    key_of: Callable[[weather.WeatherReading], str],
) -> list[values.Report]:
    grouped: dict[str, list[tuple[weather.WeatherReading, weather.WeatherReading | None]]] = (
        defaultdict(list)
    )
    for forecast, observed in pairs:
        grouped[key_of(forecast)].append((forecast, observed))
    rows: list[values.Report] = []
    for name in sorted(grouped):
        entries = grouped[name]
        matched = [(forecast, observed) for forecast, observed in entries if observed]
        exact = sum(
            1
            for forecast, observed in matched
            if observed is not None and observed.severity == forecast.severity
        )
        under = sum(
            1
            for forecast, observed in matched
            if observed is not None
            and weather.severity_rank(observed.severity) > weather.severity_rank(forecast.severity)
        )
        rows.append(
            {
                key_name: name,
                "forecasts": len(entries),
                "matched": len(matched),
                "hit_rate_percent": values.ratio_percent(len(matched), len(entries)),
                "exact_percent": values.ratio_percent(exact, len(matched)),
                "under_forecast": under,
            }
        )
    rows.sort(key=lambda entry: (entry["exact_percent"] is None, entry["exact_percent"] or 0))
    return rows


def phenomenon_skill(store: Store, from_date: str, to_date: str) -> values.Report:
    """Which phenomena verify worst, under-forecasts named."""
    verify_from, verify_to, pairs = _paired(store, from_date, to_date)
    rows = _skill_rows(pairs, "phenomenon", lambda forecast: forecast.phenomenon)
    return {
        **values.range_fields(verify_from, verify_to),
        "phenomena": rows,
        "worst_phenomenon": rows[0]["phenomenon"] if rows else None,
        "partial": any(entry["under_forecast"] for entry in rows),
    }


def place_skill(store: Store, from_date: str, to_date: str) -> values.Report:
    """Which places verify worst: the exposed section, the sheltered one."""
    verify_from, verify_to, pairs = _paired(store, from_date, to_date)
    rows = _skill_rows(pairs, "place", lambda forecast: forecast.place)
    return {
        **values.range_fields(verify_from, verify_to),
        "places": rows,
        "worst_place": rows[0]["place"] if rows else None,
        "partial": any(entry["under_forecast"] for entry in rows),
    }


def source_skill(store: Store, from_date: str, to_date: str) -> values.Report:
    """Which forecast source has earned its authority, and which has not."""
    verify_from, verify_to, pairs = _paired(store, from_date, to_date)
    rows = _skill_rows(pairs, "source", lambda forecast: forecast.source)
    return {
        **values.range_fields(verify_from, verify_to),
        "sources": rows,
        "worst_source": rows[0]["source"] if rows else None,
        "partial": any(entry["under_forecast"] for entry in rows),
    }


def verification_digest(store: Store, from_date: str, to_date: str) -> values.Report:
    """Calibration, bias and skill in one season-review answer."""
    calibrated = calibration(store, from_date, to_date)
    biased = measure_bias(store, from_date, to_date)
    by_phenomenon = phenomenon_skill(store, from_date, to_date)
    by_source = source_skill(store, from_date, to_date)
    return {
        "from": calibrated["from"],
        "to": calibrated["to"],
        "forecasts": calibrated["forecasts"],
        "critical_reliability_percent": calibrated["critical_reliability_percent"],
        "worst_phenomenon": by_phenomenon["worst_phenomenon"],
        "worst_source": by_source["worst_source"],
        "calibration": calibrated["calibration"],
        "measures": biased["measures"],
        "partial": bool(
            calibrated["partial"]
            or biased["partial"]
            or by_phenomenon["partial"]
            or by_source["partial"]
        ),
    }
