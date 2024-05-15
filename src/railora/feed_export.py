"""Passenger feed export, publication and stale-feed health.

Building a feed joins the boards, alterations feed, live
notices and live running records for one date into the payload
:mod:`railora.feed_contract` states; publishing validates that
payload before recording it, checksums the canonical form, and
stores the verdict either way -- a failed validation is a
recorded failure, never a silent publish. Staleness is then
arithmetic: the age of the newest published feed of each kind
against its threshold, so a feed nobody refreshed is degraded
health with a number attached. CSV carries the same rows with
spreadsheet formula cells neutralised, as interchange CSV does.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
from dataclasses import dataclass
from typing import ClassVar

from railora import (
    departure_boards,
    feed_contract,
    interchange_files,
    network,
    observability,
    passenger_notices,
    records,
    running,
    values,
)
from railora.errors import ConflictError
from railora.store import Store

FEED_FORMATS = ("json", "csv")


@dataclass(frozen=True)
class FeedRequest:
    """One feed ask: date, generated minute, kind, format, scope.

    Export and publish differ only in what they do with the
    verdict, so the ask they share is stated once as a value.
    """

    on_date: str
    generated_min: int
    kind: str = "full"
    format: str = "json"
    station_code: str | None = None


def _columns(spec: str) -> tuple[str, ...]:
    """CSV column order stated as one readable spec per array."""
    return tuple(spec.split())


_NOTICE_ROW = (
    "reference headline body channel severity station:station_code "
    "service:service_code disruption:disruption_reference valid_on "
    "valid_from_min valid_to_min"
)
_RUNNING_ROW = (
    "reference service:service_code date:service_date station:station_code "
    "stop_seq event:event_kind planned_min actual_min delay_min reason source"
)

_CSV_COLUMNS: dict[str, tuple[str, ...]] = {
    "departures": _columns(
        "service date station origin destination platform planned_min "
        "expected_min actual_min delay_min status basis"
    ),
    "alterations": _columns(
        "reference kind status service date at_station via_station delay_min "
        "disruption notice_issued"
    ),
    "notices": _columns(
        "reference headline channel severity station service disruption valid_on "
        "valid_from_min valid_to_min"
    ),
    "running": _columns(
        "reference service date station stop_seq event planned_min actual_min "
        "delay_min reason source"
    ),
}


@dataclass(frozen=True)
class FeedPublication(records.ReferencedRecord):
    id: int
    reference: str
    feed_kind: str
    feed_date: str
    generated_min: int
    format: str
    station_code: str | None
    row_count: int
    checksum: str
    valid: bool
    problem_count: int
    status: str
    published_by: str
    created_at: str

    presentation_drop_extra = ("generated_min",)
    presentation_rename: ClassVar[dict[str, str]] = {"station_code": "station"}
    presentation_clocks = (("generated_at", "generated_min"),)


_PUBLICATION_SELECT = "SELECT * FROM feed_publications "
_publication_from_row = records.row_factory(FeedPublication)

get_publication = records.reference_getter(
    _PUBLICATION_SELECT + "WHERE reference = ?", _publication_from_row, "feed publication"
)

list_publications = records.list_factory(
    _PUBLICATION_SELECT,
    _publication_from_row,
    "feed_date, generated_min, reference",
    (
        records.date_filter("on_date", "feed_date", field="date"),
        *records.choice_filters(
            ("feed_kind", "feed_kind", feed_contract.FEED_KINDS, "kind"),
            ("status", "status", ("published", "failed")),
        ),
    ),
)


def _departure_rows(store: Store, day: str, station_code: str | None) -> list[values.Report]:
    """Board rows for one station or the whole network, feed-shaped."""
    stations = (
        [network.get_station(store, station_code)] if station_code else network.list_stations(store)
    )
    rows: list[values.Report] = []
    for station in stations:
        board = departure_boards.board(
            store,
            departure_boards.BoardRequest(
                station.code, day, window_min=departure_boards.MAX_WINDOW_MIN, limit=500
            ),
        )
        for entry in values.report_rows(board["rows"]):
            cancelled = entry["status"] == "cancelled"
            row = {key: entry[key] for key in _CSV_COLUMNS["departures"]}
            row.update(date=day, station=station.code)
            if cancelled:
                row.update(expected_min=None, delay_min=0)
            rows.append(row)
    rows.sort(key=lambda row: (records.as_int(row["planned_min"]), str(row["service"])))
    return rows


def build_feed(store: Store, request: FeedRequest) -> values.Report:
    """The feed payload for one date and kind, unvalidated.

    Validation is a separate stated step (:func:`export_feed`
    and :func:`publish_feed` both run it) so a caller can build,
    inspect and judge a payload without publishing anything.
    """
    day = values.judged_day(request.on_date)
    generated = values.int_range(request.generated_min, "generated_min", 0, running.MAX_EVENT_MIN)
    feed_kind = values.require_choice(request.kind, feed_contract.FEED_KINDS, field="kind")
    station = (
        network.require_station_code(store, request.station_code) if request.station_code else None
    )
    payload: values.Report = {
        "format": feed_contract.FEED_FORMAT,
        "version": feed_contract.FEED_VERSION,
        "kind": feed_kind,
        "date": day,
        "generated_min": generated,
        "station": station,
    }
    if feed_kind in ("departures", "full"):
        payload["departures"] = _departure_rows(store, day, station)
    if feed_kind in ("alterations", "full"):
        feed = departure_boards.alterations_feed(store, day)
        payload["alterations"] = [
            {key: entry.get(key) for key in _CSV_COLUMNS["alterations"]}
            for entry in values.report_rows(feed["entries"])
        ]
    if feed_kind in ("notices", "full"):
        payload["notices"] = [
            records.spec_row(n, _NOTICE_ROW)
            for n in passenger_notices.live_notices(
                store, day, at_min=generated, station_code=station
            )
        ]
    if feed_kind in ("running", "full"):
        payload["running"] = [
            records.spec_row(r, _RUNNING_ROW)
            for r in running.list_records(store, on_date=day, status="live")
        ]
    return payload


def _row_count(payload: values.Report) -> int:
    return sum(
        len(values.report_rows(payload.get(array)))
        for array in ("departures", "alterations", "notices", "running")
    )


def _checksum(payload: values.Report) -> str:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _csv_text(payload: values.Report, kind: str) -> str:
    """One array as CSV; a full feed carries departures, its core."""
    array = "departures" if kind == "full" else kind
    columns = _CSV_COLUMNS[array]
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(columns)
    for row in values.report_rows(payload.get(array)):
        writer.writerow([interchange_files.csv_safe(row.get(column)) for column in columns])
    return buffer.getvalue()


def _prepared(store: Store, request: FeedRequest) -> tuple[values.Report, values.Report, str]:
    """Build and contract-validate one feed, format checked first.

    Export and publish differ only in what they do with the
    verdict; building and judging the payload is one step here.
    """
    feed_format = values.require_choice(request.format, FEED_FORMATS, field="format")
    payload = build_feed(store, request)
    return payload, feed_contract.validate_feed(payload), feed_format


def _presented(
    payload: values.Report, validation: values.Report, feed_format: str
) -> values.Report:
    """The export answer shape export and publish share."""
    result: values.Report = {
        "kind": payload["kind"],
        "date": payload["date"],
        "generated_min": payload["generated_min"],
        "format": feed_format,
        "row_count": _row_count(payload),
        "checksum": _checksum(payload),
        "validation": validation,
        "partial": not validation["valid"],
    }
    if feed_format == "csv":
        result["content"] = _csv_text(payload, str(payload["kind"]))
    else:
        result["payload"] = payload
    return result


def export_feed(store: Store, request: FeedRequest) -> values.Report:
    """Build, contract-validate and present a feed without publishing.

    An invalid payload is returned with its problems and
    ``partial: true`` rather than raised, so an operator sees
    every problem in one pass; publishing refuses it outright.
    """
    payload, validation, feed_format = _prepared(store, request)
    return _presented(payload, validation, feed_format)


def publish_feed(store: Store, actor: str | None, request: FeedRequest) -> values.Report:
    """Validate, record and publish one feed; refuse an invalid one.

    The publication row is recorded with the verdict either way
    before any refusal is raised, so a failed publish is evidence
    in the register, not a gap in it.
    """
    payload, validation, feed_format = _prepared(store, request)
    valid = bool(validation["valid"])
    problems = records.as_int(validation["problem_count"])
    with store.mutation(actor) as who:
        reference = records.new_reference(store, "feed_publications", "FEED")
        store.insert_audited(
            who,
            "INSERT INTO feed_publications(reference, feed_kind, feed_date, "
            "generated_min, format, station_code, row_count, checksum, valid, "
            "problem_count, status, published_by, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                reference,
                payload["kind"],
                payload["date"],
                payload["generated_min"],
                feed_format,
                payload["station"],
                _row_count(payload),
                _checksum(payload),
                1 if valid else 0,
                problems,
                "published" if valid else "failed",
            ),
            ("feed.publish", "feed_publication", reference, str(payload["kind"])),
        )
    observability.log_event(
        "feed.published" if valid else "feed.failed",
        entity="feed_publication",
        reference=reference,
        actor=who,
        detail=f"{payload['kind']} {problems} problems",
    )
    if not valid:
        raise ConflictError(
            f"feed failed contract validation with {problems} problem(s); recorded as {reference}",
            code="feed_invalid",
        )
    result = get_publication(store, reference).to_dict()
    presented = _presented(payload, validation, feed_format)
    result["validation"] = validation
    result["content" if feed_format == "csv" else "payload"] = presented[
        "content" if feed_format == "csv" else "payload"
    ]
    return result


def feed_health(store: Store, on_date: str, *, at_min: int) -> values.Report:
    """Stale-feed detection: age of the newest publish per kind.

    A full feed refreshes every kind it carries. A kind with no
    publication that day, or one older than its threshold, is
    stale and named; the verdict is partial while any kind is.
    """
    day = values.judged_day(on_date)
    moment = values.int_range(at_min, "at_min", 0, running.MAX_EVENT_MIN)
    kinds: list[values.Report] = []
    for kind, threshold in feed_contract.STALE_AFTER_MIN.items():
        row = store.fetchone(
            "SELECT reference, generated_min FROM feed_publications "
            "WHERE feed_date = ? AND status = 'published' "
            "AND (feed_kind = ? OR feed_kind = 'full') "
            "ORDER BY generated_min DESC, id DESC LIMIT 1",
            (day, kind),
        )
        age = moment - int(row["generated_min"]) if row is not None else None
        stale = age is None or age > threshold or age < 0
        kinds.append(
            {
                "kind": kind,
                "threshold_min": threshold,
                "age_min": age,
                "stale": stale,
                "latest_reference": row["reference"] if row is not None else None,
                "generated_min": int(row["generated_min"]) if row is not None else None,
            }
        )
    stale_kinds = [str(entry["kind"]) for entry in kinds if entry["stale"]]
    return values.dated_entry(
        values.parse_date(day),
        at=values.format_clock(moment),
        status="degraded" if stale_kinds else "ok",
        stale_kinds=stale_kinds,
        kinds=kinds,
        partial=bool(stale_kinds),
    )
