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
from railora.errors import (
    ConflictError,
    StateError,
    Transitions,
    require_second_person,
    require_transition,
)
from railora.store import Store, utc_now_iso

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
WORK_KINDS = ("remedial", "preventive", "renewal", "emergency")
WORK_STATUSES = ("planned", "approved", "in_progress", "completed", "cancelled")
_DEFECT_TRANSITIONS: Transitions = {
    "open": ("monitoring", "remedial_planned", "closed"),
    "monitoring": ("open", "remedial_planned", "closed"),
    "remedial_planned": ("open", "closed"),
    "closed": (),
}
_WORK_TRANSITIONS: Transitions = {
    "planned": ("approved", "cancelled"),
    "approved": ("in_progress", "cancelled"),
    "in_progress": ("completed", "cancelled"),
    "completed": (),
    "cancelled": (),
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
class StructureInspection(records.Record):
    id: int
    reference: str
    structure_code: str
    regime: str
    inspected_on: str
    inspector: str
    condition_grade: str
    severity: str
    findings: str
    asset_inspection_id: int | None
    recorded_by: str

    presentation_drop = ("id",)

    @property
    def next_due_on(self) -> str:
        """This regime's next examination, derived from its cycle."""
        anchor = date.fromisoformat(self.inspected_on)
        return (anchor + timedelta(days=REGIME_INTERVAL_DAYS[self.regime])).isoformat()

    def presentation_extra(self) -> values.Report:
        return {"next_due_on": self.next_due_on}


@dataclass(frozen=True)
class StructureDefect(records.Record):
    id: int
    reference: str
    structure_code: str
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

    presentation_drop = ("id",)

    def presentation_extra(self) -> values.Report:
        return {"band": defect_band(self.grade)}

    def dated_dict(self, on_day: date) -> values.Report:
        entry = self.to_dict()
        entry["overdue"] = self.status != "closed" and self.remedial_due_on < str(on_day)
        entry["days_overdue"] = max(0, (on_day - date.fromisoformat(self.remedial_due_on)).days)
        return entry


@dataclass(frozen=True)
class StructureWork(records.Record):
    id: int
    reference: str
    structure_code: str
    defect_id: int | None
    defect_reference: str | None
    kind: str
    title: str
    planned_on: str
    possession_id: int | None
    estimated_cents: int
    actual_cents: int | None
    contractor: str
    status: str
    completed_on: str | None
    approved_by: str | None
    created_by: str

    presentation_drop = ("id", "defect_id", "estimated_cents", "actual_cents")

    def presentation_extra(self) -> values.Report:
        presented = records.money_presentation(estimated=self.estimated_cents)
        presented["actual"] = (
            values.format_money(self.actual_cents) if self.actual_cents is not None else None
        )
        presented["actual_cents"] = self.actual_cents
        if self.actual_cents is not None:
            presented.update(records.variance_fields(self.estimated_cents, self.actual_cents))
        return presented


_INSPECTION_SELECT = "SELECT * FROM structure_inspections "
_DEFECT_SELECT = "SELECT * FROM structure_defects "
_WORK_SELECT = (
    "SELECT w.*, d.reference AS defect_reference FROM structure_works w "
    "LEFT JOIN structure_defects d ON d.id = w.defect_id "
)
_inspection_from_row = records.row_factory(StructureInspection)
_defect_from_row = records.row_factory(StructureDefect)
_work_from_row = records.row_factory(StructureWork)
get_inspection = records.reference_getter(
    _INSPECTION_SELECT + "WHERE reference = ?", _inspection_from_row, "structure inspection"
)
get_defect = records.reference_getter(
    _DEFECT_SELECT + "WHERE reference = ?", _defect_from_row, "structure defect"
)
get_work = records.reference_getter(
    _WORK_SELECT + "WHERE w.reference = ?", _work_from_row, "structure work"
)


def _possession_id(store: Store, possession_id: int | None, section_id: int) -> int | None:
    """A linked possession must exist and close the structure's section."""
    if possession_id is None:
        return None
    wanted = values.int_range(possession_id, "possession_id", 1, 10**9)
    row = store.fetchone("SELECT section_id, status FROM possessions WHERE id = ?", (wanted,))
    if row is None:
        raise ConflictError(f"possession {wanted} does not exist", code="possession_not_found")
    if int(row["section_id"]) != section_id:
        raise ConflictError(
            f"possession {wanted} does not close the structure's section",
            code="structure_possession_section",
        )
    if row["status"] in ("completed", "cancelled"):
        raise ConflictError(
            f"possession {wanted} is {row['status']} and cannot carry work",
            code="structure_possession_state",
        )
    return wanted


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
        values.require_choice(defect_category, DEFECT_CATEGORIES, field="defect_category")
        if defect_category
        else None
    )
    defect_level = (
        values.int_range(defect_grade, "defect_grade", 1, 5) if defect_grade is not None else None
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


def list_inspections(
    store: Store,
    *,
    structure_code: str | None = None,
    regime: str | None = None,
    severity: str | None = None,
) -> list[StructureInspection]:
    """Examinations, newest first, optionally for one structure."""
    return records.filtered_list(
        store,
        _INSPECTION_SELECT,
        ("structure_code", "regime", "severity"),
        (
            structures.structure_code_or_none(store, structure_code),
            values.choice_or_none(regime, REGIMES, field="regime"),
            values.choice_or_none(severity, FINDING_SEVERITIES, field="severity"),
        ),
        "inspected_on DESC, id DESC",
        _inspection_from_row,
    )


def inspection_due(store: Store, on_date: str) -> values.Report:
    """Structures past a regime's due date, or never examined under it."""
    day = values.on_day(on_date)
    entries: list[values.Report] = []
    for structure in structures.list_structures(store):
        if structure.status == "retired":
            continue
        for regime in REGIMES:
            row = store.fetchone(
                "SELECT MAX(inspected_on) AS latest FROM structure_inspections "
                "WHERE structure_code = ? AND regime = ?",
                (structure.code, regime),
            )
            latest = str(row["latest"]) if row is not None and row["latest"] else None
            due = (
                date.fromisoformat(latest) + timedelta(days=REGIME_INTERVAL_DAYS[regime])
                if latest
                else None
            )
            if due is None or due < day:
                entries.append(
                    {
                        "structure": structure.code,
                        "kind": structure.kind,
                        "section": structure.section,
                        "regime": regime,
                        "last_inspected_on": latest,
                        "due_on": due.isoformat() if due else None,
                        "days_overdue": (day - due).days if due else None,
                    }
                )
    entries.sort(
        key=lambda entry: (
            entry["days_overdue"] is not None,
            -(entry["days_overdue"] or 0),  # type: ignore[operator]
            str(entry["structure"]),
        )
    )
    return {"on": day.isoformat(), "due": entries, "partial": bool(entries)}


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
        possession = _possession_id(store, possession_id, structure.section_id)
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


def list_defects(
    store: Store,
    *,
    structure_code: str | None = None,
    status: str | None = None,
    category: str | None = None,
    on_date: str | None = None,
) -> list[StructureDefect]:
    """Defects worst-first; dated listings judge the remedial clock."""
    rows = records.filtered_list(
        store,
        _DEFECT_SELECT,
        ("structure_code", "status", "category"),
        (
            structures.structure_code_or_none(store, structure_code),
            values.choice_or_none(status, DEFECT_STATUSES, field="status"),
            values.choice_or_none(category, DEFECT_CATEGORIES, field="category"),
        ),
        "grade DESC, remedial_due_on, reference",
        _defect_from_row,
    )
    if on_date:
        values.on_day(on_date)
    return rows


def transition_defect(
    store: Store,
    actor: str | None,
    reference: str,
    target: str,
    *,
    on_date: str | None = None,
    note: str = "",
    possession_id: int | None = None,
) -> StructureDefect:
    """Monitor, plan remedy for, reopen or close a defect."""
    wanted = values.require_choice(target, DEFECT_STATUSES, field="status")
    remark = values.note_text(note, max_length=500)
    day = values.parse_date(on_date, field="on") if on_date else None
    with store.mutation(actor) as who:
        defect = get_defect(store, reference)
        require_transition(f"defect {defect.reference}", defect.status, wanted, _DEFECT_TRANSITIONS)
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
            store.execute(
                "UPDATE structure_defects SET status = 'closed', closed_on = ?, "
                "closed_by = ?, close_note = ? WHERE id = ?",
                (day.isoformat(), who, remark, defect.id),
            )
        elif wanted == "remedial_planned":
            structure = structures.get_structure(store, defect.structure_code)
            possession = _possession_id(store, possession_id, structure.section_id)
            store.execute(
                "UPDATE structure_defects SET status = ?, "
                "possession_id = COALESCE(?, possession_id) WHERE id = ?",
                (wanted, possession, defect.id),
            )
        else:
            store.execute(
                "UPDATE structure_defects SET status = ? WHERE id = ?",
                (wanted, defect.id),
            )
        store.audit(
            who,
            f"structure.defect_{wanted}",
            "structure",
            defect.structure_code,
            defect.reference,
        )
    return get_defect(store, reference)


def plan_work(
    store: Store,
    actor: str | None,
    structure_code: str,
    *,
    kind: str,
    title: str,
    planned_on: str,
    defect_reference: str | None = None,
    possession_id: int | None = None,
    estimated_cents: int = 0,
    contractor: str = "",
) -> StructureWork:
    """Plan remedial or preventive work, priced and possession-linked."""
    chosen = values.require_choice(kind, WORK_KINDS, field="kind")
    heading = values.require_text(title, field="title", max_length=200)
    day = values.parse_date(planned_on, field="planned_on")
    estimate = values.int_range(estimated_cents, "estimated_cents", 0, 10**11)
    firm = values.optional_text(contractor, field="contractor", max_length=120)
    with store.mutation(actor) as who:
        structure = structures.live_structure(store, structure_code, "worked on")
        defect_id = records.linked_reference_id(
            store,
            "structure_defects",
            defect_reference,
            "structure defect",
            "structure_defect_not_found",
        )
        if defect_id is not None:
            defect = get_defect(store, defect_reference or "")
            if defect.structure_code != structure.code:
                raise ConflictError(
                    "the linked defect belongs to another structure",
                    code="structure_work_defect",
                )
            if defect.status == "closed":
                raise StateError(
                    f"defect {defect.reference} is already closed",
                    code="structure_work_defect_closed",
                )
        if chosen == "remedial" and defect_id is None:
            raise ConflictError(
                "remedial work must name the defect it remedies",
                code="structure_work_unjustified",
            )
        possession = _possession_id(store, possession_id, structure.section_id)
        reference = records.new_reference(store, "structure_works", "SW")
        store.execute(
            "INSERT INTO structure_works(reference, structure_code, defect_id, "
            "kind, title, planned_on, possession_id, estimated_cents, "
            "contractor, status, created_by, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'planned', ?, ?)",
            (
                reference,
                structure.code,
                defect_id,
                chosen,
                heading,
                day.isoformat(),
                possession,
                estimate,
                firm,
                who,
                utc_now_iso(),
            ),
        )
        if defect_id is not None:
            store.execute(
                "UPDATE structure_defects SET status = 'remedial_planned' "
                "WHERE id = ? AND status IN ('open', 'monitoring')",
                (defect_id,),
            )
        store.audit(who, "structure.work_plan", "structure", structure.code, reference)
    return get_work(store, reference)


def list_works(
    store: Store,
    *,
    structure_code: str | None = None,
    status: str | None = None,
    kind: str | None = None,
) -> list[StructureWork]:
    """Works by planned date, optionally for one structure."""
    return records.filtered_list(
        store,
        _WORK_SELECT,
        ("w.structure_code", "w.status", "w.kind"),
        (
            structures.structure_code_or_none(store, structure_code),
            values.choice_or_none(status, WORK_STATUSES, field="status"),
            values.choice_or_none(kind, WORK_KINDS, field="kind"),
        ),
        "w.planned_on, w.reference",
        _work_from_row,
    )


def transition_work(
    store: Store,
    actor: str | None,
    reference: str,
    target: str,
    *,
    on_date: str | None = None,
    actual_cents: int | None = None,
    close_defect: bool = False,
) -> StructureWork:
    """Approve, start, complete or cancel a work.

    Approval is a second person's decision. Completion states its
    date and actual cost, and closes the linked defect only when
    the completer explicitly says the remedy held.
    """
    wanted = values.require_choice(target, WORK_STATUSES, field="status")
    day = values.parse_date(on_date, field="on") if on_date else None
    actual = (
        values.int_range(actual_cents, "actual_cents", 0, 10**11)
        if actual_cents is not None
        else None
    )
    with store.mutation(actor) as who:
        work = get_work(store, reference)
        require_transition(f"work {work.reference}", work.status, wanted, _WORK_TRANSITIONS)
        if wanted == "approved":
            require_second_person(
                who,
                work.created_by,
                "structure work must be approved by someone other than its planner",
            )
            store.execute(
                "UPDATE structure_works SET status = 'approved', approved_by = ? WHERE id = ?",
                (who, work.id),
            )
        elif wanted == "completed":
            if day is None or actual is None:
                raise ConflictError(
                    "completing work needs its date and actual cost",
                    code="structure_work_completion",
                )
            if day.isoformat() < work.planned_on:
                raise ConflictError(
                    "work cannot complete before its planned date",
                    code="structure_work_order",
                )
            store.execute(
                "UPDATE structure_works SET status = 'completed', "
                "completed_on = ?, actual_cents = ? WHERE id = ?",
                (day.isoformat(), actual, work.id),
            )
            if close_defect and work.defect_id is not None:
                store.execute(
                    "UPDATE structure_defects SET status = 'closed', "
                    "closed_on = ?, closed_by = ?, close_note = ? WHERE id = ?",
                    (day.isoformat(), who, f"remedied by {work.reference}", work.defect_id),
                )
        else:
            store.execute("UPDATE structure_works SET status = ? WHERE id = ?", (wanted, work.id))
        store.audit(
            who, f"structure.work_{wanted}", "structure", work.structure_code, work.reference
        )
    return get_work(store, reference)
