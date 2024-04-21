"""Predicted arrivals and departures, and how accurate they were.

A prediction is what passengers were told to expect, issued at a
stated minute against the service date. Propagation carries the
furthest live running delay (or an applied retime, or the
timetable itself) forward to every stop event not yet reported;
a manual prediction states one event directly. Reissuing
supersedes the live row, never edits it, and a prediction issued
after the actual event is hindsight: accuracy excludes it and
says how many it excluded, so the measured error is the error
passengers actually experienced.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar

from railora import observability, records, running, timetable, values
from railora.errors import ConflictError, StateError, ValidationError
from railora.store import Store

PREDICTION_BASES = ("running", "alteration", "timetable", "manual")
PREDICTION_CONFIDENCES = ("high", "medium", "low")
PREDICTION_STATUSES = ("live", "superseded", "expired")
#: Horizon past which a propagated prediction drops a confidence
#: band: the further ahead, the more can still change.
CONFIDENCE_HORIZON_MIN = 60


@dataclass(frozen=True)
class Prediction(records.ReferencedRecord):
    id: int
    reference: str
    service_id: int
    stop_seq: int
    station_code: str
    event_kind: str
    planned_min: int
    predicted_min: int
    delay_min: int
    basis: str
    confidence: str
    issued_on: str
    issued_min: int
    status: str
    issued_by: str
    created_at: str
    service_code: str = ""
    service_date: str = ""

    presentation_drop_extra = ("service_id", "planned_min", "predicted_min", "issued_min")
    presentation_rename: ClassVar[dict[str, str]] = {"station_code": "station"}
    presentation_clocks = (
        ("planned", "planned_min"),
        ("predicted", "predicted_min"),
        ("issued_at", "issued_min"),
    )


_PREDICTION_SELECT = (
    "SELECT p.*, s.code AS service_code, s.service_date AS service_date "
    "FROM predictions p JOIN services s ON s.id = p.service_id "
)
_prediction_from_row = records.row_factory(Prediction)

get_prediction = records.reference_getter(
    _PREDICTION_SELECT + "WHERE p.reference = ?", _prediction_from_row, "prediction"
)

list_predictions = records.list_factory(
    _PREDICTION_SELECT,
    _prediction_from_row,
    "s.service_date, s.code, p.planned_min, p.reference",
    (
        records.date_filter("on_date", "s.service_date", field="date"),
        records.code_filter("service_code", "s.code", field="service code"),
        records.station_filter("p.station_code"),
        records.choice_filter("status", "p.status", PREDICTION_STATUSES, field="status"),
        records.choice_filter("basis", "p.basis", PREDICTION_BASES, field="basis"),
    ),
)


def live_prediction(
    store: Store, service_id: int, stop_seq: int, event_kind: str
) -> Prediction | None:
    """The live prediction for one stop event, if one was issued."""
    return store.optional(
        _PREDICTION_SELECT + "WHERE p.service_id = ? AND p.stop_seq = ? "
        "AND p.event_kind = ? AND p.status = 'live'",
        (service_id, stop_seq, event_kind),
        _prediction_from_row,
    )


def _confidence(basis: str, horizon_min: int) -> str:
    """Confidence from basis and horizon, stated once for propagation."""
    if basis == "timetable":
        return "high" if horizon_min <= CONFIDENCE_HORIZON_MIN else "medium"
    if basis == "running":
        return "high" if horizon_min <= 30 else "medium" if horizon_min <= 120 else "low"
    return "medium" if horizon_min <= CONFIDENCE_HORIZON_MIN else "low"


def _issue(
    store: Store,
    who: str,
    service: timetable.Service,
    stop: timetable.Stop,
    event_kind: str,
    planned_min: int,
    predicted_min: int,
    *,
    basis: str,
    confidence: str,
    issued_min: int,
) -> str:
    """Supersede any live row and insert the new prediction."""
    store.execute(
        "UPDATE predictions SET status = 'superseded' WHERE service_id = ? "
        "AND stop_seq = ? AND event_kind = ? AND status = 'live'",
        (service.id, stop.seq, event_kind),
    )
    reference = records.new_reference(store, "predictions", "PRD")
    store.insert_audited(
        who,
        "INSERT INTO predictions(reference, service_id, stop_seq, station_code, "
        "event_kind, planned_min, predicted_min, delay_min, basis, confidence, "
        "issued_on, issued_min, issued_by, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            reference,
            service.id,
            stop.seq,
            stop.station_code,
            event_kind,
            planned_min,
            predicted_min,
            predicted_min - planned_min,
            basis,
            confidence,
            service.service_date,
            issued_min,
        ),
        ("prediction.issue", "prediction", reference, f"{service.ref} {basis}"),
    )
    return reference


def issue_prediction(
    store: Store,
    actor: str | None,
    service_code: str,
    service_date: str,
    *,
    stop_seq: int,
    event_kind: str,
    predicted_min: int,
    issued_min: int,
    basis: str = "manual",
    confidence: str = "medium",
) -> Prediction:
    """State one predicted event directly, superseding the live row.

    A prediction for an event already reported actual is refused:
    telling passengers what already happened is not a prediction,
    and admitting it would corrupt the accuracy measure.
    """
    checked_basis = values.require_choice(basis, PREDICTION_BASES, field="basis")
    checked_confidence = values.require_choice(
        confidence, PREDICTION_CONFIDENCES, field="confidence"
    )
    issued = values.int_range(issued_min, "issued_min", 0, running.MAX_EVENT_MIN)
    predicted = values.int_range(predicted_min, "predicted_min", 0, running.MAX_EVENT_MIN)
    with store.mutation(actor) as who:
        service = timetable.get_service(store, service_code, service_date)
        running.require_runnable(service)
        stop, planned = running.planned_event(service, stop_seq, event_kind)
        if checked_basis == "timetable" and predicted != planned:
            raise ValidationError(
                "a timetable prediction restates the plan; use basis manual",
                code="prediction_timetable_delay",
            )
        reported = store.fetchone(
            "SELECT reference FROM running_records WHERE service_id = ? "
            "AND stop_seq = ? AND event_kind = ? AND status = 'live'",
            (service.id, stop.seq, event_kind),
        )
        if reported is not None:
            raise ConflictError(
                f"{service.code} stop {stop.seq} {event_kind} already ran "
                f"({reported['reference']}); nothing left to predict",
                code="prediction_already_ran",
            )
        reference = _issue(
            store,
            who,
            service,
            stop,
            event_kind,
            planned,
            predicted,
            basis=checked_basis,
            confidence=checked_confidence,
            issued_min=issued,
        )
    observability.log_event(
        "prediction.issued", entity="prediction", reference=reference, actor=who, detail=basis
    )
    return get_prediction(store, reference)


def _alteration_delay(store: Store, service: timetable.Service) -> int | None:
    """Delay from a live retime alteration, when one rewrites the day."""
    row = store.fetchone(
        "SELECT delay_min FROM disruption_alterations WHERE service_code = ? "
        "AND service_date = ? AND kind = 'retime' "
        "AND status IN ('planned', 'applied') LIMIT 1",
        (service.code, service.service_date),
    )
    return int(row["delay_min"]) if row is not None else None


def predict_service(
    store: Store,
    actor: str | None,
    service_code: str,
    service_date: str,
    *,
    issued_min: int,
) -> list[Prediction]:
    """Propagate current running to every unreported stop event.

    Basis is the strongest evidence available: the furthest live
    running delay, else a live retime alteration, else the
    timetable. A predicted time never precedes the minute it was
    issued -- a train cannot be expected before now -- and events
    already reported actual are left alone.
    """
    issued = values.int_range(issued_min, "issued_min", 0, running.MAX_EVENT_MIN)
    references: list[str] = []
    with store.mutation(actor) as who:
        service = timetable.get_service(store, service_code, service_date)
        running.require_runnable(service)
        delay = running.latest_delay(store, service)
        basis = "running"
        if delay is None:
            delay = _alteration_delay(store, service)
            basis = "alteration"
        if delay is None:
            delay, basis = 0, "timetable"
        reported = {
            (record.stop_seq, record.event_kind) for record in running.live_records(store, service)
        }
        for stop in service.stops:
            for kind, planned in (
                ("arrival", stop.arrival_min),
                ("departure", stop.departure_min),
            ):
                if planned is None or (stop.seq, kind) in reported:
                    continue
                predicted = max(planned + delay, issued)
                # Clamping to the issue minute is control stating
                # "expected now", not the timetable speaking.
                event_basis = basis if predicted == planned + delay else "manual"
                references.append(
                    _issue(
                        store,
                        who,
                        service,
                        stop,
                        kind,
                        planned,
                        predicted,
                        basis=event_basis,
                        confidence=_confidence(event_basis, predicted - issued),
                        issued_min=issued,
                    )
                )
    observability.log_event(
        "prediction.propagated",
        entity="service",
        reference=f"{service_code}@{service_date}",
        actor=who,
        detail=f"{len(references)} predictions, basis {basis}",
    )
    return [get_prediction(store, reference) for reference in references]


def expire_predictions(
    store: Store, actor: str | None, on_date: str, *, at_min: int
) -> values.Report:
    """Expire live predictions whose event minute has passed.

    Expiry is the tidy end of a prediction nobody superseded;
    accuracy still judges it against the actual when one lands.
    """
    day = values.parse_date(on_date, field="date").isoformat()
    moment = values.int_range(at_min, "at_min", 0, running.MAX_EVENT_MIN)
    with store.mutation(actor) as who:
        cursor = store.execute(
            "UPDATE predictions SET status = 'expired' WHERE status = 'live' "
            "AND service_id IN (SELECT id FROM services WHERE service_date = ?) "
            "AND predicted_min < ?",
            (day, moment),
        )
        expired = cursor.rowcount
        store.audit(who, "prediction.expire", "prediction", day, f"{expired} expired")
    return {"on": day, "at": values.format_clock(moment), "expired": expired}


def withdraw_prediction(store: Store, actor: str | None, reference: str) -> Prediction:
    """Expire one live prediction early, e.g. its service cancelled."""
    with store.mutation(actor) as who:
        current = get_prediction(store, reference)
        if current.status != "live":
            raise StateError(
                f"prediction {current.reference} is already {current.status}",
                code="prediction_not_live",
            )
        store.execute("UPDATE predictions SET status = 'expired' WHERE id = ?", (current.id,))
        store.audit(who, "prediction.withdraw", "prediction", current.reference, "")
    return get_prediction(store, reference)


def accuracy_report(store: Store, from_date: str, to_date: str) -> values.Report:
    """Predicted against actual: error, bias and within-band rates.

    Every prediction issued before its actual event is judged,
    live, superseded or expired -- passengers saw each of them.
    Predictions issued at or after the actual minute are
    hindsight, excluded and counted. Error is predicted minus
    actual, so a positive bias means trains ran earlier than
    passengers were told.
    """
    first, last = values.year_range_text(from_date, to_date)
    rows = store.fetchall(
        "SELECT p.basis AS basis, p.confidence AS confidence, "
        "p.predicted_min - r.actual_min AS error, p.issued_min AS issued, "
        "r.actual_min AS actual, s.code AS service, s.service_date AS date, "
        "p.station_code AS station FROM predictions p "
        "JOIN services s ON s.id = p.service_id "
        "JOIN running_records r ON r.service_id = p.service_id "
        "AND r.stop_seq = p.stop_seq AND r.event_kind = p.event_kind "
        "AND r.status = 'live' "
        "WHERE s.service_date BETWEEN ? AND ?",
        (first, last),
    )
    judged = [row for row in rows if int(row["issued"]) < int(row["actual"])]
    errors = [int(row["error"]) for row in judged]

    def band(key: str) -> list[values.Report]:
        groups: dict[str, list[int]] = {}
        for row in judged:
            groups.setdefault(str(row[key]), []).append(int(row["error"]))
        return [
            {
                key: name,
                "predictions": len(group),
                "mean_absolute_error_min": values.mean_or_none(
                    sum(abs(error) for error in group), len(group)
                ),
                "bias_min": values.mean_or_none(sum(group), len(group)),
                "within_5_min_percent": values.ratio_percent(
                    sum(1 for error in group if abs(error) <= 5), len(group)
                ),
            }
            for name, group in sorted(groups.items())
        ]

    worst = sorted(judged, key=lambda row: -abs(int(row["error"])))[:10]
    return values.range_entry(
        first,
        last,
        predictions=len(errors),
        hindsight_excluded=len(rows) - len(judged),
        mean_absolute_error_min=values.mean_or_none(
            sum(abs(error) for error in errors), len(errors)
        ),
        bias_min=values.mean_or_none(sum(errors), len(errors)),
        within_2_min_percent=values.ratio_percent(
            sum(1 for error in errors if abs(error) <= 2), len(errors)
        ),
        within_5_min_percent=values.ratio_percent(
            sum(1 for error in errors if abs(error) <= 5), len(errors)
        ),
        by_basis=band("basis"),
        by_confidence=band("confidence"),
        worst=[
            {
                "service": row["service"],
                "date": row["date"],
                "station": row["station"],
                "error_min": int(row["error"]),
                "basis": row["basis"],
            }
            for row in worst
        ],
    )
