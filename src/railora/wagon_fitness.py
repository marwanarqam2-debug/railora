"""Wagon fitness: may this wagon be assigned today, and why not.

Fitness reads the three evidence registers together -- live
detentions, open critical defects and the inspection clock --
and names every reason at once, because a planner fixing a
consist needs the whole list. Split from
:mod:`railora.wagon_inspections`, which keeps the registers
themselves; assignment refuses on this same list.
"""

from __future__ import annotations

from datetime import date

from railora import values, wagons
from railora import wagon_inspections as inspections
from railora.errors import ConflictError
from railora.store import Store


def fitness_problems(
    store: Store, profile: wagons.WagonProfile, on_day: date
) -> list[values.Report]:
    """Why this wagon may not be assigned on a day: every reason."""
    problems: list[values.Report] = []
    for detention in inspections.live_detentions(store, profile.unit_id):
        problems.append(
            {
                "code": "wagon_detained",
                "detail": f"detained for {detention.reason} by {detention.authority} "
                f"since {detention.detained_on} ({detention.reference})",
            }
        )
    for defect in inspections.list_defects(store, unit_code=profile.unit_code):
        if (
            defect.status in inspections.OPEN_DEFECT_STATUSES
            and defect.severity == "critical"
        ):
            problems.append(
                {
                    "code": "wagon_critical_defect",
                    "detail": f"critical {defect.category} defect {defect.reference} "
                    f"is {defect.status}, due {defect.due_on}",
                }
            )
    state = inspections.inspection_state(store, profile, on_day)
    if state["state"] in ("never_inspected", "overdue", "failed"):
        problems.append(
            {
                "code": "wagon_inspection_lapsed",
                "detail": f"inspection state is {state['state']}"
                + (f", due {state['next_due_on']}" if state["next_due_on"] else ""),
            }
        )
    return problems


def require_fit(store: Store, profile: wagons.WagonProfile, on_day: date) -> None:
    problems = fitness_problems(store, profile, on_day)
    if problems:
        raise ConflictError(str(problems[0]["detail"]), code=str(problems[0]["code"]))


def fitness_board(store: Store, on_date: str) -> values.Report:
    """Every profiled wagon's fitness on a day, worst first."""
    day = values.parse_date(on_date, field="on date")
    rows: list[values.Report] = []
    for profile in wagons.list_profiles(store):
        problems = fitness_problems(store, profile, day)
        defects = [
            defect
            for defect in inspections.list_defects(store, unit_code=profile.unit_code)
            if defect.status in inspections.OPEN_DEFECT_STATUSES
        ]
        rows.append(
            {
                **wagons.identity_fields(profile, owner=False, status=True),
                "fit": not problems and profile.status == "available",
                "problems": problems,
                "open_defects": len(defects),
                "overdue_defects": sum(
                    1 for defect in defects if defect.due_on < day.isoformat()
                ),
                "inspection": inspections.inspection_state(store, profile, day),
            }
        )
    rows.sort(key=lambda row: (bool(row["fit"]), str(row["wagon"])))
    unfit = [row for row in rows if not row["fit"]]
    return {
        **values.dated_entry(day),
        "wagons": rows,
        "fit": len(rows) - len(unfit),
        "unfit": len(unfit),
        "partial": bool(unfit),
    }
