"""Passenger notices for a disruption, split from alterations.

Rewriting dated services (:mod:`railora.disruption_alterations`)
and telling passengers about it are different concerns: a notice is
channelled information -- station, onboard or online -- issued
against a live disruption and withdrawable, with no effect on the
services themselves.
"""

from __future__ import annotations

from dataclasses import dataclass

from railora import disruptions, network, records, values
from railora.disruption_alterations import require_live_disruption
from railora.disruptions import get_disruption
from railora.errors import StateError, ValidationError
from railora.records import get_one
from railora.store import Store, utc_now_iso

NOTICE_CHANNELS = ("station", "onboard", "online")


@dataclass(frozen=True)
class Notice(records.Record):
    id: int
    reference: str
    disruption_reference: str
    channel: str
    station_code: str | None
    message: str
    issued_on: str
    issued_min: int
    status: str
    issued_by: str

    presentation_drop = ("issued_min",)

    def presentation_extra(self) -> dict[str, object]:
        return {"issued_at": values.format_clock(self.issued_min)}


_notice_from_row = records.row_factory(Notice)
_NOTICE_SELECT = (
    "SELECT n.*, d.reference AS disruption_reference FROM disruption_notices n "
    "JOIN disruptions d ON d.id = n.disruption_id "
)


def issue_notice(
    store: Store,
    actor: str | None,
    reference: str,
    *,
    channel: str,
    message: str,
    issued_on: str,
    issued_min: int,
    station: str | None = None,
) -> Notice:
    """Publish a passenger information notice for a live disruption."""
    notice_channel = values.require_choice(channel, NOTICE_CHANNELS, field="channel")
    notice_message = values.require_text(message, field="message", max_length=500)
    notice_day = values.parse_date(issued_on, field="issued date")
    notice_clock = values.require_int_range(issued_min, field="issued_min", minimum=0, maximum=1439)
    if notice_channel == "station" and station is None:
        raise ValidationError("a station notice needs the station it is shown at")
    with store.mutation(actor) as who:
        parent_notice = get_disruption(store, reference)
        require_live_disruption(parent_notice)
        if disruptions.moment(notice_day.isoformat(), notice_clock) < disruptions.moment(
            parent_notice.declared_on, parent_notice.declared_min
        ):
            raise ValidationError("a notice cannot predate its disruption")
        notice_station = network.require_station_code(store, station) if station else None
        notice_reference = records.new_reference(store, "disruption_notices", "N")
        store.insert_id(
            "INSERT INTO disruption_notices(reference, disruption_id, channel, "
            "station_code, message, issued_on, issued_min, issued_by, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                notice_reference,
                parent_notice.id,
                notice_channel,
                notice_station,
                notice_message,
                notice_day.isoformat(),
                notice_clock,
                who,
                utc_now_iso(),
            ),
        )
        store.audit(who, "disruption.notice", "disruption", parent_notice.reference, notice_channel)
    return get_notice(store, notice_reference)


def get_notice(store: Store, reference: str) -> Notice:
    wanted_notice = values.normalise_reference(reference)
    return get_one(
        store,
        _NOTICE_SELECT + "WHERE n.reference = ?",
        wanted_notice,
        _notice_from_row,
        "notice",
    )


def list_notices(store: Store, reference: str, *, status: str | None = None) -> list[Notice]:
    wanted_notice_status = values.choice_or_none(status, ("issued", "withdrawn"), field="status")
    parent_for_notices = get_disruption(store, reference)
    return store.query(
        _NOTICE_SELECT + "WHERE n.disruption_id = ? AND (? IS NULL OR n.status = ?) "
        "ORDER BY n.issued_on, n.issued_min, n.reference",
        (parent_for_notices.id, wanted_notice_status, wanted_notice_status),
        _notice_from_row,
    )


def withdraw_notice(store: Store, actor: str | None, reference: str) -> Notice:
    with store.mutation(actor) as who:
        moving_notice = get_notice(store, reference)
        if moving_notice.status != "issued":
            raise StateError(
                f"notice {moving_notice.reference} is already {moving_notice.status}",
                code="notice_not_issued",
            )
        store.execute(
            "UPDATE disruption_notices SET status = 'withdrawn' WHERE id = ?",
            (moving_notice.id,),
        )
        store.audit(who, "notice.withdrawn", "disruption_notice", moving_notice.reference, "")
    return get_notice(store, reference)
