"""Structure trends: recurrence, variance, reliability and age.

Split from :mod:`railora.structure_analytics` (which keeps the
current-state analytics: ageing, compliance, strikes, burden,
readiness and watches) at the seam between what is true now and
how the estate is trending over a range. Names are re-exported
from structure_analytics, so existing callers keep one import.
"""

from __future__ import annotations

from collections import Counter
from datetime import date

import railora.structure_inspections as structure_inspections
import railora.structure_restrictions as structure_restrictions
import railora.structure_systems as structure_systems
from railora import records, structures, values
from railora.store import Store


@values.range_report
def defect_recurrence(store: Store, first: str, last: str) -> values.Report:
    """Whether defects repeat: same structure, same category, again.

    A single defect is an event; the same category returning to the
    same structure inside one range is a pattern the remedial plan
    is not breaking. Closed defects are judged against their
    remedial clock, so recurrence and lateness read together.
    """
    defects = records.in_date_range(
        structure_inspections.list_defects(store), "reported_on", first, last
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
    repeats.sort(
        key=lambda entry: (-records.as_int(entry["defects"]), str(entry["structure"]))
    )
    closed = [
        defect for defect in defects if defect.status == "closed" and defect.closed_on
    ]
    closed_on_time = sum(
        1 for defect in closed if str(defect.closed_on) <= defect.remedial_due_on
    )
    closure_days = [
        (
            date.fromisoformat(str(defect.closed_on))
            - date.fromisoformat(defect.reported_on)
        ).days
        for defect in closed
    ]
    return {
        "defects": len(defects),
        "structures_affected": len(by_structure),
        "repeat_pairs": len(repeats),
        "repeat_defects": sum(records.as_int(entry["defects"]) for entry in repeats),
        "mean_grade": values.mean_or_none(sum(d.grade for d in defects), len(defects)),
        "grade_4_plus": sum(1 for defect in defects if defect.grade >= 4),
        "closed": len(closed),
        "closed_on_time_percent": values.ratio_percent(closed_on_time, len(closed)),
        "mean_closure_days": values.mean_or_none(sum(closure_days), len(closure_days)),
        "by_category": records.ranked_counter(dict(by_category), key="category"),
        "by_structure": records.ranked_counter(dict(by_structure), key="structure"),
        "repeats": repeats,
        "partial": bool(repeats),
    }


@values.range_report
def works_variance(store: Store, first: str, last: str) -> values.Report:
    """Estimated against actual remedial spend, by kind and contractor.

    Only completed works carry an actual; planned and approved works
    are counted as committed spend so the range shows both what the
    estate has spent and what it has already promised to spend.
    """
    works = records.in_date_range(
        structure_inspections.list_works(store), "planned_on", first, last
    )
    completed = [work for work in works if work.actual_cents is not None]
    estimated = sum(work.estimated_cents for work in completed)
    actual = sum(int(work.actual_cents or 0) for work in completed)
    overruns = [
        work for work in completed if int(work.actual_cents or 0) > work.estimated_cents
    ]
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
    return {
        "works": len(works),
        "completed": len(completed),
        "estimated_cents": estimated,
        "actual_cents": actual,
        "variance_cents": actual - estimated,
        "variance_percent": values.ratio_percent(actual - estimated, estimated),
        "overruns": len(overruns),
        "committed_cents": committed,
        "emergency_works": sum(1 for work in works if work.kind == "emergency"),
        "worst_overrun": {
            "reference": worst.reference,
            "structure": worst.structure_code,
            "variance_cents": int(worst.actual_cents or 0) - worst.estimated_cents,
        }
        if worst is not None and int(worst.actual_cents or 0) > worst.estimated_cents
        else None,
        "variance_by_kind": records.ranked_counter(dict(by_kind), key="kind"),
        "variance_by_contractor": records.ranked_counter(
            dict(by_contractor), key="contractor"
        ),
        "partial": bool(overruns),
    }


@values.range_report
def findings_trend(store: Store, first: str, last: str) -> values.Report:
    """Examination findings over a range: severity, condition, inspectors.

    A regime can be fully compliant on dates while its findings
    worsen; this report separates the calendar question from the
    condition question and names how concentrated inspection work
    is among the people signing the examinations.
    """
    inspections = records.in_date_range(
        structure_inspections.list_inspections(store), "inspected_on", first, last
    )
    by_regime: Counter[str] = Counter(row.regime for row in inspections)
    by_severity: Counter[str] = Counter(row.severity for row in inspections)
    by_condition: Counter[str] = Counter(row.condition_grade for row in inspections)
    by_inspector: Counter[str] = Counter(row.inspector for row in inspections)
    with_findings = [row for row in inspections if row.severity != "none"]
    serious = [row for row in inspections if row.severity in ("major", "critical")]
    structures_seen = {row.structure_code for row in inspections}
    return {
        "inspections": len(inspections),
        "structures_examined": len(structures_seen),
        "inspectors": len(by_inspector),
        "with_findings": len(with_findings),
        "findings_percent": values.ratio_percent(len(with_findings), len(inspections)),
        "serious_findings": len(serious),
        "linked_asset_inspections": sum(
            1 for row in inspections if row.asset_inspection_id is not None
        ),
        "by_regime": records.ranked_counter(dict(by_regime), key="regime"),
        "by_severity": records.ranked_counter(dict(by_severity), key="severity"),
        "by_condition": records.ranked_counter(
            dict(by_condition), key="condition_grade"
        ),
        "by_inspector": records.ranked_counter(dict(by_inspector), key="inspector"),
        "partial": bool(serious),
    }


@values.range_report
def system_reliability(store: Store, first: str, last: str) -> values.Report:
    """Tunnel life-safety test outcomes and overdue test clocks.

    Pass rates are reported per system kind, because a ventilation
    failure and a drainage failure do not carry the same weight,
    and systems whose test interval has lapsed by the range end
    are counted even when they produced no test inside the range.
    """
    tests = records.in_date_range(
        structure_systems.list_tests(store), "tested_on", first, last
    )
    end_day = date.fromisoformat(last)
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
            "pass_percent": values.ratio_percent(
                counts.get("pass", 0), sum(counts.values())
            ),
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
    return {
        "tests": len(tests),
        "passed": sum(1 for test in tests if test.result == "pass"),
        "degraded": sum(1 for test in tests if test.result == "degraded"),
        "failed": failures,
        "pass_percent": values.ratio_percent(
            sum(1 for test in tests if test.result == "pass"), len(tests)
        ),
        "by_system": systems,
        "overdue_systems": overdue,
        "partial": bool(failures or overdue),
    }


_AGE_BANDS = ((25, "under-25"), (50, "25-49"), (100, "50-99"), (150, "100-149"))


@values.dated_report(key="on")
def age_profile(store: Store, *, profile_day: date) -> values.Report:
    """The estate by age: bands, kinds and the oldest structures.

    Structures without a build date are counted, not silently
    dropped, because an unknown age is itself an asset-data gap;
    the mean age is judged only over the dated part of the estate.
    """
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
    oldest = [
        {"structure": code, "kind": kind, "age_years": age}
        for age, code, kind in dated[:10]
    ]
    return {
        "structures": len(live),
        "dated": len(dated),
        "unknown_age": bands.get("unknown", 0),
        "mean_age_years": values.mean_or_none(
            sum(age for age, _c, _k in dated), len(dated)
        ),
        "centenarians": sum(1 for age, _c, _k in dated if age >= 100),
        "by_age_band": records.ranked_counter(dict(bands), key="band"),
        "by_kind": records.ranked_counter(dict(by_kind), key="kind"),
        "oldest": oldest,
        "partial": bands.get("unknown", 0) > 0,
    }


@values.dated_report(key="on")
def restriction_audit(store: Store, *, audit_day: date) -> values.Report:
    """Live structural restrictions judged on their remaining life.

    A restriction is a promise to fix something by its expiry; this
    audit separates restrictions with time in hand from those
    expiring inside a month and those still marked active after
    their expiry has passed, which need lifting or re-imposing
    rather than drifting.
    """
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
    return {
        "active_restrictions": len(rows),
        "in_force": sum(1 for row in rows if row.in_force_on(audit_day)),
        "justified_by_defect": justified_by_defect,
        "closures": by_kind.get("closure", 0),
        "expiring_within_30_days": expiring_soon,
        "expired_but_active": expired_active,
        "by_kind": records.ranked_counter(dict(by_kind), key="kind"),
        "partial": bool(expired_active),
    }
