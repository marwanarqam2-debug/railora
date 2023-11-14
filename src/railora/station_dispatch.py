"""Platform dispatch: the train-ready procedure at a station platform.

Dispatch is where a timetable becomes a train leaving. One record
covers one dated service at one platform, worked by a named
dispatcher: the checklist (doors checked, platform clear, signal
observed) must be complete before the train may be called ready, a
ready train may be held only with a stated reason, and a held train
must be re-readied before it can be dispatched -- nobody waves a held
train away on the strength of an earlier check. The service must
actually stop at that station and platform, and the dispatcher must
be qualified for the station, so the record cannot describe a
departure that could not have happened. Delay against the booked
departure is derived from the timetable stop, never typed in.
"""

from __future__ import annotations

from dataclasses import dataclass

from railora import crew, network, records, timetable, values
from railora.errors import ConflictError, Transitions, require_transition
from railora.store import Store, utc_now_iso
from railora.values import choice_or_none, require_choice, require_int_range

DISPATCH_STATUSES = ("planned", "ready", "dispatched", "held", "cancelled")
CHECKLIST_STEPS = ("doors_checked", "platform_clear", "signal_observed")
_DISPATCH_TRANSITIONS: Transitions = {
    "planned": ("ready", "held", "cancelled"),
    "ready": ("dispatched", "held", "cancelled"),
    "held": ("ready", "cancelled"),
    "dispatched": (),
    "cancelled": (),
}


@dataclass(frozen=True)
class PlatformDispatch(records.Record):
    id: int
    reference: str
    station_code: str
    platform: int
    service_id: int
    service_code: str
    service_date: str
    dispatcher_code: str
    status: str
    doors_checked: bool
    platform_clear: bool
    signal_observed: bool
    ready_min: int | None
    dispatched_min: int | None
    booked_departure_min: int | None
    hold_reason: str
    created_by: str

    presentation_drop = (
        "id",
        "service_id",
        "ready_min",
        "dispatched_min",
        "booked_departure_min",
    )

    @property
    def checklist_complete(self) -> bool:
        return self.doors_checked and self.platform_clear and self.signal_observed

    @property
    def missing_steps(self) -> list[str]:
        return [step for step in CHECKLIST_STEPS if not getattr(self, step)]

    @property
    def delay_min(self) -> int | None:
        """Minutes after the booked departure the train actually left."""
        if self.dispatched_min is None or self.booked_departure_min is None:
            return None
        return self.dispatched_min - self.booked_departure_min

    def presentation_extra(self) -> values.Report:
        return {
            "checklist_complete": self.checklist_complete,
            "missing_steps": self.missing_steps,
            "ready_at": values.format_clock(self.ready_min) if self.ready_min else None,
            "dispatched_at": (
                values.format_clock(self.dispatched_min) if self.dispatched_min else None
            ),
            "booked_departure": (
                values.format_clock(self.booked_departure_min)
                if self.booked_departure_min is not None
                else None
            ),
            "delay_min": self.delay_min,
        }


_DISPATCH_SELECT = (
    "SELECT d.*, s.code AS service_code, s.service_date AS service_date, "
    "st.departure_min AS booked_departure_min FROM platform_dispatches d "
    "JOIN services s ON s.id = d.service_id "
    "LEFT JOIN stops st ON st.service_id = d.service_id "
    "AND st.station_code = d.station_code AND st.platform = d.platform "
)
_dispatch_from_row = records.row_factory(PlatformDispatch)
get_dispatch = records.reference_getter(
    _DISPATCH_SELECT + "WHERE d.reference = ?", _dispatch_from_row, "platform dispatch"
)


def plan_dispatch(
    store: Store,
    actor: str | None,
    station_code: str,
    service_code: str,
    service_date: str,
    *,
    platform: int,
    dispatcher_code: str,
) -> PlatformDispatch:
    """Open a dispatch record for a service that stops at this platform."""
    wanted_platform = require_int_range(platform, field="platform", minimum=1, maximum=40)
    with store.mutation(actor) as who:
        station = network.get_station(store, station_code)
        if wanted_platform > station.platforms:
            raise ConflictError(
                f"{station.code} has {station.platforms} platforms, not {wanted_platform}",
                code="dispatch_platform_unknown",
            )
        service = timetable.get_service(store, service_code, service_date)
        stop = store.fetchone(
            "SELECT departure_min FROM stops WHERE service_id = ? AND station_code = ? "
            "AND platform = ?",
            (service.id, station.code, wanted_platform),
        )
        if stop is None or stop["departure_min"] is None:
            raise ConflictError(
                f"{service.code} on {service.service_date} does not depart "
                f"{station.code} platform {wanted_platform}",
                code="dispatch_no_departure",
            )
        dispatcher = crew.get_member(store, dispatcher_code)
        if station.code not in dispatcher.qualifications:
            raise ConflictError(
                f"{dispatcher.code} is not qualified for {station.code}, so cannot dispatch there",
                code="dispatch_unqualified",
            )
        clash = store.fetchone(
            "SELECT reference FROM platform_dispatches WHERE service_id = ? "
            "AND station_code = ? AND status IN ('planned', 'ready', 'held')",
            (service.id, station.code),
        )
        if clash is not None:
            raise ConflictError(
                f"dispatch {clash['reference']} already covers this departure",
                code="dispatch_exists",
            )
        reference = records.new_reference(store, "platform_dispatches", "PD")
        store.execute(
            "INSERT INTO platform_dispatches(reference, station_code, platform, "
            "service_id, dispatcher_code, created_by, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                reference,
                station.code,
                wanted_platform,
                service.id,
                dispatcher.code,
                who,
                utc_now_iso(),
            ),
        )
        store.audit(
            who,
            "dispatch.plan",
            "platform_dispatch",
            reference,
            f"{service.code} {service.service_date} {station.code} p{wanted_platform}",
        )
    return get_dispatch(store, reference)


def record_checklist(
    store: Store,
    actor: str | None,
    reference: str,
    *,
    doors_checked: bool = False,
    platform_clear: bool = False,
    signal_observed: bool = False,
) -> PlatformDispatch:
    """Tick checklist steps; steps only ever accumulate before dispatch."""
    steps = {
        "doors_checked": doors_checked,
        "platform_clear": platform_clear,
        "signal_observed": signal_observed,
    }
    if not any(steps.values()):
        raise ConflictError("name at least one checklist step", code="dispatch_no_steps")
    with store.mutation(actor) as who:
        dispatch = get_dispatch(store, reference)
        if dispatch.status not in ("planned", "held"):
            raise ConflictError(
                f"checklist is closed once dispatch is {dispatch.status}",
                code="dispatch_checklist_closed",
            )
        store.execute(
            "UPDATE platform_dispatches SET doors_checked = MAX(doors_checked, ?), "
            "platform_clear = MAX(platform_clear, ?), "
            "signal_observed = MAX(signal_observed, ?) WHERE id = ?",
            (
                int(doors_checked),
                int(platform_clear),
                int(signal_observed),
                dispatch.id,
            ),
        )
        done = ", ".join(step for step, ticked in steps.items() if ticked)
        store.audit(who, "dispatch.checklist", "platform_dispatch", dispatch.reference, done)
    return get_dispatch(store, reference)


def transition_dispatch(
    store: Store,
    actor: str | None,
    reference: str,
    target: str,
    *,
    at_min: int | None = None,
    reason: str = "",
) -> PlatformDispatch:
    """Ready, hold, dispatch or cancel, with the checklist as the gate."""
    wanted = require_choice(target, DISPATCH_STATUSES, field="status")
    minute = (
        require_int_range(at_min, field="at", minimum=0, maximum=2879)
        if at_min is not None
        else None
    )
    why = values.optional_text(reason, field="reason", max_length=500)
    with store.mutation(actor) as who:
        dispatch = get_dispatch(store, reference)
        require_transition(
            f"dispatch {dispatch.reference}", dispatch.status, wanted, _DISPATCH_TRANSITIONS
        )
        if wanted == "ready":
            if not dispatch.checklist_complete:
                raise ConflictError(
                    "train is not ready: still missing " + ", ".join(dispatch.missing_steps),
                    code="dispatch_checklist_incomplete",
                )
            if minute is None:
                raise ConflictError(
                    "ready needs the minute it became ready", code="dispatch_no_time"
                )
            store.execute(
                "UPDATE platform_dispatches SET status = 'ready', ready_min = ?, "
                "hold_reason = '' WHERE id = ?",
                (minute, dispatch.id),
            )
        elif wanted == "held":
            if not why:
                raise ConflictError("holding a train needs a reason", code="dispatch_hold_reason")
            store.execute(
                "UPDATE platform_dispatches SET status = 'held', hold_reason = ? WHERE id = ?",
                (why, dispatch.id),
            )
        elif wanted == "dispatched":
            if minute is None:
                raise ConflictError(
                    "dispatch needs the minute the train left", code="dispatch_no_time"
                )
            if dispatch.ready_min is not None and minute < dispatch.ready_min:
                raise ConflictError(
                    "a train cannot leave before it was ready", code="dispatch_before_ready"
                )
            store.execute(
                "UPDATE platform_dispatches SET status = 'dispatched', "
                "dispatched_min = ? WHERE id = ?",
                (minute, dispatch.id),
            )
        else:  # cancelled
            store.execute(
                "UPDATE platform_dispatches SET status = 'cancelled' WHERE id = ?",
                (dispatch.id,),
            )
        store.audit(
            who,
            f"dispatch.{wanted}",
            "platform_dispatch",
            dispatch.reference,
            why or (values.format_clock(minute) if minute is not None else ""),
        )
    return get_dispatch(store, reference)


def list_dispatches(
    store: Store,
    *,
    station_code: str | None = None,
    status: str | None = None,
    service_date: str | None = None,
) -> list[PlatformDispatch]:
    station = network.station_code_or_none(store, station_code)
    day = values.date_or_none(service_date, field="service_date")
    return records.filtered_list(
        store,
        _DISPATCH_SELECT,
        ("d.station_code", "d.status", "s.service_date"),
        (station, choice_or_none(status, DISPATCH_STATUSES, field="status"), day),
        "s.service_date, st.departure_min, d.station_code, d.platform",
        _dispatch_from_row,
    )


def dispatch_report(store: Store, from_date: str, to_date: str) -> values.Report:
    """Dispatch punctuality and holds by station over a range."""
    first, last = values.year_range_text(from_date, to_date)
    rows = store.query(
        "SELECT d.station_code AS station, COUNT(*) AS dispatches, "
        "SUM(d.status = 'dispatched') AS dispatched, "
        "SUM(d.status = 'held') AS held, "
        "SUM(d.status = 'cancelled') AS cancelled, "
        "COALESCE(SUM(CASE WHEN d.status = 'dispatched' "
        "THEN d.dispatched_min - st.departure_min END), 0) AS delay_minutes, "
        "SUM(d.status = 'dispatched' AND d.dispatched_min <= st.departure_min + 2) "
        "AS on_time FROM platform_dispatches d "
        "JOIN services s ON s.id = d.service_id "
        "LEFT JOIN stops st ON st.service_id = d.service_id "
        "AND st.station_code = d.station_code AND st.platform = d.platform "
        "WHERE s.service_date BETWEEN ? AND ? GROUP BY d.station_code "
        "ORDER BY d.station_code",
        (first, last),
        records.dict_factory(
            "station",
            "dispatches",
            "dispatched",
            "held",
            "cancelled",
            "delay_minutes",
            "on_time",
            int_fields=(
                "dispatches",
                "dispatched",
                "held",
                "cancelled",
                "delay_minutes",
                "on_time",
            ),
        ),
    )
    for row in rows:
        row["on_time_percent"] = values.ratio_percent(
            records.as_int(row["on_time"]), records.as_int(row["dispatched"])
        )
        row["mean_delay_min"] = values.mean_or_none(
            records.as_int(row["delay_minutes"]), records.as_int(row["dispatched"])
        )
    return {**values.range_fields(first, last), "stations": rows}
