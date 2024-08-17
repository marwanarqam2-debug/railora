"""Structure inspection regimes, defect grading and remedial works.

Three regimes examine a structure: a principal examination on the
long cycle, a detailed examination between principals, and general
exams in between. Each regime's next due date is derived from its
last examination, never stored. An examination restates the
structure's condition grade -- the register cannot claim fair while
its latest principal says critical -- and a serious finding may
raise a graded defect in the same breath. Defects are graded 1 to
5; the grade sets the remedial clock. Works answer defects (or
prevent them), are priced in cents, and name the possession that
gives them the line where one is needed; completing a work closes
its defect only when the closer says so on the record.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from railora import assets, records, structures, values
from railora.errors import ConflictError, Transitions
from railora.store import Store, utc_now_iso
from railora.structure_works import WORK_KINDS as WORK_KINDS
from railora.structure_works import WORK_STATUSES as WORK_STATUSES
from railora.structure_works import StructureWork as StructureWork
from railora.structure_works import get_work as get_work
from railora.structure_works import list_works as list_works
from railora.structure_works import plan_work as plan_work
from railora.structure_works import transition_work as transition_work
from railora.structures import linked_defect_id as linked_defect_id

REGIMES = ("principal", "detailed", "general")
# Examination cycles in days: principal every six years, detailed
# every two, a general exam twice a year.
REGIME_INTERVAL_DAYS = {"principal": 2190, "detailed": 730, "general": 182}
FINDING_SEVERITIES = ("none", "minor", "major", "critical")
DEFECT_CATEGORIES = (
    "cracking",
    "corrosion",
    "scour",
    "deformation",
    "leakage",
    "spalling",
    "vegetation",
    "drainage",
    "other",
)
DEFECT_STATUSES = ("open", "monitoring", "remedial_planned", "closed")
# Days a defect of each grade may wait for remedy: grade 5 is a
# failed element and gets a week, grade 1 is recorded for the file.
DEFECT_DUE_DAYS = {1: 730, 2: 365, 3: 180, 4: 30, 5: 7}
_DEFECT_TRANSITIONS: Transitions = {
    "open": ("monitoring", "remedial_planned", "closed"),
    "monitoring": ("open", "remedial_planned", "closed"),
    "remedial_planned": ("open", "closed"),
    "closed": (),
}


def defect_band(grade: int) -> str:
    """The remedial urgency a defect grade carries, in one word."""
    if grade >= 5:
        return "immediate"
    if grade == 4:
        return "urgent"
    if grade == 3:
        return "planned"
    return "monitor"


@dataclass(frozen=True)
class StructureInspection(structures.ReferencedStructureRecord):
    regime: str
    inspected_on: str
    inspector: str
    condition_grade: str
    severity: str
    findings: str
    asset_inspection_id: int | None
    recorded_by: str

    @property
    def next_due_on(self) -> str:
        """This regime's next examination, derived from its cycle."""
        anchor = date.fromisoformat(self.inspected_on)
        return (anchor + timedelta(days=REGIME_INTERVAL_DAYS[self.regime])).isoformat()

    presentation_computed = (("next_due_on", "next_due_on"),)


@dataclass(frozen=True)
class StructureDefect(structures.ReferencedStructureRecord):
    inspection_id: int | None
    category: str
    grade: int
    description: str
    reported_on: str
    status: str
    remedial_due_on: str
    possession_id: int | None
    closed_on: str | None
    closed_by: str | None
    close_note: str
    reported_by: str

    def presentation_extra(self) -> values.Report:
        return {"band": defect_band(self.grade)}

    def dated_dict(self, on_day: date) -> values.Report:
        entry = self.to_dict()
        entry["overdue"] = self.status != "closed" and self.remedial_due_on < str(
            on_day
        )
        entry["days_overdue"] = max(
            0, (on_day - date.fromisoformat(self.remedial_due_on)).days
        )
        return entry


_INSPECTION_SELECT = "SELECT * FROM structure_inspections "
_DEFECT_SELECT = "SELECT * FROM structure_defects "
_inspection_from_row = records.row_factory(StructureInspection)
_defect_from_row = records.row_factory(StructureDefect)
get_inspection = records.reference_getter(
    _INSPECTION_SELECT + "WHERE reference = ?",
    _inspection_from_row,
    "structure inspection",
)
get_defect = records.reference_getter(
    _DEFECT_SELECT + "WHERE reference = ?", _defect_from_row, "structure defect"
)


def insert_defect(
    store: Store,
    who: str,
    structure: structures.Structure,
    *,
    inspection_id: int | None,
    category: str,
    grade: int,
    description: str,
    reported: date,
    possession_id: int | None,
) -> StructureDefect:
    reference = records.new_reference(store, "structure_defects", "SD")
    due = reported + timedelta(days=DEFECT_DUE_DAYS[grade])
    store.execute(
        "INSERT INTO structure_defects(reference, structure_code, inspection_id, "
        "category, grade, description, reported_on, status, remedial_due_on, "
        "possession_id, reported_by, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, 'open', ?, ?, ?, ?)",
        (
            reference,
            structure.code,
            inspection_id,
            category,
            grade,
            description,
            reported.isoformat(),
            due.isoformat(),
            possession_id,
            who,
            utc_now_iso(),
        ),
    )
    detail = f"{category} grade {grade} due {due.isoformat()}"
    store.audit(who, "structure.defect_report", "structure", structure.code, detail)
    return get_defect(store, reference)


def record_inspection(
    store: Store,
    actor: str | None,
    structure_code: str,
    *,
    regime: str,
    inspected_on: str,
    inspector: str,
    condition_grade: str,
    severity: str = "none",
    findings: str = "",
    asset_inspection_reference: str | None = None,
    defect_category: str | None = None,
    defect_grade: int | None = None,
) -> StructureInspection:
    """Record one examination; it restates the structure's condition.

    A serious finding (major or critical) may raise its defect in
    the same transaction when a category and grade are stated, so
    the examination and the remedial clock cannot drift apart.
    """
    chosen_regime = values.require_choice(regime, REGIMES, field="regime")
    day = values.parse_date(inspected_on, field="inspected_on")
    examiner = values.require_text(inspector, field="inspector", max_length=120)
    grade = assets.require_condition(condition_grade)
    level = values.require_choice(severity, FINDING_SEVERITIES, field="severity")
    found = values.optional_text(findings, field="findings", max_length=1000)
    if level != "none" and not found:
        raise ConflictError(
            "a finding above none must state what was found",
            code="structure_inspection_findings",
        )
    category = (
        values.require_choice(
            defect_category, DEFECT_CATEGORIES, field="defect_category"
        )
        if defect_category
        else None
    )
    defect_level = (
        values.int_range(defect_grade, "defect_grade", 1, 5)
        if defect_grade is not None
        else None
    )
    if (category is None) != (defect_level is None):
        raise ConflictError(
            "raising a defect needs both its category and its grade",
            code="structure_defect_shape",
        )
    if category is not None and level == "none":
        raise ConflictError(
            "a defect cannot hang off an examination with no finding",
            code="structure_defect_unjustified",
        )
    with store.mutation(actor) as who:
        structure = structures.live_structure(store, structure_code, "inspected")
        asset_inspection = records.linked_reference_id(
            store,
            "asset_inspections",
            asset_inspection_reference,
            "asset inspection",
            "asset_inspection_not_found",
        )
        if asset_inspection is not None:
            row = store.fetchone(
                "SELECT asset_code FROM asset_inspections WHERE id = ?",
                (asset_inspection,),
            )
            if row is None or row["asset_code"] != structure.asset_code:
                raise ConflictError(
                    "the linked asset inspection is not against this structure's asset",
                    code="structure_inspection_asset",
                )
        reference = records.new_reference(store, "structure_inspections", "SI")
        inspection_id = store.insert_id(
            "INSERT INTO structure_inspections(reference, structure_code, regime, "
            "inspected_on, inspector, condition_grade, severity, findings, "
            "asset_inspection_id, recorded_by, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                reference,
                structure.code,
                chosen_regime,
                day.isoformat(),
                examiner,
                grade,
                level,
                found,
                asset_inspection,
                who,
                utc_now_iso(),
            ),
        )
        store.execute(
            "UPDATE structures SET condition_grade = ? WHERE code = ?",
            (grade, structure.code),
        )
        if structure.asset_code:
            assets.set_condition(store, structure.asset_code, grade)
        detail = f"{chosen_regime} {grade} severity {level}"
        store.audit(who, "structure.inspect", "structure", structure.code, detail)
        if category is not None and defect_level is not None:
            insert_defect(
                store,
                who,
                structure,
                inspection_id=inspection_id,
                category=category,
                grade=defect_level,
                description=found,
                reported=day,
                possession_id=None,
            )
    return get_inspection(store, reference)


list_inspections = structures.structure_list_factory(
    _INSPECTION_SELECT,
    _inspection_from_row,
    "inspected_on DESC, id DESC",
    (
        ("regime", "regime", values.choice_validator(REGIMES, field="regime")),
        (
            "severity",
            "severity",
            values.choice_validator(FINDING_SEVERITIES, field="severity"),
        ),
    ),
)


def latest_inspection_on(store: Store, structure_code: str, regime: str) -> str | None:
    """The latest examination date under one regime, if any."""
    row = store.fetchone(
        "SELECT MAX(inspected_on) AS latest FROM structure_inspections "
        "WHERE structure_code = ? AND regime = ?",
        (structure_code, regime),
    )
    return str(row["latest"]) if row is not None and row["latest"] else None


def regime_due_on(latest: str | None, regime: str) -> date | None:
    """When a regime next falls due, from its latest examination."""
    if latest is None:
        return None
    return date.fromisoformat(latest) + timedelta(days=REGIME_INTERVAL_DAYS[regime])


@values.dated_report(key="on")
def inspection_due(store: Store, due_day: date) -> values.Report:
    """Structures past a regime's due date, or never examined under it."""
    due_entries: list[values.Report] = []
    for structure in structures.list_structures(store):
        if structure.status == "retired":
            continue
        for regime in REGIMES:
            latest = latest_inspection_on(store, structure.code, regime)
            due = regime_due_on(latest, regime)
            if due is None or due < due_day:
                due_entries.append(
                    {
                        "structure": structure.code,
                        "kind": structure.kind,
                        "section": structure.section,
                        "regime": regime,
                        "last_inspected_on": latest,
                        "due_on": due.isoformat() if due else None,
                        "days_overdue": (due_day - due).days if due else None,
                    }
                )
    due_entries.sort(
        key=lambda entry: (
            entry["days_overdue"] is not None,
            -(entry["days_overdue"] or 0),  # type: ignore[operator]
            str(entry["structure"]),
        )
    )
    return {
        "due": due_entries,
        "partial": bool(due_entries),
    }


def report_defect(
    store: Store,
    actor: str | None,
    structure_code: str,
    *,
    category: str,
    grade: int,
    description: str,
    reported_on: str,
    inspection_reference: str | None = None,
    possession_id: int | None = None,
) -> StructureDefect:
    """Grade and record one defect outside an examination."""
    chosen = values.require_choice(category, DEFECT_CATEGORIES, field="category")
    level = values.int_range(grade, "grade", 1, 5)
    text = values.require_text(description, field="description", max_length=1000)
    day = values.parse_date(reported_on, field="reported_on")
    with store.mutation(actor) as who:
        structure = structures.live_structure(store, structure_code, "defected")
        inspection_id = records.linked_reference_id(
            store,
            "structure_inspections",
            inspection_reference,
            "structure inspection",
            "structure_inspection_not_found",
        )
        if inspection_id is not None:
            row = store.fetchone(
                "SELECT structure_code FROM structure_inspections WHERE id = ?",
                (inspection_id,),
            )
            if row is None or row["structure_code"] != structure.code:
                raise ConflictError(
                    "the linked inspection examined another structure",
                    code="structure_defect_inspection",
                )
        possession = structures.possession_for_section(
            store, possession_id, structure.section_id
        )
        return insert_defect(
            store,
            who,
            structure,
            inspection_id=inspection_id,
            category=chosen,
            grade=level,
            description=text,
            reported=day,
            possession_id=possession,
        )


_list_defects = structures.structure_list_factory(
    _DEFECT_SELECT,
    _defect_from_row,
    "grade DESC, remedial_due_on, reference",
    (
        ("status", "status", values.choice_validator(DEFECT_STATUSES, field="status")),
        (
            "category",
            "category",
            values.choice_validator(DEFECT_CATEGORIES, field="category"),
        ),
    ),
)


def list_defects(
    store: Store, *, on_date: str | None = None, **filters: str | None
) -> list[StructureDefect]:
    """Defects worst-first; a dated listing validates its day."""
    if on_date:
        values.on_day(on_date)
    return _list_defects(store, **filters)


def transition_defect(
    store: Store,
    actor: str | None,
    reference: str,
    target: str,
    *,
    note: str = "",
    possession_id: int | None = None,
    on_date: str | None = None,
) -> StructureDefect:
    """Monitor, plan remedy for, reopen or close a defect."""
    remark = values.note_text(note, max_length=500)
    day = values.parse_date(on_date, field="on") if on_date else None

    def guard(_who: str, defect: StructureDefect, wanted: str) -> None:
        if wanted == "closed":
            if day is None:
                raise ConflictError(
                    "closing a defect needs the date it was remedied",
                    code="structure_defect_close_date",
                )
            if day.isoformat() < defect.reported_on:
                raise ConflictError(
                    "a defect cannot close before it was reported",
                    code="structure_defect_close_order",
                )

    def extra(who: str, defect: StructureDefect, wanted: str) -> dict[str, object]:
        if wanted == "closed":
            return {
                "closed_on": day.isoformat() if day is not None else None,
                "closed_by": who,
                "close_note": remark,
            }
        if wanted == "remedial_planned":
            structure = structures.get_structure(store, defect.structure_code)
            possession = structures.possession_for_section(
                store, possession_id, structure.section_id
            )
            return {
                "possession_id": possession
                if possession is not None
                else defect.possession_id
            }
        return {}

    defect_spec = records.TransitionSpec(
        statuses=DEFECT_STATUSES,
        transitions=_DEFECT_TRANSITIONS,
        table="structure_defects",
        label="defect",
        action_prefix="structure.defect_{wanted}",
        entity="structure",
    )
    return defect_spec.move(
        store,
        actor,
        target,
        lambda: get_defect(store, reference),
        lambda defect, _move: defect.reference,
        guard,
        extra,
        entity_id=lambda defect: defect.structure_code,
    )
