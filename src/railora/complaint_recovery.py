"""Service recovery: resolving, reopening and escalating complaints.

Split from :mod:`railora.complaints` at the recovery seam: intake,
triage and investigation notes stay there, while the money outcomes
-- refund capped at the ticket's recoverable remainder, a loyalty
voucher, delay compensation at the ladder amount creating the
approved claim -- plus reopening inside its window and SLA breach
escalation live here. Large payouts are segregated from both the
filer and the assignee, and a complaint resolved with money cannot
reopen, so a payout can never be quietly unwound and remade.
"""

from __future__ import annotations

from datetime import date

from railora import (
    compensation,
    complaints,
    incident_reviews,
    incidents,
    loyalty,
    loyalty_vouchers,
    ticket_changes,
    tickets,
    values,
)
from railora.errors import ConflictError, StateError
from railora.store import Store, utc_now_iso


def _refund_headroom(
    store: Store, complaint: complaints.Complaint
) -> tuple[tickets.Ticket, int]:
    if not complaint.ticket_reference:
        raise ConflictError(
            "a refund outcome needs a linked ticket", code="complaint_no_ticket"
        )
    ticket = tickets.get_ticket(store, complaint.ticket_reference)
    if ticket.status == "refunded":
        raise StateError(
            f"ticket {ticket.reference} was already refunded in full",
            code="complaint_ticket_refunded",
        )
    already = store.scalar_int(
        "SELECT COALESCE(SUM(outcome_amount_cents), 0) AS total FROM complaints "
        "WHERE ticket_reference = ? AND outcome = 'refund' AND id <> ?",
        (ticket.reference, complaint.id),
        "total",
    )
    return ticket, ticket.net_paid_cents - already


def _compensation_claim(
    store: Store, complaint: complaints.Complaint, who: str, amount_cents: int
) -> int:
    """Create the approved delay-compensation claim this outcome pays."""
    if complaint.incident_id is None or not complaint.ticket_reference:
        raise ConflictError(
            "a compensation outcome needs a linked incident and ticket",
            code="complaint_no_incident",
        )
    incident = incidents.get_incident(store, complaint.incident_id)
    ticket = tickets.get_ticket(store, complaint.ticket_reference)
    percent = compensation.compensation_percent(incident.delay_min)
    owed = values.percent_of(ticket.net_paid_cents, percent)
    if not percent or amount_cents != owed:
        raise ConflictError(
            f"the delay ladder owes {values.format_money(owed)} on this ticket, "
            f"not {values.format_money(amount_cents)}",
            code="complaint_compensation_amount",
        )
    if compensation.live_claim_count(store, ticket.id):
        raise ConflictError(
            f"ticket {ticket.reference} already has a live compensation claim",
            code="claim_already_filed",
        )
    return store.insert_id(
        "INSERT INTO compensation_claims(incident_id, ticket_id, delay_min, "
        "percent, amount_cents, status, filed_by, filed_at, decided_by, "
        "decided_at, decision_note) VALUES (?, ?, ?, ?, ?, 'approved', ?, ?, ?, ?, ?)",
        (
            incident.id,
            ticket.id,
            incident.delay_min,
            percent,
            owed,
            complaint.filed_by,
            utc_now_iso(),
            who,
            utc_now_iso(),
            f"service recovery for complaint {complaint.reference}",
        ),
    )


def resolve_complaint(
    store: Store,
    actor: str | None,
    reference: str,
    *,
    outcome: str,
    on_date: str,
    amount_cents: int = 0,
    note: str = "",
    root_cause_category: str | None = None,
    root_cause: str = "",
) -> complaints.Complaint:
    """Resolve with one outcome; money outcomes are capped and segregated."""
    wanted = values.require_choice(outcome, complaints.OUTCOMES, field="outcome")
    amount = values.require_int_range(
        amount_cents, field="amount_cents", minimum=0, maximum=10**9
    )
    outcome_note = values.note_text(note, max_length=1000)
    cause_text = values.optional_text(root_cause, field="root_cause", max_length=1000)
    resolved = values.parse_date(on_date, field="resolution date")
    with store.mutation(actor) as who:
        complaint = complaints.transition_target(store, reference, "resolved")
        complaints.day_not_before(resolved, complaint.filed_on, "resolution date")
        cause = None
        if root_cause_category:
            cause = values.require_choice(
                root_cause_category,
                incident_reviews.ROOT_CAUSE_CATEGORIES,
                field="root cause category",
            )
        if (
            complaint.category == "safety" or complaint.severity == "critical"
        ) and not cause:
            raise ConflictError(
                "safety and critical complaints need a root-cause tag",
                code="complaint_root_cause_required",
            )
        if wanted in ("apology", "explanation") and amount:
            raise ConflictError(
                f"an {wanted} outcome carries no payout",
                code="complaint_outcome_amount",
            )
        if wanted in ("refund", "voucher", "compensation") and not amount:
            raise ConflictError(
                f"a {wanted} outcome needs a positive amount",
                code="complaint_outcome_amount",
            )
        ticket_changes.second_person(amount, who, complaint.filed_by)
        if complaint.assigned_to:
            ticket_changes.second_person(amount, who, complaint.assigned_to)
        voucher_reference = None
        claim_id = None
        if wanted == "refund":
            ticket, headroom = _refund_headroom(store, complaint)
            if amount > headroom:
                raise ConflictError(
                    f"refund exceeds the {values.format_money(headroom)} still "
                    f"recoverable on ticket {ticket.reference}",
                    code="complaint_refund_exceeds_ticket",
                )
        elif wanted == "voucher":
            if not complaint.loyalty_member_code:
                raise ConflictError(
                    "a voucher outcome needs a linked loyalty member",
                    code="complaint_no_member",
                )
            member = loyalty.get_member(store, complaint.loyalty_member_code)
            if member.status != "active":
                raise StateError(
                    f"loyalty member {member.code} is suspended",
                    code="loyalty_member_suspended",
                )
            voucher = loyalty_vouchers.issue_voucher(
                store, member.id, value_cents=amount, issued_on=resolved
            )
            voucher_reference = voucher.reference
        elif wanted == "compensation":
            claim_id = _compensation_claim(store, complaint, who, amount)
        store.execute(
            "UPDATE complaints SET status = 'resolved', outcome = ?, "
            "outcome_amount_cents = ?, outcome_note = ?, voucher_reference = ?, "
            "compensation_claim_id = ?, resolved_on = ?, resolved_by = ?, "
            "root_cause_category = ?, root_cause = ?, "
            "first_responded_on = COALESCE(first_responded_on, ?) WHERE id = ?",
            (
                wanted,
                amount,
                outcome_note,
                voucher_reference,
                claim_id,
                resolved.isoformat(),
                who,
                cause,
                cause_text,
                resolved.isoformat(),
                complaint.id,
            ),
        )
        complaints.audit_complaint(
            store,
            who,
            "resolve",
            complaint,
            f"{wanted} {values.format_money(amount)}".strip(),
        )
    return complaints.get_complaint(store, reference)


def close_complaint(
    store: Store, actor: str | None, reference: str, *, on_date: str
) -> complaints.Complaint:
    closed = values.parse_date(on_date, field="close date")
    with store.mutation(actor) as who:
        complaint = complaints.transition_target(store, reference, "closed")
        if complaint.resolved_on and closed.isoformat() < complaint.resolved_on:
            raise ConflictError(
                "a complaint cannot close before it resolved",
                code="complaint_date_order",
            )
        store.execute(
            "UPDATE complaints SET status = 'closed' WHERE id = ?", (complaint.id,)
        )
        complaints.audit_complaint(store, who, "close", complaint, closed.isoformat())
    return complaints.get_complaint(store, reference)


def reopen_complaint(
    store: Store, actor: str | None, reference: str, *, on_date: str, reason: str
) -> complaints.Complaint:
    """Reopen inside the window; the resolution clock restarts."""
    why = values.require_text(reason, field="reason", max_length=1000)
    reopened = values.parse_date(on_date, field="reopen date")
    with store.mutation(actor) as who:
        complaint = complaints.transition_target(store, reference, "reopened")
        if complaint.outcome_amount_cents:
            raise StateError(
                "a complaint resolved with a payout cannot reopen; file a new one",
                code="complaint_reopen_paid",
            )
        resolved_on = values.parse_date(
            complaint.resolved_on or "", field="resolution date"
        )
        if (
            reopened < resolved_on
            or (reopened - resolved_on).days > complaints.REOPEN_WINDOW_DAYS
        ):
            raise ConflictError(
                f"complaints reopen within {complaints.REOPEN_WINDOW_DAYS} days of resolution "
                f"({complaint.resolved_on})",
                code="complaint_reopen_window",
            )
        _response_due, resolution_due = complaints.sla_due_dates(
            complaint.severity, reopened
        )
        store.execute(
            "UPDATE complaints SET status = 'reopened', outcome = NULL, "
            "outcome_amount_cents = 0, outcome_note = '', voucher_reference = NULL, "
            "compensation_claim_id = NULL, resolved_on = NULL, resolved_by = NULL, "
            "reopened_count = reopened_count + 1, reopened_on = ?, "
            "resolution_due_on = ?, escalation_level = 0, escalated_on = NULL "
            "WHERE id = ?",
            (reopened.isoformat(), resolution_due.isoformat(), complaint.id),
        )
        note_id = store.insert_id(
            "INSERT INTO complaint_notes(complaint_id, kind, author, note, "
            "noted_on, created_at) VALUES (?, 'investigation', ?, ?, ?, ?)",
            (
                complaint.id,
                who,
                f"reopened: {why}",
                reopened.isoformat(),
                utc_now_iso(),
            ),
        )
        _ = note_id
        complaints.audit_complaint(store, who, "reopen", complaint, why)
    return complaints.get_complaint(store, reference)


def _breaches(complaint: complaints.Complaint, on: date) -> tuple[bool, bool]:
    response_breach = (
        complaint.first_responded_on is None
        and on.isoformat() > complaint.first_response_due_on
    )
    resolution_breach = on.isoformat() > complaint.resolution_due_on
    return response_breach, resolution_breach


def _breach_entry(
    complaint: complaints.Complaint, breaches: tuple[bool, bool]
) -> values.Report:
    """The identity-and-breach shape escalation and the SLA board share."""
    return {
        "reference": complaint.reference,
        "severity": complaint.severity,
        "assigned_to": complaint.assigned_to,
        "first_response_breached": breaches[0],
        "resolution_breached": breaches[1],
    }


def escalate_overdue(store: Store, actor: str | None, *, on_date: str) -> values.Report:
    """Escalate open complaints past a clock, one level per day to the cap."""
    on = values.parse_date(on_date, field="escalation date")
    escalated: list[values.Report] = []
    with store.mutation(actor) as who:
        for complaint in complaints.list_complaints(store):
            if complaint.status not in complaints.OPEN_STATUSES:
                continue
            response_breach, resolution_breach = _breaches(complaint, on)
            if not (response_breach or resolution_breach):
                continue
            if complaint.escalation_level >= complaints.MAX_ESCALATION_LEVEL:
                continue
            if (
                complaint.escalated_on is not None
                and complaint.escalated_on >= on.isoformat()
            ):
                continue
            level = complaint.escalation_level + 1
            store.execute(
                "UPDATE complaints SET escalation_level = ?, escalated_on = ? WHERE id = ?",
                (level, on.isoformat(), complaint.id),
            )
            complaints.audit_complaint(
                store, who, "escalate", complaint, f"level {level}"
            )
            entry = _breach_entry(complaint, (response_breach, resolution_breach))
            entry["escalation_level"] = level
            escalated.append(entry)
    return {
        "on_date": on.isoformat(),
        "escalated": escalated,
        "partial": bool(escalated),
    }


def sla_board(store: Store, *, on_date: str) -> values.Report:
    """Open complaints against their clocks, worst breach first."""
    on = values.parse_date(on_date, field="board date")
    board_entries: list[values.Report] = []
    for complaint in complaints.list_complaints(store):
        if complaint.status not in complaints.OPEN_STATUSES:
            continue
        response_breach, resolution_breach = _breaches(complaint, on)
        board_entry = _breach_entry(complaint, (response_breach, resolution_breach))
        board_entry.update(
            status=complaint.status,
            category=complaint.category,
            first_response_due_on=complaint.first_response_due_on,
            resolution_due_on=complaint.resolution_due_on,
            days_overdue=max(
                0, (on - date.fromisoformat(complaint.resolution_due_on)).days
            ),
            escalation_level=complaint.escalation_level,
        )
        board_entries.append(board_entry)
    board_entries.sort(
        key=lambda entry: (-int(str(entry["days_overdue"])), str(entry["reference"]))
    )
    breached = sum(
        1
        for entry in board_entries
        if entry["first_response_breached"] or entry["resolution_breached"]
    )
    return {
        "on_date": on.isoformat(),
        "open": len(board_entries),
        "breached": breached,
        "complaints": board_entries,
        "partial": bool(breached),
    }
