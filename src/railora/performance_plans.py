"""Performance improvement plans: the response to a breach.

A breached regime without a plan is just a number people feel bad
about. A plan names the scope, the owner, the window and the one
measure it must move, with the baseline frozen from the facts at
opening -- judged later against where things stood when the plan
started, not where anyone remembers them standing. Actions are
the owned steps; closing one done requires evidence, because
"done" without saying what changed is how plans complete on paper
while the trains stay late.

Completion is judged, not declared: a plan may only complete
when its target measure, over its own window and scope, has
actually reached the target, or the closer states an outcome note
explaining why it closes short -- abandoned is the honest word
for that, and the register keeps the two apart. Progress reads
the live measure against baseline and target so the gap closing
(or widening) is visible before the due date arrives.
"""

from __future__ import annotations

from dataclasses import dataclass

from railora import performance_regimes, punctuality, records, values
from railora.errors import ConflictError, Transitions, require_transition
from railora.store import Store, utc_now_iso

PLAN_STATUSES = ("draft", "active", "completed", "abandoned")
_PLAN_TRANSITIONS: Transitions = {
    "draft": ("active", "abandoned"),
    "active": ("completed", "abandoned"),
    "completed": (),
    "abandoned": (),
}
ACTION_STATUSES = ("open", "in_progress", "done", "cancelled")
_ACTION_TRANSITIONS: Transitions = {
    "open": ("in_progress", "done", "cancelled"),
    "in_progress": ("done", "cancelled"),
    "done": (),
    "cancelled": (),
}
TARGET_MEASURES = ("right_time", "ppm", "cancellations", "mean_delay")
#: Measures where lower is better; the rest improve upward.
_CEILING_MEASURES = ("cancellations", "mean_delay")


@dataclass(frozen=True)
class ImprovementPlan(records.ReferencedRecord, punctuality.ScopedRecord):
    id: int
    reference: str
    title: str
    regime_reference: str | None
    scope_kind: str
    scope_code: str | None
    owner: str
    starts_on: str
    due_on: str
    target_measure: str
    baseline_tenths: int | None
    target_tenths: int
    status: str
    created_by: str
    created_at: str
    closed_by: str | None
    closed_at: str | None
    outcome_note: str

    def presentation_extra(self) -> values.Report:
        return {
            "scope": self.scope.label,
            "baseline": (None if self.baseline_tenths is None else self.baseline_tenths / 10),
            "target": self.target_tenths / 10,
        }


@dataclass(frozen=True)
class ImprovementAction(records.ReferencedRecord):
    id: int
    reference: str
    plan_reference: str
    title: str
    owner: str
    due_on: str
    status: str
    evidence: str
    created_by: str
    created_at: str
    closed_by: str | None
    closed_at: str | None


_PLAN_SELECT = (
    "SELECT p.*, g.reference AS regime_reference FROM improvement_plans p "
    "LEFT JOIN performance_regimes g ON g.id = p.regime_id "
)
_plan_from_row = records.row_factory(ImprovementPlan)
get_plan = records.reference_getter(
    _PLAN_SELECT + "WHERE p.reference = ?", _plan_from_row, "improvement plan"
)
list_plans = records.list_factory(
    _PLAN_SELECT,
    _plan_from_row,
    "p.due_on, p.reference",
    (
        *records.choice_filters(
            ("status", "p.status", PLAN_STATUSES),
            ("target_measure", "p.target_measure", TARGET_MEASURES),
        ),
    ),
)

_ACTION_SELECT = (
    "SELECT a.*, p.reference AS plan_reference FROM improvement_actions a "
    "JOIN improvement_plans p ON p.id = a.plan_id "
)
_action_from_row = records.row_factory(ImprovementAction)
get_action = records.reference_getter(
    _ACTION_SELECT + "WHERE a.reference = ?", _action_from_row, "improvement action"
)


def _measure_tenths(
    store: Store, scope: punctuality.Scope, first: str, last: str, measure: str
) -> int | None:
    """One headline measure in tenths over a window and scope."""
    summary = punctuality.measure(store, first, last, scope)
    return punctuality.measure_tenths(summary, measure)


@dataclass(frozen=True)
class PlanDraft:
    """An improvement plan as its author states it."""

    title: str
    scope: punctuality.Scope
    owner: str
    starts_on: str
    due_on: str
    target_measure: str
    target_tenths: int
    regime_reference: str | None = None


def create_plan(store: Store, actor: str | None, draft: PlanDraft) -> ImprovementPlan:
    """Open a plan, freezing the baseline from the preceding window.

    The baseline is the same measure over the equally long window
    immediately before the plan starts, so a four-week plan is
    judged against the four weeks that provoked it. Where that
    window measured nothing the baseline stays unstated rather
    than invented.
    """
    title = values.require_text(draft.title, field="title", max_length=160)
    owner = values.require_text(draft.owner, field="owner", max_length=80)
    scope = punctuality.checked_scope(store, draft.scope.kind, draft.scope.code)
    measure = values.require_choice(draft.target_measure, TARGET_MEASURES, field="measure")
    target = values.int_range(draft.target_tenths, "target", 0, 100000)
    if measure in ("right_time", "ppm", "cancellations") and target > 1000:
        raise ConflictError(
            f"a {measure} target is a percent and cannot pass 100.0",
            code="plan_target_range",
        )
    starts, due = values.parse_date_range(draft.starts_on, draft.due_on, max_days=3660)
    span_days = (due - starts).days
    baseline_from = starts.fromordinal(starts.toordinal() - span_days - 1)
    baseline_to = starts.fromordinal(starts.toordinal() - 1)
    baseline = _measure_tenths(
        store, scope, baseline_from.isoformat(), baseline_to.isoformat(), measure
    )
    with store.mutation(actor) as who:
        regime_id = None
        if draft.regime_reference:
            regime = performance_regimes.get_regime(store, draft.regime_reference)
            regime_id = regime.id
        reference = records.new_reference(store, "improvement_plans", "PLN")
        store.insert_audited(
            who,
            "INSERT INTO improvement_plans(reference, title, regime_id, "
            "scope_kind, scope_code, owner, starts_on, due_on, "
            "target_measure, baseline_tenths, target_tenths, "
            "created_by, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                reference,
                title,
                regime_id,
                scope.kind,
                scope.code,
                owner,
                starts.isoformat(),
                due.isoformat(),
                measure,
                baseline,
                target,
            ),
            ("plan.create", "improvement_plan", reference, f"{scope.label} {measure}"),
        )
    return get_plan(store, reference)


def plan_progress(store: Store, reference: str) -> values.Report:
    """Live measure against baseline and target, with action counts."""
    plan = get_plan(store, reference)
    current = _measure_tenths(store, plan.scope, plan.starts_on, plan.due_on, plan.target_measure)
    ceiling = plan.target_measure in _CEILING_MEASURES
    if current is None:
        reached = None
        gap = None
    else:
        reached = current <= plan.target_tenths if ceiling else current >= plan.target_tenths
        gap = (current - plan.target_tenths) if ceiling else (plan.target_tenths - current)
    counts = store.fetchall(
        "SELECT status, COUNT(*) AS n FROM improvement_actions WHERE plan_id = ? GROUP BY status",
        (plan.id,),
    )
    by_status = {str(row["status"]): int(row["n"]) for row in counts}
    return {
        "plan": plan.to_dict(),
        "current": None if current is None else current / 10,
        "baseline": None if plan.baseline_tenths is None else plan.baseline_tenths / 10,
        "target": plan.target_tenths / 10,
        "gap": None if gap is None else gap / 10,
        "target_reached": reached,
        "actions": {status: by_status.get(status, 0) for status in ACTION_STATUSES},
        "open_actions": by_status.get("open", 0) + by_status.get("in_progress", 0),
    }


def transition_plan(
    store: Store,
    actor: str | None,
    reference: str,
    target: str,
    *,
    outcome_note: str = "",
) -> ImprovementPlan:
    """Activate, complete or abandon one plan.

    Completion is judged against the facts: the target measure
    over the plan window must have reached the target, and no
    action may still be open. Closing short is abandonment with
    an outcome note, stated as such.
    """
    wanted = values.require_choice(target, PLAN_STATUSES, field="status")
    note = values.optional_text(outcome_note, field="outcome_note", max_length=500)
    plan = get_plan(store, reference)
    if wanted == "completed":
        progress = plan_progress(store, reference)
        if progress["target_reached"] is not True:
            raise ConflictError(
                f"{plan.target_measure} stands at {progress['current']} against "
                f"a target of {progress['target']}; the plan has not landed",
                code="plan_target_not_reached",
            )
        open_actions = progress["open_actions"]
        if isinstance(open_actions, int) and open_actions > 0:
            raise ConflictError(
                f"{progress['open_actions']} actions are still open; "
                "finish or cancel them before completing the plan",
                code="plan_actions_open",
            )
    if wanted == "abandoned" and not note:
        raise ConflictError(
            "abandoning a plan needs an outcome note saying why",
            code="plan_outcome_required",
        )
    with store.mutation(actor) as who:
        current = get_plan(store, reference)
        require_transition(
            f"improvement plan {current.reference}", current.status, wanted, _PLAN_TRANSITIONS
        )
        if wanted == "active":
            store.execute(
                "UPDATE improvement_plans SET status = 'active' WHERE id = ?",
                (current.id,),
            )
        else:
            store.execute(
                "UPDATE improvement_plans SET status = ?, closed_by = ?, "
                "closed_at = ?, outcome_note = ? WHERE id = ?",
                (wanted, who, utc_now_iso(), note, current.id),
            )
        store.audit(who, f"plan.{wanted}", "improvement_plan", current.reference, current.title)
    return get_plan(store, reference)


def add_action(
    store: Store,
    actor: str | None,
    plan_reference: str,
    *,
    title: str,
    owner: str,
    due_on: str,
) -> ImprovementAction:
    """Add one owned step to a draft or active plan."""
    checked_title = values.require_text(title, field="title", max_length=160)
    checked_owner = values.require_text(owner, field="owner", max_length=80)
    due = values.parse_date(due_on, field="due").isoformat()
    with store.mutation(actor) as who:
        plan = get_plan(store, plan_reference)
        if plan.status not in ("draft", "active"):
            raise ConflictError(
                f"plan {plan.reference} is {plan.status}; actions belong to a live plan",
                code="plan_not_live",
            )
        if due > plan.due_on:
            raise ConflictError(
                f"action due {due} falls after the plan due date {plan.due_on}",
                code="action_after_plan",
            )
        reference = records.new_reference(store, "improvement_actions", "ACT")
        store.insert_audited(
            who,
            "INSERT INTO improvement_actions(reference, plan_id, title, "
            "owner, due_on, created_by, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (reference, plan.id, checked_title, checked_owner, due),
            ("plan.action_add", "improvement_action", reference, plan.reference),
        )
    return get_action(store, reference)


def list_actions(
    store: Store, plan_reference: str, *, status: str | None = None
) -> list[ImprovementAction]:
    """One plan's actions in due order, optionally by status."""
    plan = get_plan(store, plan_reference)
    wanted = values.choice_or_none(status, ACTION_STATUSES, field="status")
    return store.query(
        _ACTION_SELECT + "WHERE a.plan_id = ? AND (? IS NULL OR a.status = ?) "
        "ORDER BY a.due_on, a.reference",
        (plan.id, wanted, wanted),
        _action_from_row,
    )


def transition_action(
    store: Store,
    actor: str | None,
    reference: str,
    target: str,
    *,
    evidence: str = "",
) -> ImprovementAction:
    """Move one action; done requires evidence of what changed."""
    wanted = values.require_choice(target, ACTION_STATUSES, field="status")
    checked_evidence = values.optional_text(evidence, field="evidence", max_length=500)
    if wanted == "done" and not checked_evidence:
        raise ConflictError(
            "closing an action done needs evidence of what changed",
            code="action_evidence_required",
        )
    with store.mutation(actor) as who:
        current = get_action(store, reference)
        require_transition(
            f"improvement action {current.reference}",
            current.status,
            wanted,
            _ACTION_TRANSITIONS,
        )
        if wanted in ("done", "cancelled"):
            store.execute(
                "UPDATE improvement_actions SET status = ?, evidence = ?, "
                "closed_by = ?, closed_at = ? WHERE id = ?",
                (wanted, checked_evidence, who, utc_now_iso(), current.id),
            )
        else:
            store.execute(
                "UPDATE improvement_actions SET status = ? WHERE id = ?",
                (wanted, current.id),
            )
        store.audit(
            who,
            f"plan.action_{wanted}",
            "improvement_action",
            current.reference,
            current.title,
        )
    return get_action(store, reference)


def overdue_plans(store: Store, on_date: str) -> values.Report:
    """Active plans and open actions past their due dates."""
    day = values.parse_date(on_date, field="on").isoformat()
    plans = store.fetchall(
        "SELECT reference, title, owner, due_on, target_measure "
        "FROM improvement_plans WHERE status = 'active' AND due_on < ? "
        "ORDER BY due_on, reference",
        (day,),
    )
    actions = store.fetchall(
        "SELECT a.reference AS reference, a.title AS title, a.owner AS owner, "
        "a.due_on AS due_on, p.reference AS plan FROM improvement_actions a "
        "JOIN improvement_plans p ON p.id = a.plan_id "
        "WHERE a.status IN ('open', 'in_progress') AND a.due_on < ? "
        "ORDER BY a.due_on, a.reference",
        (day,),
    )
    return {
        "on": day,
        "overdue_plans": [dict(row) for row in plans],
        "overdue_actions": [dict(row) for row in actions],
        "overdue_plan_count": len(plans),
        "overdue_action_count": len(actions),
    }
