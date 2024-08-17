"""Structure analytics: ageing, compliance, strikes and burden.

The registers answer what is true now; analytics answer how the
estate is trending. Defect ageing shows whether remedial clocks
are being met or merely recorded, examination compliance shows
which regime is slipping, the strike profile prices road-vehicle
damage in delay, restriction burden counts the days each kind of
limit has bound the railway, the readiness board ranks tunnels by
evacuation state, and watch history shows how often rivers have
put structures under watch. Range trends -- recurrence, works
variance, findings, system reliability, age profile and the
restriction audit -- live in :mod:`railora.structure_trends` and
are re-exported here. Every answer is partial while the
risk it measures is live, so a clean-looking report cannot hide
an overdue defect or an unready tunnel.
"""

from __future__ import annotations

from collections import Counter
from datetime import date
from typing import cast

import railora.structure_events as structure_events
import railora.structure_inspections as structure_inspections
import railora.structure_restrictions as structure_restrictions
import railora.structure_systems as structure_systems
from railora import records, structures, values
from railora.store import Store
from railora.structure_trends import age_profile as age_profile
from railora.structure_trends import defect_recurrence as defect_recurrence
from railora.structure_trends import findings_trend as findings_trend
from railora.structure_trends import restriction_audit as restriction_audit
from railora.structure_trends import system_reliability as system_reliability
from railora.structure_trends import works_variance as works_variance

_AGE_BUCKETS = ((30, "0-30"), (90, "31-90"), (180, "91-180"), (365, "181-365"))


def _age_bucket(days: int) -> str:
    for limit, label in _AGE_BUCKETS:
        if days <= limit:
            return label
    return "over-365"


@values.dated_report(key="on")
def defect_ageing(store: Store, *, ageing_day: date) -> values.Report:
    """Open defects by age, band and structure, overdue first."""
    open_defects = [
        defect
        for defect in structure_inspections.list_defects(store)
        if defect.status != "closed"
    ]
    buckets: Counter[str] = Counter()
    bands: Counter[str] = Counter()
    by_structure: Counter[str] = Counter()
    overdue_by_structure: Counter[str] = Counter()
    ageing_entries: list[values.Report] = []
    for defect in open_defects:
        age_days = (ageing_day - date.fromisoformat(defect.reported_on)).days
        overdue_days = max(
            0, (ageing_day - date.fromisoformat(defect.remedial_due_on)).days
        )
        buckets[_age_bucket(age_days)] += 1
        bands[structure_inspections.defect_band(defect.grade)] += 1
        by_structure[defect.structure_code] += 1
        if overdue_days:
            overdue_by_structure[defect.structure_code] += 1
        ageing_entries.append(
            {
                "reference": defect.reference,
                "structure": defect.structure_code,
                "category": defect.category,
                "grade": defect.grade,
                "band": structure_inspections.defect_band(defect.grade),
                "age_days": age_days,
                "remedial_due_on": defect.remedial_due_on,
                "days_overdue": overdue_days,
            }
        )
    ageing_entries.sort(
        key=lambda entry: (
            -records.as_int(entry["days_overdue"]),
            -records.as_int(entry["grade"]),
        )
    )
    overdue = sum(
        1 for entry in ageing_entries if records.as_int(entry["days_overdue"]) > 0
    )
    return {
        "open_defects": len(open_defects),
        "overdue_defects": overdue,
        "grade_4_plus": sum(1 for defect in open_defects if defect.grade >= 4),
        "by_age_bucket": records.ranked_counter(dict(buckets), key="bucket"),
        "by_band": records.ranked_counter(dict(bands), key="band"),
        "by_structure": records.ranked_counter(dict(by_structure), key="structure"),
        "overdue_by_structure": records.ranked_counter(
            dict(overdue_by_structure), key="structure"
        ),
        "defects": ageing_entries,
        "partial": overdue > 0,
    }


@values.dated_report(key="on")
def examination_compliance(store: Store, *, compliance_day: date) -> values.Report:
    """Per-regime examination compliance across the live register."""
    live = [row for row in structures.list_structures(store) if row.status != "retired"]
    regimes: list[values.Report] = []
    total_due = 0
    for regime in structure_inspections.REGIMES:
        never = 0
        overdue = 0
        current = 0
        worst_overdue_days = 0
        for structure in live:
            latest = structure_inspections.latest_inspection_on(
                store, structure.code, regime
            )
            if latest is None:
                never += 1
                continue
            due = structure_inspections.regime_due_on(latest, regime)
            if due is not None and due < compliance_day:
                overdue += 1
                worst_overdue_days = max(
                    worst_overdue_days, (compliance_day - due).days
                )
            else:
                current += 1
        due_count = never + overdue
        total_due += due_count
        regimes.append(
            {
                "regime": regime,
                "interval_days": structure_inspections.REGIME_INTERVAL_DAYS[regime],
                "structures": len(live),
                "current": current,
                "overdue": overdue,
                "never_examined": never,
                "worst_overdue_days": worst_overdue_days,
                "compliance_percent": values.ratio_percent(current, len(live)),
            }
        )
    return {
        "structures": len(live),
        "regimes": regimes,
        "examinations_due": total_due,
        "partial": total_due > 0,
    }


@values.range_report
def strike_profile(store: Store, first: str, last: str) -> values.Report:
    """Bridge strikes over a range by damage, vehicle and delay."""
    strikes = records.in_date_range(
        structure_events.list_strikes(store), "occurred_on", first, last
    )
    by_damage: Counter[str] = Counter(strike.damage for strike in strikes)
    by_vehicle: Counter[str] = Counter(strike.vehicle_kind for strike in strikes)
    by_structure: Counter[str] = Counter(strike.structure_code for strike in strikes)
    damaging = [strike for strike in strikes if strike.damage != "none"]
    return {
        "strikes": len(strikes),
        "damaging": len(damaging),
        "road_closures": sum(1 for strike in strikes if strike.road_closed),
        "delay_min": sum(strike.delay_min for strike in strikes),
        "worst_over_height_mm": max(
            (strike.over_height_mm for strike in strikes), default=None
        ),
        "open_strikes": sum(1 for strike in strikes if strike.status != "closed"),
        "by_damage": records.ranked_counter(dict(by_damage), key="damage"),
        "by_vehicle": records.ranked_counter(dict(by_vehicle), key="vehicle_kind"),
        "by_structure": records.ranked_counter(dict(by_structure), key="structure"),
        "partial": any(strike.status != "closed" for strike in damaging),
    }


@values.range_report
def restriction_burden(store: Store, start_day: date, end_day: date) -> values.Report:
    """Restriction-days bound inside a range, by kind and structure."""
    by_kind: Counter[str] = Counter()
    by_structure: Counter[str] = Counter()
    counted = 0
    live_now = 0
    for row in structure_restrictions.list_restrictions(store):
        imposed = date.fromisoformat(row.imposed_on)
        expires = date.fromisoformat(row.expires_on)
        lifted = date.fromisoformat(row.lifted_on) if row.lifted_on else None
        effective_end = min(expires, lifted) if lifted else expires
        overlap_start = max(imposed, start_day)
        overlap_end = min(effective_end, end_day)
        if overlap_end < overlap_start:
            continue
        days = (overlap_end - overlap_start).days + 1
        counted += 1
        by_kind[row.kind] += days
        by_structure[row.structure_code] += days
        if row.in_force_on(end_day):
            live_now += 1
    return {
        "restrictions": counted,
        "restriction_days": sum(by_kind.values()),
        "closure_days": by_kind.get("closure", 0),
        "live_at_range_end": live_now,
        "by_kind": records.ranked_counter(dict(by_kind), key="kind"),
        "by_structure": records.ranked_counter(dict(by_structure), key="structure"),
        "partial": live_now > 0,
    }


@values.dated_report(key="on")
def readiness_board(store: Store, *, board_day: date) -> values.Report:
    """Every tunnel ranked by evacuation readiness, unready first."""
    tunnels = [
        row
        for row in structures.list_structures(store, kind="tunnel")
        if row.status != "retired"
    ]
    board_entries: list[values.Report] = []
    for tunnel in tunnels:
        verdict = structure_systems.evacuation_readiness(
            store, tunnel.code, on_date=board_day.isoformat()
        )
        board_entries.append(
            {
                "structure": tunnel.code,
                "section": tunnel.section,
                "ready": verdict["ready"],
                "blockers": verdict["blockers"],
                "warnings": verdict["warnings"],
                "required_missing": verdict["required_missing"],
                "longest_walk_m": verdict["longest_walk_m"],
            }
        )
    board_entries.sort(
        key=lambda entry: (
            bool(entry["ready"]),
            -len(cast("list[object]", entry["blockers"])),
            str(entry["structure"]),
        )
    )
    unready = sum(1 for entry in board_entries if not entry["ready"])
    return {
        "tunnels": len(board_entries),
        "ready": len(board_entries) - unready,
        "unready": unready,
        "entries": board_entries,
        "partial": unready > 0,
    }


@values.range_report
def watch_history(store: Store, first: str, last: str) -> values.Report:
    """Scour and weather watches over a range, alarms and lag."""
    watches = records.in_date_range(
        structure_events.list_watches(store), "starts_on", first, last
    )
    by_kind: Counter[str] = Counter(watch.kind for watch in watches)
    by_level: Counter[str] = Counter(watch.level for watch in watches)
    by_structure: Counter[str] = Counter(watch.structure_code for watch in watches)
    stood_down = [watch for watch in watches if watch.stood_down_on]
    lags = [
        (
            date.fromisoformat(str(watch.stood_down_on))
            - date.fromisoformat(watch.starts_on)
        ).days
        for watch in stood_down
    ]
    return {
        "watches": len(watches),
        "alarms": sum(1 for watch in watches if watch.effective_level == "alarm"),
        "still_active": sum(1 for watch in watches if watch.status == "active"),
        "mean_watch_days": values.mean_or_none(sum(lags), len(lags)),
        "by_kind": records.ranked_counter(dict(by_kind), key="kind"),
        "by_level": records.ranked_counter(dict(by_level), key="level"),
        "by_structure": records.ranked_counter(dict(by_structure), key="structure"),
        "partial": any(watch.effective_level == "alarm" for watch in watches),
    }
