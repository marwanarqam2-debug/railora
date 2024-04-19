"""Real-time running records: when trains actually called.

The timetable states the plan; a running record states the fact.
Each record freezes the planned minute from the stop it judges,
so delay (actual minus planned) stays true even if the service
is later replanned, and a delay of five minutes or more must
carry a reason -- ``none`` is only honest for a train that ran
to time. One live record per stop event: a correction supersedes
the row it replaces instead of rewriting it, so what was first
reported and what replaced it both survive. Predictions
(:mod:`railora.predictions`) and departure boards
(:mod:`railora.departure_boards`) read the live rows from here;
nothing else writes them.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar

from railora import observability, records, timetable, values
from railora.errors import ConflictError, StateError, ValidationError
from railora.store import Store

EVENT_KINDS = ("arrival", "departure")
DELAY_REASONS = (
    "none",
    "signal",
    "track",
    "stock",
    "crew",
    "weather",
    "passenger",
    "congestion",
    "late_inbound",
    "other",
)
RUNNING_SOURCES = ("manual", "signalling", "gps", "crew", "system")
RUNNING_STATUSES = ("live", "superseded")
#: A delay at or past this many minutes must carry a reason, and
#: counts as late in every report that judges punctuality.
LATE_THRESHOLD_MIN = 5
MAX_EVENT_MIN = 2879


@dataclass(frozen=True)
class RunningRecord(records.ReferencedRecord):
    id: int
    reference: str
    service_id: int
    stop_seq: int
    station_code: str
    event_kind: str
    planned_min: int
    actual_min: int
    delay_min: int
    reason: str
    source: str
    status: str
    supersedes_id: int | None
    note: str
    recorded_by: str
    created_at: str
    service_code: str = ""
    service_date: str = ""
    supersedes_reference: str | None = None

    presentation_drop_extra = ("service_id", "supersedes_id", "planned_min", "actual_min")
    presentation_rename: ClassVar[dict[str, str]] = {"station_code": "station"}
    presentation_clocks = (("planned", "planned_min"), ("actual", "actual_min"))
    presentation_computed = (("late", "late"),)

    @property
    def late(self) -> bool:
        return self.delay_min >= LATE_THRESHOLD_MIN


_RUNNING_SELECT = (
    "SELECT r.*, s.code AS service_code, s.service_date AS service_date, "
    "p.reference AS supersedes_reference FROM running_records r "
    "JOIN services s ON s.id = r.service_id "
    "LEFT JOIN running_records p ON p.id = r.supersedes_id "
)
_record_from_row = records.row_factory(RunningRecord)

get_record = records.reference_getter(
    _RUNNING_SELECT + "WHERE r.reference = ?", _record_from_row, "running record"
)

list_records = records.list_factory(
    _RUNNING_SELECT,
    _record_from_row,
    "s.service_date, s.code, r.planned_min, r.reference",
    (
        records.date_filter("on_date", "s.service_date", field="date"),
        records.code_filter("service_code", "s.code", field="service code"),
        records.station_filter("r.station_code"),
        records.choice_filter("status", "r.status", RUNNING_STATUSES, field="status"),
        records.choice_filter("reason", "r.reason", DELAY_REASONS, field="reason"),
        records.choice_filter("source", "r.source", RUNNING_SOURCES, field="source"),
    ),
)


def planned_event(
    service: timetable.Service, stop_seq: int, event_kind: str
) -> tuple[timetable.Stop, int]:
    """The stop and planned minute one event kind judges, or refusal.

    Running records and predictions both address a stop event;
    stating the lookup once keeps an arrival at a departure-only
    stop refused identically in both registers.
    """
    wanted_kind = values.require_choice(event_kind, EVENT_KINDS, field="event")
    wanted_seq = values.int_range(stop_seq, "stop_seq", 1, 500)
    for stop in service.stops:
        if stop.seq != wanted_seq:
            continue
        planned = stop.arrival_min if wanted_kind == "arrival" else stop.departure_min
        if planned is None:
            raise ValidationError(
                f"{service.code} stop {wanted_seq} at {stop.station_code} "
                f"has no planned {wanted_kind}",
                code="running_no_planned_event",
            )
        return stop, planned
    raise ValidationError(
        f"{service.code} on {service.service_date} has no stop {wanted_seq}",
        code="running_no_stop",
    )


def require_runnable(service: timetable.Service) -> None:
    """Only a published or completed service can have run."""
    if service.status not in ("published", "completed"):
        raise StateError(
            f"service {service.code} is {service.status}; "
            "only published or completed services have running records",
            code="running_service_not_published",
        )


def _checked_delay(planned_min: int, actual_min: int, reason: str) -> tuple[int, str]:
    """Delay arithmetic and the reason a late train must carry."""
    actual = values.int_range(actual_min, "actual_min", 0, MAX_EVENT_MIN)
    delay = actual - planned_min
    if not -720 <= delay <= 1440:
        raise ValidationError(
            f"actual time is {delay} minutes from plan; outside the recordable range",
            code="running_delay_range",
        )
    checked_reason = values.require_choice(reason, DELAY_REASONS, field="reason")
    if delay >= LATE_THRESHOLD_MIN and checked_reason == "none":
        raise ValidationError(
            f"a delay of {delay} minutes must carry a reason",
            code="running_reason_required",
        )
    return delay, checked_reason


def _check_order(
    store: Store, service: timetable.Service, planned_min: int, actual_min: int
) -> None:
    """Actual times must not run backwards along the service.

    A later stop cannot be reached before an earlier one was
    left; catching that here keeps one mistyped clock from
    poisoning every prediction propagated from it.
    """
    clash = store.fetchone(
        "SELECT reference, station_code FROM running_records "
        "WHERE service_id = ? AND status = 'live' AND "
        "((planned_min < ? AND actual_min > ?) "
        "OR (planned_min > ? AND actual_min < ?)) LIMIT 1",
        (service.id, planned_min, actual_min, planned_min, actual_min),
    )
    if clash is not None:
        raise ConflictError(
            f"actual time runs backwards against live record "
            f"{clash['reference']} at {clash['station_code']}",
            code="running_out_of_order",
        )


def record_actual(
    store: Store,
    actor: str | None,
    service_code: str,
    service_date: str,
    *,
    stop_seq: int,
    event_kind: str,
    actual_min: int,
    reason: str = "none",
    source: str = "manual",
    note: str = "",
) -> RunningRecord:
    """Record when one stop event actually happened.

    The planned minute is frozen from the timetable, the delay
    derived, and a second live record for the same event refused:
    correcting a fact is :func:`correct_record`, so the first
    report is never silently overwritten.
    """
    checked_source = values.require_choice(source, RUNNING_SOURCES, field="source")
    checked_note = values.optional_text(note, field="note", max_length=300)
    with store.mutation(actor) as who:
        service = timetable.get_service(store, service_code, service_date)
        require_runnable(service)
        stop, planned = planned_event(service, stop_seq, event_kind)
        delay, checked_reason = _checked_delay(planned, actual_min, reason)
        live = store.fetchone(
            "SELECT reference FROM running_records WHERE service_id = ? "
            "AND stop_seq = ? AND event_kind = ? AND status = 'live'",
            (service.id, stop.seq, event_kind),
        )
        if live is not None:
            raise ConflictError(
                f"{service.code} stop {stop.seq} {event_kind} already has live "
                f"record {live['reference']}; correct it instead",
                code="running_exists",
            )
        _check_order(store, service, planned, actual_min)
        reference = records.new_reference(store, "running_records", "RUN")
        store.insert_audited(
            who,
            "INSERT INTO running_records(reference, service_id, stop_seq, "
            "station_code, event_kind, planned_min, actual_min, delay_min, "
            "reason, source, note, recorded_by, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                reference,
                service.id,
                stop.seq,
                stop.station_code,
                event_kind,
                planned,
                actual_min,
                delay,
                checked_reason,
                checked_source,
                checked_note,
            ),
            ("running.record", "running_record", reference, f"{service.ref} {delay:+d}m"),
        )
    observability.log_event(
        "running.recorded",
        entity="running_record",
        reference=reference,
        actor=who,
        detail=f"{service_code} delay {delay:+d}m",
    )
    return get_record(store, reference)


def correct_record(
    store: Store,
    actor: str | None,
    reference: str,
    *,
    actual_min: int,
    reason: str = "none",
    source: str = "manual",
    note: str = "",
) -> RunningRecord:
    """Supersede a live record with a corrected actual time.

    The replaced row stays, marked superseded; the correction
    names it, so an auditor can walk from the current truth back
    to what was first reported and who changed it.
    """
    checked_source = values.require_choice(source, RUNNING_SOURCES, field="source")
    checked_note = values.optional_text(note, field="note", max_length=300)
    with store.mutation(actor) as who:
        current = get_record(store, reference)
        if current.status != "live":
            raise StateError(
                f"running record {current.reference} is already {current.status}",
                code="running_not_live",
            )
        service = timetable.get_service(store, current.service_code, current.service_date)
        delay, checked_reason = _checked_delay(current.planned_min, actual_min, reason)
        store.execute(
            "UPDATE running_records SET status = 'superseded' WHERE id = ?", (current.id,)
        )
        _check_order(store, service, current.planned_min, actual_min)
        new_reference = records.new_reference(store, "running_records", "RUN")
        store.insert_audited(
            who,
            "INSERT INTO running_records(reference, service_id, stop_seq, "
            "station_code, event_kind, planned_min, actual_min, delay_min, "
            "reason, source, supersedes_id, note, recorded_by, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                new_reference,
                current.service_id,
                current.stop_seq,
                current.station_code,
                current.event_kind,
                current.planned_min,
                actual_min,
                delay,
                checked_reason,
                checked_source,
                current.id,
                checked_note,
            ),
            (
                "running.correct",
                "running_record",
                new_reference,
                f"supersedes {current.reference}",
            ),
        )
    observability.log_event(
        "running.corrected",
        entity="running_record",
        reference=new_reference,
        actor=who,
        detail=f"supersedes {current.reference}",
    )
    return get_record(store, new_reference)


def live_records(store: Store, service: timetable.Service) -> list[RunningRecord]:
    """The live running facts for one dated service, plan order."""
    return store.query(
        _RUNNING_SELECT + "WHERE r.service_id = ? AND r.status = 'live' "
        "ORDER BY r.planned_min, r.stop_seq",
        (service.id,),
        _record_from_row,
    )


def latest_delay(store: Store, service: timetable.Service) -> int | None:
    """Delay at the furthest live record, or None when unreported."""
    row = store.fetchone(
        "SELECT delay_min FROM running_records WHERE service_id = ? "
        "AND status = 'live' ORDER BY planned_min DESC, stop_seq DESC LIMIT 1",
        (service.id,),
    )
    return int(row["delay_min"]) if row is not None else None
