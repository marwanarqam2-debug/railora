"""Structure analytics: ageing, compliance, strikes and burden.

The registers answer what is true now; analytics answer how the
estate is trending. Defect ageing shows whether remedial clocks
are being met or merely recorded, examination compliance shows
which regime is slipping, the strike profile prices road-vehicle
damage in delay, restriction burden counts the days each kind of
limit has bound the railway, the readiness board ranks tunnels by
evacuation state, and watch history shows how often rivers have
put structures under watch. Every answer is partial while the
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

_AGE_BUCKETS = ((30, "0-30"), (90, "31-90"), (180, "91-180"), (365, "181-365"))


def _age_bucket(days: int) -> str:
    for limit, label in _AGE_BUCKETS:
        if days <= limit:
            return label
    return "over-365"


def defect_ageing(store: Store, *, on_date: str) -> values.Report:
    """Open defects by age, band and structure, overdue first."""
    ageing_day = values.on_day(on_date)
    open_defects = [
        defect for defect in structure_inspections.list_defects(store) if defect.status != "closed"
    ]
    buckets: Counter[str] = Counter()
    bands: Counter[str] = Counter()
    by_structure: Counter[str] = Counter()
    overdue_by_structure: Counter[str] = Counter()
    ageing_entries: list[values.Report] = []
    for defect in open_defects:
        age_days = (ageing_day - date.fromisoformat(defect.reported_on)).days
        overdue_days = max(0, (ageing_day - date.fromisoformat(defect.remedial_due_on)).days)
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
        key=lambda entry: (-records.as_int(entry["days_overdue"]), -records.as_int(entry["grade"]))
    )
    overdue = sum(1 for entry in ageing_entries if records.as_int(entry["days_overdue"]) > 0)
    return values.dated_entry(
        ageing_day,
        open_defects=len(open_defects),
        overdue_defects=overdue,
        grade_4_plus=sum(1 for defect in open_defects if defect.grade >= 4),
        by_age_bucket=records.ranked_counter(dict(buckets), key="bucket"),
        by_band=records.ranked_counter(dict(bands), key="band"),
        by_structure=records.ranked_counter(dict(by_structure), key="structure"),
        overdue_by_structure=records.ranked_counter(dict(overdue_by_structure), key="structure"),
        defects=ageing_entries,
        partial=overdue > 0,
    )


def examination_compliance(store: Store, *, on_date: str) -> values.Report:
    """Per-regime examination compliance across the live register."""
    compliance_day = values.on_day(on_date)
    live = [row for row in structures.list_structures(store) if row.status != "retired"]
    regimes: list[values.Report] = []
    total_due = 0
    for regime in structure_inspections.REGIMES:
        never = 0
        overdue = 0
        current = 0
        worst_overdue_days = 0
        for structure in live:
            latest = structure_inspections.latest_inspection_on(store, structure.code, regime)
            if latest is None:
                never += 1
                continue
            due = structure_inspections.regime_due_on(latest, regime)
            if due is not None and due < compliance_day:
                overdue += 1
                worst_overdue_days = max(worst_overdue_days, (compliance_day - due).days)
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
    return values.dated_entry(
        compliance_day,
        structures=len(live),
        regimes=regimes,
        examinations_due=total_due,
        partial=total_due > 0,
    )


def strike_profile(store: Store, from_date: str, to_date: str) -> values.Report:
    """Bridge strikes over a range by damage, vehicle and delay."""
    start, end, strikes = records.range_filter(
        structure_events.list_strikes(store), "occurred_on", from_date, to_date
    )
    by_damage: Counter[str] = Counter(strike.damage for strike in strikes)
    by_vehicle: Counter[str] = Counter(strike.vehicle_kind for strike in strikes)
    by_structure: Counter[str] = Counter(strike.structure_code for strike in strikes)
    damaging = [strike for strike in strikes if strike.damage != "none"]
    return values.range_entry(
        start,
        end,
        strikes=len(strikes),
        damaging=len(damaging),
        road_closures=sum(1 for strike in strikes if strike.road_closed),
        delay_min=sum(strike.delay_min for strike in strikes),
        worst_over_height_mm=max((strike.over_height_mm for strike in strikes), default=None),
        open_strikes=sum(1 for strike in strikes if strike.status != "closed"),
        by_damage=records.ranked_counter(dict(by_damage), key="damage"),
        by_vehicle=records.ranked_counter(dict(by_vehicle), key="vehicle_kind"),
        by_structure=records.ranked_counter(dict(by_structure), key="structure"),
        partial=any(strike.status != "closed" for strike in damaging),
    )


def restriction_burden(store: Store, from_date: str, to_date: str) -> values.Report:
    """Restriction-days bound inside a range, by kind and structure."""
    start_day, end_day = values.year_range(from_date, to_date)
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
    return values.range_entry(
        start_day,
        end_day,
        restrictions=counted,
        restriction_days=sum(by_kind.values()),
        closure_days=by_kind.get("closure", 0),
        live_at_range_end=live_now,
        by_kind=records.ranked_counter(dict(by_kind), key="kind"),
        by_structure=records.ranked_counter(dict(by_structure), key="structure"),
        partial=live_now > 0,
    )


def readiness_board(store: Store, *, on_date: str) -> values.Report:
    """Every tunnel ranked by evacuation readiness, unready first."""
    board_day = values.on_day(on_date)
    tunnels = [
        row for row in structures.list_structures(store, kind="tunnel") if row.status != "retired"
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
    return values.dated_entry(
        board_day,
        tunnels=len(board_entries),
        ready=len(board_entries) - unready,
        unready=unready,
        entries=board_entries,
        partial=unready > 0,
    )


def watch_history(store: Store, from_date: str, to_date: str) -> values.Report:
    """Scour and weather watches over a range, alarms and lag."""
    start, end, watches = records.range_filter(
        structure_events.list_watches(store), "starts_on", from_date, to_date
    )
    by_kind: Counter[str] = Counter(watch.kind for watch in watches)
    by_level: Counter[str] = Counter(watch.level for watch in watches)
    by_structure: Counter[str] = Counter(watch.structure_code for watch in watches)
    stood_down = [watch for watch in watches if watch.stood_down_on]
    lags = [
        (date.fromisoformat(str(watch.stood_down_on)) - date.fromisoformat(watch.starts_on)).days
        for watch in stood_down
    ]
    return values.range_entry(
        start,
        end,
        watches=len(watches),
        alarms=sum(1 for watch in watches if watch.effective_level == "alarm"),
        still_active=sum(1 for watch in watches if watch.status == "active"),
        mean_watch_days=values.mean_or_none(sum(lags), len(lags)),
        by_kind=records.ranked_counter(dict(by_kind), key="kind"),
        by_level=records.ranked_counter(dict(by_level), key="level"),
        by_structure=records.ranked_counter(dict(by_structure), key="structure"),
        partial=any(watch.effective_level == "alarm" for watch in watches),
    )


def defect_recurrence(store: Store, from_date: str, to_date: str) -> values.Report:
    """Whether defects repeat: same structure, same category, again.

    A single defect is an event; the same category returning to the
    same structure inside one range is a pattern the remedial plan
    is not breaking. Closed defects are judged against their
    remedial clock, so recurrence and lateness read together.
    """
    start, end, defects = records.range_filter(
        structure_inspections.list_defects(store), "reported_on", from_date, to_date
    )
    by_category: Counter[str] = Counter(defect.category for defect in defects)
    by_structure: Counter[str] = Counter(defect.structure_code for defect in defects)
    pair_counts: Counter[tuple[str, str]] = Counter(
        (defect.structure_code, defect.category) for defect in defects
    )
    repeats = [
        {"structure": structure, "category": category, "defects": count}
        for (structure, category), count in sorted(pair_counts.items())
        if count >= 2
    ]
    repeats.sort(key=lambda entry: (-records.as_int(entry["defects"]), str(entry["structure"])))
    closed = [defect for defect in defects if defect.status == "closed" and defect.closed_on]
    closed_on_time = sum(1 for defect in closed if str(defect.closed_on) <= defect.remedial_due_on)
    closure_days = [
        (date.fromisoformat(str(defect.closed_on)) - date.fromisoformat(defect.reported_on)).days
        for defect in closed
    ]
    return values.range_entry(
        start,
        end,
        defects=len(defects),
        structures_affected=len(by_structure),
        repeat_pairs=len(repeats),
        repeat_defects=sum(records.as_int(entry["defects"]) for entry in repeats),
        mean_grade=values.mean_or_none(sum(d.grade for d in defects), len(defects)),
        grade_4_plus=sum(1 for defect in defects if defect.grade >= 4),
        closed=len(closed),
        closed_on_time_percent=values.ratio_percent(closed_on_time, len(closed)),
        mean_closure_days=values.mean_or_none(sum(closure_days), len(closure_days)),
        by_category=records.ranked_counter(dict(by_category), key="category"),
        by_structure=records.ranked_counter(dict(by_structure), key="structure"),
        repeats=repeats,
        partial=bool(repeats),
    )


def works_variance(store: Store, from_date: str, to_date: str) -> values.Report:
    """Estimated against actual remedial spend, by kind and contractor.

    Only completed works carry an actual; planned and approved works
    are counted as committed spend so the range shows both what the
    estate has spent and what it has already promised to spend.
    """
    start, end, works = records.range_filter(
        structure_inspections.list_works(store), "planned_on", from_date, to_date
    )
    completed = [work for work in works if work.actual_cents is not None]
    estimated = sum(work.estimated_cents for work in completed)
    actual = sum(int(work.actual_cents or 0) for work in completed)
    overruns = [work for work in completed if int(work.actual_cents or 0) > work.estimated_cents]
    by_kind: Counter[str] = Counter()
    by_contractor: Counter[str] = Counter()
    for work in completed:
        variance = int(work.actual_cents or 0) - work.estimated_cents
        by_kind[work.kind] += variance
        by_contractor[work.contractor or "in-house"] += variance
    committed = sum(
        work.estimated_cents
        for work in works
        if work.status in ("planned", "approved", "in_progress")
    )
    worst = max(
        completed,
        key=lambda work: int(work.actual_cents or 0) - work.estimated_cents,
        default=None,
    )
    return values.range_entry(
        start,
        end,
        works=len(works),
        completed=len(completed),
        estimated_cents=estimated,
        actual_cents=actual,
        variance_cents=actual - estimated,
        variance_percent=values.ratio_percent(actual - estimated, estimated),
        overruns=len(overruns),
        committed_cents=committed,
        emergency_works=sum(1 for work in works if work.kind == "emergency"),
        worst_overrun=(
            {
                "reference": worst.reference,
                "structure": worst.structure_code,
                "variance_cents": int(worst.actual_cents or 0) - worst.estimated_cents,
            }
            if worst is not None and int(worst.actual_cents or 0) > worst.estimated_cents
            else None
        ),
        variance_by_kind=records.ranked_counter(dict(by_kind), key="kind"),
        variance_by_contractor=records.ranked_counter(dict(by_contractor), key="contractor"),
        partial=bool(overruns),
    )


def findings_trend(store: Store, from_date: str, to_date: str) -> values.Report:
    """Examination findings over a range: severity, condition, inspectors.

    A regime can be fully compliant on dates while its findings
    worsen; this report separates the calendar question from the
    condition question and names how concentrated inspection work
    is among the people signing the examinations.
    """
    start, end, inspections = records.range_filter(
        structure_inspections.list_inspections(store), "inspected_on", from_date, to_date
    )
    by_regime: Counter[str] = Counter(row.regime for row in inspections)
    by_severity: Counter[str] = Counter(row.severity for row in inspections)
    by_condition: Counter[str] = Counter(row.condition_grade for row in inspections)
    by_inspector: Counter[str] = Counter(row.inspector for row in inspections)
    with_findings = [row for row in inspections if row.severity != "none"]
    serious = [row for row in inspections if row.severity in ("major", "critical")]
    structures_seen = {row.structure_code for row in inspections}
    return values.range_entry(
        start,
        end,
        inspections=len(inspections),
        structures_examined=len(structures_seen),
        inspectors=len(by_inspector),
        with_findings=len(with_findings),
        findings_percent=values.ratio_percent(len(with_findings), len(inspections)),
        serious_findings=len(serious),
        linked_asset_inspections=sum(
            1 for row in inspections if row.asset_inspection_id is not None
        ),
        by_regime=records.ranked_counter(dict(by_regime), key="regime"),
        by_severity=records.ranked_counter(dict(by_severity), key="severity"),
        by_condition=records.ranked_counter(dict(by_condition), key="condition_grade"),
        by_inspector=records.ranked_counter(dict(by_inspector), key="inspector"),
        partial=bool(serious),
    )


def system_reliability(store: Store, from_date: str, to_date: str) -> values.Report:
    """Tunnel life-safety test outcomes and overdue test clocks.

    Pass rates are reported per system kind, because a ventilation
    failure and a drainage failure do not carry the same weight,
    and systems whose test interval has lapsed by the range end
    are counted even when they produced no test inside the range.
    """
    start, end, tests = records.range_filter(
        structure_systems.list_tests(store), "tested_on", from_date, to_date
    )
    end_day = date.fromisoformat(end)
    by_system: dict[str, Counter[str]] = {}
    for test in tests:
        by_system.setdefault(test.system, Counter())[test.result] += 1
    systems = [
        {
            "system": system,
            "tests": sum(counts.values()),
            "pass": counts.get("pass", 0),
            "degraded": counts.get("degraded", 0),
            "fail": counts.get("fail", 0),
            "pass_percent": values.ratio_percent(counts.get("pass", 0), sum(counts.values())),
        }
        for system, counts in sorted(by_system.items())
    ]
    overdue = []
    for tunnel in structures.list_structures(store, kind="tunnel"):
        if tunnel.status == "retired":
            continue
        for system in structure_systems.list_systems(store, structure_code=tunnel.code):
            anchor = system.last_tested_on or system.installed_on
            due = date.fromisoformat(anchor).toordinal() + system.test_interval_days
            if due < end_day.toordinal():
                overdue.append(
                    {
                        "structure": tunnel.code,
                        "system": system.system,
                        "name": system.name,
                        "days_overdue": end_day.toordinal() - due,
                    }
                )
    overdue.sort(key=lambda entry: -records.as_int(entry["days_overdue"]))
    failures = sum(1 for test in tests if test.result == "fail")
    return values.range_entry(
        start,
        end,
        tests=len(tests),
        passed=sum(1 for test in tests if test.result == "pass"),
        degraded=sum(1 for test in tests if test.result == "degraded"),
        failed=failures,
        pass_percent=values.ratio_percent(
            sum(1 for test in tests if test.result == "pass"), len(tests)
        ),
        by_system=systems,
        overdue_systems=overdue,
        partial=bool(failures or overdue),
    )


_AGE_BANDS = ((25, "under-25"), (50, "25-49"), (100, "50-99"), (150, "100-149"))


def age_profile(store: Store, *, on_date: str) -> values.Report:
    """The estate by age: bands, kinds and the oldest structures.

    Structures without a build date are counted, not silently
    dropped, because an unknown age is itself an asset-data gap;
    the mean age is judged only over the dated part of the estate.
    """
    profile_day = values.on_day(on_date)
    live = [row for row in structures.list_structures(store) if row.status != "retired"]
    bands: Counter[str] = Counter()
    by_kind: Counter[str] = Counter()
    dated: list[tuple[int, str, str]] = []
    for row in live:
        by_kind[row.kind] += 1
        if not row.built_on:
            bands["unknown"] += 1
            continue
        age_years = (profile_day - date.fromisoformat(row.built_on)).days // 365
        dated.append((age_years, row.code, row.kind))
        for limit, label in _AGE_BANDS:
            if age_years < limit:
                bands[label] += 1
                break
        else:
            bands["150-plus"] += 1
    dated.sort(reverse=True)
    oldest = [{"structure": code, "kind": kind, "age_years": age} for age, code, kind in dated[:10]]
    return values.dated_entry(
        profile_day,
        structures=len(live),
        dated=len(dated),
        unknown_age=bands.get("unknown", 0),
        mean_age_years=values.mean_or_none(sum(age for age, _c, _k in dated), len(dated)),
        centenarians=sum(1 for age, _c, _k in dated if age >= 100),
        by_age_band=records.ranked_counter(dict(bands), key="band"),
        by_kind=records.ranked_counter(dict(by_kind), key="kind"),
        oldest=oldest,
        partial=bands.get("unknown", 0) > 0,
    )


def restriction_audit(store: Store, *, on_date: str) -> values.Report:
    """Live structural restrictions judged on their remaining life.

    A restriction is a promise to fix something by its expiry; this
    audit separates restrictions with time in hand from those
    expiring inside a month and those still marked active after
    their expiry has passed, which need lifting or re-imposing
    rather than drifting.
    """
    audit_day = values.on_day(on_date)
    rows = structure_restrictions.list_restrictions(store, status="active")
    expiring_soon = []
    expired_active = []
    by_kind: Counter[str] = Counter()
    justified_by_defect = 0
    for row in rows:
        by_kind[row.kind] += 1
        if row.defect_reference:
            justified_by_defect += 1
        remaining = (date.fromisoformat(row.expires_on) - audit_day).days
        entry = {
            "reference": row.reference,
            "structure": row.structure_code,
            "kind": row.kind,
            "expires_on": row.expires_on,
            "days_remaining": remaining,
        }
        if remaining < 0:
            expired_active.append(entry)
        elif remaining <= 30:
            expiring_soon.append(entry)
    expiring_soon.sort(key=lambda entry: records.as_int(entry["days_remaining"]))
    return values.dated_entry(
        audit_day,
        active_restrictions=len(rows),
        in_force=sum(1 for row in rows if row.in_force_on(audit_day)),
        justified_by_defect=justified_by_defect,
        closures=by_kind.get("closure", 0),
        expiring_within_30_days=expiring_soon,
        expired_but_active=expired_active,
        by_kind=records.ranked_counter(dict(by_kind), key="kind"),
        partial=bool(expired_active),
    )
