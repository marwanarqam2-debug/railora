"""Station-day digest: one station, one day, every register answering.

The duty manager's morning page. Coverage, dispatch, crowd, cases,
gateline, information and presentation for a single station-day are
joined into one answer with an attention list: the facts that need a
decision before the peak, each stated with its evidence, in the
order a manager would act on them. Nothing here writes; the digest
reads the registers the round built and refuses to summarise a
station or date that does not exist.
"""

from __future__ import annotations

from railora import network, values
from railora import station_care as care
from railora import station_cleaning as cleaning
from railora import station_crowd as crowd
from railora import station_dispatch as dispatching
from railora import station_evacuation as evacuation
from railora import station_gateline as gateline
from railora import station_information as information
from railora import station_staffing as staffing
from railora.store import Store
from railora.values import parse_date


def _attention(
    coverage: values.Report,
    dispatches: list[dispatching.PlatformDispatch],
    counts: list[crowd.CrowdCount],
    controls: list[crowd.CrowdControl],
    cases: list[care.VulnerableCase],
    failures: list[gateline.GatelineFailure],
    checks: list[information.InformationCheck],
    *,
    drill_overdue: bool,
) -> list[str]:
    """Decision-first facts, worst first, each with its evidence."""
    notes: list[str] = []
    missing = coverage["minimum_duties_missing"]
    if isinstance(missing, list) and missing:
        notes.append(
            f"minimum duties unstaffed: {', '.join(str(duty) for duty in missing)}"
        )
    held = [dispatch for dispatch in dispatches if dispatch.status == "held"]
    for dispatch in held:
        notes.append(
            f"{dispatch.service_code} held at platform {dispatch.platform}: {dispatch.hold_reason}"
        )
    critical = [count for count in counts if count.level == "critical"]
    for count in critical:
        notes.append(
            f"{count.area} critical at {count.occupancy_percent:.0f}% of capacity "
            f"({count.headcount} people)"
        )
    for control in controls:
        if control.status == "active":
            notes.append(
                f"{control.kind} control live in {control.area}: {control.reason}"
            )
    for case in cases:
        if case.status in ("reported", "searching", "escalated"):
            notes.append(f"{case.kind} case {case.reference} is {case.status}")
    for failure in failures:
        if failure.crowd_risk and failure.status == "open":
            notes.append(
                f"gate {failure.gate_code} {failure.kind} is a crowd risk "
                f"({failure.passengers_affected} passengers affected)"
            )
    uncorrected = [
        check for check in checks if not check.accurate and check.corrected_min is None
    ]
    for check in uncorrected:
        notes.append(f"{check.channel} still inaccurate: {check.discrepancy}")
    if drill_overdue:
        notes.append("evacuation drill overdue or never completed")
    return notes


def station_day_digest(store: Store, station_code: str, on_date: str) -> values.Report:
    """Everything the registers know about one station on one day."""
    digest_station = network.require_station_code(store, station_code)
    day = parse_date(on_date, field="date").isoformat()
    coverage = staffing.station_day_coverage(store, digest_station, day)
    dispatches = dispatching.list_dispatches(
        store, station_code=digest_station, service_date=day
    )
    counts = crowd.list_counts(store, station_code=digest_station, counted_on=day)
    controls = crowd.list_controls(store, station_code=digest_station, starts_on=day)
    cases = [
        case
        for case in care.list_cases(store, station_code=digest_station)
        if case.reported_on == day
    ]
    gate_counts = gateline.list_gateline_counts(
        store, station_code=digest_station, counted_on=day
    )
    failures = [
        failure
        for failure in gateline.list_failures(store, station_code=digest_station)
        if failure.failed_on == day
    ]
    checks = information.list_information_checks(
        store, station_code=digest_station, checked_on=day
    )
    inspections = [
        inspection
        for inspection in cleaning.list_cleaning(store, station_code=digest_station)
        if inspection.inspected_on == day
    ]
    due = evacuation.drills_due(store, day)
    due_entries = due["due"] if isinstance(due["due"], list) else []
    drill_overdue = any(
        isinstance(entry, dict) and entry.get("station") == digest_station
        for entry in due_entries
    )
    dispatched = [
        dispatch for dispatch in dispatches if dispatch.status == "dispatched"
    ]
    passengers = sum(count.passengers for count in gate_counts)
    attention = _attention(
        coverage,
        dispatches,
        counts,
        controls,
        cases,
        failures,
        checks,
        drill_overdue=drill_overdue,
    )
    return {
        "station": digest_station,
        "date": day,
        "attention": attention,
        "partial": bool(attention),
        "coverage": coverage,
        "dispatch": {
            "planned": len(dispatches),
            "dispatched": len(dispatched),
            "held": sum(1 for dispatch in dispatches if dispatch.status == "held"),
            "mean_delay_min": (
                round(
                    sum(dispatch.delay_min or 0 for dispatch in dispatched)
                    / len(dispatched),
                    1,
                )
                if dispatched
                else None
            ),
        },
        "crowd": {
            "counts": len(counts),
            "peak_occupancy_percent": (
                max(count.occupancy_percent for count in counts) if counts else None
            ),
            "critical_counts": sum(1 for count in counts if count.level == "critical"),
            "controls": len(controls),
            "active_controls": sum(
                1 for control in controls if control.status == "active"
            ),
        },
        "care": {
            "cases": len(cases),
            "open": sum(
                1
                for case in cases
                if case.status in ("reported", "searching", "escalated")
            ),
            "reunited": sum(1 for case in cases if case.status == "reunited"),
        },
        "gateline": {
            "passengers": passengers,
            "rejected": sum(count.rejected for count in gate_counts),
            "failures": len(failures),
            "crowd_risk_failures": sum(1 for failure in failures if failure.crowd_risk),
        },
        "information": {
            "checks": len(checks),
            "inaccurate": sum(1 for check in checks if not check.accurate),
            "uncorrected": sum(
                1
                for check in checks
                if not check.accurate and check.corrected_min is None
            ),
        },
        "presentation": {
            "inspections": len(inspections),
            "mean_score": (
                round(sum(item.score for item in inspections) / len(inspections), 1)
                if inspections
                else None
            ),
            "poor": sum(1 for item in inspections if item.score < 70),
        },
        "evacuation": {"drill_overdue": drill_overdue},
    }
