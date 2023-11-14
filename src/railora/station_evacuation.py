"""Evacuation drills and real evacuations at stations.

A drill is only evidence if the muster arithmetic is stated:
participants, how many reached the muster point, how long it took,
pass or fail. A pass must account for everyone -- a drill that loses
three people and passes teaches the wrong lesson -- and a fail must
say what was found. Completing a drill sets the next due date six
months out; a station with no completed drill, or one past due, is
named by the due report rather than quietly assumed ready. Real
evacuations share the register, so a real failure cannot hide among
rehearsals, but only drills reset the due clock.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta

from railora import network, records, values
from railora.errors import ConflictError, Transitions, require_transition
from railora.store import Store, utc_now_iso
from railora.values import choice_or_none, parse_date, require_choice, require_int_range

DRILL_KINDS = ("drill", "real")
DRILL_STATUSES = ("scheduled", "completed", "cancelled")
DRILL_INTERVAL_DAYS = 180
_DRILL_TRANSITIONS: Transitions = {
    "scheduled": ("completed", "cancelled"),
    "completed": (),
    "cancelled": (),
}


@dataclass(frozen=True)
class EvacuationDrill(records.Record):
    id: int
    reference: str
    station_code: str
    kind: str
    status: str
    scheduled_on: str
    muster_point: str
    participants: int
    evacuated: int
    duration_min: int | None
    outcome: str | None
    findings: str
    next_due_on: str | None
    created_by: str

    presentation_drop = ("id",)

    @property
    def unaccounted(self) -> int:
        return self.participants - self.evacuated

    def presentation_extra(self) -> values.Report:
        return {"unaccounted": self.unaccounted}


_DRILL_SELECT = "SELECT * FROM evacuation_drills "
_drill_from_row = records.row_factory(EvacuationDrill)
get_drill = records.reference_getter(
    _DRILL_SELECT + "WHERE reference = ?", _drill_from_row, "evacuation drill"
)


def schedule_drill(
    store: Store,
    actor: str | None,
    station_code: str,
    *,
    scheduled_on: str,
    muster_point: str,
    kind: str = "drill",
    participants: int = 0,
) -> EvacuationDrill:
    """Schedule an evacuation drill (or open a real-evacuation record)."""
    chosen_kind = require_choice(kind, DRILL_KINDS, field="kind")
    day = parse_date(scheduled_on, field="scheduled_on").isoformat()
    muster = values.require_text(muster_point, field="muster_point")
    people = require_int_range(participants, field="participants", minimum=0, maximum=100000)
    with store.mutation(actor) as who:
        station = network.require_station_code(store, station_code)
        reference = records.new_reference(store, "evacuation_drills", "EV")
        store.execute(
            "INSERT INTO evacuation_drills(reference, station_code, kind, "
            "scheduled_on, muster_point, participants, created_by, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (reference, station, chosen_kind, day, muster, people, who, utc_now_iso()),
        )
        store.audit(who, "evacuation.schedule", "evacuation_drill", reference, chosen_kind)
    return get_drill(store, reference)


def complete_drill(
    store: Store,
    actor: str | None,
    reference: str,
    *,
    participants: int,
    evacuated: int,
    duration_min: int,
    outcome: str,
    findings: str = "",
) -> EvacuationDrill:
    """Close a drill with muster arithmetic; a pass accounts for everyone."""
    people = require_int_range(participants, field="participants", minimum=1, maximum=100000)
    out = require_int_range(evacuated, field="evacuated", minimum=0, maximum=100000)
    minutes = require_int_range(duration_min, field="duration_min", minimum=1, maximum=1440)
    result = require_choice(outcome, ("pass", "fail"), field="outcome")
    notes = values.note_text(findings)
    if out > people:
        raise ConflictError(
            "more people reached the muster point than took part", code="evacuation_muster"
        )
    if result == "pass" and out < people:
        raise ConflictError(
            f"a pass must account for everyone: {people - out} unaccounted",
            code="evacuation_unaccounted",
        )
    if result == "fail" and not notes:
        raise ConflictError("a failed drill needs findings", code="evacuation_findings")
    with store.mutation(actor) as who:
        drill = get_drill(store, reference)
        require_transition(
            f"evacuation {drill.reference}", drill.status, "completed", _DRILL_TRANSITIONS
        )
        due = parse_date(drill.scheduled_on, field="scheduled_on") + timedelta(
            days=DRILL_INTERVAL_DAYS
        )
        store.execute(
            "UPDATE evacuation_drills SET status = 'completed', participants = ?, "
            "evacuated = ?, duration_min = ?, outcome = ?, findings = ?, "
            "next_due_on = ? WHERE id = ?",
            (people, out, minutes, result, notes, due.isoformat(), drill.id),
        )
        store.audit(
            who,
            "evacuation.complete",
            "evacuation_drill",
            drill.reference,
            f"{result} {out}/{people} in {minutes}min",
        )
    return get_drill(store, reference)


def cancel_drill(store: Store, actor: str | None, reference: str) -> EvacuationDrill:
    with store.mutation(actor) as who:
        drill = get_drill(store, reference)
        require_transition(
            f"evacuation {drill.reference}", drill.status, "cancelled", _DRILL_TRANSITIONS
        )
        store.execute("UPDATE evacuation_drills SET status = 'cancelled' WHERE id = ?", (drill.id,))
        store.audit(who, "evacuation.cancel", "evacuation_drill", drill.reference, drill.kind)
    return get_drill(store, reference)


def list_drills(
    store: Store,
    *,
    station_code: str | None = None,
    status: str | None = None,
    kind: str | None = None,
) -> list[EvacuationDrill]:
    station = network.station_code_or_none(store, station_code)
    return records.filtered_list(
        store,
        _DRILL_SELECT,
        ("station_code", "status", "kind"),
        (
            station,
            choice_or_none(status, DRILL_STATUSES, field="status"),
            choice_or_none(kind, DRILL_KINDS, field="kind"),
        ),
        "scheduled_on DESC, station_code",
        _drill_from_row,
    )


def drills_due(store: Store, on_date: str) -> values.Report:
    """Stations whose last completed drill is past its due date, or never."""
    day = parse_date(on_date, field="date")
    stations = network.list_stations(store)
    entries: list[values.Report] = []
    for station in stations:
        row = store.fetchone(
            "SELECT MAX(next_due_on) AS due, MAX(scheduled_on) AS last_on "
            "FROM evacuation_drills WHERE station_code = ? AND status = 'completed' "
            "AND kind = 'drill'",
            (station.code,),
        )
        due = row["due"] if row is not None else None
        if due is None or str(due) < day.isoformat():
            entries.append(
                {
                    "station": station.code,
                    "last_drill_on": row["last_on"] if row is not None else None,
                    "next_due_on": due,
                    "overdue_days": (
                        (day - parse_date(str(due), field="next_due_on")).days if due else None
                    ),
                }
            )
    return {"on": day.isoformat(), "due": entries, "partial": bool(entries)}
