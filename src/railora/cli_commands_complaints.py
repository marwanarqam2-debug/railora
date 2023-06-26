"""Complaint dispatch: filing, investigation and recovery handlers.

Split from :mod:`railora.cli_commands_operations` at the complaint
seam, following the asset, depot and signal dispatch splits.
Handlers remain one expression each -- translation only.
"""

from __future__ import annotations

from railora import complaint_notes, complaint_recovery, complaint_reports, complaints
from railora.cli_handlers import Handler, dicts, listed
from railora.values import parse_money_cents


def _dated_reference(fn: object) -> Handler:
    """Handler for complaint leaves taking a reference and an --on date."""
    return lambda a, s: fn(s, a.actor, a.reference, on_date=a.on_date).to_dict()  # type: ignore[operator]


COMPLAINT_COMMANDS: dict[str, Handler] = {
    "file": lambda a, s: complaints.file_complaint(
        s,
        a.actor,
        channel=a.channel,
        category=a.category,
        severity=a.severity,
        complainant_name=a.name,
        complainant_contact=a.contact,
        summary=a.summary,
        filed_on=a.on_date,
        detail=a.detail or "",
        ticket_reference=a.ticket,
        service_code=a.service,
        service_date=a.date,
        station_code=a.station,
        incident_id=a.incident,
        loyalty_member_code=a.member,
    ).to_dict(),
    "show": lambda a, s: complaint_notes.complaint_detail(s, a.reference),
    "notes": lambda a, s: dicts(complaint_notes.list_notes(s, a.reference)),
    "list": listed(
        lambda a, s: complaints.list_complaints(
            s,
            status=a.status,
            category=a.category,
            station_code=a.station,
            assigned_to=a.assignee,
            severity=a.severity,
        )
    ),
    "triage": lambda a, s: complaints.triage_complaint(
        s, a.actor, a.reference, assigned_to=a.assign, on_date=a.on_date, severity=a.severity
    ).to_dict(),
    "investigate": _dated_reference(complaints.investigate_complaint),
    "note": lambda a, s: complaint_notes.add_note(
        s, a.actor, a.reference, note=a.note, on_date=a.on_date, kind=a.kind
    ).to_dict(),
    "resolve": lambda a, s: complaint_recovery.resolve_complaint(
        s,
        a.actor,
        a.reference,
        outcome=a.outcome,
        on_date=a.on_date,
        amount_cents=parse_money_cents(a.amount, field="amount"),
        note=a.note or "",
        root_cause_category=a.root_cause_category,
        root_cause=a.root_cause or "",
    ).to_dict(),
    "close": _dated_reference(complaint_recovery.close_complaint),
    "reopen": lambda a, s: complaint_recovery.reopen_complaint(
        s, a.actor, a.reference, on_date=a.on_date, reason=a.reason
    ).to_dict(),
    "escalate": lambda a, s: complaint_recovery.escalate_overdue(s, a.actor, on_date=a.on_date),
    "sla": lambda a, s: complaint_recovery.sla_board(s, on_date=a.on_date),
    "report": lambda a, s: complaint_reports.complaints_report(s, a.from_date, a.to_date),
}
