"""Passenger command dispatch: running records to feed health."""

from __future__ import annotations

import railora.departure_boards as boards
import railora.feed_export as feed
import railora.passenger_notices as notices
import railora.passenger_reference as reference
import railora.predictions as predictions
import railora.running as running
import railora.running_reports as running_reports
from railora import cli_handlers as handlers
from railora.values import parse_clock


def _minutes(text: str, day_offset: int | None, field: str) -> int:
    """A clock plus its day offset, in service-date minutes."""
    return parse_clock(text, field=field) + 1440 * (day_offset or 0)


def _notice_transition(target: str) -> handlers.Handler:
    return lambda args, store: notices.transition_notice(
        store,
        args.actor,
        args.reference,
        target,
        at_min=parse_clock(args.at, field="at"),
        reason=args.reason or "",
    ).to_dict()


PASSENGER_COMMANDS: dict[str, handlers.Handler] = {
    "record": lambda args, store: running.record_actual(
        store,
        args.actor,
        args.service,
        args.date,
        stop_seq=args.seq,
        event_kind=args.event,
        actual_min=_minutes(args.actual, args.day_offset, "actual"),
        reason=args.reason or "none",
        source=args.source or "manual",
        note=args.note or "",
    ).to_dict(),
    "correct": lambda args, store: running.correct_record(
        store,
        args.actor,
        args.reference,
        actual_min=_minutes(args.actual, args.day_offset, "actual"),
        reason=args.reason or "none",
        source=args.source or "manual",
        note=args.note or "",
    ).to_dict(),
    "records": handlers.listed_kwargs(
        running.list_records,
        on_date=None,
        service_code="service",
        station_code="station",
        status=None,
        reason=None,
        source=None,
    ),
    "record-show": handlers.presented(running.get_record, "reference"),
    "running": handlers.call(running_reports.service_running, "service", "date"),
    "delay-report": handlers.range_report(running_reports.delay_report),
    "predict": lambda args, store: handlers.dicts(
        predictions.predict_service(
            store,
            args.actor,
            args.service,
            args.date,
            issued_min=_minutes(args.issued, args.day_offset, "issued"),
        )
    ),
    "prediction": lambda args, store: predictions.issue_prediction(
        store,
        args.actor,
        args.service,
        args.date,
        stop_seq=args.seq,
        event_kind=args.event,
        predicted_min=_minutes(args.predicted, args.day_offset, "predicted"),
        issued_min=parse_clock(args.issued, field="issued"),
        basis=args.basis or "manual",
        confidence=args.confidence or "medium",
    ).to_dict(),
    "predictions": handlers.listed_kwargs(
        predictions.list_predictions,
        on_date=None,
        service_code="service",
        station_code="station",
        status=None,
        basis=None,
    ),
    "prediction-show": handlers.presented(predictions.get_prediction, "reference"),
    "prediction-withdraw": lambda args, store: predictions.withdraw_prediction(
        store, args.actor, args.reference
    ).to_dict(),
    "predictions-expire": lambda args, store: predictions.expire_predictions(
        store, args.actor, args.date, at_min=parse_clock(args.at, field="at")
    ),
    "accuracy": handlers.range_report(predictions.accuracy_report),
    "board": lambda args, store: boards.board(
        store,
        args.station,
        args.date,
        at_min=parse_clock(args.at, field="at") if args.at else 0,
        kind=args.kind or "departures",
        platform=args.platform,
        window_min=args.window or boards.DEFAULT_WINDOW_MIN,
        limit=args.limit or boards.DEFAULT_LIMIT,
    ),
    "alterations": handlers.call(boards.alterations_feed, "date"),
    "notice-create": lambda args, store: notices.create_notice(
        store,
        args.actor,
        headline=args.headline,
        body=args.body,
        channel=args.channel,
        valid_on=args.on_date,
        valid_from_min=parse_clock(args.from_date, field="from"),
        valid_to_min=parse_clock(args.to_date, field="to"),
        severity=args.severity or "info",
        station_code=args.station,
        service_code=args.service,
        service_date=args.service_date,
        disruption_reference=args.disruption,
        weather_notice_reference=args.weather_notice,
    ).to_dict(),
    "notices": handlers.listed_kwargs(
        notices.list_notices,
        on_date=None,
        station_code="station",
        status=None,
        channel=None,
        severity=None,
    ),
    "notice-show": handlers.presented(notices.get_notice, "reference"),
    "notice-publish": _notice_transition("published"),
    "notice-expire": _notice_transition("expired"),
    "notice-withdraw": _notice_transition("withdrawn"),
    "notices-live": lambda args, store: handlers.dicts(
        notices.live_notices(
            store,
            args.date,
            at_min=parse_clock(args.at, field="at"),
            station_code=args.station,
            service_code=args.service,
        )
    ),
    "coverage": handlers.call(notices.coverage_report, "date"),
    "feed-export": lambda args, store: feed.export_feed(
        store,
        args.date,
        generated_min=parse_clock(args.generated, field="generated"),
        kind=args.kind or "full",
        format=args.format or "json",
        station_code=args.station,
    ),
    "feed-publish": lambda args, store: feed.publish_feed(
        store,
        args.actor,
        args.date,
        generated_min=parse_clock(args.generated, field="generated"),
        kind=args.kind or "full",
        format=args.format or "json",
        station_code=args.station,
    ),
    "feed-publications": handlers.listed_kwargs(
        feed.list_publications, on_date=None, feed_kind="kind", status=None
    ),
    "feed-publication-show": handlers.presented(feed.get_publication, "reference"),
    "feed-health": lambda args, store: feed.feed_health(
        store, args.date, at_min=parse_clock(args.at, field="at")
    ),
    **handlers.reference_commands(reference.serving),
}
