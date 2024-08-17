"""Remedial works answering structure defects.

Split from railora.structure_inspections at the seam between
finding defects and fixing them: works are priced in cents, name
the possession that gives them the line where one is needed, are
approved by a second person, and close their defect only when the
completer says so on the record. Names are re-exported from
railora.structure_inspections so callers keep one import.
"""

from __future__ import annotations

from dataclasses import dataclass

from railora import errors, records, structures, values
from railora.errors import ConflictError, StateError, Transitions
from railora.records import money_fields
from railora.store import Store, utc_now_iso

WORK_KINDS = ("remedial", "preventive", "renewal", "emergency")
WORK_STATUSES = ("planned", "approved", "in_progress", "completed", "cancelled")
_WORK_TRANSITIONS: Transitions = {
    "planned": ("approved", "cancelled"),
    "approved": ("in_progress", "cancelled"),
    "in_progress": ("completed", "cancelled"),
    "completed": (),
    "cancelled": (),
}


@dataclass(frozen=True)
class StructureWork(structures.ReferencedStructureRecord):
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

    presentation_drop_extra = ("defect_id", "estimated_cents", "actual_cents")

    def presentation_extra(self) -> values.Report:
        presented = money_fields(estimated=self.estimated_cents)
        presented["actual"] = (
            values.format_money(self.actual_cents)
            if self.actual_cents is not None
            else None
        )
        presented["actual_cents"] = self.actual_cents
        if self.actual_cents is not None:
            presented.update(
                records.variance_fields(self.estimated_cents, self.actual_cents)
            )
        return presented


_WORK_SELECT = (
    "SELECT w.*, d.reference AS defect_reference FROM structure_works w "
    "LEFT JOIN structure_defects d ON d.id = w.defect_id "
)
_work_from_row = records.row_factory(StructureWork)
get_work = records.reference_getter(
    _WORK_SELECT + "WHERE w.reference = ?", _work_from_row, "structure work"
)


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
        defect_id = structures.linked_defect_id(store, defect_reference, structure.code)
        defect_row = (
            store.fetchone(
                "SELECT status FROM structure_defects WHERE id = ?", (defect_id,)
            )
            if defect_id is not None
            else None
        )
        if defect_row is not None and defect_row["status"] == "closed":
            raise StateError(
                f"defect {defect_reference} is already closed",
                code="structure_work_defect_closed",
            )
        if chosen == "remedial" and defect_id is None:
            raise ConflictError(
                "remedial work must name the defect it remedies",
                code="structure_work_unjustified",
            )
        possession = structures.possession_for_section(
            store, possession_id, structure.section_id
        )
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


list_works = structures.structure_list_factory(
    _WORK_SELECT,
    _work_from_row,
    "w.planned_on, w.reference",
    (
        ("status", "w.status", values.choice_validator(WORK_STATUSES, field="status")),
        ("kind", "w.kind", values.choice_validator(WORK_KINDS, field="kind")),
    ),
    structure_column="w.structure_code",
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
    day = values.parse_date(on_date, field="on") if on_date else None
    actual = (
        values.int_range(actual_cents, "actual_cents", 0, 10**11)
        if actual_cents is not None
        else None
    )

    def guard(who: str, work: StructureWork, wanted: str) -> None:
        if wanted == "approved":
            errors.second_person(
                who,
                work.created_by,
                "structure work must be approved by someone other than its planner",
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

    def extra(who: str, work: StructureWork, wanted: str) -> dict[str, object]:
        if wanted == "approved":
            return {"approved_by": who}
        if wanted == "completed":
            if day is not None and close_defect and work.defect_id is not None:
                store.execute(
                    "UPDATE structure_defects SET status = 'closed', "
                    "closed_on = ?, closed_by = ?, close_note = ? WHERE id = ?",
                    (
                        day.isoformat(),
                        who,
                        f"remedied by {work.reference}",
                        work.defect_id,
                    ),
                )
            return {
                "completed_on": day.isoformat() if day is not None else None,
                "actual_cents": actual,
            }
        return {}

    work_spec = records.TransitionSpec(
        statuses=WORK_STATUSES,
        transitions=_WORK_TRANSITIONS,
        table="structure_works",
        label="work",
        action_prefix="structure.work_{wanted}",
        entity="structure",
    )
    return work_spec.move(
        store,
        actor,
        target,
        lambda: get_work(store, reference),
        lambda work, _move: work.reference,
        guard,
        extra,
        entity_id=lambda work: work.structure_code,
    )
