"""Signalling reliability analytics over a dated range.

The range report in :mod:`railora.signalling_reports` answers what
happened; this module answers where the railway is wearing out.
Per-signal reliability ranks the register by failure count, outage
minutes and availability, failure modes are laid out as a Pareto so
the vital few are visible, places (sections, and stations for their
own signals) collect failures, degraded minutes and SPADs together,
and monthly trend rows show whether the picture is improving.
Degraded working and SPADs each get a summary of their own shape:
planned against actual minutes and who worked it, overshoot bands
and repeat drivers. An open failure's outage is counted to the end
of the range, so the answer is reproducible for a stated range and
never depends on when the question was asked.
"""

from __future__ import annotations

import sqlite3
from collections import Counter
from datetime import date
from typing import cast

from railora import records, values
from railora.store import Store

_SECTION_LABEL = (
    "CASE WHEN sec.id IS NULL THEN NULL ELSE sec.from_code || '-' || sec.to_code END AS section "
)
_SEVERITY_WEIGHT = {"minor": 1, "major": 3, "critical": 9}
_OVERSHOOT_BANDS = ((0, 0, "at_the_signal"), (1, 10, "short"), (11, 50, "medium"))


def _range(from_date: str, to_date: str) -> tuple[date, date]:
    """A reliability range, capped at a year like the range report."""
    return values.parse_date_range(from_date, to_date, max_days=366)


def _place(row: sqlite3.Row) -> str:
    """Where a joined signal sits: its section label or its station."""
    section = row["section"]
    return str(section) if section is not None else str(row["station_code"])


def _outage_minutes(row: sqlite3.Row, range_end: date) -> int:
    """Outage minutes for one failure, open ones counted to range end."""
    reported_day = date.fromisoformat(str(row["reported_on"]))
    reported_minute = int(row["reported_min"])
    if row["restored_on"] is not None and row["restored_min"] is not None:
        restored_day = date.fromisoformat(str(row["restored_on"]))
        restored_minute = int(row["restored_min"])
    else:
        restored_day = range_end
        restored_minute = 1440
    span_days = (restored_day - reported_day).days
    return max(0, span_days * 1440 + restored_minute - reported_minute)


def _failure_rows(store: Store, start: date, end: date) -> list[sqlite3.Row]:
    """Failures reported in the range, with their signal and place."""
    return store.fetchall(
        "SELECT f.signal_code AS signal_code, f.mode AS mode, "
        "f.severity AS severity, f.status AS status, "
        "f.reported_on AS reported_on, f.reported_min AS reported_min, "
        "f.restored_on AS restored_on, f.restored_min AS restored_min, "
        "s.kind AS kind, s.station_code AS station_code, "
        + _SECTION_LABEL
        + "FROM signal_failures f JOIN signals s ON s.code = f.signal_code "
        "LEFT JOIN sections sec ON sec.id = s.section_id "
        "WHERE f.reported_on BETWEEN ? AND ? "
        "ORDER BY f.reported_on, f.reported_min, f.id",
        (start.isoformat(), end.isoformat()),
    )


def _bump(entry: dict[str, object], key: str, amount: int = 1) -> None:
    """Add to one integer counter field of a report entry."""
    entry[key] = cast(int, entry[key]) + amount


def _mean(total: int, count: int) -> float | None:
    """A one-decimal mean, or None when there is nothing to average."""
    return round(total / count, 1) if count else None


def reliability_report(store: Store, from_date: str, to_date: str) -> dict[str, object]:
    """Per-signal reliability over a range, worst signals first.

    Availability is judged against the whole range: a signal dark
    for a day of a thirty-day range was available 96.7% of it.
    Severity is weighted minor/major/critical as 1/3/9 so a single
    wrong-side failure outranks a handful of intermittent ones in
    the weighted score, while the raw counts stay visible beside it.
    """
    range_start, range_end = _range(from_date, to_date)
    range_days = (range_end - range_start).days + 1
    range_minutes = range_days * 1440
    grouped: dict[str, list[sqlite3.Row]] = {}
    for row in _failure_rows(store, range_start, range_end):
        grouped.setdefault(str(row["signal_code"]), []).append(row)
    entries: list[dict[str, object]] = []
    for code, rows in grouped.items():
        outage = sum(_outage_minutes(row, range_end) for row in rows)
        modes = Counter(str(row["mode"]) for row in rows)
        severities = Counter(str(row["severity"]) for row in rows)
        open_count = sum(1 for row in rows if row["status"] == "open")
        critical_count = severities.get("critical", 0)
        weighted = sum(_SEVERITY_WEIGHT[name] * count for name, count in severities.items())
        entries.append(
            {
                "signal": code,
                "kind": rows[0]["kind"],
                "place": _place(rows[0]),
                "failures": len(rows),
                "open": open_count,
                "critical": critical_count,
                "outage_minutes": outage,
                "mean_outage_minutes": _mean(outage, len(rows)),
                "availability_percent": round(
                    max(0, range_minutes - outage) * 100 / range_minutes, 2
                ),
                "failures_per_30_days": round(len(rows) * 30 / range_days, 2),
                "weighted_score": weighted,
                "by_mode": dict(sorted(modes.items())),
                "by_severity": dict(sorted(severities.items())),
                "repeat_modes": sorted(name for name, count in modes.items() if count > 1),
                "worst_mode": records.ranked_counter(modes)[0]["name"],
            }
        )
    entries.sort(
        key=lambda entry: (
            -cast(int, entry["weighted_score"]),
            -cast(int, entry["outage_minutes"]),
            str(entry["signal"]),
        )
    )
    total_failures = sum(cast(int, entry["failures"]) for entry in entries)
    total_outage = sum(cast(int, entry["outage_minutes"]) for entry in entries)
    open_critical = sum(
        cast(int, entry["critical"]) for entry in entries if cast(int, entry["open"]) > 0
    )
    return values.range_entry(
        range_start,
        range_end,
        days=range_days,
        signals_affected=len(entries),
        failures=total_failures,
        outage_minutes=total_outage,
        mean_outage_minutes=_mean(total_outage, total_failures),
        worst_signal=entries[0]["signal"] if entries else None,
        repeat_offenders=[entry["signal"] for entry in entries if cast(int, entry["failures"]) > 1],
        signals=entries,
        partial=bool(open_critical),
    )


def mode_pareto(store: Store, from_date: str, to_date: str) -> dict[str, object]:
    """Failure modes as a Pareto: share and cumulative share of the range.

    The cumulative column is the point of the exercise -- it states
    plainly how few modes account for most of the failure count, so
    a renewal case can be aimed at those modes first.
    """
    pareto_start, pareto_end = _range(from_date, to_date)
    rows = _failure_rows(store, pareto_start, pareto_end)
    by_mode: dict[str, list[sqlite3.Row]] = {}
    for row in rows:
        by_mode.setdefault(str(row["mode"]), []).append(row)
    total = len(rows)
    pareto: list[dict[str, object]] = []
    cumulative = 0
    for mode, mode_rows in sorted(by_mode.items(), key=lambda item: (-len(item[1]), item[0])):
        cumulative += len(mode_rows)
        outage = sum(_outage_minutes(row, pareto_end) for row in mode_rows)
        pareto.append(
            {
                "mode": mode,
                "failures": len(mode_rows),
                "share_percent": values.ratio_percent(len(mode_rows), total),
                "cumulative_percent": values.ratio_percent(cumulative, total),
                "open": sum(1 for row in mode_rows if row["status"] == "open"),
                "critical": sum(1 for row in mode_rows if row["severity"] == "critical"),
                "outage_minutes": outage,
                "mean_outage_minutes": _mean(outage, len(mode_rows)),
                "signals_affected": len({str(row["signal_code"]) for row in mode_rows}),
            }
        )
    vital = [entry["mode"] for entry in pareto if cast(float, entry["cumulative_percent"]) <= 80]
    if pareto and len(vital) < len(pareto):
        vital.append(pareto[len(vital)]["mode"])
    return values.range_entry(
        pareto_start,
        pareto_end,
        failures=total,
        modes=pareto,
        vital_few=vital,
        dominant_mode=pareto[0]["mode"] if pareto else None,
    )


def _degraded_rows(store: Store, start: date, end: date) -> list[sqlite3.Row]:
    """Degraded authorisations in the range, with their section label."""
    return store.fetchall(
        "SELECT d.kind AS kind, d.status AS status, d.auth_date AS auth_date, "
        "d.start_min AS start_min, d.end_min AS end_min, "
        "d.completed_end_min AS completed_end_min, d.pilotman AS pilotman, "
        "d.requested_by AS requested_by, d.authorised_by AS authorised_by, "
        "d.failure_reference AS failure_reference, "
        "sec.from_code || '-' || sec.to_code AS section "
        "FROM degraded_authorisations d "
        "JOIN sections sec ON sec.id = d.section_id "
        "WHERE d.auth_date BETWEEN ? AND ? ORDER BY d.auth_date, d.start_min, d.id",
        (start.isoformat(), end.isoformat()),
    )


def _degraded_minutes(row: sqlite3.Row, *, actual: bool) -> int:
    """Planned or actual minutes for one authorisation; cancelled is zero."""
    if row["status"] == "cancelled":
        return 0
    finish = row["end_min"]
    if actual and row["completed_end_min"] is not None:
        finish = row["completed_end_min"]
    return max(0, int(finish) - int(row["start_min"]))


def degraded_summary(store: Store, from_date: str, to_date: str) -> dict[str, object]:
    """Degraded working over a range: planned against actual, and who.

    Planned minutes are what was authorised, actual minutes what
    completion stated; the difference is the overrun the timetable
    actually absorbed. Cancelled authorisations count in neither.
    """
    degraded_start, degraded_end = _range(from_date, to_date)
    rows = _degraded_rows(store, degraded_start, degraded_end)
    planned = sum(_degraded_minutes(row, actual=False) for row in rows)
    actual = sum(_degraded_minutes(row, actual=True) for row in rows)
    by_kind: Counter[str] = Counter()
    kind_minutes: Counter[str] = Counter()
    section_minutes: Counter[str] = Counter()
    pilotman_minutes: Counter[str] = Counter()
    statuses: Counter[str] = Counter(str(row["status"]) for row in rows)
    longest: dict[str, object] | None = None
    for row in rows:
        minutes = _degraded_minutes(row, actual=True)
        by_kind[str(row["kind"])] += 1
        kind_minutes[str(row["kind"])] += minutes
        section_minutes[str(row["section"])] += minutes
        pilotman_minutes[str(row["pilotman"])] += minutes
        if longest is None or minutes > cast(int, longest["minutes"]):
            longest = {
                "section": row["section"],
                "kind": row["kind"],
                "date": row["auth_date"],
                "pilotman": row["pilotman"],
                "minutes": minutes,
            }
    completed = statuses.get("completed", 0)
    return values.range_entry(
        degraded_start,
        degraded_end,
        authorisations=len(rows),
        by_status=dict(sorted(statuses.items())),
        planned_minutes=planned,
        actual_minutes=actual,
        overrun_minutes=actual - planned,
        mean_actual_minutes=_mean(actual, len(rows) - statuses.get("cancelled", 0)),
        completion_percent=values.ratio_percent(completed, len(rows)),
        by_kind=[
            {"kind": kind, "authorisations": count, "minutes": kind_minutes[kind]}
            for kind, count in sorted(by_kind.items())
        ],
        by_section=records.ranked_counter(section_minutes),
        by_pilotman=records.ranked_counter(pilotman_minutes),
        failure_justified=sum(1 for row in rows if row["failure_reference"] is not None),
        longest=longest,
    )


def _spad_rows(store: Store, start: date, end: date) -> list[sqlite3.Row]:
    """SPAD events in the range, with signal place and service identity."""
    return store.fetchall(
        "SELECT e.signal_code AS signal_code, e.driver_code AS driver_code, "
        "e.occurred_on AS occurred_on, e.overshoot_m AS overshoot_m, "
        "e.incident_id AS incident_id, svc.code AS service, "
        "s.station_code AS station_code, "
        + _SECTION_LABEL
        + "FROM spad_events e JOIN services svc ON svc.id = e.service_id "
        "JOIN signals s ON s.code = e.signal_code "
        "LEFT JOIN sections sec ON sec.id = s.section_id "
        "WHERE e.occurred_on BETWEEN ? AND ? "
        "ORDER BY e.occurred_on, e.occurred_min, e.id",
        (start.isoformat(), end.isoformat()),
    )


def _overshoot_band(metres: int) -> str:
    """The overshoot band a SPAD falls in; beyond medium is long."""
    for low, high, name in _OVERSHOOT_BANDS:
        if low <= metres <= high:
            return name
    return "long"


def spad_summary(store: Store, from_date: str, to_date: str) -> dict[str, object]:
    """SPADs over a range by signal, driver and overshoot band.

    Repeat signals point at sighting or layout, repeat drivers at
    route knowledge; the summary keeps both rankings side by side
    and states how many events carry a linked incident.
    """
    spad_start, spad_end = _range(from_date, to_date)
    rows = _spad_rows(store, spad_start, spad_end)
    by_signal: Counter[str] = Counter(str(row["signal_code"]) for row in rows)
    by_driver: Counter[str] = Counter(
        str(row["driver_code"]) for row in rows if row["driver_code"] is not None
    )
    by_place: Counter[str] = Counter(_place(row) for row in rows)
    bands: Counter[str] = Counter(_overshoot_band(int(row["overshoot_m"])) for row in rows)
    overshoots = [int(row["overshoot_m"]) for row in rows]
    worst = max(rows, key=lambda row: int(row["overshoot_m"]), default=None)
    return values.range_entry(
        spad_start,
        spad_end,
        events=len(rows),
        by_signal=records.ranked_counter(by_signal),
        by_driver=records.ranked_counter(by_driver),
        by_place=records.ranked_counter(by_place),
        overshoot_bands={
            name: bands.get(name, 0) for name in ("at_the_signal", "short", "medium", "long")
        },
        mean_overshoot_m=_mean(sum(overshoots), len(overshoots)),
        worst_overshoot_m=max(overshoots) if overshoots else None,
        worst_event=(
            {
                "signal": worst["signal_code"],
                "service": worst["service"],
                "date": worst["occurred_on"],
                "driver": worst["driver_code"],
                "overshoot_m": int(worst["overshoot_m"]),
            }
            if worst is not None
            else None
        ),
        with_incident=sum(1 for row in rows if row["incident_id"] is not None),
        without_driver=sum(1 for row in rows if row["driver_code"] is None),
        repeat_signals=sorted(name for name, count in by_signal.items() if count > 1),
        repeat_drivers=sorted(name for name, count in by_driver.items() if count > 1),
    )


def place_reliability(store: Store, from_date: str, to_date: str) -> dict[str, object]:
    """Reliability by place: failures, degraded minutes and SPADs together.

    A section that fails, needs degraded working and collects SPADs
    is one story told three ways; this lays the three counts on the
    same row so the story can be read at a glance. Station signals
    report under their station, section signals under their section.
    """
    place_start, place_end = _range(from_date, to_date)
    places: dict[str, dict[str, object]] = {}

    def bucket(place: str) -> dict[str, object]:
        return places.setdefault(
            place,
            {
                "place": place,
                "signals": set(),
                "failures": 0,
                "open": 0,
                "critical": 0,
                "outage_minutes": 0,
                "degraded_minutes": 0,
                "degraded_authorisations": 0,
                "spads": 0,
                "weighted_score": 0,
            },
        )

    for row in _failure_rows(store, place_start, place_end):
        entry = bucket(_place(row))
        cast(set[str], entry["signals"]).add(str(row["signal_code"]))
        _bump(entry, "failures")
        _bump(entry, "open", 1 if row["status"] == "open" else 0)
        _bump(entry, "critical", 1 if row["severity"] == "critical" else 0)
        _bump(entry, "outage_minutes", _outage_minutes(row, place_end))
        _bump(entry, "weighted_score", _SEVERITY_WEIGHT[str(row["severity"])])
    for row in _degraded_rows(store, place_start, place_end):
        entry = bucket(str(row["section"]))
        _bump(entry, "degraded_minutes", _degraded_minutes(row, actual=True))
        _bump(entry, "degraded_authorisations")
    for row in _spad_rows(store, place_start, place_end):
        entry = bucket(_place(row))
        cast(set[str], entry["signals"]).add(str(row["signal_code"]))
        _bump(entry, "spads")
    ranked = []
    for entry in places.values():
        ranked.append({**entry, "signals": len(cast(set[str], entry["signals"]))})
    ranked.sort(
        key=lambda entry: (
            -cast(int, entry["weighted_score"]),
            -cast(int, entry["degraded_minutes"]),
            str(entry["place"]),
        )
    )
    return values.range_entry(
        place_start,
        place_end,
        places=ranked,
        worst_place=ranked[0]["place"] if ranked else None,
        places_affected=len(ranked),
    )


def _month_keys(start: date, end: date) -> list[str]:
    """Every YYYY-MM month the range touches, in order, gaps included."""
    keys: list[str] = []
    year, month = start.year, start.month
    while (year, month) <= (end.year, end.month):
        keys.append(f"{year:04d}-{month:02d}")
        month += 1
        if month > 12:
            year, month = year + 1, 1
    return keys


def monthly_trend(store: Store, from_date: str, to_date: str) -> dict[str, object]:
    """Month-by-month failures, outage, degraded minutes and SPADs.

    Quiet months are rows too: a trend with the gaps removed would
    flatter nobody and mislead everybody. Direction compares the
    second half of the range's failures with the first half.
    """
    trend_start, trend_end = _range(from_date, to_date)
    months = {
        key: {
            "month": key,
            "failures": 0,
            "restored": 0,
            "critical": 0,
            "outage_minutes": 0,
            "degraded_minutes": 0,
            "spads": 0,
        }
        for key in _month_keys(trend_start, trend_end)
    }
    for row in _failure_rows(store, trend_start, trend_end):
        entry = months[str(row["reported_on"])[:7]]
        _bump(entry, "failures")
        entry["restored"] = cast(int, entry["restored"]) + (1 if row["status"] == "restored" else 0)
        _bump(entry, "critical", 1 if row["severity"] == "critical" else 0)
        _bump(entry, "outage_minutes", _outage_minutes(row, trend_end))
    for row in _degraded_rows(store, trend_start, trend_end):
        entry = months[str(row["auth_date"])[:7]]
        _bump(entry, "degraded_minutes", _degraded_minutes(row, actual=True))
    for row in _spad_rows(store, trend_start, trend_end):
        entry = months[str(row["occurred_on"])[:7]]
        _bump(entry, "spads")
    ordered = [months[key] for key in _month_keys(trend_start, trend_end)]
    half = len(ordered) // 2
    first_half = sum(cast(int, entry["failures"]) for entry in ordered[:half]) if half else 0
    second_half = sum(cast(int, entry["failures"]) for entry in ordered[half:])
    if not half or first_half == second_half:
        direction = "flat"
    elif second_half > first_half:
        direction = "worsening"
    else:
        direction = "improving"
    busiest = max(ordered, key=lambda entry: cast(int, entry["failures"]), default=None)
    return values.range_entry(
        trend_start,
        trend_end,
        months=ordered,
        direction=direction,
        busiest_month=busiest["month"] if busiest and busiest["failures"] else None,
        total_failures=sum(cast(int, entry["failures"]) for entry in ordered),
        total_degraded_minutes=sum(cast(int, entry["degraded_minutes"]) for entry in ordered),
        total_spads=sum(cast(int, entry["spads"]) for entry in ordered),
    )
