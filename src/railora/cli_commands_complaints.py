"""Complaint dispatch: filing, investigation and recovery handlers.

Split from :mod:`railora.cli_commands_operations` at the complaint
seam, following the asset, depot and signal dispatch splits.
Handlers remain one expression each -- translation only.
"""

from __future__ import annotations

from railora import complaint_notes, complaint_recovery, complaint_reports, complaints
from railora.cli_handlers import (
    Handler,
    call,
    category_kwargs,
    dicts,
    listed_kwargs,
    presented,
)
from railora.values import parse_money_cents


def _dated_reference(fn: object) -> Handler:
    """Handler for complaint leaves taking a reference and an --on date."""
    return lambda a, s: fn(s, a.actor, a.reference, on_date=a.on_date).to_dict()  # type: ignore[operator]


COMPLAINT_COMMANDS: dict[str, Handler] = {
    "file": lambda a, s: complaints.file_complaint(
        s,
        a.actor,
        channel=a.channel,
        complainant_name=a.name,
        **category_kwargs(a),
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
    "show": call(complaint_notes.complaint_detail, "reference"),
    "notes": lambda a, s: dicts(complaint_notes.list_notes(s, a.reference)),
    "list": listed_kwargs(
        complaints.list_complaints,
        status=None,
        category=None,
        station_code="station",
        assigned_to="assignee",
        severity=None,
    ),
    "triage": presented(
        complaints.triage_complaint,
        "actor",
        "reference",
        assigned_to="assign",
        on_date=None,
        severity=None,
    ),
    "investigate": _dated_reference(complaints.investigate_complaint),
    "note": presented(
        complaint_notes.add_note,
        "actor",
        "reference",
        note=None,
        on_date=None,
        kind=None,
    ),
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
    "reopen": presented(
        complaint_recovery.reopen_complaint,
        "actor",
        "reference",
        on_date=None,
        reason=None,
    ),
    "escalate": call(complaint_recovery.escalate_overdue, "actor", on_date=None),
    "sla": call(complaint_recovery.sla_board, on_date=None),
    "report": call(complaint_reports.complaints_report, "from_date", "to_date"),
}
