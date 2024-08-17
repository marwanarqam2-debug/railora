"""Complaint investigation notes, split from :mod:`railora.complaints`.

Intake, triage and the SLA clocks live with the complaint record;
the append-only note trail -- investigation, internal and the
response note that stamps first response -- is its own concern, read
back as the complaint detail view.
"""

from __future__ import annotations

from dataclasses import dataclass

from railora import complaints, records, values
from railora.errors import StateError
from railora.store import Store, utc_now_iso

NOTE_KINDS = ("investigation", "response", "internal")


@dataclass(frozen=True)
class ComplaintNote(records.Record):
    id: int
    complaint_reference: str
    kind: str
    author: str
    note: str
    noted_on: str


_note_from_row = records.row_factory(ComplaintNote)
_NOTE_SELECT = (
    "SELECT n.id, c.reference AS complaint_reference, n.kind, n.author, "
    "n.note, n.noted_on FROM complaint_notes n "
    "JOIN complaints c ON c.id = n.complaint_id "
)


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
        noted_complaint = complaints.get_complaint(store, reference)
        if noted_complaint.status in ("resolved", "closed"):
            raise StateError(
                f"complaint {noted_complaint.reference} is "
                f"{noted_complaint.status}; reopen it first",
                code="complaint_not_open",
            )
        complaints.day_not_before(noted, noted_complaint.filed_on, "note date")
        note_id = store.insert_id(
            "INSERT INTO complaint_notes(complaint_id, kind, author, note, "
            "noted_on, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (
                noted_complaint.id,
                note_kind,
                who,
                text,
                noted.isoformat(),
                utc_now_iso(),
            ),
        )
        if note_kind == "response" and noted_complaint.first_responded_on is None:
            store.execute(
                "UPDATE complaints SET first_responded_on = ? WHERE id = ?",
                (noted.isoformat(), noted_complaint.id),
            )
        complaints.audit_complaint(store, who, "note", noted_complaint, note_kind)
    note_row = store.fetchone(_NOTE_SELECT + "WHERE n.id = ?", (note_id,))
    return _note_from_row(records.require_row(note_row, "noted_complaint note"))


def list_notes(store: Store, reference: str) -> list[ComplaintNote]:
    parent = complaints.get_complaint(store, reference)
    return store.query(
        _NOTE_SELECT + "WHERE n.complaint_id = ? ORDER BY n.id",
        (parent.id,),
        _note_from_row,
    )


def complaint_detail(store: Store, reference: str) -> values.Report:
    shown = complaints.get_complaint(store, reference)
    return {
        **shown.to_dict(),
        "notes": [note.to_dict() for note in list_notes(store, reference)],
    }
