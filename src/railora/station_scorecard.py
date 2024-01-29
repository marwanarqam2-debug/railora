"""Station performance scorecards: one judged answer per station.

The scorecard joins the station-operations registers -- staffing
coverage, dispatch punctuality, crowd pressure, evacuation
readiness, vulnerable-passenger reunions, cleaning presentation,
gateline rejection and information accuracy -- into component scores
and one weighted overall. A component with no evidence in the period
is unjudged (None), never scored as perfect or zero, and the overall
is weighted only over judged components with the judged weight
stated, so a thinly measured station cannot outrank a thoroughly
measured one by silence. Every component names its evidence counts,
so any score can be traced back to the registers it came from.
"""

from __future__ import annotations

from typing import cast

from railora import network, values
from railora.station_care import list_cases
from railora.station_cleaning import list_cleaning
from railora.station_crowd import list_counts
from railora.station_dispatch import list_dispatches
from railora.station_evacuation import list_drills
from railora.station_gateline import list_failures, list_gateline_counts
from railora.station_information import list_information_checks
from railora.station_staffing import list_shifts, station_day_coverage
from railora.store import Store

# Component weights; they sum to 100 across a fully judged station.
COMPONENT_WEIGHTS = {
    "staffing": 15,
    "dispatch": 20,
    "crowd": 15,
    "evacuation": 10,
    "care": 10,
    "presentation": 10,
    "gateline": 10,
    "information": 10,
}


def scorecard_grade(score: float | None) -> str | None:
    """Band for a component score; unjudged stays unjudged."""
    return values.score_grade(score) if score is not None else None


def _component(score: float | None, **evidence: object) -> values.Report:
    return {
        "score": round(score, 1) if score is not None else None,
        "grade": scorecard_grade(score),
        **evidence,
    }


def _staffing(store: Store, station: str, first: str, last: str) -> values.Report:
    shifts = [
        shift
        for shift in list_shifts(store, station_code=station)
        if first <= shift.shift_date <= last
    ]
    worked = [shift for shift in shifts if shift.status in ("planned", "active", "completed")]
    if not shifts:
        return _component(None, shifts=0)
    absent = sum(1 for shift in shifts if shift.status == "absent")
    days = {shift.shift_date for shift in worked}
    covered_days = sum(
        1 for day in days if not station_day_coverage(store, station, day)["minimum_duties_missing"]
    )
    absence_score = 100 * (1 - absent / len(shifts))
    coverage_score = 100 * covered_days / len(days) if days else absence_score
    return _component(
        (absence_score + coverage_score) / 2,
        shifts=len(shifts),
        absent=absent,
        days_staffed=len(days),
        days_fully_covered=covered_days,
    )


def _dispatch(store: Store, station: str, first: str, last: str) -> values.Report:
    dispatches = [
        item
        for item in list_dispatches(store, station_code=station)
        if first <= item.service_date <= last
    ]
    left = [item for item in dispatches if item.status == "dispatched"]
    if not left:
        return _component(None, dispatches=len(dispatches), dispatched=0)
    on_time = sum(1 for item in left if (item.delay_min or 0) <= 2)
    return _component(
        100 * on_time / len(left),
        dispatches=len(dispatches),
        dispatched=len(left),
        held=sum(1 for item in dispatches if item.status == "held"),
        on_time=on_time,
        mean_delay_min=values.mean_or_none(sum(item.delay_min or 0 for item in left), len(left)),
    )


def _crowd(store: Store, station: str, first: str, last: str) -> values.Report:
    counts = [
        item
        for item in list_counts(store, station_code=station)
        if first <= item.counted_on <= last
    ]
    if not counts:
        return _component(None, counts=0)
    critical = sum(1 for item in counts if item.level == "critical")
    crowded = sum(1 for item in counts if item.level == "crowded")
    score = 100 - (100 * critical + 40 * crowded) / len(counts)
    return _component(
        max(0.0, score),
        counts=len(counts),
        critical=critical,
        crowded=crowded,
        peak_occupancy_percent=max(item.occupancy_percent for item in counts),
    )


def _evacuation(store: Store, station: str, last: str) -> values.Report:
    drills = [
        item
        for item in list_drills(store, station_code=station, kind="drill")
        if item.status == "completed"
    ]
    if not drills:
        return _component(None, drills_completed=0, overdue=True)
    latest = max(drills, key=lambda item: item.scheduled_on)
    overdue = latest.next_due_on is not None and latest.next_due_on < last
    base = 100.0 if latest.outcome == "pass" else 40.0
    return _component(
        base - 30 if overdue else base,
        drills_completed=len(drills),
        latest_outcome=latest.outcome,
        latest_on=latest.scheduled_on,
        next_due_on=latest.next_due_on,
        overdue=overdue,
    )


def _care(store: Store, station: str, first: str, last: str) -> values.Report:
    cases = [
        item
        for item in list_cases(store, station_code=station)
        if first <= item.reported_on <= last
    ]
    if not cases:
        return _component(None, cases=0)
    reunited = [item for item in cases if item.minutes_to_reunion is not None]
    within_hour = sum(1 for item in reunited if (item.minutes_to_reunion or 0) <= 60)
    unresolved = sum(1 for item in cases if item.open)
    score = 100 * within_hour / len(cases) - 10 * unresolved
    return _component(
        max(0.0, score),
        cases=len(cases),
        reunited=len(reunited),
        reunited_within_hour=within_hour,
        still_open=unresolved,
    )


def _presentation(store: Store, station: str, first: str, last: str) -> values.Report:
    items = [
        item
        for item in list_cleaning(store, station_code=station)
        if first <= item.inspected_on <= last
    ]
    if not items:
        return _component(None, inspections=0)
    return _component(
        sum(item.score for item in items) / len(items),
        inspections=len(items),
        poor=sum(1 for item in items if item.grade == "poor"),
        remedial_open=sum(1 for item in items if item.remedial_status == "open"),
    )


def _gateline(store: Store, station: str, first: str, last: str) -> values.Report:
    counts = [
        item
        for item in list_gateline_counts(store, station_code=station)
        if first <= item.counted_on <= last
    ]
    failures = [
        item
        for item in list_failures(store, station_code=station)
        if first <= item.failed_on <= last
    ]
    if not counts and not failures:
        return _component(None, counts=0, failures=0)
    passengers = sum(item.passengers for item in counts)
    rejected = sum(item.rejected for item in counts)
    rejection = values.ratio_percent(rejected, passengers + rejected) or 0.0
    risk = sum(1 for item in failures if item.crowd_risk)
    score = 100 - 4 * rejection - 10 * risk - 2 * len(failures)
    return _component(
        max(0.0, score),
        passengers=passengers,
        rejection_percent=rejection,
        failures=len(failures),
        crowd_risk_failures=risk,
    )


def _information(store: Store, station: str, first: str, last: str) -> values.Report:
    checks = [
        item
        for item in list_information_checks(store, station_code=station)
        if first <= item.checked_on <= last
    ]
    if not checks:
        return _component(None, checks=0)
    accurate = sum(1 for item in checks if item.accurate)
    uncorrected = sum(1 for item in checks if item.uncorrected)
    score = 100 * accurate / len(checks) - 5 * uncorrected
    return _component(
        max(0.0, score),
        checks=len(checks),
        accurate=accurate,
        uncorrected=uncorrected,
    )


def station_scorecard(
    store: Store, station_code: str, from_date: str, to_date: str
) -> values.Report:
    """One scorecard_station's judged components and weighted overall for a period."""
    scorecard_station = network.require_station_code(store, station_code)
    first, last = values.year_range_text(from_date, to_date)
    components = {
        "staffing": _staffing(store, scorecard_station, first, last),
        "dispatch": _dispatch(store, scorecard_station, first, last),
        "crowd": _crowd(store, scorecard_station, first, last),
        "evacuation": _evacuation(store, scorecard_station, last),
        "care": _care(store, scorecard_station, first, last),
        "presentation": _presentation(store, scorecard_station, first, last),
        "gateline": _gateline(store, scorecard_station, first, last),
        "information": _information(store, scorecard_station, first, last),
    }
    judged_weight = sum(
        COMPONENT_WEIGHTS[name]
        for name, component in components.items()
        if component["score"] is not None
    )
    overall: float | None = None
    if judged_weight:
        overall = round(
            sum(
                COMPONENT_WEIGHTS[name] * cast(float, component["score"])
                for name, component in components.items()
                if component["score"] is not None
            )
            / judged_weight,
            1,
        )
    return {
        "scorecard_station": scorecard_station,
        **values.range_fields(first, last),
        "overall_score": overall,
        "overall_grade": scorecard_grade(overall),
        "judged_weight": judged_weight,
        "components": components,
        "partial": judged_weight < 100,
    }


def scorecard_report(store: Store, from_date: str, to_date: str) -> values.Report:
    """Every station ranked by overall score, unjudged stations last."""
    first, last = values.year_range_text(from_date, to_date)
    cards = [
        station_scorecard(store, station.code, first, last)
        for station in network.list_stations(store)
    ]
    cards.sort(
        key=lambda card: (
            card["overall_score"] is None,
            -(cast(float, card["overall_score"]) if card["overall_score"] is not None else 0.0),
            str(card["station"]),
        )
    )
    return {**values.range_fields(first, last), "stations": cards}
