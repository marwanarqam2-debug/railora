"""Passenger weather notices: advice published, tied to its cause.

Alerts say what the weather is doing; notices are what the railway
tells passengers about it, and the two must not drift apart. A
notice is drafted with a headline, body, channel and validity,
optionally tied to the reading or restriction that caused it and
the station it speaks for. Publishing is a second person's act
where the notice announces a closure, because telling passengers a
line is closed is an operational decision, not copywriting.
Withdrawal needs a reason. Notices whose validity has passed are
expired by the digest, never silently deleted, so what passengers
were told on the day can always be reconstructed.
"""

from __future__ import annotations

from dataclasses import dataclass

from railora import network, records, values, weather
from railora import weather_restrictions as restrictions
from railora.errors import StateError, ValidationError, second_person
from railora.records import insert_register
from railora.store import Store

CHANNELS = ("station", "onboard", "website", "app", "all")
NOTICE_STATUSES = ("draft", "published", "withdrawn", "expired")


@dataclass(frozen=True)
class WeatherNotice(records.ReferencedRecord):
    id: int
    reference: str
    headline: str
    body: str
    channel: str
    station_code: str | None
    reading_reference: str | None
    restriction_reference: str | None
    valid_from: str
    valid_to: str
    status: str
    published_by: str | None
    published_on: str | None
    withdrawn_by: str | None
    withdraw_reason: str
    created_by: str

    def in_validity(self, on_date: str) -> bool:
        """Whether the notice speaks for the given day."""
        return self.valid_from <= on_date <= self.valid_to


_notice_from_row = records.row_factory(WeatherNotice)
get_notice = records.reference_getter(
    "SELECT * FROM weather_notices WHERE reference = ?",
    _notice_from_row,
    "weather notice",
    "notice_missing",
)


def draft_notice(
    store: Store,
    actor: str,
    *,
    headline: str,
    body: str,
    channel: str,
    valid_from: str,
    valid_to: str,
    station_code: values.MaybeStr = None,
    reading_reference: values.MaybeStr = None,
    restriction_reference: values.MaybeStr = None,
) -> WeatherNotice:
    """Draft a passenger notice, tied to its cause where one is named."""
    with store.mutation(actor) as who:
        notice_channel = values.require_choice(channel, CHANNELS, field="channel")
        if not headline.strip() or not body.strip():
            raise ValidationError(
                "a notice needs a headline and a body passengers can act on",
                code="notice_text",
            )
        start = values.parse_date(valid_from, field="valid_from")
        end = values.parse_date(valid_to, field="valid_to")
        if end < start:
            raise ValidationError(
                "notice validity runs backwards", code="notice_validity"
            )
        if (end - start).days > 31:
            raise ValidationError(
                "a weather notice speaks for at most thirty-one days",
                code="notice_validity",
            )
        station = (
            network.require_station_code(store, station_code)
            if station_code is not None
            else None
        )
        notices_reading = (
            weather.get_reading(store, reading_reference).reference
            if reading_reference is not None
            else None
        )
        restriction = (
            restrictions.get_restriction(store, restriction_reference).reference
            if restriction_reference is not None
            else None
        )
        reference = records.new_reference(store, "weather_notices", "WN")
        insert_register(
            store,
            who,
            "weather_notices",
            ("weather.notice_draft", "weather_notice", reference, notice_channel),
            reference,
            headline=headline.strip(),
            body=body.strip(),
            channel=notice_channel,
            valid_from=start.isoformat(),
            valid_to=end.isoformat(),
            station_code=station,
            reading_reference=notices_reading,
            restriction_reference=restriction,
            status="draft",
        )
        return get_notice(store, reference)


def _announces_closure(store: Store, notice: WeatherNotice) -> bool:
    if notice.restriction_reference is None:
        return False
    notices_row = restrictions.get_restriction(store, notice.restriction_reference)
    return notices_row.kind == "closure"


def publish_notice(
    store: Store, actor: str, reference: str, *, on_date: str
) -> WeatherNotice:
    """Publish a draft; closure notices need a second person."""
    with store.mutation(actor) as who:
        notices_notice = get_notice(store, reference)
        if notices_notice.status != "draft":
            raise StateError(
                f"notice {notices_notice.reference} is {notices_notice.status} "
                "and cannot be published",
                code="notice_state",
            )
        publish_day = values.judged_day(on_date)
        if publish_day > notices_notice.valid_to:
            raise ValidationError(
                "the notice validity has already passed", code="notice_validity"
            )
        if _announces_closure(store, notices_notice):
            second_person(who, notices_notice.created_by, "publishing a closure notice")
        store.execute(
            "UPDATE weather_notices SET status = 'published', published_by = ?, "
            "published_on = ? WHERE reference = ?",
            (who, publish_day, notices_notice.reference),
        )
        store.audit(
            who,
            "weather.notice_publish",
            "weather_notice",
            notices_notice.reference,
            "",
        )
        return get_notice(store, notices_notice.reference)


def withdraw_notice(
    store: Store, actor: str, reference: str, *, reason: str
) -> WeatherNotice:
    """Withdraw a published notice, reason stated."""
    with store.mutation(actor) as who:
        notices_notice = get_notice(store, reference)
        if notices_notice.status != "published":
            raise StateError(
                f"notice {notices_notice.reference} is {notices_notice.status} "
                "and cannot be withdrawn",
                code="notice_state",
            )
        if not reason.strip():
            raise ValidationError(
                "withdrawing passenger advice needs a reason", code="notice_reason"
            )
        store.execute(
            "UPDATE weather_notices SET status = 'withdrawn', withdrawn_by = ?, "
            "withdraw_reason = ? WHERE reference = ?",
            (who, reason.strip(), notices_notice.reference),
        )
        store.audit(
            who,
            "weather.notice_withdraw",
            "weather_notice",
            notices_notice.reference,
            reason,
        )
        return get_notice(store, notices_notice.reference)


def list_notices(
    store: Store,
    *,
    status: values.MaybeStr = None,
    channel: values.MaybeStr = None,
    station_code: values.MaybeStr = None,
    on_date: values.MaybeStr = None,
) -> list[WeatherNotice]:
    """Notices by state, channel, station or the day they speak for."""
    notices_rows = store.fetchall(
        "SELECT * FROM weather_notices "
        "WHERE (? IS NULL OR status = ?) AND (? IS NULL OR channel = ?) "
        "AND (? IS NULL OR station_code = ?) "
        "AND (? IS NULL OR (valid_from <= ? AND valid_to >= ?)) "
        "ORDER BY valid_from, reference",
        (
            status,
            values.choice_or_none(status, NOTICE_STATUSES, field="status"),
            channel,
            values.choice_or_none(channel, CHANNELS, field="channel"),
            station_code,
            station_code,
            on_date,
            on_date,
            on_date,
        ),
    )
    return [_notice_from_row(notices_row) for notices_row in notices_rows]


def expire_notices(store: Store, actor: str, *, on_date: str) -> values.Report:
    """Expire published notices whose validity has passed."""
    with store.mutation(actor) as who:
        expire_day = values.judged_day(on_date)
        notices_stale = [
            notices_notice
            for notices_notice in list_notices(store, status="published")
            if notices_notice.valid_to < expire_day
        ]
        for notices_notice in notices_stale:
            store.execute(
                "UPDATE weather_notices SET status = 'expired' WHERE reference = ?",
                (notices_notice.reference,),
            )
            store.audit(
                who,
                "weather.notice_expire",
                "weather_notice",
                notices_notice.reference,
                "",
            )
        return {
            "on_date": expire_day,
            "expired": [notices_notice.reference for notices_notice in notices_stale],
            "expired_total": len(notices_stale),
            "partial": False,
        }


def notice_digest(store: Store, on_date: str) -> values.Report:
    """What passengers are being told today, by channel and station."""
    digest_day = values.judged_day(on_date)
    notices_live = list_notices(store, status="published", on_date=digest_day)
    drafts = list_notices(store, status="draft", on_date=digest_day)
    by_channel: dict[str, int] = {}
    for notices_notice in notices_live:
        by_channel[notices_notice.channel] = (
            by_channel.get(notices_notice.channel, 0) + 1
        )
    closure_notices = [
        notices_notice.reference
        for notices_notice in notices_live
        if _announces_closure(store, notices_notice)
    ]
    return {
        "on_date": digest_day,
        "published": [notices_notice.reference for notices_notice in notices_live],
        "published_total": len(notices_live),
        "by_channel": by_channel,
        "closure_notices": closure_notices,
        "drafts_waiting": [notices_notice.reference for notices_notice in drafts],
        "partial": bool(closure_notices or drafts),
    }
