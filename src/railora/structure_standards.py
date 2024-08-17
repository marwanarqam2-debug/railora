"""Structure standards: the enforced numbers, stated in one place.

Examination cycles, defect remedial clocks, tunnel system test
intervals and health-index weights live in the domain modules that
enforce them. This module reads those constants and presents them
as the standard an examiner or planner can quote, with the reason
each number is what it is, so the published standard and the
enforced standard cannot drift apart: change a clock in code and
the standard served here changes with it.
"""

from __future__ import annotations

from railora import structure_inspections, structure_reports, structure_systems, values
from railora.errors import ValidationError

_EXAMINATION_NOTES = {
    "principal": (
        "Close examination of every load-bearing element every six "
        "years; the findings restate condition for the whole "
        "structure and its linked asset."
    ),
    "detailed": (
        "Measured examination every two years, close enough for "
        "section loss, crack width and bearing movement to be "
        "numbers rather than impressions."
    ),
    "general": (
        "Walk-over twice a year for what changed since the last "
        "visit; a regime never examined is due now, not exempt."
    ),
}

_DEFECT_NOTES = {
    5: "Failed element: remedy inside a week, restriction expected.",
    4: "Serious defect: remedy inside a month, works planned now.",
    3: "Planned remedy inside a season, possession booked with it.",
    2: "Monitor with remedy inside a year; regrade at each exam.",
    1: "Recorded for the file, remedy or regrade inside two years.",
}

_SYSTEM_NOTES = {
    "ventilation": "Smoke control proven quarterly under load.",
    "lighting": "Escape-route lighting proven quarterly, lux measured.",
    "fire_detection": "Detection proven monthly; it is the first alarm.",
    "fire_suppression": "Suppression proven half-yearly, discharge aside.",
    "cross_passage": "Passage doors, seals and spacing checked half-yearly.",
    "communications": "Tunnel radio and telephones proven quarterly.",
    "drainage": "Drainage proven half-yearly before the wet season.",
}

_HEALTH_NOTES = {
    "condition": "Examiner's grade, the oldest evidence in the score.",
    "defects": "Open graded defects, overdue remedies penalised extra.",
    "inspections": "Examination currency decaying past each due date.",
    "restrictions": "Live limits the structure currently imposes.",
    "systems": "Tunnel life-safety state and test currency, tunnels only.",
    "events": "Recent bridge strikes and watches currently in force.",
}


def examination_standard() -> values.Report:
    """Examination regimes with their enforced cycles in days."""
    return {
        "regimes": [
            {
                "regime": regime,
                "interval_days": structure_inspections.REGIME_INTERVAL_DAYS[regime],
                "note": _EXAMINATION_NOTES[regime],
            }
            for regime in structure_inspections.REGIMES
        ]
    }


def defect_standard() -> values.Report:
    """Defect grades with the remedial clock each grade commits to."""
    return {
        "grades": [
            {
                "grade": grade,
                "remedial_due_days": structure_inspections.DEFECT_DUE_DAYS[grade],
                "band": structure_inspections.defect_band(grade),
                "note": _DEFECT_NOTES[grade],
            }
            for grade in sorted(structure_inspections.DEFECT_DUE_DAYS, reverse=True)
        ],
        "categories": list(structure_inspections.DEFECT_CATEGORIES),
    }


def system_standard() -> values.Report:
    """Tunnel life-safety systems, required set and test cycles."""
    return {
        "required_systems": list(structure_systems.REQUIRED_SYSTEMS),
        "systems": [
            {
                "system": system,
                "test_interval_days": structure_systems.SYSTEM_TEST_INTERVAL_DAYS[
                    system
                ],
                "required": system in structure_systems.REQUIRED_SYSTEMS,
                "note": _SYSTEM_NOTES[system],
            }
            for system in structure_systems.SYSTEM_KINDS
        ],
    }


def health_standard() -> values.Report:
    """Health-index component weights and condition scores."""
    return {
        "weights": [
            {"component": name, "weight": weight, "note": _HEALTH_NOTES[name]}
            for name, weight in structure_reports.HEALTH_WEIGHTS.items()
        ],
        "total_weight": sum(structure_reports.HEALTH_WEIGHTS.values()),
        "condition_scores": dict(structure_reports.CONDITION_SCORES),
        "unjudged": (
            "Components that cannot be judged are excluded and the "
            "judged weight stated, never assumed perfect."
        ),
    }


_STANDARDS = {
    "examinations": examination_standard,
    "defects": defect_standard,
    "systems": system_standard,
    "health": health_standard,
}


def standard_names() -> list[str]:
    """The standards this module serves, in reading order."""
    return list(_STANDARDS)


def standard(name: str) -> values.Report:
    """One standard by name, refusing an unknown name."""
    chosen = values.require_choice(name, tuple(_STANDARDS), field="standard")
    return {"standard": chosen, **_STANDARDS[chosen]()}


def standards() -> values.Report:
    """Every structure standard together, for a briefing pack."""
    return {"standards": [standard(name) for name in _STANDARDS]}


def standard_search(word: str) -> values.Report:
    """Standards whose name or notes mention a word."""
    needle = values.require_text(word, field="word", max_length=80).lower()
    matches = []
    for name in _STANDARDS:
        entry = standard(name)
        if needle in name or needle in str(entry).lower():
            matches.append(entry)
    if not matches:
        raise ValidationError(f"no standard mentions {word!r}", code="standard_search")
    return {"word": needle, "matches": matches, "match_count": len(matches)}
