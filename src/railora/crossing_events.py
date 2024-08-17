"""Crossing events: misuse, near misses and kit failures.

What happens at a crossing is recorded against it with a severity
floor -- a collision is always critical, a barrier failure or a near
miss at least major -- because the risk assessment and the closure
case are only as honest as the event history under them. A kit
failure must name kit the crossing actually has, must state the
degraded working that covers the road meanwhile (attendant, temporary
lights, a speed restriction), and puts the crossing into degraded
status until the failure is cleared and normal working is explicitly
restored. An event may link to the incident it caused, so delay
attribution and crossing safety read the same record.
"""

from __future__ import annotations

from dataclasses import dataclass

from railora import crossings, incidents, records, values
from railora.errors import ConflictError, StateError, ValidationError
from railora.store import Store, utc_now_iso

EVENT_KINDS = (
    "misuse",
    "near_miss",
    "collision",
    "barrier_failure",
    "light_failure",
    "bell_failure",
    "obstruction",
)
EVENT_SEVERITIES = ("minor", "major", "critical")
EVENT_STATUSES = ("open", "cleared")
KIT_FAILURES = ("barrier_failure", "light_failure", "bell_failure")
_SEVERITY_FLOOR = {
    "collision": "critical",
    "near_miss": "major",
    "barrier_failure": "major",
}
_KIT_FOR_FAILURE = {
    "barrier_failure": "barriers",
    "light_failure": "lights",
    "bell_failure": "bells",
}


@dataclass(frozen=True)
class CrossingEvent(records.Record):
    id: int
    reference: str
    crossing_code: str
    kind: str
    severity: str
    occurred_on: str
    occurred_min: int
    description: str
    incident_id: int | None
    degraded_working: str
    status: str
    cleared_on: str | None
    cleared_min: int | None
    cleared_by: str | None
    clearance_note: str
    created_by: str

    def presentation_extra(self) -> values.Report:
        entry: values.Report = {"occurred_at": values.format_clock(self.occurred_min)}
        if self.cleared_on is not None and self.cleared_min is not None:
            entry["cleared_at"] = values.format_clock(self.cleared_min)
            entry["open_minutes"] = values.moment(
                self.cleared_on, self.cleared_min
            ) - values.moment(self.occurred_on, self.occurred_min)
        return entry


_EVENT_SELECT = "SELECT * FROM crossing_events "
_event_from_row = records.row_factory(CrossingEvent)

get_event = records.reference_getter(
    _EVENT_SELECT + "WHERE reference = ?", _event_from_row, "crossing event"
)


def _check_severity(kind: str, severity: str) -> str:
    """The stated severity, refused below the kind's floor."""
    chosen = values.require_choice(severity, EVENT_SEVERITIES, field="severity")
    floor = _SEVERITY_FLOOR.get(kind)
    if floor and EVENT_SEVERITIES.index(chosen) < EVENT_SEVERITIES.index(floor):
        raise ValidationError(
            f"a {kind} is at least {floor}, not {chosen}",
            code="crossing_event_severity",
        )
    return chosen


def record_event(
    store: Store,
    actor: str | None,
    crossing_code: str,
    *,
    kind: str,
    severity: str,
    occurred_on: str,
    occurred_min: int,
    description: str,
    incident_id: int | None = None,
    degraded_working: str = "",
) -> CrossingEvent:
    """Record one event; a kit failure degrades the crossing at once."""
    event_kind = values.require_choice(kind, EVENT_KINDS, field="event kind")
    chosen_severity = _check_severity(event_kind, severity)
    occurred_day = values.parse_date(occurred_on, field="occurred_on")
    minute = values.int_range(occurred_min, "occurred_min", 0, 1439)
    text = values.require_text(description, field="description", max_length=500)
    cover = values.optional_text(
        degraded_working, field="degraded_working", max_length=500
    )
    if event_kind in KIT_FAILURES and not cover:
        raise ValidationError(
            f"a {event_kind} must state the degraded working covering the road meanwhile",
            code="crossing_degraded_working",
        )
    with store.mutation(actor) as who:
        crossing = crossings.live_crossing(store, crossing_code, "given new events")
        if occurred_day.isoformat() < crossing.installed_on:
            raise ValidationError(
                f"crossing {crossing.code} was installed on {crossing.installed_on}",
                code="crossing_event_before_install",
            )
        kit = _KIT_FOR_FAILURE.get(event_kind)
        if kit is not None and not getattr(crossing, kit):
            raise ConflictError(
                f"crossing {crossing.code} has no {kit} to fail "
                f"(protection: {crossing.protection})",
                code="crossing_kit_absent",
            )
        linked_incident = None
        if incident_id is not None:
            linked_incident = incidents.get_incident(store, incident_id).id
        reference = records.new_reference(store, "crossing_events", "CX")
        store.execute(
            "INSERT INTO crossing_events(reference, crossing_code, kind, severity, "
            "occurred_on, occurred_min, description, incident_id, degraded_working, "
            "status, created_by, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'open', ?, ?)",
            (
                reference,
                crossing.code,
                event_kind,
                chosen_severity,
                occurred_day.isoformat(),
                minute,
                text,
                linked_incident,
                cover,
                who,
                utc_now_iso(),
            ),
        )
        if event_kind in KIT_FAILURES and crossing.status == "active":
            store.execute(
                "UPDATE level_crossings SET status = 'degraded' WHERE code = ?",
                (crossing.code,),
            )
        store.audit(
            who,
            "crossing.event",
            "level_crossing",
            crossing.code,
            f"{event_kind} {reference}",
        )
    return get_event(store, reference)


def clear_event(
    store: Store,
    actor: str | None,
    reference: str,
    *,
    cleared_on: str,
    cleared_min: int,
    note: str = "",
) -> CrossingEvent:
    """Clear one open event, timed after it occurred, with a note."""
    cleared_day = values.parse_date(cleared_on, field="cleared_on")
    minute = values.int_range(cleared_min, "cleared_min", 0, 1439)
    clearance = values.optional_text(note, field="note", max_length=500)
    with store.mutation(actor) as who:
        event = get_event(store, reference)
        if event.status == "cleared":
            raise StateError(
                f"event {event.reference} is already cleared",
                code="crossing_event_cleared",
            )
        if values.moment(cleared_day.isoformat(), minute) < values.moment(
            event.occurred_on, event.occurred_min
        ):
            raise ValidationError(
                "an event cannot clear before it occurred",
                code="crossing_event_clearance_time",
            )
        store.execute(
            "UPDATE crossing_events SET status = 'cleared', cleared_on = ?, "
            "cleared_min = ?, cleared_by = ?, clearance_note = ? WHERE reference = ?",
            (cleared_day.isoformat(), minute, who, clearance, event.reference),
        )
        store.audit(
            who,
            "crossing.event_clear",
            "level_crossing",
            event.crossing_code,
            event.reference,
        )
    return get_event(store, reference)


def list_events(
    store: Store,
    *,
    event_crossing: str | None = None,
    event_kind: str | None = None,
    event_status: str | None = None,
    event_severity: str | None = None,
) -> list[CrossingEvent]:
    """Crossing events, open and severe first, optionally filtered."""
    filters = (
        crossings.crossing_code_or_none(store, event_crossing),
        values.choice_or_none(event_kind, EVENT_KINDS, field="event kind"),
        values.choice_or_none(event_status, EVENT_STATUSES, field="status"),
        values.choice_or_none(event_severity, EVENT_SEVERITIES, field="severity"),
    )
    event_listing = records.filtered_list
    return event_listing(
        store,
        _EVENT_SELECT,
        ("crossing_code", "kind", "status", "severity"),
        filters,
        "CASE status WHEN 'open' THEN 0 ELSE 1 END, "
        "CASE severity WHEN 'critical' THEN 0 WHEN 'major' THEN 1 ELSE 2 END, "
        "occurred_on DESC, occurred_min DESC, id DESC",
        _event_from_row,
    )


def crossing_history(store: Store, crossing_code: str) -> values.Report:
    """One crossing with its events, assessments and proposals together."""
    subject = crossings.get_crossing(store, crossing_code)
    events = list_events(store, event_crossing=subject.code)
    assessments = records.dict_rows(
        store,
        "SELECT reference, assessed_on, assessor, risk_score, risk_band, "
        "recommendation, next_review_on FROM crossing_assessments "
        "WHERE crossing_code = ? ORDER BY assessed_on DESC, id DESC",
        (subject.code,),
    )
    proposals = records.dict_rows(
        store,
        "SELECT reference, kind, title, cost_cents, annual_benefit_cents, "
        "status, proposed_on FROM crossing_proposals "
        "WHERE crossing_code = ? ORDER BY proposed_on DESC, id DESC",
        (subject.code,),
    )
    return {
        "crossing": subject.to_dict(),
        "events": [event.to_dict() for event in events],
        "assessments": assessments,
        "proposals": proposals,
        "open_events": subject.open_events,
        "misuse_events": sum(1 for event in events if event.kind == "misuse"),
        "near_misses": sum(1 for event in events if event.kind == "near_miss"),
    }
