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
) -> tuple[
    str, str, list[tuple[weather.WeatherReading, weather.WeatherReading | None]]
]:
    """Each forecast in range with its worst matching observation."""
    verify_from, verify_to = values.year_range_text(from_date, to_date)
    verification_readings = [
        verification_row
        for verification_row in weather.list_readings(store)
        if verify_from <= verification_row.valid_on <= verify_to
        and verification_row.status != "withdrawn"
    ]
    verification_forecasts = [
        verification_row
        for verification_row in verification_readings
        if verification_row.kind == "forecast"
    ]
    verification_observed = [
        verification_row
        for verification_row in verification_readings
        if verification_row.kind == "observed" and verification_row.status == "active"
    ]
    verification_pairs: list[
        tuple[weather.WeatherReading, weather.WeatherReading | None]
    ] = []
    for verification_forecast in verification_forecasts:
        matching = [
            verification_row
            for verification_row in verification_observed
            if verification_row.phenomenon == verification_forecast.phenomenon
            and verification_row.valid_on == verification_forecast.valid_on
            and (verification_row.section_id, verification_row.station_code)
            == (verification_forecast.section_id, verification_forecast.station_code)
            and weather.windows_overlap(
                (verification_row.start_min, verification_row.end_min),
                (verification_forecast.start_min, verification_forecast.end_min),
            )
        ]
        verification_worst = (
            max(matching, key=lambda row: weather.severity_rank(row.severity))
            if matching
            else None
        )
        verification_pairs.append((verification_forecast, verification_worst))
    return verify_from, verify_to, verification_pairs


def calibration(store: Store, from_date: str, to_date: str) -> values.Report:
    """Forecast severity against observed severity, cell by cell."""
    verify_from, verify_to, verification_pairs = _paired(store, from_date, to_date)
    matrix: dict[str, Counter[str]] = {severity: Counter() for severity in _SEVERITIES}
    verification_unmatched: Counter[str] = Counter()
    for verification_forecast, verification_observed in verification_pairs:
        if verification_observed is None:
            verification_unmatched[verification_forecast.severity] += 1
        else:
            matrix[verification_forecast.severity][verification_observed.severity] += 1
    verification_rows: list[values.Report] = []
    for severity in _SEVERITIES:
        verification_matched = sum(matrix[severity].values())
        verification_rows.append(
            {
                "forecast_severity": severity,
                "matched": verification_matched,
                "unmatched": verification_unmatched[severity],
                "observed": {name: matrix[severity][name] for name in _SEVERITIES},
                "exact_percent": values.ratio_percent(
                    matrix[severity][severity], verification_matched
                ),
            }
        )
    critical_row = verification_rows[-1]
    critical_exact = critical_row["exact_percent"]
    return {
        **values.range_fields(verify_from, verify_to),
        "forecasts": len(verification_pairs),
        "calibration": verification_rows,
        "critical_reliability_percent": critical_exact,
        "partial": bool(verification_unmatched["critical"])
        or (isinstance(critical_exact, float) and critical_exact < 50.0),
    }


def measure_bias(store: Store, from_date: str, to_date: str) -> values.Report:
    """Signed forecast error by measure: hot, gusty, wet, or honest."""
    verify_from, verify_to, verification_pairs = _paired(store, from_date, to_date)
    verification_signed: dict[str, list[int]] = defaultdict(list)
    for verification_forecast, verification_observed in verification_pairs:
        if verification_observed is None:
            continue
        for measure in _MEASURES:
            forecast_value = getattr(verification_forecast, measure)
            observed_value = getattr(verification_observed, measure)
            if forecast_value is not None and observed_value is not None:
                verification_signed[measure].append(forecast_value - observed_value)
    verification_measures: list[values.Report] = []
    for measure in _MEASURES:
        verification_errors = verification_signed[measure]
        verification_measures.append(
            {
                "measure": measure,
                "pairs": len(verification_errors),
                "mean_bias": round(
                    sum(verification_errors) / len(verification_errors), 1
                )
                if verification_errors
                else None,
                "mean_absolute_error": (
                    round(
                        sum(abs(error) for error in verification_errors)
                        / len(verification_errors),
                        1,
                    )
                    if verification_errors
                    else None
                ),
                "forecast_high": sum(1 for error in verification_errors if error > 0),
                "forecast_low": sum(1 for error in verification_errors if error < 0),
                "exact": sum(1 for error in verification_errors if error == 0),
            }
        )
    return {
        **values.range_fields(verify_from, verify_to),
        "measures": verification_measures,
        "partial": any(
            isinstance(verification_entry["mean_bias"], float)
            and isinstance(verification_entry["mean_absolute_error"], float)
            and verification_entry["mean_absolute_error"] > 0
            and abs(verification_entry["mean_bias"])
            >= verification_entry["mean_absolute_error"] * 0.8
            and verification_entry["pairs"] >= 3  # type: ignore[operator]
            for verification_entry in verification_measures
        ),
    }


def _skill_rows(
    pairs: list[tuple[weather.WeatherReading, weather.WeatherReading | None]],
    key_name: str,
    key_of: Callable[[weather.WeatherReading], str],
) -> list[values.Report]:
    verification_grouped: dict[
        str, list[tuple[weather.WeatherReading, weather.WeatherReading | None]]
    ] = defaultdict(list)
    for verification_forecast, verification_observed in pairs:
        verification_grouped[key_of(verification_forecast)].append(
            (verification_forecast, verification_observed)
        )
    verification_rows: list[values.Report] = []
    for name in sorted(verification_grouped):
        verification_entries = verification_grouped[name]
        verification_matched = [
            (verification_forecast, verification_observed)
            for verification_forecast, verification_observed in verification_entries
            if verification_observed
        ]
        verification_exact = sum(
            1
            for verification_forecast, verification_observed in verification_matched
            if verification_observed is not None
            and verification_observed.severity == verification_forecast.severity
        )
        verification_under = sum(
            1
            for verification_forecast, verification_observed in verification_matched
            if verification_observed is not None
            and weather.severity_rank(verification_observed.severity)
            > weather.severity_rank(verification_forecast.severity)
        )
        verification_rows.append(
            {
                key_name: name,
                "forecasts": len(verification_entries),
                "matched": len(verification_matched),
                "hit_rate_percent": values.ratio_percent(
                    len(verification_matched), len(verification_entries)
                ),
                "exact_percent": values.ratio_percent(
                    verification_exact, len(verification_matched)
                ),
                "under_forecast": verification_under,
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
        f"worst_{singular}": verification_rows[0][singular]
        if verification_rows
        else None,
        "partial": any(
            verification_entry["under_forecast"]
            for verification_entry in verification_rows
        ),
    }


def phenomenon_skill(store: Store, from_date: str, to_date: str) -> values.Report:
    """Which phenomena verify worst, under-forecasts named."""
    return _skill_answer(
        store,
        from_date,
        to_date,
        "phenomena",
        "phenomenon",
        lambda forecast: forecast.phenomenon,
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
