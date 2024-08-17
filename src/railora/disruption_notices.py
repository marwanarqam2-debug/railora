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
from railora.records import insert_register
from railora.store import Store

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

    presentation_clocks = (("issued_at", "issued_min"),)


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
    notice_clock = values.require_int_range(
        issued_min, field="issued_min", minimum=0, maximum=1439
    )
    if notice_channel == "station" and station is None:
        raise ValidationError("a station notice needs the station it is shown at")
    with store.mutation(actor) as who:
        parent_notice = get_disruption(store, reference)
        require_live_disruption(parent_notice)
        if disruptions.moment(
            notice_day.isoformat(), notice_clock
        ) < disruptions.moment(parent_notice.declared_on, parent_notice.declared_min):
            raise ValidationError("a notice cannot predate its disruption")
        notice_station = (
            network.require_station_code(store, station) if station else None
        )
        notice_reference = records.new_reference(store, "disruption_notices", "N")
        insert_register(
            store,
            who,
            "disruption_notices",
            (
                "disruption.notice",
                "disruption",
                parent_notice.reference,
                notice_channel,
            ),
            reference=notice_reference,
            disruption_id=parent_notice.id,
            channel=notice_channel,
            station_code=notice_station,
            message=notice_message,
            issued_on=notice_day.isoformat(),
            issued_min=notice_clock,
            stamp=("issued_by", "created_at"),
        )
    return get_notice(store, notice_reference)


get_notice = records.reference_getter(
    _NOTICE_SELECT + "WHERE n.reference = ?", _notice_from_row, "notice"
)


_list_notices = records.list_factory(
    _NOTICE_SELECT,
    _notice_from_row,
    "n.issued_on, n.issued_min, n.reference",
    (
        records.value_filter("disruption_id", "n.disruption_id"),
        records.choice_filter(
            "status", "n.status", ("issued", "withdrawn"), field="status"
        ),
    ),
)


def list_notices(
    store: Store, reference: str, *, status: str | None = None
) -> list[Notice]:
    return _list_notices(
        store, disruption_id=get_disruption(store, reference).id, status=status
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
        store.audit(
            who, "notice.withdrawn", "disruption_notice", moving_notice.reference, ""
        )
    return get_notice(store, reference)
