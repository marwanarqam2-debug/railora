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

from railora import incidents, records, tickets
from railora.errors import ConflictError, StateError, Transitions, require_transition
from railora.store import Store, utc_now_iso
from railora.values import format_money, parse_date_range, percent_of, require_choice

# (minimum delay minutes, percent of net paid), checked in order.
COMPENSATION_LADDER: tuple[tuple[int, int], ...] = (
    (120, 100),
    (60, 50),
    (30, 25),
)
CLAIM_STATUSES = ("filed", "approved", "rejected", "paid")
_TRANSITIONS: Transitions = {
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
class CompensationClaim(records.Record):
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

    presentation_drop = ("amount_cents",)

    def presentation_extra(self) -> dict[str, object]:
        return {
            "amount": format_money(self.amount_cents),
            "amount_cents": self.amount_cents,
        }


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


def get_claim(store: Store, claim_id: int) -> CompensationClaim:
    row = store.fetchone(_CLAIM_SELECT + "WHERE c.id = ?", (claim_id,))
    row = records.require_found(
        row, f"compensation claim {claim_id} does not exist", "claim_not_found"
    )
    return _from_row(row)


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
        live = store.scalar_int(
            "SELECT COUNT(*) AS n FROM compensation_claims "
            "WHERE ticket_id = ? AND status <> 'rejected'",
            (ticket.id,),
            "n",
        )
        if live:
            raise ConflictError(
                f"ticket {ticket.reference} already has a live compensation claim",
                code="claim_already_filed",
            )
        amount = percent_of(ticket.net_paid_cents, percent)
        claim_id = store.insert_id(
            "INSERT INTO compensation_claims"
            "(incident_id, ticket_id, delay_min, percent, amount_cents, status, "
            "filed_by, filed_at) VALUES (?, ?, ?, ?, ?, 'filed', ?, ?)",
            (incident.id, ticket.id, incident.delay_min, percent, amount, who, utc_now_iso()),
        )
        _audit_claim(store, who, "file", claim_id, ticket.reference, amount)
    return get_claim(store, claim_id)


def transition_claim(
    store: Store, actor: str | None, claim_id: int, target: str, *, note: str = ""
) -> CompensationClaim:
    """Approve, reject or pay a claim, with second-person cash gates."""
    wanted = require_choice(target, CLAIM_STATUSES, field="status")
    with store.mutation(actor) as who:
        claim = get_claim(store, claim_id)
        require_transition(f"compensation claim {claim.id}", claim.status, wanted, _TRANSITIONS)
        if wanted == "approved":
            tickets.require_second_person(claim.amount_cents, who, claim.filed_by)
        if wanted == "paid" and claim.decided_by is not None:
            tickets.require_second_person(claim.amount_cents, who, claim.decided_by)
        if wanted in ("approved", "rejected"):
            store.execute(
                "UPDATE compensation_claims SET status = ?, decided_by = ?, "
                "decided_at = ?, decision_note = ? WHERE id = ?",
                (wanted, who, utc_now_iso(), note.strip(), claim.id),
            )
        else:
            store.execute(
                "UPDATE compensation_claims SET status = 'paid', paid_by = ?, "
                "paid_at = ? WHERE id = ?",
                (who, utc_now_iso(), claim.id),
            )
        _audit_claim(store, who, wanted, claim.id, claim.ticket_reference, claim.amount_cents)
    return get_claim(store, claim_id)


def list_claims(
    store: Store, *, incident_id: int | None = None, status: str | None = None
) -> list[CompensationClaim]:
    wanted = require_choice(status, CLAIM_STATUSES, field="status") if status else None
    if incident_id is not None:
        incidents.get_incident(store, incident_id)
    return store.query(
        _CLAIM_SELECT + "WHERE (? IS NULL OR c.incident_id = ?) "
        "AND (? IS NULL OR c.status = ?) ORDER BY c.id",
        (incident_id, incident_id, wanted, wanted),
        _from_row,
    )


def compensation_report(store: Store, from_date: str, to_date: str) -> dict[str, object]:
    """Claims by status over a range, attributed to the service date.

    Filed, approved and paid money are stated separately so the report
    shows exposure (filed), commitment (approved) and cash out (paid)
    without blending them into one misleading total.
    """
    start, end = parse_date_range(from_date, to_date, max_days=366)
    groups = store.query(
        "SELECT c.status AS status, COUNT(*) AS claims, "
        "COALESCE(SUM(c.amount_cents), 0) AS amount_cents "
        "FROM compensation_claims c "
        "JOIN incidents i ON i.id = c.incident_id "
        "JOIN services s ON s.id = i.service_id "
        "WHERE s.service_date BETWEEN ? AND ? "
        "GROUP BY c.status ORDER BY c.status",
        (start.isoformat(), end.isoformat()),
        records.dict_factory(
            "status", "claims", "amount_cents", int_fields=("claims", "amount_cents")
        ),
    )
    report = records.grouped_range_report(start, end, groups, ("claims", "amount_cents"))
    by_status = {str(group["status"]): records.as_int(group["amount_cents"]) for group in groups}
    report["exposure_cents"] = by_status.get("filed", 0)
    report["committed_cents"] = by_status.get("approved", 0)
    report["paid_cents"] = by_status.get("paid", 0)
    return report
