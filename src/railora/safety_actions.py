"""Safety actions: dated, owned risk-reduction work.

An action is linked to a hazard, an incident or a root-cause review
(at least one, often the hazard an incident revealed), carries an
owner and a due date, and closes as done or cancelled. Overdue
actions escalate by age -- supervisor, manager, then executive --
derived from the due date at read time, so the escalation level can
never be edited away or left stale.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from railora import incidents, records, safety, values
from railora.errors import StateError, ValidationError
from railora.store import Store, utc_now_iso

ACTION_STATUSES = safety.ACTION_STATUSES


@dataclass(frozen=True)
class SafetyAction(records.Record):
    id: int
    reference: str
    hazard_reference: str | None
    incident_id: int | None
    review_id: int | None
    title: str
    owner: str
    due_on: str
    status: str
    created_by: str


_ACTION_SELECT = (
    "SELECT a.*, h.reference AS hazard_reference FROM safety_actions a "
    "LEFT JOIN safety_hazards h ON h.id = a.hazard_id "
)
_action_from_row = records.row_factory(SafetyAction)


def get_action(store: Store, reference: str) -> SafetyAction:
    found: SafetyAction = safety.by_reference(
        store,
        _ACTION_SELECT + "WHERE a.reference = ?",
        reference,
        _action_from_row,
        "safety action",
    )
    return found


def add_action(
    store: Store,
    actor: str | None,
    *,
    title: str,
    owner: str,
    due_on: str,
    hazard_reference: str | None = None,
    incident_id: int | None = None,
    review_id: int | None = None,
) -> SafetyAction:
    """Raise a dated safety action against a hazard, incident or review."""
    if hazard_reference is None and incident_id is None and review_id is None:
        raise ValidationError(
            "a safety action must link to a hazard, an incident or a review",
            code="safety_action_unlinked",
        )
    heading = values.require_text(title, field="action title", max_length=200)
    action_owner = values.require_text(owner, field="action owner", max_length=80)
    due = values.parse_date(due_on, field="due_on").isoformat()
    with store.mutation(actor) as who:
        hazard_id = (
            safety.live_hazard(store, hazard_reference, "given new actions").id
            if hazard_reference
            else None
        )
        _linked_incident(store, incident_id)
        _linked_review(store, review_id)
        reference = records.new_reference(store, "safety_actions", "SA")
        store.execute(
            "INSERT INTO safety_actions(reference, hazard_id, incident_id, review_id, "
            "title, owner, due_on, status, created_by, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, 'open', ?, ?)",
            (
                reference,
                hazard_id,
                incident_id,
                review_id,
                heading,
                action_owner,
                due,
                who,
                utc_now_iso(),
            ),
        )
        store.audit(who, "safety.action_add", "safety_action", reference, heading)
    return get_action(store, reference)


def _linked_incident(store: Store, incident_id: int | None) -> None:
    if incident_id is None:
        return
    incident = incidents.get_incident(store, incident_id)
    if incident.status == "resolved":
        raise StateError(
            f"incident {incident.id} is resolved; its safety actions are history",
            code="incident_resolved",
        )


def _linked_review(store: Store, review_id: int | None) -> None:
    if review_id is None:
        return
    row = store.fetchone("SELECT id FROM incident_reviews WHERE id = ?", (review_id,))
    records.require_found(row, f"incident review {review_id} does not exist", "review_not_found")


def transition_action(store: Store, actor: str | None, reference: str, target: str) -> SafetyAction:
    wanted = values.require_choice(target, ("done", "cancelled"), field="status")
    with store.mutation(actor) as who:
        action = get_action(store, reference)
        if action.status != "open":
            raise StateError(
                f"safety action {action.reference} is already {action.status}",
                code="safety_action_closed",
            )
        store.execute(
            "UPDATE safety_actions SET status = ?, closed_by = ?, closed_at = ? WHERE id = ?",
            (wanted, who, utc_now_iso(), action.id),
        )
        store.audit(who, f"safety.action_{wanted}", "safety_action", action.reference, action.title)
    return get_action(store, action.reference)


def list_actions(
    store: Store,
    *,
    status: str | None = None,
    hazard_reference: str | None = None,
    owner: str | None = None,
) -> list[SafetyAction]:
    wanted = values.choice_or_none(status, ACTION_STATUSES, field="status")
    hazard_id = safety.get_hazard(store, hazard_reference).id if hazard_reference else None
    return store.query(
        _ACTION_SELECT + "WHERE (? IS NULL OR a.status = ?) AND (? IS NULL OR a.hazard_id = ?) "
        "AND (? IS NULL OR a.owner = ?) ORDER BY a.due_on, a.id",
        (wanted, wanted, hazard_id, hazard_id, owner, owner),
        _action_from_row,
    )


def escalation(days_overdue: int) -> tuple[int, str]:
    """Escalation level and audience for an overdue safety action."""
    if days_overdue > 30:
        return 3, "executive"
    return (2, "manager") if days_overdue > 7 else (1, "supervisor")


def _overdue_entry(action: SafetyAction, as_of: date) -> dict[str, object] | None:
    days = (as_of - date.fromisoformat(action.due_on)).days
    if days <= 0:
        return None
    level, audience = escalation(days)
    return {
        **action.to_dict(),
        "days_overdue": days,
        "escalation_level": level,
        "escalate_to": audience,
    }


def overdue_actions(store: Store, on_date: str) -> list[dict[str, object]]:
    """Open safety actions past due, oldest first, escalation derived."""
    overdue_day = values.parse_date(on_date, field="on_date")
    entries = [_overdue_entry(action, overdue_day) for action in list_actions(store, status="open")]
    return [entry for entry in entries if entry is not None]
