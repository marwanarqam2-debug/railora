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
    verification_readings = [
        row
        for row in weather.list_readings(store)
        if verify_from <= row.valid_on <= verify_to and row.status != "withdrawn"
    ]
    verification_forecasts = [row for row in verification_readings if row.kind == "forecast"]
    observed = [
        row for row in verification_readings if row.kind == "observed" and row.status == "active"
    ]
    verification_pairs: list[tuple[weather.WeatherReading, weather.WeatherReading | None]] = []
    for forecast in verification_forecasts:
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
        verification_pairs.append((forecast, worst))
    return verify_from, verify_to, verification_pairs


def calibration(store: Store, from_date: str, to_date: str) -> values.Report:
    """Forecast severity against observed severity, cell by cell."""
    verify_from, verify_to, verification_pairs = _paired(store, from_date, to_date)
    matrix: dict[str, Counter[str]] = {severity: Counter() for severity in _SEVERITIES}
    unmatched: Counter[str] = Counter()
    for forecast, observed in verification_pairs:
        if observed is None:
            unmatched[forecast.severity] += 1
        else:
            matrix[forecast.severity][observed.severity] += 1
    verification_rows: list[values.Report] = []
    for severity in _SEVERITIES:
        matched = sum(matrix[severity].values())
        verification_rows.append(
            {
                "forecast_severity": severity,
                "matched": matched,
                "unmatched": unmatched[severity],
                "observed": {name: matrix[severity][name] for name in _SEVERITIES},
                "exact_percent": values.ratio_percent(matrix[severity][severity], matched),
            }
        )
    critical_row = verification_rows[-1]
    critical_exact = critical_row["exact_percent"]
    return {
        **values.range_fields(verify_from, verify_to),
        "forecasts": len(verification_pairs),
        "calibration": verification_rows,
        "critical_reliability_percent": critical_exact,
        "partial": bool(unmatched["critical"])
        or (isinstance(critical_exact, float) and critical_exact < 50.0),
    }


def measure_bias(store: Store, from_date: str, to_date: str) -> values.Report:
    """Signed forecast error by measure: hot, gusty, wet, or honest."""
    verify_from, verify_to, verification_pairs = _paired(store, from_date, to_date)
    signed: dict[str, list[int]] = defaultdict(list)
    for forecast, observed in verification_pairs:
        if observed is None:
            continue
        for measure in _MEASURES:
            forecast_value = getattr(forecast, measure)
            observed_value = getattr(observed, measure)
            if forecast_value is not None and observed_value is not None:
                signed[measure].append(forecast_value - observed_value)
    verification_measures: list[values.Report] = []
    for measure in _MEASURES:
        errors = signed[measure]
        verification_measures.append(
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
        "measures": verification_measures,
        "partial": any(
            isinstance(entry["mean_bias"], float)
            and isinstance(entry["mean_absolute_error"], float)
            and entry["mean_absolute_error"] > 0
            and abs(entry["mean_bias"]) >= entry["mean_absolute_error"] * 0.8
            and entry["pairs"] >= 3  # type: ignore[operator]
            for entry in verification_measures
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
    verification_rows: list[values.Report] = []
    for name in sorted(grouped):
        verification_entries = grouped[name]
        matched = [(forecast, observed) for forecast, observed in verification_entries if observed]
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
        verification_rows.append(
            {
                key_name: name,
                "forecasts": len(verification_entries),
                "matched": len(matched),
                "hit_rate_percent": values.ratio_percent(len(matched), len(verification_entries)),
                "exact_percent": values.ratio_percent(exact, len(matched)),
                "under_forecast": under,
            }
        )
    verification_rows.sort(
        key=lambda entry: (entry["exact_percent"] is None, entry["exact_percent"] or 0)
    )
    return verification_rows


def _skill_answer(
    store: Store,
    from_date: str,
    to_date: str,
    plural: str,
    singular: str,
    key_of: Callable[[weather.WeatherReading], str],
) -> values.Report:
    """One skill ranking answered: range, rows, worst named, partial."""
    verify_from, verify_to, verification_pairs = _paired(store, from_date, to_date)
    verification_rows = _skill_rows(verification_pairs, singular, key_of)
    return {
        **values.range_fields(verify_from, verify_to),
        plural: verification_rows,
        f"worst_{singular}": verification_rows[0][singular] if verification_rows else None,
        "partial": any(entry["under_forecast"] for entry in verification_rows),
    }


def phenomenon_skill(store: Store, from_date: str, to_date: str) -> values.Report:
    """Which phenomena verify worst, under-forecasts named."""
    return _skill_answer(
        store, from_date, to_date, "phenomena", "phenomenon", lambda forecast: forecast.phenomenon
    )


def place_skill(store: Store, from_date: str, to_date: str) -> values.Report:
    """Which places verify worst: the exposed section, the sheltered one."""
    return _skill_answer(
        store, from_date, to_date, "places", "place", lambda forecast: forecast.place
    )


def source_skill(store: Store, from_date: str, to_date: str) -> values.Report:
    """Which forecast source has earned its authority, and which has not."""
    return _skill_answer(
        store, from_date, to_date, "sources", "source", lambda forecast: forecast.source
    )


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
