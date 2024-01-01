"""Structure health index, plans and reports.

The health index scores a structure 0-100 from stated components --
condition, open defects by grade, inspection currency across the
three regimes, live restrictions, tunnel system state where it
applies, and strike/watch pressure -- weighted over the components
that can be judged, with the judged weight stated. A component
with no evidence is unjudged, never scored as perfect: a structure
never examined does not earn inspection points for silence. Plans
look forward (examinations, defect deadlines, works, test clocks)
and reports look back over a range; both derive from the registers
every time, so nothing here can disagree with them.
"""

from __future__ import annotations

from datetime import date, timedelta

from railora import (
    records,
    structure_events,
    structure_inspections,
    structure_restrictions,
    structure_systems,
    structures,
    values,
)
from railora.store import Store

_CONDITION_SCORE = {"good": 100, "fair": 75, "poor": 40, "critical": 10}
# Component weights; they sum to 100 for a tunnel, and the judged
# weight is stated so a culvert (no systems) is not silently scaled.
_WEIGHTS = {
    "condition": 25,
    "defects": 25,
    "inspections": 20,
    "restrictions": 10,
    "systems": 10,
    "events": 10,
}


def _defect_score(store: Store, code: str, day: date) -> tuple[float, values.Report]:
    defects = [
        defect
        for defect in structure_inspections.list_defects(store, structure_code=code)
        if defect.status != "closed"
    ]
    penalty = sum({1: 2, 2: 5, 3: 12, 4: 30, 5: 60}[d.grade] for d in defects)
    overdue = sum(1 for d in defects if d.remedial_due_on < str(day))
    penalty += overdue * 10
    detail: values.Report = {
        "open_defects": len(defects),
        "worst_grade": max((d.grade for d in defects), default=None),
        "overdue_defects": overdue,
    }
    return max(0.0, 100.0 - penalty), detail


def _inspection_score(store: Store, code: str, day: date) -> tuple[float | None, values.Report]:
    judged: list[float] = []
    regimes: dict[str, object] = {}
    for regime in structure_inspections.REGIMES:
        row = store.fetchone(
            "SELECT MAX(inspected_on) AS latest FROM structure_inspections "
            "WHERE structure_code = ? AND regime = ?",
            (code, regime),
        )
        latest = str(row["latest"]) if row is not None and row["latest"] else None
        if latest is None:
            regimes[regime] = {"last_inspected_on": None, "due_on": None}
            continue
        interval = structure_inspections.REGIME_INTERVAL_DAYS[regime]
        due = date.fromisoformat(latest) + timedelta(days=interval)
        regimes[regime] = {"last_inspected_on": latest, "due_on": due.isoformat()}
        overdue_days = (day - due).days
        judged.append(100.0 if overdue_days <= 0 else max(0.0, 100.0 - overdue_days / 3.65))
    if not judged:
        return None, {"regimes": regimes}
    return round(sum(judged) / len(judged), 1), {"regimes": regimes}


def _system_score(
    store: Store, structure: structures.Structure, day: date
) -> tuple[float | None, values.Report]:
    if structure.kind != "tunnel":
        return None, {"applicable": False}
    systems = structure_systems.list_systems(store, structure_code=structure.code)
    if not systems:
        return None, {"applicable": True, "systems": 0}
    points = {"operational": 100, "degraded": 50, "offline": 25, "failed": 0}
    score = sum(points[entry.status] for entry in systems) / len(systems)
    overdue = sum(1 for entry in systems if entry.next_test_due_on < str(day))
    score = max(0.0, score - overdue * 10)
    return round(score, 1), {
        "applicable": True,
        "systems": len(systems),
        "failed": sum(1 for entry in systems if entry.status == "failed"),
        "tests_overdue": overdue,
    }


def _event_score(store: Store, code: str, day: date) -> tuple[float, values.Report]:
    strikes = structure_events.list_strikes(store, structure_code=code)
    recent = [
        strike
        for strike in strikes
        if (day - date.fromisoformat(strike.occurred_on)).days <= 365
        and strike.occurred_on <= str(day)
    ]
    watches = [
        watch
        for watch in structure_events.list_watches(store, structure_code=code)
        if watch.in_force_on(day)
    ]
    penalty = sum({"none": 2, "minor": 8, "major": 25, "critical": 50}[s.damage] for s in recent)
    penalty += sum(
        {"normal": 0, "watch": 5, "warning": 15, "alarm": 30}[w.effective_level] for w in watches
    )
    return max(0.0, 100.0 - penalty), {
        "strikes_last_year": len(recent),
        "watches_in_force": len(watches),
    }


def health_index(store: Store, structure_code: str, *, on_date: str) -> values.Report:
    """One structure's health index with every component stated."""
    day = values.on_day(on_date)
    structure = structures.get_structure(store, structure_code)
    live = [
        row
        for row in structure_restrictions.list_restrictions(store, structure_code=structure.code)
        if row.in_force_on(day)
    ]
    restriction_score = 100.0
    for row in live:
        restriction_score -= {"closure": 100, "speed": 30, "axle_load": 20, "gauge": 20}[row.kind]
    components: dict[str, tuple[float | None, values.Report]] = {
        "condition": (
            float(_CONDITION_SCORE[structure.condition_grade]),
            {"condition_grade": structure.condition_grade, "status": structure.status},
        ),
        "defects": _defect_score(store, structure.code, day),
        "inspections": _inspection_score(store, structure.code, day),
        "restrictions": (
            max(0.0, restriction_score),
            {"live_restrictions": [row.reference for row in live]},
        ),
        "systems": _system_score(store, structure, day),
        "events": _event_score(store, structure.code, day),
    }
    judged_weight = sum(
        _WEIGHTS[name] for name, (score, _detail) in components.items() if score is not None
    )
    weighted = sum(
        _WEIGHTS[name] * (score or 0.0)
        for name, (score, _detail) in components.items()
        if score is not None
    )
    index = round(weighted / judged_weight, 1) if judged_weight else None
    return {
        "structure": structure.code,
        "kind": structure.kind,
        "section": structure.section,
        "on": day.isoformat(),
        "health_index": index,
        "grade": values.score_grade(index) if index is not None else None,
        "judged_weight": judged_weight,
        "components": {
            name: {"weight": _WEIGHTS[name], "score": score, **detail}
            for name, (score, detail) in components.items()
        },
        "partial": judged_weight < 100,
    }


def health_register(store: Store, *, on_date: str) -> values.Report:
    """Every live structure ranked by health, worst first."""
    day = values.on_day(on_date)
    entries = [
        health_index(store, structure.code, on_date=day.isoformat())
        for structure in structures.list_structures(store)
        if structure.status != "retired"
    ]
    entries.sort(
        key=lambda entry: (
            entry["health_index"] is None,
            entry["health_index"] or 0.0,  # type: ignore[operator]
            str(entry["structure"]),
        )
    )
    return {
        "on": day.isoformat(),
        "structures": entries,
        "poor_or_worse": sum(
            1
            for entry in entries
            if isinstance(entry["health_index"], (int, float)) and entry["health_index"] < 60
        ),
        "partial": any(bool(entry["partial"]) for entry in entries),
    }


def structure_plan(store: Store, *, on_date: str, horizon_days: int = 365) -> values.Report:
    """Forward plan: examinations, defect deadlines, works, tests.

    Everything falling due inside the horizon, plus everything
    already overdue, in date order per register. The plan is a
    partial answer while anything in it is already overdue.
    """
    day, horizon = values.plan_window(on_date, horizon_days)
    until = day + timedelta(days=horizon)
    examinations: list[values.Report] = []
    for structure in structures.list_structures(store):
        if structure.status == "retired":
            continue
        for regime in structure_inspections.REGIMES:
            row = store.fetchone(
                "SELECT MAX(inspected_on) AS latest FROM structure_inspections "
                "WHERE structure_code = ? AND regime = ?",
                (structure.code, regime),
            )
            latest = str(row["latest"]) if row is not None and row["latest"] else None
            due = (
                date.fromisoformat(latest)
                + timedelta(days=structure_inspections.REGIME_INTERVAL_DAYS[regime])
                if latest
                else day
            )
            if due <= until:
                examinations.append(
                    {
                        "structure": structure.code,
                        "regime": regime,
                        "due_on": due.isoformat(),
                        "never_examined": latest is None,
                        "overdue": due < day,
                    }
                )
    examinations.sort(key=lambda entry: (str(entry["due_on"]), str(entry["structure"])))
    defects = [
        defect.dated_dict(day)
        for defect in structure_inspections.list_defects(store)
        if defect.status != "closed" and defect.remedial_due_on <= str(until)
    ]
    works = [
        work.to_dict()
        for work in structure_inspections.list_works(store)
        if work.status in ("planned", "approved", "in_progress") and work.planned_on <= str(until)
    ]
    tests = [
        entry.dated_dict(day)
        for entry in structure_systems.list_systems(store)
        if entry.next_test_due_on <= str(until)
    ]
    overdue_any = (
        any(bool(entry["overdue"]) for entry in examinations)
        or any(bool(entry["overdue"]) for entry in defects)
        or any(bool(entry["test_overdue"]) for entry in tests)
    )
    return values.plan_fields(
        day,
        horizon,
        examinations=examinations,
        defects=defects,
        works=works,
        system_tests=tests,
        estimated_works_cents=sum(
            int(work["estimated_cents"])  # type: ignore[arg-type]
            for work in works
        ),
        partial=overdue_any,
    )


def structure_report(store: Store, from_date: str, to_date: str) -> values.Report:
    """Activity over a range: examinations, defects, works, strikes."""
    first, last = values.year_range_text(from_date, to_date)
    by_kind = store.query(
        "SELECT kind AS kind, status AS status, COUNT(*) AS structures "
        "FROM structures GROUP BY kind, status ORDER BY kind, status",
        (),
        records.int_dict_factory("kind", "status", "structures", text_fields=("kind", "status")),
    )
    examinations = store.query(
        "SELECT regime AS regime, severity AS severity, COUNT(*) AS examinations "
        "FROM structure_inspections WHERE inspected_on BETWEEN ? AND ? "
        "GROUP BY regime, severity ORDER BY regime, severity",
        (first, last),
        records.int_dict_factory(
            "regime", "severity", "examinations", text_fields=("regime", "severity")
        ),
    )
    defect_rows = store.query(
        "SELECT category AS category, grade AS grade, status AS status, "
        "COUNT(*) AS defects FROM structure_defects "
        "WHERE reported_on BETWEEN ? AND ? GROUP BY category, grade, status "
        "ORDER BY grade DESC, category",
        (first, last),
        records.int_dict_factory(
            "category", "grade", "status", "defects", text_fields=("category", "status")
        ),
    )
    works = [
        work for work in structure_inspections.list_works(store) if first <= work.planned_on <= last
    ]
    strikes = [
        strike
        for strike in structure_events.list_strikes(store)
        if first <= strike.occurred_on <= last
    ]
    return values.range_entry(
        first,
        last,
        register=by_kind,
        examinations=examinations,
        defects=defect_rows,
        works={
            "planned": len(works),
            "completed": sum(1 for work in works if work.status == "completed"),
            "estimated_cents": sum(work.estimated_cents for work in works),
            "actual_cents": sum(work.actual_cents or 0 for work in works),
        },
        strikes={
            "total": len(strikes),
            "damaging": sum(1 for strike in strikes if strike.damage != "none"),
            "delay_min": sum(strike.delay_min for strike in strikes),
            "road_closures": sum(1 for strike in strikes if strike.road_closed),
        },
    )


def snapshot(store: Store, *, on_date: str) -> values.Report:
    """Register counts and open risk across structures, as of a day."""
    day = values.on_day(on_date)
    register = structures.list_structures(store)
    live = [entry for entry in register if entry.status != "retired"]
    defects = [
        defect for defect in structure_inspections.list_defects(store) if defect.status != "closed"
    ]
    restrictions = [
        row for row in structure_restrictions.list_restrictions(store) if row.in_force_on(day)
    ]
    systems = structure_systems.list_systems(store)
    present_kinds = [k for k in structures.STRUCTURE_KINDS if any(e.kind == k for e in live)]
    return {
        "on": day.isoformat(),
        "structures": len(live),
        "by_kind": records.ranked_counter(
            {kind: sum(1 for e in live if e.kind == kind) for kind in present_kinds},
            key="kind",
        ),
        "closed": sum(1 for entry in live if entry.status == "closed"),
        "restricted": sum(1 for entry in live if entry.status == "restricted"),
        "open_defects": len(defects),
        "grade_4_plus_defects": sum(1 for defect in defects if defect.grade >= 4),
        "overdue_defects": sum(1 for defect in defects if defect.remedial_due_on < str(day)),
        "live_restrictions": len(restrictions),
        "closures_in_force": sum(1 for row in restrictions if row.kind == "closure"),
        "failed_systems": sum(1 for entry in systems if entry.status == "failed"),
        "open_strikes": sum(
            1 for strike in structure_events.list_strikes(store) if strike.status != "closed"
        ),
        "watches_in_force": len(structure_events.list_watches(store, on_date=day.isoformat())),
    }
