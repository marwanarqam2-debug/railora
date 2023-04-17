"""Customer complaints and service recovery.

A complaint arrives through a channel, about a category, linked to a ticket, a dated
service, a station or an incident (a ticket or incident link fixes the service, and a
contradicting service is refused rather than silently preferred). Severity sets two SLA
clocks at intake -- first response and resolution, in days -- and triage may tighten
them by raising severity, never loosen them by lowering it. Investigation notes are
append-only; a response note stamps the first response. Open complaints past a clock
escalate one level a day, to a cap, so breach is a managed state rather than a surprise.

Resolution (in :mod:`railora.complaint_recovery`) is one outcome: apology or explanation
(no money), a refund capped at what the linked ticket actually paid less complaint
refunds already made against it, a loyalty voucher minted through
:mod:`railora.loyalty_vouchers`, or delay compensation at exactly the published ladder
amount, which creates the approved claim the incident claim commands then pay. Large
payouts need a resolver who is neither the filer nor the assignee. Safety complaints and
critical ones must carry a root-cause tag from the incident-review vocabulary, so they
feed the same recurrence picture. A resolved complaint may reopen inside a stated
window; reopening restarts the resolution clock and clears the outcome, but the notes
and the count stay.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import ClassVar

from railora import incidents, loyalty, network, records, tickets, timetable, values
from railora.errors import ConflictError, StateError, Transitions, require_transition
from railora.records import get_by_reference
from railora.store import Store, utc_now_iso

CHANNELS = ("station", "phone", "email", "online", "onboard", "letter")
CATEGORIES = (
    "delay",
    "cancellation",
    "crowding",
    "cleanliness",
    "staff",
    "accessibility",
    "ticketing",
    "facilities",
    "safety",
    "other",
)
SEVERITIES = ("low", "standard", "high", "critical")
STATUSES = ("received", "triaged", "investigating", "resolved", "closed", "reopened")
OUTCOMES = ("apology", "explanation", "refund", "voucher", "compensation")
NOTE_KINDS = ("investigation", "response", "internal")
OPEN_STATUSES = ("received", "triaged", "investigating", "reopened")
# severity -> (first-response days, resolution days) from filing.
SLA_DAYS: dict[str, tuple[int, int]] = {
    "critical": (1, 3),
    "high": (1, 7),
    "standard": (3, 14),
    "low": (5, 28),
}
REOPEN_WINDOW_DAYS = 28
MAX_ESCALATION_LEVEL = 3
TRANSITIONS: Transitions = {
    "received": ("triaged",),
    "triaged": ("investigating", "resolved"),
    "investigating": ("resolved",),
    "resolved": ("closed", "reopened"),
    "closed": ("reopened",),
    "reopened": ("triaged", "investigating", "resolved"),
}


def sla_due_dates(severity: str, filed_on: date) -> tuple[date, date]:
    """First-response and resolution due dates for a severity."""
    response_days, resolution_days = SLA_DAYS[severity]
    return filed_on + timedelta(days=response_days), filed_on + timedelta(days=resolution_days)


@dataclass(frozen=True)
class Complaint(records.Record):
    id: int
    reference: str
    channel: str
    category: str
    severity: str
    status: str
    complainant_name: str
    complainant_contact: str
    loyalty_member_code: str | None
    ticket_reference: str | None
    service_code: str | None
    service_date: str | None
    station_code: str | None
    incident_id: int | None
    summary: str
    detail: str
    filed_on: str
    filed_by: str
    assigned_to: str | None
    triaged_on: str | None
    first_response_due_on: str
    resolution_due_on: str
    first_responded_on: str | None
    escalation_level: int
    escalated_on: str | None
    outcome: str | None
    outcome_amount_cents: int
    outcome_note: str
    voucher_reference: str | None
    compensation_claim_id: int | None
    resolved_on: str | None
    resolved_by: str | None
    reopened_count: int
    reopened_on: str | None
    root_cause_category: str | None
    root_cause: str

    presentation_drop: ClassVar[tuple[str, ...]] = ("id",)

    def presentation_extra(self) -> dict[str, object]:
        return {"outcome_amount": values.format_money(self.outcome_amount_cents)}


@dataclass(frozen=True)
class ComplaintNote(records.Record):
    id: int
    complaint_reference: str
    kind: str
    author: str
    note: str
    noted_on: str


_from_row = records.row_factory(Complaint)
_note_from_row = records.row_factory(ComplaintNote)
_NOTE_SELECT = (
    "SELECT n.id, c.reference AS complaint_reference, n.kind, n.author, "
    "n.note, n.noted_on FROM complaint_notes n "
    "JOIN complaints c ON c.id = n.complaint_id "
)


def get_complaint(store: Store, reference: str) -> Complaint:
    return get_by_reference(
        store, "SELECT * FROM complaints WHERE reference = ?", reference, _from_row, "complaint"
    )


def transition_target(store: Store, reference: str, target: str) -> Complaint:
    """The complaint, once its state machine allows the move to target."""
    candidate = get_complaint(store, reference)
    require_transition(f"complaint {candidate.reference}", candidate.status, target, TRANSITIONS)
    return candidate


def audit_complaint(store: Store, who: str, action: str, complaint: Complaint, detail: str) -> None:
    store.audit(who, f"complaint.{action}", "complaint", complaint.reference, detail)


def day_not_before(day: date, floor: str, field: str) -> str:
    if day.isoformat() < floor:
        raise ConflictError(f"{field} {day} predates filing {floor}", code="complaint_date_order")
    return day.isoformat()


def file_complaint(
    store: Store,
    actor: str | None,
    *,
    channel: str,
    category: str,
    severity: str,
    complainant_name: str,
    complainant_contact: str,
    summary: str,
    filed_on: str,
    detail: str = "",
    ticket_reference: str | None = None,
    service_code: str | None = None,
    service_date: str | None = None,
    station_code: str | None = None,
    incident_id: int | None = None,
    loyalty_member_code: str | None = None,
) -> Complaint:
    """Take one complaint in, linked and clocked by its severity."""
    via = values.require_choice(channel, CHANNELS, field="channel")
    about = values.require_choice(category, CATEGORIES, field="category")
    level = values.require_choice(severity, SEVERITIES, field="severity")
    name = values.require_passenger_name(complainant_name)
    contact = values.require_text(complainant_contact, field="contact", max_length=200)
    headline = values.require_text(summary, field="summary", max_length=200)
    body = values.optional_text(detail, field="detail", max_length=2000)
    filed = values.parse_date(filed_on, field="filed date")
    if bool(service_code) != bool(service_date):
        raise ConflictError(
            "a linked service needs both its code and its date", code="complaint_service_pair"
        )
    with store.mutation(actor) as who:
        linked_service = (service_code, service_date)
        ticket_ref = None
        if ticket_reference:
            ticket = tickets.get_ticket(store, ticket_reference)
            ticket_ref = ticket.reference
            if service_code and linked_service != (ticket.service_code, ticket.service_date):
                raise ConflictError(
                    f"ticket {ticket.reference} is for {ticket.service_code} "
                    f"{ticket.service_date}, not {service_code} {service_date}",
                    code="complaint_link_mismatch",
                )
            linked_service = (ticket.service_code, ticket.service_date)
        if incident_id is not None:
            incident = incidents.get_incident(store, incident_id)
            if linked_service[0] and linked_service != (
                incident.service_code,
                incident.service_date,
            ):
                raise ConflictError(
                    f"incident {incident.id} is on {incident.service_code} "
                    f"{incident.service_date}, not {linked_service[0]} {linked_service[1]}",
                    code="complaint_link_mismatch",
                )
            linked_service = (incident.service_code, incident.service_date)
        if linked_service[0] and linked_service[1]:
            timetable.get_service(store, linked_service[0], linked_service[1])
        linked_station = network.station_code_or_none(store, station_code)
        if not (ticket_ref or linked_service[0] or linked_station or incident_id is not None):
            raise ConflictError(
                "a complaint must link a ticket, service, station or incident",
                code="complaint_unlinked",
            )
        member_code = (
            loyalty.get_member(store, loyalty_member_code).code if loyalty_member_code else None
        )
        duplicate = store.scalar_int(
            "SELECT COUNT(*) AS n FROM complaints WHERE complainant_contact = ? "
            "AND category = ? AND ticket_reference IS ? AND status IN "
            "('received', 'triaged', 'investigating', 'reopened')",
            (contact, about, ticket_ref),
            "n",
        )
        if duplicate and ticket_ref:
            raise ConflictError(
                f"{contact} already has an open {about} complaint on {ticket_ref}",
                code="complaint_duplicate",
            )
        response_due, resolution_due = sla_due_dates(level, filed)
        reference = records.new_reference(store, "complaints", "CMP")
        store.insert_id(
            "INSERT INTO complaints(reference, channel, category, severity, "
            "complainant_name, complainant_contact, loyalty_member_code, "
            "ticket_reference, service_code, service_date, station_code, "
            "incident_id, summary, detail, filed_on, filed_by, "
            "first_response_due_on, resolution_due_on, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                reference,
                via,
                about,
                level,
                name,
                contact,
                member_code,
                ticket_ref,
                linked_service[0],
                linked_service[1],
                linked_station,
                incident_id,
                headline,
                body,
                filed.isoformat(),
                who,
                response_due.isoformat(),
                resolution_due.isoformat(),
                utc_now_iso(),
            ),
        )
        filed_complaint = get_complaint(store, reference)
        audit_complaint(store, who, "file", filed_complaint, f"{about}/{level} via {via}")
    return filed_complaint


def list_complaints(
    store: Store,
    *,
    status: str | None = None,
    category: str | None = None,
    station_code: str | None = None,
    assigned_to: str | None = None,
    severity: str | None = None,
) -> list[Complaint]:
    wanted_status = values.choice_or_none(status, STATUSES, field="status")
    wanted_category = values.choice_or_none(category, CATEGORIES, field="category")
    wanted_severity = values.choice_or_none(severity, SEVERITIES, field="severity")
    station_filter = network.station_code_or_none(store, station_code)
    return store.query(
        "SELECT * FROM complaints WHERE (? IS NULL OR status = ?) "
        "AND (? IS NULL OR category = ?) AND (? IS NULL OR station_code = ?) "
        "AND (? IS NULL OR assigned_to = ?) AND (? IS NULL OR severity = ?) "
        "ORDER BY resolution_due_on, reference",
        (
            wanted_status,
            wanted_status,
            wanted_category,
            wanted_category,
            station_filter,
            station_filter,
            assigned_to,
            assigned_to,
            wanted_severity,
            wanted_severity,
        ),
        _from_row,
    )


def triage_complaint(
    store: Store,
    actor: str | None,
    reference: str,
    *,
    assigned_to: str,
    on_date: str,
    severity: str | None = None,
) -> Complaint:
    """Assign an owner; raising severity tightens both SLA clocks."""
    owner = values.require_text(assigned_to, field="assigned_to", max_length=120)
    triaged = values.parse_date(on_date, field="triage date")
    with store.mutation(actor) as who:
        complaint = transition_target(store, reference, "triaged")
        day_not_before(triaged, complaint.filed_on, "triage date")
        level = complaint.severity
        if severity:
            raised = values.require_choice(severity, SEVERITIES, field="severity")
            if SEVERITIES.index(raised) < SEVERITIES.index(level):
                raise ConflictError(
                    "triage may raise severity, never lower it", code="complaint_severity_lowered"
                )
            level = raised
        filed = values.parse_date(complaint.filed_on, field="filed date")
        tightened_response, tightened_resolution = sla_due_dates(level, filed)
        store.execute(
            "UPDATE complaints SET status = 'triaged', assigned_to = ?, "
            "triaged_on = ?, severity = ?, first_response_due_on = ?, "
            "resolution_due_on = ? WHERE id = ?",
            (
                owner,
                triaged.isoformat(),
                level,
                min(tightened_response.isoformat(), complaint.first_response_due_on),
                min(tightened_resolution.isoformat(), complaint.resolution_due_on),
                complaint.id,
            ),
        )
        audit_complaint(store, who, "triage", complaint, f"assigned to {owner} at {level}")
    return get_complaint(store, reference)


def investigate_complaint(
    store: Store, actor: str | None, reference: str, *, on_date: str
) -> Complaint:
    started = values.parse_date(on_date, field="investigation date")
    with store.mutation(actor) as who:
        complaint = transition_target(store, reference, "investigating")
        day_not_before(started, complaint.filed_on, "investigation date")
        store.execute(
            "UPDATE complaints SET status = 'investigating' WHERE id = ?", (complaint.id,)
        )
        audit_complaint(store, who, "investigate", complaint, started.isoformat())
    return get_complaint(store, reference)


def add_note(
    store: Store,
    actor: str | None,
    reference: str,
    *,
    note: str,
    on_date: str,
    kind: str = "investigation",
) -> ComplaintNote:
    """Append a note; a response note stamps the first response."""
    note_kind = values.require_choice(kind, NOTE_KINDS, field="kind")
    text = values.require_text(note, field="note", max_length=2000)
    noted = values.parse_date(on_date, field="note date")
    with store.mutation(actor) as who:
        noted_complaint = get_complaint(store, reference)
        if noted_complaint.status in ("resolved", "closed"):
            raise StateError(
                f"complaint {noted_complaint.reference} is "
                f"{noted_complaint.status}; reopen it first",
                code="complaint_not_open",
            )
        day_not_before(noted, noted_complaint.filed_on, "note date")
        note_id = store.insert_id(
            "INSERT INTO complaint_notes(complaint_id, kind, author, note, "
            "noted_on, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (noted_complaint.id, note_kind, who, text, noted.isoformat(), utc_now_iso()),
        )
        if note_kind == "response" and noted_complaint.first_responded_on is None:
            store.execute(
                "UPDATE complaints SET first_responded_on = ? WHERE id = ?",
                (noted.isoformat(), noted_complaint.id),
            )
        audit_complaint(store, who, "note", noted_complaint, note_kind)
    row = store.fetchone(_NOTE_SELECT + "WHERE n.id = ?", (note_id,))
    return _note_from_row(records.require_row(row, "noted_complaint note"))


def list_notes(store: Store, reference: str) -> list[ComplaintNote]:
    parent = get_complaint(store, reference)
    return store.query(
        _NOTE_SELECT + "WHERE n.complaint_id = ? ORDER BY n.id", (parent.id,), _note_from_row
    )


def complaint_detail(store: Store, reference: str) -> dict[str, object]:
    shown = get_complaint(store, reference)
    return {
        **shown.to_dict(),
        "notes": [note.to_dict() for note in list_notes(store, reference)],
    }
