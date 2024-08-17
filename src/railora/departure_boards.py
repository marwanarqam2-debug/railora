"""Departure and arrival boards, and the alterations feed.

A board answers the passenger's question at one station: what
is expected, when, from which platform, and is it still coming?
Each row joins the timetable stop to the live prediction, the
live running record and any live alteration, so a cancelled
train shows as cancelled rather than vanishing, a retimed train
shows its expected minute, and a short-turn shows where it now
ends. The alterations feed is the same truth network-wide for
one date: every planned or applied alteration and cancellation,
with whether a published notice told passengers about it.
"""

from __future__ import annotations

from dataclasses import dataclass

from railora import (
    network,
    passenger_notices,
    predictions,
    records,
    running,
    timetable,
    values,
)
from railora.store import Store

BOARD_KINDS = ("departures", "arrivals")
DEFAULT_WINDOW_MIN = 120
MAX_WINDOW_MIN = 2880
DEFAULT_LIMIT = 50


@dataclass(frozen=True)
class BoardRequest:
    """One board question: station, date, minute, window and cap.

    The CLI, the feed builder and tests ask the same question;
    stating it as a value keeps the defaults in one place.
    """

    station_code: str
    on_date: str
    at_min: int = 0
    kind: str = "departures"
    platform: int | None = None
    window_min: int = DEFAULT_WINDOW_MIN
    limit: int = DEFAULT_LIMIT


def _alterations_by_service(store: Store, on_date: str) -> dict[str, dict[str, object]]:
    """Live alterations for one date, keyed by service code."""
    rows = store.fetchall(
        "SELECT a.service_code AS service, a.kind AS kind, a.status AS status, "
        "a.at_station AS at_station, a.via_station AS via_station, "
        "a.delay_min AS delay_min, a.reference AS reference, "
        "d.reference AS disruption FROM disruption_alterations a "
        "JOIN disruptions d ON d.id = a.disruption_id "
        "WHERE a.service_date = ? AND a.status IN ('planned', 'applied')",
        (on_date,),
    )
    return {str(row["service"]): dict(row) for row in rows}


def _expected_min(
    store: Store,
    service: timetable.Service,
    stop: timetable.Stop,
    event_kind: str,
    planned_min: int,
    alteration: dict[str, object] | None,
) -> tuple[int, str]:
    """Expected minute and its basis: prediction, running, retime, plan."""
    prediction = predictions.live_prediction(store, service.id, stop.seq, event_kind)
    if prediction is not None:
        return prediction.predicted_min, f"prediction:{prediction.basis}"
    delay = running.latest_delay(store, service)
    if delay is not None:
        return planned_min + delay, "running"
    if alteration is not None and alteration["kind"] == "retime":
        return planned_min + records.as_int(alteration["delay_min"]), "alteration"
    return planned_min, "timetable"


def board(store: Store, request: BoardRequest) -> values.Report:
    """One station's board at a minute, expected-time order.

    Cancelled and altered services stay on the board with their
    status stated; rows already reported actual show the actual
    minute. The window and limit are explicit in the answer, and
    truncation is stated, never silent.
    """
    station = network.get_station(store, request.station_code)
    day = values.judged_day(request.on_date)
    moment = values.int_range(request.at_min, "at_min", 0, running.MAX_EVENT_MIN)
    board_kind = values.require_choice(request.kind, BOARD_KINDS, field="kind")
    window = values.int_range(request.window_min, "window_min", 1, MAX_WINDOW_MIN)
    capped = values.int_range(request.limit, "limit", 1, 500)
    wanted_platform = (
        values.int_range(request.platform, "platform", 1, 40)
        if request.platform is not None
        else None
    )
    event_kind = "departure" if board_kind == "departures" else "arrival"
    alterations = _alterations_by_service(store, day)
    rows: list[tuple[int, str, values.Report]] = []
    for service in timetable.list_services(store, service_date=day):
        if service.status == "draft":
            continue
        alteration = alterations.get(service.code)
        actuals = {
            (record.stop_seq, record.event_kind): record
            for record in running.live_records(store, service)
        }
        for stop in service.stops:
            planned = (
                stop.departure_min if event_kind == "departure" else stop.arrival_min
            )
            if stop.station_code != station.code or planned is None:
                continue
            if wanted_platform is not None and stop.platform != wanted_platform:
                continue
            record = actuals.get((stop.seq, event_kind))
            expected, basis = _expected_min(
                store, service, stop, event_kind, planned, alteration
            )
            shown_min = record.actual_min if record is not None else expected
            if (
                not moment <= shown_min < moment + window
                and service.status != "cancelled"
            ):
                continue
            if (
                service.status == "cancelled"
                and not moment <= planned < moment + window
            ):
                continue
            delay = shown_min - planned
            if service.status == "cancelled":
                status = "cancelled"
            elif record is not None:
                status = "departed" if event_kind == "departure" else "arrived"
            elif alteration is not None:
                status = str(alteration["kind"])
            elif delay >= running.LATE_THRESHOLD_MIN:
                status = "delayed"
            elif delay < 0:
                status = "early"
            else:
                status = "on_time"
            rows.append(
                (
                    shown_min,
                    service.code,
                    {
                        "service": service.code,
                        "date": day,
                        "kind": service.kind,
                        "origin": service.origin,
                        "destination": (
                            alteration["at_station"]
                            if alteration is not None
                            and alteration["kind"] == "short_turn"
                            else service.destination
                        ),
                        "platform": stop.platform,
                        "station": station.code,
                        "planned_min": planned,
                        "expected_min": expected,
                        "actual_min": record.actual_min if record is not None else None,
                        "planned": values.format_clock(planned),
                        "expected": values.format_clock(expected),
                        "actual": (
                            values.format_clock(record.actual_min)
                            if record is not None
                            else None
                        ),
                        "delay_min": delay,
                        "status": status,
                        "basis": basis,
                        "alteration": alteration["reference"] if alteration else None,
                        "via": alteration["via_station"] if alteration else None,
                    },
                )
            )
    rows.sort(key=lambda item: (item[0], item[1]))
    shown = [entry for _minute, _code, entry in rows[:capped]]
    notices = passenger_notices.live_notices(
        store, day, at_min=moment, station_code=station.code
    )
    return {
        "station": station.code,
        "on": day,
        "at": values.format_clock(moment),
        "kind": board_kind,
        "platform": wanted_platform,
        "window_min": window,
        "rows": shown,
        "row_count": len(shown),
        "truncated": len(rows) > capped,
        "notices": [notice.to_dict() for notice in notices],
        "notice_count": len(notices),
    }


@values.dated_report(key="on")
def alterations_feed(store: Store, day: str) -> values.Report:
    """Every alteration and cancellation for one date, with notice cover.

    This is the feed a passenger app or station system polls:
    what changed, under which disruption, and whether a
    published passenger notice covers it. Cancelled services
    with no alteration row still appear, because passengers do
    not care which register cancelled their train.
    """
    entries = records.dict_rows(
        store,
        "SELECT a.reference AS reference, a.kind AS kind, a.status AS status, "
        "a.service_code AS service, a.service_date AS date, "
        "a.at_station AS at_station, a.via_station AS via_station, "
        "a.delay_min AS delay_min, a.note AS note, "
        "d.reference AS disruption, d.cause AS cause, d.severity AS severity, "
        "EXISTS (SELECT 1 FROM passenger_notices n "
        "WHERE n.status = 'published' AND (n.disruption_id = a.disruption_id "
        "OR n.service_id = (SELECT id FROM services "
        "WHERE code = a.service_code AND service_date = a.service_date))) "
        "AS notice_issued FROM disruption_alterations a "
        "JOIN disruptions d ON d.id = a.disruption_id "
        "WHERE a.service_date = ? AND a.status IN ('planned', 'applied') "
        "ORDER BY a.service_code, a.reference",
        (day,),
    )
    for entry in entries:
        entry["notice_issued"] = bool(entry["notice_issued"])
    altered = {str(entry["service"]) for entry in entries}
    cancellations: list[values.Report] = []
    for service in timetable.list_services(store, service_date=day, status="cancelled"):
        if service.code in altered:
            continue
        notice = store.fetchone(
            "SELECT reference FROM passenger_notices WHERE service_id = ? "
            "AND status = 'published' LIMIT 1",
            (service.id,),
        )
        cancellations.append(
            {
                "reference": None,
                "kind": "cancel",
                "status": "applied",
                "service": service.code,
                "date": day,
                "at_station": None,
                "via_station": None,
                "delay_min": 0,
                "note": "",
                "disruption": None,
                "cause": None,
                "severity": None,
                "notice_issued": notice is not None,
            }
        )
    feed = sorted(entries + cancellations, key=lambda entry: str(entry["service"]))
    return {
        "entries": feed,
        "entry_count": len(feed),
        "cancellations": sum(1 for entry in feed if entry["kind"] == "cancel"),
        "without_notice": sum(1 for entry in feed if not entry["notice_issued"]),
        "partial": any(not entry["notice_issued"] for entry in feed),
    }
