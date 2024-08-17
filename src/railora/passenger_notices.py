"""Passenger announcements: the notice lifecycle across channels.

A disruption notice (:mod:`railora.disruption_notices`) tells
passengers about one disruption; a passenger notice is the
general announcement register -- station, onboard, online, PA
and display channels, a dated validity window, and optional
links to the station, dated service, disruption or weather
notice it concerns. Drafts are prepared, publishing puts a
notice in front of passengers, and expiry or withdrawal takes
it down with attribution. The live list at a moment is a query
over the window, and coverage judges whether live disruptions
and altered services actually have a published notice telling
anyone -- the gap passengers feel first.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar

from railora import network, observability, records, timetable, values
from railora.errors import ConflictError, Transitions
from railora.records import choice_filters, insert_register
from railora.store import Store

NOTICE_CHANNELS = ("station", "onboard", "online", "pa", "display", "all")
NOTICE_SEVERITIES = ("info", "warning", "severe")
NOTICE_STATUSES = ("draft", "published", "expired", "withdrawn")
STATION_CHANNELS = ("station", "pa", "display")
_NOTICE_TRANSITIONS: Transitions = {
    "draft": ("published", "withdrawn"),
    "published": ("expired", "withdrawn"),
    "expired": (),
    "withdrawn": (),
}


@dataclass(frozen=True)
class NoticeDraft:
    """One announcement as drafted, before the register judges it.

    Headline, channel, validity window and optional links travel
    together from CLI, interchange import and tests into
    :func:`create_notice`, stated once instead of as fourteen
    loose keyword arguments in the same order everywhere.
    """

    headline: str
    body: str
    channel: str
    valid_on: str
    valid_from_min: int
    valid_to_min: int
    severity: str = "info"
    station_code: str | None = None
    service_code: str | None = None
    service_date: str | None = None
    disruption_reference: str | None = None
    weather_notice_reference: str | None = None


@dataclass(frozen=True)
class PassengerNotice(records.ReferencedRecord):
    id: int
    reference: str
    headline: str
    body: str
    channel: str
    severity: str
    station_code: str | None
    service_id: int | None
    disruption_id: int | None
    weather_notice_reference: str | None
    valid_on: str
    valid_from_min: int
    valid_to_min: int
    status: str
    published_by: str | None
    published_min: int | None
    closed_by: str | None
    closed_min: int | None
    close_reason: str
    created_by: str
    created_at: str
    service_code: str | None = None
    service_date: str | None = None
    disruption_reference: str | None = None

    presentation_drop_extra = (
        "service_id",
        "disruption_id",
        "valid_from_min",
        "valid_to_min",
        "published_min",
        "closed_min",
    )
    presentation_rename: ClassVar[dict[str, str]] = {
        "station_code": "station",
        "weather_notice_reference": "weather_notice",
    }
    presentation_clocks = (
        ("valid_from", "valid_from_min"),
        ("valid_to", "valid_to_min"),
        ("published_at", "published_min"),
        ("closed_at", "closed_min"),
    )

    def live_at(self, on_date: str, at_min: int) -> bool:
        """Whether passengers see this notice at the stated moment."""
        return (
            self.status == "published"
            and self.valid_on == on_date
            and self.valid_from_min <= at_min < self.valid_to_min
        )


_NOTICE_SELECT = (
    "SELECT n.*, s.code AS service_code, s.service_date AS service_date, "
    "d.reference AS disruption_reference FROM passenger_notices n "
    "LEFT JOIN services s ON s.id = n.service_id "
    "LEFT JOIN disruptions d ON d.id = n.disruption_id "
)
_notice_from_row = records.row_factory(PassengerNotice)

get_notice = records.reference_getter(
    _NOTICE_SELECT + "WHERE n.reference = ?", _notice_from_row, "passenger notice"
)

list_notices = records.list_factory(
    _NOTICE_SELECT,
    _notice_from_row,
    "n.valid_on, n.valid_from_min, n.reference",
    (
        records.date_filter("on_date", "n.valid_on", field="date"),
        records.station_filter("n.station_code"),
        *choice_filters(
            ("status", "n.status", NOTICE_STATUSES),
            ("channel", "n.channel", NOTICE_CHANNELS),
            ("severity", "n.severity", NOTICE_SEVERITIES),
        ),
    ),
)


def create_notice(
    store: Store, actor: str | None, draft: NoticeDraft
) -> PassengerNotice:
    """Draft one announcement, linked to what it concerns.

    Station channels must name their station; a service link
    names code and date together; disruption and weather links
    resolve by reference. An unlinked notice is network-wide.
    """
    checked_headline = values.require_text(
        draft.headline, field="headline", max_length=160
    )
    checked_body = values.require_text(draft.body, field="body", max_length=1000)
    checked_channel = values.require_choice(
        draft.channel, NOTICE_CHANNELS, field="channel"
    )
    checked_severity = values.require_choice(
        draft.severity, NOTICE_SEVERITIES, field="severity"
    )
    valid_day = values.judged_day(draft.valid_on)
    valid_from = values.int_range(draft.valid_from_min, "valid_from_min", 0, 2879)
    valid_to = values.int_range(draft.valid_to_min, "valid_to_min", 1, 2879)
    if valid_to <= valid_from:
        raise ConflictError(
            "notice validity must end after it starts", code="notice_validity_window"
        )
    if checked_channel in STATION_CHANNELS and not draft.station_code:
        raise ConflictError(
            f"a {checked_channel} notice must name its station",
            code="notice_station_required",
        )
    if bool(draft.service_code) != bool(draft.service_date):
        raise ConflictError(
            "a service link names service code and date together",
            code="notice_service_link",
        )
    with store.mutation(actor) as who:
        station = (
            network.require_station_code(store, draft.station_code)
            if draft.station_code
            else None
        )
        service_id = (
            timetable.get_service(
                store, draft.service_code or "", draft.service_date or ""
            ).id
            if draft.service_code
            else None
        )
        disruption_id = records.linked_reference_id(
            store,
            "disruptions",
            draft.disruption_reference,
            "disruption",
            "disruption_missing",
        )
        weather_reference = records.linked_reference(
            store,
            "weather_notices",
            draft.weather_notice_reference,
            "weather notice",
            "weather_notice_missing",
        )
        reference = records.new_reference(store, "passenger_notices", "PN")
        insert_register(
            store,
            who,
            "passenger_notices",
            ("notice.create", "passenger_notice", reference, checked_channel),
            reference,
            headline=checked_headline,
            body=checked_body,
            channel=checked_channel,
            severity=checked_severity,
            station_code=station,
            service_id=service_id,
            disruption_id=disruption_id,
            weather_notice_reference=weather_reference,
            valid_on=valid_day,
            valid_from_min=valid_from,
            valid_to_min=valid_to,
        )
    return get_notice(store, reference)


def transition_notice(
    store: Store,
    actor: str | None,
    reference: str,
    target: str,
    *,
    at_min: int,
    reason: str = "",
) -> PassengerNotice:
    """Publish, expire or withdraw a notice at a stated minute.

    Publishing after the validity window has closed is refused:
    passengers cannot be told yesterday's news as if it were
    live. Closing records who took it down and why.
    """
    wanted = values.require_choice(
        target, ("published", "expired", "withdrawn"), field="status"
    )
    moment = values.int_range(at_min, "at_min", 0, 2879)
    close_reason = values.optional_text(reason, field="reason", max_length=300)

    def guard(_who: str, notice: PassengerNotice, move: str) -> None:
        if move == "published" and moment >= notice.valid_to_min:
            raise ConflictError(
                f"notice {notice.reference} validity ended at "
                f"{values.format_clock(notice.valid_to_min)}; draft a new one",
                code="notice_validity_passed",
            )

    moved_by: list[str] = []

    def extra(who: str, _notice: PassengerNotice, move: str) -> dict[str, object]:
        moved_by.append(who)
        if move == "published":
            return {"published_by": who, "published_min": moment}
        return {"closed_by": who, "closed_min": moment, "close_reason": close_reason}

    notice_spec = records.TransitionSpec(
        statuses=("published", "expired", "withdrawn"),
        transitions=_NOTICE_TRANSITIONS,
        table="passenger_notices",
        label="passenger notice",
        action_prefix="notice.{wanted}",
        entity="passenger_notice",
    )
    moved = notice_spec.move(
        store,
        actor,
        wanted,
        lambda: get_notice(store, reference),
        lambda _row, _move: close_reason,
        guard,
        extra,
    )
    observability.log_event(
        f"notice.{wanted}",
        entity="passenger_notice",
        reference=reference,
        actor=moved_by[0],
    )
    return moved


def live_notices(
    store: Store,
    on_date: str,
    *,
    at_min: int,
    station_code: str | None = None,
    service_code: str | None = None,
) -> list[PassengerNotice]:
    """Notices passengers see at a moment, optionally scoped.

    A station scope shows that station's notices plus network
    and online ones; a service scope shows its own plus the
    disruption notices for alterations on it. Unscoped shows all.
    """
    day = values.judged_day(on_date)
    moment = values.int_range(at_min, "at_min", 0, 2879)
    station = (
        network.require_station_code(store, station_code) if station_code else None
    )
    service = (
        timetable.get_service(store, service_code, day).id if service_code else None
    )
    return store.query(
        _NOTICE_SELECT + "WHERE n.status = 'published' AND n.valid_on = ? "
        "AND n.valid_from_min <= ? AND ? < n.valid_to_min "
        "AND (? IS NULL OR n.station_code = ? OR n.station_code IS NULL) "
        "AND (? IS NULL OR n.service_id = ? OR n.service_id IS NULL) "
        "ORDER BY n.severity DESC, n.valid_from_min, n.reference",
        (day, moment, moment, station, station, service, service),
        _notice_from_row,
    )


@values.dated_report(key="on")
def coverage_report(store: Store, day: str) -> values.Report:
    """Whether live disruption and altered services told anyone.

    A live disruption with no published passenger notice linked
    to it, and a cancelled or altered service that day with no
    published notice naming the service or its disruption, are
    the two silences passengers experience as no information.
    """
    silent_disruptions = records.dict_rows(
        store,
        "SELECT d.reference AS reference, d.cause AS cause, "
        "d.severity AS severity, d.title AS title FROM disruptions d "
        "WHERE d.status IN ('declared', 'active') AND d.declared_on <= ? "
        "AND NOT EXISTS (SELECT 1 FROM passenger_notices n "
        "WHERE n.disruption_id = d.id AND n.status = 'published') "
        "ORDER BY d.reference",
        (day,),
    )
    silent_services = records.dict_rows(
        store,
        "SELECT s.code AS service, s.status AS status, a.kind AS alteration, "
        "a.reference AS alteration_reference FROM services s "
        "LEFT JOIN disruption_alterations a ON a.service_code = s.code "
        "AND a.service_date = s.service_date "
        "AND a.status IN ('planned', 'applied') "
        "WHERE s.service_date = ? "
        "AND (s.status = 'cancelled' OR a.id IS NOT NULL) "
        "AND NOT EXISTS (SELECT 1 FROM passenger_notices n "
        "WHERE n.status = 'published' AND (n.service_id = s.id "
        "OR n.disruption_id = a.disruption_id)) "
        "ORDER BY s.code",
        (day,),
    )
    published = store.scalar_int(
        "SELECT COUNT(*) AS n FROM passenger_notices WHERE status = 'published' AND valid_on = ?",
        (day,),
        "n",
    )
    return {
        "published_notices": published,
        "silent_disruptions": silent_disruptions,
        "silent_disruption_count": len(silent_disruptions),
        "silent_services": silent_services,
        "silent_service_count": len(silent_services),
        "covered": not silent_disruptions and not silent_services,
        "partial": bool(silent_disruptions or silent_services),
    }
