"""Welfare checks and crew support after incidents.

The investigation asks what happened; welfare asks how the person
is. A support case opens after an incident, a SPAD, an assault or
worse, names a coordinator, and tracks the phased return to work
separately from any disciplinary or investigative record, which
lives elsewhere and must never be the only trace that someone was
looked after. Welfare checks are the scheduled conversations --
routine, post-incident, return-to-work, fatigue follow-up, medical
review -- each completed with an outcome or honestly marked missed,
because a check that quietly vanishes usually belonged to the
member hardest to reach.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from railora import crew, incidents, records, signalling_protection, values
from railora.errors import ConflictError, StateError, Transitions
from railora.store import Store

TRIGGER_KINDS = ("incident", "spad", "near_miss", "assault", "fatality", "other")
CASE_STATUSES = ("open", "supporting", "returned", "closed")
_CASE_TRANSITIONS: Transitions = {
    "open": ("supporting", "closed"),
    "supporting": ("returned", "closed"),
    "returned": ("closed",),
    "closed": (),
}
CHECK_KINDS = (
    "routine",
    "post_incident",
    "return_to_work",
    "fatigue_follow_up",
    "medical_review",
)
CHECK_STATUSES = ("scheduled", "completed", "missed", "cancelled")
CHECK_OUTCOMES = ("fit", "fit_with_adjustments", "temporarily_unfit", "referred")
_CHECK_TRANSITIONS: Transitions = {
    "scheduled": ("completed", "missed", "cancelled"),
    "completed": (),
    "missed": (),
    "cancelled": (),
}


@dataclass(frozen=True)
class _EventLinked(records.ReferencedRecord):
    """Fields support cases and welfare checks share: member and event."""

    id: int
    reference: str
    crew_code: str
    incident_id: int | None
    spad_reference: str | None
    created_by: str


@dataclass(frozen=True)
class SupportCase(_EventLinked):
    trigger_kind: str
    opened_on: str
    coordinator: str
    status: str
    return_to_work_on: str | None
    phased_return_days: int
    closed_by: str | None
    outcome_note: str


@dataclass(frozen=True)
class WelfareCheck(_EventLinked):
    support_case_reference: str | None
    kind: str
    due_on: str
    status: str
    outcome: str | None
    checker: str | None
    completed_on: str | None
    note: str


_CASE_SELECT = (
    "SELECT c.id, c.reference, m.code AS crew_code, c.trigger_kind, "
    "c.incident_id, e.reference AS spad_reference, c.opened_on, "
    "c.coordinator, c.status, c.return_to_work_on, c.phased_return_days, "
    "c.created_by, c.closed_by, c.outcome_note FROM crew_support_cases c "
    "JOIN crew_members m ON m.id = c.crew_id "
    "LEFT JOIN spad_events e ON e.id = c.spad_id "
)
_case_from_row = records.row_factory(SupportCase)
get_support_case = records.reference_getter(
    _CASE_SELECT + "WHERE c.reference = ?", _case_from_row, "support case"
)
list_cases = records.crew_register_list(
    _CASE_SELECT,
    _case_from_row,
    "c.opened_on DESC, c.reference",
    "c.crew_id",
    (
        ("status", "c.status", CASE_STATUSES),
        ("trigger_kind", "c.trigger_kind", TRIGGER_KINDS),
    ),
)

_CHECK_SELECT = (
    "SELECT w.id, w.reference, m.code AS crew_code, "
    "c.reference AS support_case_reference, w.incident_id, "
    "e.reference AS spad_reference, w.kind, w.due_on, w.status, "
    "w.outcome, w.checker, w.completed_on, w.note, w.created_by "
    "FROM welfare_checks w JOIN crew_members m ON m.id = w.crew_id "
    "LEFT JOIN crew_support_cases c ON c.id = w.support_case_id "
    "LEFT JOIN spad_events e ON e.id = w.spad_id "
)
_check_from_row = records.row_factory(WelfareCheck)
get_check = records.reference_getter(
    _CHECK_SELECT + "WHERE w.reference = ?", _check_from_row, "welfare check"
)
list_checks = records.crew_register_list(
    _CHECK_SELECT,
    _check_from_row,
    "w.due_on, w.reference",
    "w.crew_id",
    (("status", "w.status", CHECK_STATUSES), ("kind", "w.kind", CHECK_KINDS)),
)


def _linked_ids(
    store: Store, incident_id: int | None, spad_reference: str | None
) -> tuple[int | None, int | None]:
    """Incident and SPAD links checked against their registers."""
    if incident_id is not None:
        incidents.get_incident(store, incident_id)
    spad_id = None
    if spad_reference:
        spad_id = signalling_protection.get_spad(store, spad_reference).id
    return incident_id, spad_id


@dataclass(frozen=True)
class CaseDraft:
    """A support case as its coordinator states it."""

    crew_code: str
    trigger_kind: str
    opened_on: str
    coordinator: str
    incident_id: int | None = None
    spad_reference: str | None = None


def open_case(store: Store, actor: str | None, draft: CaseDraft) -> SupportCase:
    """Open support; incident and SPAD triggers must name their event."""
    trigger = values.require_choice(draft.trigger_kind, TRIGGER_KINDS, field="trigger")
    opened = values.parse_date(draft.opened_on, field="opened date")
    coordinator = values.require_text(
        draft.coordinator, field="coordinator", max_length=80
    )
    if trigger == "incident" and draft.incident_id is None:
        raise ConflictError(
            "an incident support case names its incident", code="support_incident_link"
        )
    if trigger == "spad" and not draft.spad_reference:
        raise ConflictError(
            "a SPAD support case names its SPAD event", code="support_spad_link"
        )
    with store.mutation(actor) as who:
        member = crew.get_member(store, draft.crew_code)
        incident_id, spad_id = _linked_ids(
            store, draft.incident_id, draft.spad_reference
        )
        duplicate = store.fetchone(
            "SELECT reference FROM crew_support_cases WHERE crew_id = ? "
            "AND status <> 'closed' AND trigger_kind = ? "
            "AND COALESCE(incident_id, -1) = COALESCE(?, -1) "
            "AND COALESCE(spad_id, -1) = COALESCE(?, -1) "
            "AND (incident_id IS NOT NULL OR spad_id IS NOT NULL)",
            (member.id, trigger, incident_id, spad_id),
        )
        if duplicate is not None:
            raise ConflictError(
                f"{duplicate['reference']} already supports {member.code} for this event",
                code="support_case_open",
            )
        reference = records.new_reference(store, "crew_support_cases", "SUP")
        case_insert_sql = (
            "INSERT INTO crew_support_cases(reference, crew_id, trigger_kind, "
            "incident_id, spad_id, opened_on, coordinator, created_by, "
            "created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)"
        )
        case_insert_params = (
            reference,
            member.id,
            trigger,
            incident_id,
            spad_id,
            opened.isoformat(),
            coordinator,
        )
        case_insert_audit = (
            "welfare.case_open",
            "support_case",
            reference,
            f"{member.code} {trigger}",
        )
        store.insert_audited(
            who, case_insert_sql, case_insert_params, case_insert_audit
        )
    return get_support_case(store, reference)


def transition_support_case(
    store: Store,
    actor: str | None,
    reference: str,
    target: str,
    *,
    return_to_work_on: str | None = None,
    phased_return_days: int = 0,
    note: str = "",
) -> SupportCase:
    """Support, return with a phased plan, or close with an outcome."""
    wanted = values.require_choice(target, CASE_STATUSES, field="status")
    outcome_text = values.optional_text(note, field="note", max_length=500)
    phased = values.require_int_range(
        phased_return_days, field="phased_return_days", minimum=0, maximum=365
    )

    def guard(_who: str, subject_case: SupportCase, move: str) -> None:
        if move == "returned":
            if not return_to_work_on:
                raise ConflictError(
                    "a return states the return-to-work date",
                    code="support_return_date",
                )
            returned = values.parse_date(return_to_work_on, field="return date")
            if returned.isoformat() < subject_case.opened_on:
                raise ConflictError(
                    "return to work cannot precede the case opening",
                    code="support_return_date",
                )
        if move == "closed" and subject_case.status != "returned" and not outcome_text:
            raise ConflictError(
                "closing support before a return states why", code="support_outcome"
            )

    def extra(who: str, _case: SupportCase, move: str) -> dict[str, object]:
        if move == "returned":
            returned = values.parse_date(return_to_work_on or "", field="return date")
            return {
                "return_to_work_on": returned.isoformat(),
                "phased_return_days": phased,
            }
        if move == "closed":
            return records.closing_extra(outcome_text)(who, _case, move)
        return {}

    support_case_spec = records.TransitionSpec(
        statuses=CASE_STATUSES,
        transitions=_CASE_TRANSITIONS,
        table="crew_support_cases",
        label="support case",
        action_prefix="welfare.case",
        entity="support_case",
    )
    return support_case_spec.move(
        store,
        actor,
        wanted,
        lambda: get_support_case(store, reference),
        lambda _row, _move: outcome_text,
        guard,
        extra,
    )


def case_detail(store: Store, reference: str) -> values.Report:
    """One case with its welfare checks and days under support."""
    case = get_support_case(store, reference)
    checks = [
        check
        for check in list_checks(store, crew_code=case.crew_code)
        if check.support_case_reference == case.reference
    ]
    return {
        **case.to_dict(),
        "checks": [check.to_dict() for check in checks],
        "checks_completed": sum(1 for check in checks if check.status == "completed"),
        "checks_outstanding": sum(1 for check in checks if check.status == "scheduled"),
    }


@dataclass(frozen=True)
class CheckDraft:
    """A welfare check as its scheduler states it."""

    crew_code: str
    kind: str
    due_on: str
    support_case_reference: str | None = None
    incident_id: int | None = None
    spad_reference: str | None = None


def schedule_check(store: Store, actor: str | None, draft: CheckDraft) -> WelfareCheck:
    """Schedule one check; linked case must belong to the same member."""
    kind = values.require_choice(draft.kind, CHECK_KINDS, field="kind")
    due = values.parse_date(draft.due_on, field="due date")
    with store.mutation(actor) as who:
        member = crew.get_member(store, draft.crew_code)
        case_id = None
        if draft.support_case_reference:
            case = get_support_case(store, draft.support_case_reference)
            if case.crew_code != member.code:
                raise ConflictError(
                    f"support case {case.reference} belongs to {case.crew_code}, not {member.code}",
                    code="welfare_case_member",
                )
            if case.status == "closed":
                raise StateError(
                    f"support case {case.reference} is closed",
                    code="welfare_case_closed",
                )
            case_id = case.id
        incident_id, spad_id = _linked_ids(
            store, draft.incident_id, draft.spad_reference
        )
        reference = records.new_reference(store, "welfare_checks", "WEL")
        check_insert_sql = (
            "INSERT INTO welfare_checks(reference, crew_id, support_case_id, "
            "incident_id, spad_id, kind, due_on, created_by, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)"
        )
        check_insert_params = (
            reference,
            member.id,
            case_id,
            incident_id,
            spad_id,
            kind,
            due.isoformat(),
        )
        check_insert_audit = (
            "welfare.check_schedule",
            "welfare_check",
            reference,
            f"{member.code} {kind}",
        )
        store.insert_audited(
            who, check_insert_sql, check_insert_params, check_insert_audit
        )
    return get_check(store, reference)


def transition_check(
    store: Store,
    actor: str | None,
    reference: str,
    target: str,
    *,
    outcome: str | None = None,
    on_date: str | None = None,
    note: str = "",
) -> WelfareCheck:
    """Complete with an outcome, mark missed after due, or cancel."""
    wanted = values.require_choice(target, CHECK_STATUSES, field="status")
    note_text = values.optional_text(note, field="note", max_length=500)

    def guard(_who: str, subject_check: WelfareCheck, move: str) -> None:
        if move == "completed":
            values.require_choice(outcome or "", CHECK_OUTCOMES, field="outcome")
            completed = values.date_or_today(on_date, field="completed date")
            if completed.isoformat() < subject_check.due_on and not note_text:
                raise ConflictError(
                    "completing a check before its due date states why it moved",
                    code="welfare_early_completion",
                )
        if move == "missed":
            judged_on = values.date_or_today(on_date, field="on date")
            if judged_on.isoformat() <= subject_check.due_on:
                raise ConflictError(
                    f"check {subject_check.reference} is not missed "
                    f"until after {subject_check.due_on}",
                    code="welfare_not_missed",
                )

    def extra(who: str, _check: WelfareCheck, move: str) -> dict[str, object]:
        if move != "completed":
            return {"note": note_text}
        completed = values.date_or_today(on_date, field="completed date")
        return {
            "outcome": values.require_choice(
                outcome or "", CHECK_OUTCOMES, field="outcome"
            ),
            "checker": who,
            "completed_on": completed.isoformat(),
            "note": note_text,
        }

    welfare_check_spec = records.TransitionSpec(
        statuses=CHECK_STATUSES,
        transitions=_CHECK_TRANSITIONS,
        table="welfare_checks",
        label="welfare check",
        action_prefix="welfare.check",
        entity="welfare_check",
    )
    return welfare_check_spec.move(
        store,
        actor,
        wanted,
        lambda: get_check(store, reference),
        lambda _row, _move: note_text,
        guard,
        extra,
    )


def welfare_board(store: Store, on_date: str) -> values.Report:
    """Overdue checks, open cases by age, and unfit outcomes standing."""
    board_day = values.parse_date(on_date, field="on date")
    overdue = [
        scheduled_check
        for scheduled_check in list_checks(store, status="scheduled")
        if scheduled_check.due_on < board_day.isoformat()
    ]
    due_soon = [
        scheduled_check
        for scheduled_check in list_checks(store, status="scheduled")
        if board_day.isoformat()
        <= scheduled_check.due_on
        <= date.fromordinal(board_day.toordinal() + 7).isoformat()
    ]
    open_cases = [case for case in list_cases(store) if case.status != "closed"]
    unfit = [
        check
        for check in list_checks(store, status="completed")
        if check.outcome in ("temporarily_unfit", "referred")
    ]
    return {
        "on_date": board_day.isoformat(),
        "overdue_checks": [
            {
                **scheduled_check.to_dict(),
                "days_overdue": (
                    board_day - date.fromisoformat(scheduled_check.due_on)
                ).days,
            }
            for scheduled_check in overdue
        ],
        "due_within_week": [scheduled_check.to_dict() for scheduled_check in due_soon],
        "open_cases": [
            {
                **case.to_dict(),
                "days_open": (board_day - date.fromisoformat(case.opened_on)).days,
            }
            for case in open_cases
        ],
        "unfit_or_referred": [check.to_dict() for check in unfit],
        "partial": bool(overdue or unfit),
    }
