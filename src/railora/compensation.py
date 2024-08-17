"""Delay-compensation claims against incidents, per ticket.

Compensation follows a published ladder on the incident delay: thirty
minutes pays a quarter of what the passenger actually paid (ticket price
plus any class-change adjustment), an hour pays half, two hours pays in
full. The amount is computed at filing from the ticket and the incident
and then frozen on the claim, so a later class change or a corrected
delay never silently rewrites money already promised.

A claim moves filed -> approved -> paid, or filed -> rejected. Large
amounts need a second person twice over: the approver must differ from
whoever filed, and the payer from whoever approved -- the same
segregation of duties as large refunds, applied at both cash gates.
One live claim per ticket; a rejected claim may be refiled.
"""

from __future__ import annotations

from dataclasses import dataclass

from railora import incidents, records, ticket_changes, tickets, values
from railora.errors import ConflictError, StateError, Transitions
from railora.records import store_filter
from railora.store import Store, utc_now_iso
from railora.values import format_money, percent_of, require_choice

# (minimum delay minutes, percent of net paid), checked in order.
COMPENSATION_LADDER: tuple[tuple[int, int], ...] = (
    (120, 100),
    (60, 50),
    (30, 25),
)
CLAIM_STATUSES = ("filed", "approved", "rejected", "paid")
_CLAIM_TRANSITIONS: Transitions = {
    "filed": ("approved", "rejected"),
    "approved": ("paid",),
    "rejected": (),
    "paid": (),
}


def compensation_percent(delay_min: int) -> int:
    """Percent of net paid owed for a delay; zero below thirty minutes."""
    for threshold, percent in COMPENSATION_LADDER:
        if delay_min >= threshold:
            return percent
    return 0


@dataclass(frozen=True)
class CompensationClaim(records.AmountRecord):
    id: int
    incident_id: int
    ticket_reference: str
    service_code: str
    service_date: str
    delay_min: int
    percent: int
    amount_cents: int
    status: str
    filed_by: str
    filed_at: str
    decided_by: str | None
    decided_at: str | None
    decision_note: str
    paid_by: str | None
    paid_at: str | None


_CLAIM_SELECT = (
    "SELECT c.*, t.reference AS ticket_reference, s.code AS service_code, "
    "s.service_date AS service_date FROM compensation_claims c "
    "JOIN tickets t ON t.id = c.ticket_id "
    "JOIN incidents i ON i.id = c.incident_id "
    "JOIN services s ON s.id = i.service_id "
)

_from_row = records.row_factory(CompensationClaim)


def _audit_claim(
    store: Store, who: str, action: str, claim_id: int, reference: str, amount: int
) -> None:
    store.audit(
        who,
        f"compensation.{action}",
        "compensation_claim",
        str(claim_id),
        f"{reference} {format_money(amount)}",
    )


get_claim = records.key_getter(
    _CLAIM_SELECT + "WHERE c.id = ?", _from_row, "compensation claim", "claim_not_found"
)


def live_claim_count(store: Store, ticket_id: int) -> int:
    """Non-rejected claims against one ticket; one live claim at most."""
    return store.scalar_int(
        "SELECT COUNT(*) AS n FROM compensation_claims "
        "WHERE ticket_id = ? AND status <> 'rejected'",
        (ticket_id,),
        "n",
    )


def file_claim(
    store: Store, actor: str | None, incident_id: int, ticket_reference: str
) -> CompensationClaim:
    """File one ticket's claim against one incident on its own service."""
    with store.mutation(actor) as who:
        incident = incidents.get_incident(store, incident_id)
        ticket = tickets.get_ticket(store, ticket_reference)
        if (ticket.service_code, ticket.service_date) != (
            incident.service_code,
            incident.service_date,
        ):
            raise ConflictError(
                f"ticket {ticket.reference} is for {ticket.service_code} "
                f"{ticket.service_date}, not the incident service "
                f"{incident.service_code} {incident.service_date}",
                code="claim_wrong_service",
            )
        if ticket.status not in ("sold", "used"):
            raise StateError(
                f"ticket {ticket.reference} is {ticket.status}; no compensation",
                code="claim_ticket_not_travelled",
            )
        percent = compensation_percent(incident.delay_min)
        if not percent:
            raise ConflictError(
                f"delay of {incident.delay_min} minutes is below the "
                "30-minute compensation threshold",
                code="claim_below_threshold",
            )
        if live_claim_count(store, ticket.id):
            raise ConflictError(
                f"ticket {ticket.reference} already has a live compensation claim",
                code="claim_already_filed",
            )
        amount = percent_of(ticket.net_paid_cents, percent)
        claim_id = store.insert_id(
            "INSERT INTO compensation_claims"
            "(incident_id, ticket_id, delay_min, percent, amount_cents, status, "
            "filed_by, filed_at) VALUES (?, ?, ?, ?, ?, 'filed', ?, ?)",
            (
                incident.id,
                ticket.id,
                incident.delay_min,
                percent,
                amount,
                who,
                utc_now_iso(),
            ),
        )
        _audit_claim(store, who, "file", claim_id, ticket.reference, amount)
    return get_claim(store, claim_id)


def transition_claim(
    store: Store, actor: str | None, claim_id: int, target: str, *, note: str = ""
) -> CompensationClaim:
    """Approve, reject or pay a claim, with second-person cash gates."""
    wanted = require_choice(target, CLAIM_STATUSES, field="status")

    def guard(who: str, claim: CompensationClaim, move: str) -> None:
        if move == "approved":
            ticket_changes.second_person(claim.amount_cents, who, claim.filed_by)
        if move == "paid" and claim.decided_by is not None:
            ticket_changes.second_person(claim.amount_cents, who, claim.decided_by)

    def extra(who: str, _claim: CompensationClaim, move: str) -> dict[str, object]:
        if move in ("approved", "rejected"):
            return {
                "decided_by": who,
                "decided_at": utc_now_iso(),
                "decision_note": note.strip(),
            }
        return {"paid_by": who, "paid_at": utc_now_iso()}

    compensation_claim_spec = records.TransitionSpec(
        statuses=CLAIM_STATUSES,
        transitions=_CLAIM_TRANSITIONS,
        table="compensation_claims",
        label="compensation claim",
        action_prefix="compensation.{wanted}",
        entity="compensation_claim",
    )
    return compensation_claim_spec.move(
        store,
        actor,
        wanted,
        lambda: get_claim(store, claim_id),
        lambda row, _move: f"{row.ticket_reference} {format_money(row.amount_cents)}",
        guard,
        extra,
        entity_id=lambda row: str(row.id),
    )


list_claims = records.list_factory(
    _CLAIM_SELECT,
    _from_row,
    "c.id",
    (
        store_filter(
            "incident_id",
            "c.incident_id",
            lambda store, ref: (
                incidents.get_incident(store, int(ref)).id if ref else None
            ),
        ),
        records.choice_filter("status", "c.status", CLAIM_STATUSES, field="status"),
    ),
)


def compensation_report(store: Store, from_date: str, to_date: str) -> values.Report:
    """Claims by status over a range, attributed to the service date.

    Filed, approved and paid money are stated separately so the report
    shows exposure (filed), commitment (approved) and cash out (paid)
    without blending them into one misleading total.
    """
    claims_summary, groups = records.range_report(
        store,
        "SELECT c.status AS status, COUNT(*) AS claims, "
        "COALESCE(SUM(c.amount_cents), 0) AS amount_cents "
        "FROM compensation_claims c "
        "JOIN incidents i ON i.id = c.incident_id "
        "JOIN services s ON s.id = i.service_id "
        "WHERE s.service_date BETWEEN ? AND ? "
        "GROUP BY c.status ORDER BY c.status",
        from_date,
        to_date,
        "status",
        "claims",
        "amount_cents",
        int_fields=("claims", "amount_cents"),
        total_fields=("claims", "amount_cents"),
    )
    by_status = {
        str(group["status"]): records.as_int(group["amount_cents"]) for group in groups
    }
    claims_summary["exposure_cents"] = by_status.get("filed", 0)
    claims_summary["committed_cents"] = by_status.get("approved", 0)
    claims_summary["paid_cents"] = by_status.get("paid", 0)
    return claims_summary
