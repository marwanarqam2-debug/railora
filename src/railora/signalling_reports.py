"""The signalling report: failures, degraded minutes, SPADs, coverage.

One range answer for the signalling manager: where failures are
concentrating (by section, station signals under their station),
how long degraded working actually ran, how many SPADs were
recorded and where, and whether the powered fleet's protection
fitment covers what the signals demand -- expired certifications
counted as uncovered. Inspection overdue is judged at the end of
the range so the answer is reproducible.
"""

from __future__ import annotations

from typing import cast

from railora import records, signalling, signalling_protection, values
from railora.store import Store


def _failures_by_place(store: Store, start: str, end: str) -> list[values.Report]:
    place_rows = store.fetchall(
        "SELECT COALESCE(sec.from_code || '-' || sec.to_code, s.station_code) "
        "AS place, COUNT(*) AS failures, "
        "SUM(CASE WHEN f.status = 'open' THEN 1 ELSE 0 END) AS open_failures, "
        "SUM(CASE WHEN f.severity = 'critical' THEN 1 ELSE 0 END) AS critical "
        "FROM signal_failures f JOIN signals s ON s.code = f.signal_code "
        "LEFT JOIN sections sec ON sec.id = s.section_id "
        "WHERE f.reported_on BETWEEN ? AND ? GROUP BY place "
        "ORDER BY failures DESC, place",
        (start, end),
    )
    return [
        {
            "place": row["place"],
            "failures": int(row["failures"]),
            "open": int(row["open_failures"]),
            "critical": int(row["critical"]),
        }
        for row in place_rows
    ]


def _degraded_minutes(store: Store, start: str, end: str) -> values.Report:
    degraded_rows = store.fetchall(
        "SELECT d.kind AS kind, sec.from_code || '-' || sec.to_code AS section, "
        "d.status AS status, d.start_min AS start_min, d.end_min AS end_min, "
        "d.completed_end_min AS completed_end_min "
        "FROM degraded_authorisations d JOIN sections sec ON sec.id = d.section_id "
        "WHERE d.auth_date BETWEEN ? AND ? AND d.status <> 'cancelled'",
        (start, end),
    )
    by_kind: dict[str, int] = {}
    by_section: dict[str, int] = {}
    for row in degraded_rows:
        minutes = int(row["completed_end_min"] or row["end_min"]) - int(
            row["start_min"]
        )
        by_kind[str(row["kind"])] = by_kind.get(str(row["kind"]), 0) + minutes
        by_section[str(row["section"])] = (
            by_section.get(str(row["section"]), 0) + minutes
        )
    return {
        "minutes": sum(by_kind.values()),
        "authorisations": len(degraded_rows),
        "by_kind": by_kind,
        "by_section": by_section,
    }


def _spad_summary(store: Store, start: str, end: str) -> values.Report:
    spad_rows = store.fetchall(
        "SELECT signal_code, COUNT(*) AS events, "
        "COALESCE(MAX(overshoot_m), 0) AS worst_overshoot_m "
        "FROM spad_events WHERE occurred_on BETWEEN ? AND ? "
        "GROUP BY signal_code ORDER BY events DESC, signal_code",
        (start, end),
    )
    by_signal = [
        {
            "signal": row["signal_code"],
            "events": int(row["events"]),
            "worst_overshoot_m": int(row["worst_overshoot_m"]),
        }
        for row in spad_rows
    ]
    return {
        "count": sum(cast(int, entry["events"]) for entry in by_signal),
        "by_signal": by_signal,
    }


def _protection_coverage(store: Store, as_of: str) -> values.Report:
    fitments = signalling_protection.list_fitments(store)
    by_system: dict[str, int] = {}
    expired: list[str] = []
    covered = 0
    for fitment in fitments:
        by_system[fitment.system] = by_system.get(fitment.system, 0) + 1
        if fitment.expires_on is not None and fitment.expires_on < as_of:
            expired.append(fitment.unit_code)
        elif fitment.level > 0:
            covered += 1
    demanding = store.scalar_int(
        "SELECT COALESCE(MAX(protection_level), 0) AS level FROM signals WHERE status = 'active'",
        (),
        "level",
    )
    return {
        "powered_units": len(fitments),
        "by_system": by_system,
        "covered_units": covered,
        "coverage_percent": values.ratio_percent(covered, len(fitments)),
        "expired_units": expired,
        "highest_required_level": demanding,
        "units_below_required": [
            fitment.unit_code
            for fitment in fitments
            if fitment.level < demanding
            or (fitment.expires_on is not None and fitment.expires_on < as_of)
        ],
    }


def signalling_report(store: Store, from_date: str, to_date: str) -> values.Report:
    """Failures by place, degraded minutes, SPADs and protection coverage."""
    start, end = values.year_range(from_date, to_date)
    start_text, end_text = start.isoformat(), end.isoformat()
    failures = _failures_by_place(store, start_text, end_text)
    open_critical = store.scalar_int(
        "SELECT COUNT(*) AS n FROM signal_failures WHERE status = 'open' AND severity = 'critical'",
        (),
        "n",
    )
    overdue = [
        signal.code
        for signal in signalling.list_signals(store, status="active")
        if signal.next_inspection_due_on < end
    ]
    routes = records.dict_rows(
        store,
        "SELECT status, COUNT(*) AS routes FROM interlocking_routes "
        "WHERE route_date BETWEEN ? AND ? GROUP BY status ORDER BY status",
        (start_text, end_text),
    )
    return {
        **values.range_fields(start, end),
        "failures_by_place": failures,
        "failures": sum(cast(int, entry["failures"]) for entry in failures),
        "open_failures": sum(cast(int, entry["open"]) for entry in failures),
        "open_critical_failures": open_critical,
        "degraded": _degraded_minutes(store, start_text, end_text),
        "spads": _spad_summary(store, start_text, end_text),
        "protection": _protection_coverage(store, end_text),
        "routes_by_status": {
            str(row["status"]): cast(int, row["routes"]) for row in routes
        },
        "inspection_overdue": overdue,
        "partial": bool(open_critical or overdue),
    }


def inspection_plan(
    store: Store, *, on_date: str, horizon_days: int = 30
) -> values.Report:
    """Signals overdue or due inspection inside the horizon, worst first."""
    day, horizon = values.plan_window(on_date, horizon_days)
    overdue: list[values.Report] = []
    upcoming: list[values.Report] = []
    for signal in signalling.list_signals(store, status="active"):
        due_in = (signal.next_inspection_due_on - day).days
        entry: values.Report = {
            "code": signal.code,
            "kind": signal.kind,
            "place": signal.section or signal.station_code,
            "next_inspection_due_on": signal.next_inspection_due_on.isoformat(),
            "due_in_days": due_in,
            "open_failures": signal.open_failures,
        }
        if due_in < 0:
            overdue.append(entry)
        elif due_in <= horizon:
            upcoming.append(entry)
    records.sort_entries_by_int(overdue, "due_in_days")
    records.sort_entries_by_int(upcoming, "due_in_days")
    return values.plan_fields(
        day, horizon, overdue=overdue, upcoming=upcoming, partial=bool(overdue)
    )
