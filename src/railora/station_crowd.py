"""Crowd counts and crowd controls at stations.

Counting comes first: a headcount in one area against that area's
stated capacity, judged normal / busy / crowded / critical by fixed
thresholds derived at read time, so history re-judges consistently if
thresholds are ever retuned. Controls -- queues, one-way flows,
holding, entry metering, platform closure, exit-only -- are the
response, usually declared under a disruption; two live controls may
not claim the same area at the same time, because contradictory
instructions to a crowd are worse than none. Evacuation drills, the
last resort when counting and controlling are not enough, live in
railora.station_evacuation.
"""

from __future__ import annotations

from dataclasses import dataclass

from railora import network, records, values
from railora.errors import ConflictError, Transitions, require_transition
from railora.store import Store, utc_now_iso
from railora.values import choice_or_none, parse_date, require_choice, require_int_range

CROWD_AREAS = ("concourse", "platform", "gateline", "subway", "footbridge", "ticket_hall")
COUNT_SOURCES = ("manual", "sensor", "gateline", "cctv_estimate")
CONTROL_KINDS = ("queue", "one_way", "holding", "entry_metering", "platform_closure", "exit_only")
CONTROL_STATUSES = ("planned", "active", "lifted", "cancelled")
# Occupancy thresholds, percent of stated capacity.
_BUSY_PERCENT = 60
_CROWDED_PERCENT = 85
_CONTROL_TRANSITIONS: Transitions = {
    "planned": ("active", "cancelled"),
    "active": ("lifted",),
    "lifted": (),
    "cancelled": (),
}


def crowd_level(headcount: int, capacity: int) -> str:
    """Normal below 60% of capacity, busy to 85%, crowded to capacity."""
    percent = headcount * 100 / capacity
    if percent > 100:
        return "critical"
    if percent >= _CROWDED_PERCENT:
        return "crowded"
    if percent >= _BUSY_PERCENT:
        return "busy"
    return "normal"


@dataclass(frozen=True)
class CrowdCount(records.Record):
    id: int
    reference: str
    station_code: str
    area: str
    platform: int | None
    counted_on: str
    counted_min: int
    headcount: int
    capacity: int
    source: str
    disruption_id: int | None
    counted_by: str

    presentation_drop = ("id", "counted_min")

    @property
    def occupancy_percent(self) -> float:
        return round(self.headcount * 100 / self.capacity, 1)

    @property
    def level(self) -> str:
        return crowd_level(self.headcount, self.capacity)

    def presentation_extra(self) -> values.Report:
        return {
            "counted_at": values.format_clock(self.counted_min),
            "occupancy_percent": self.occupancy_percent,
            "level": self.level,
        }


@dataclass(frozen=True)
class CrowdControl(records.Record):
    id: int
    reference: str
    station_code: str
    kind: str
    area: str
    status: str
    starts_on: str
    starts_min: int
    ends_min: int
    reason: str
    disruption_id: int | None
    assistance_note: str
    lifted_min: int | None
    created_by: str

    presentation_drop = ("id", "starts_min", "ends_min", "starts_on", "lifted_min")

    def presentation_extra(self) -> values.Report:
        return {
            **records.clock_presentation(self.starts_min, self.ends_min, self.starts_on),
            "lifted_at": values.format_clock(self.lifted_min) if self.lifted_min else None,
        }


_COUNT_SELECT = "SELECT * FROM crowd_counts "
_CONTROL_SELECT = "SELECT * FROM crowd_controls "
_count_from_row = records.row_factory(CrowdCount)
_control_from_row = records.row_factory(CrowdControl)
get_count = records.reference_getter(
    _COUNT_SELECT + "WHERE reference = ?", _count_from_row, "crowd count"
)
get_control = records.reference_getter(
    _CONTROL_SELECT + "WHERE reference = ?", _control_from_row, "crowd control"
)


def _disruption_id(store: Store, reference: str | None) -> int | None:
    """Resolve an optional disruption reference, refusing unknown ones."""
    if not reference:
        return None
    row = store.fetchone(
        "SELECT id FROM disruptions WHERE reference = ?",
        (values.normalise_reference(reference),),
    )
    if row is None:
        raise ConflictError(f"disruption {reference} does not exist", code="disruption_not_found")
    return int(row["id"])


def _platform_for_area(
    store: Store, station_code: str, area: str, platform: int | None
) -> int | None:
    station = network.get_station(store, station_code)
    if area != "platform":
        if platform is not None:
            raise ConflictError(
                "only a platform count names a platform", code="crowd_platform_area"
            )
        return None
    if platform is None:
        raise ConflictError("a platform count must name its platform", code="crowd_platform_area")
    wanted = require_int_range(platform, field="platform", minimum=1, maximum=40)
    if wanted > station.platforms:
        raise ConflictError(
            f"{station.code} has {station.platforms} platforms, not {wanted}",
            code="crowd_platform_unknown",
        )
    return wanted


def record_count(
    store: Store,
    actor: str | None,
    station_code: str,
    *,
    area: str,
    counted_on: str,
    counted_min: int,
    headcount: int,
    capacity: int,
    source: str = "manual",
    platform: int | None = None,
    disruption_reference: str | None = None,
) -> CrowdCount:
    """Record one headcount against its area capacity."""
    chosen_area = require_choice(area, CROWD_AREAS, field="area")
    chosen_source = require_choice(source, COUNT_SOURCES, field="source")
    day = parse_date(counted_on, field="counted_on").isoformat()
    minute = require_int_range(counted_min, field="counted_at", minimum=0, maximum=1439)
    heads = require_int_range(headcount, field="headcount", minimum=0, maximum=1000000)
    room = require_int_range(capacity, field="capacity", minimum=1, maximum=1000000)
    with store.mutation(actor) as who:
        station = network.require_station_code(store, station_code)
        platform_no = _platform_for_area(store, station, chosen_area, platform)
        disruption = _disruption_id(store, disruption_reference)
        reference = records.new_reference(store, "crowd_counts", "CC")
        store.execute(
            "INSERT INTO crowd_counts(reference, station_code, area, platform, "
            "counted_on, counted_min, headcount, capacity, source, disruption_id, "
            "counted_by, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                reference,
                station,
                chosen_area,
                platform_no,
                day,
                minute,
                heads,
                room,
                chosen_source,
                disruption,
                who,
                utc_now_iso(),
            ),
        )
        store.audit(
            who,
            "crowd.count",
            "crowd_count",
            reference,
            f"{chosen_area} {heads}/{room} {crowd_level(heads, room)}",
        )
    return get_count(store, reference)


def list_counts(
    store: Store,
    *,
    station_code: str | None = None,
    counted_on: str | None = None,
    area: str | None = None,
) -> list[CrowdCount]:
    station = network.station_code_or_none(store, station_code)
    day = values.date_or_none(counted_on, field="counted_on")
    return records.filtered_list(
        store,
        _COUNT_SELECT,
        ("station_code", "counted_on", "area"),
        (station, day, choice_or_none(area, CROWD_AREAS, field="area")),
        "counted_on DESC, counted_min DESC, station_code, area",
        _count_from_row,
    )


def plan_control(
    store: Store,
    actor: str | None,
    station_code: str,
    *,
    kind: str,
    area: str,
    starts_on: str,
    starts_min: int,
    ends_min: int,
    reason: str,
    disruption_reference: str | None = None,
    assistance_note: str = "",
) -> CrowdControl:
    """Plan a queue / one-way / holding control for a stated window."""
    chosen_kind = require_choice(kind, CONTROL_KINDS, field="kind")
    chosen_area = require_choice(area, CROWD_AREAS, field="area")
    day = parse_date(starts_on, field="starts_on").isoformat()
    starts, ends = values.validated_window(starts_min, ends_min, field="crowd control")
    why = values.require_text(reason, field="reason", max_length=500)
    note = values.note_text(assistance_note)
    with store.mutation(actor) as who:
        station = network.require_station_code(store, station_code)
        disruption = _disruption_id(store, disruption_reference)
        clash = store.fetchone(
            "SELECT reference, kind FROM crowd_controls WHERE station_code = ? "
            "AND area = ? AND starts_on = ? AND status IN ('planned', 'active') "
            "AND starts_min < ? AND ? < ends_min ORDER BY starts_min LIMIT 1",
            (station, chosen_area, day, ends, starts),
        )
        if clash is not None:
            raise ConflictError(
                f"{clash['kind']} control {clash['reference']} already claims "
                f"the {chosen_area} then",
                code="crowd_control_overlap",
            )
        reference = records.new_reference(store, "crowd_controls", "CT")
        store.execute(
            "INSERT INTO crowd_controls(reference, station_code, kind, area, "
            "starts_on, starts_min, ends_min, reason, disruption_id, "
            "assistance_note, created_by, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                reference,
                station,
                chosen_kind,
                chosen_area,
                day,
                starts,
                ends,
                why,
                disruption,
                note,
                who,
                utc_now_iso(),
            ),
        )
        store.audit(who, "crowd.control.plan", "crowd_control", reference, chosen_kind)
    return get_control(store, reference)


def transition_control(
    store: Store,
    actor: str | None,
    reference: str,
    target: str,
    *,
    at_min: int | None = None,
) -> CrowdControl:
    """Activate, lift (with the minute) or cancel a crowd control."""
    wanted = require_choice(target, CONTROL_STATUSES, field="status")
    minute = (
        require_int_range(at_min, field="at", minimum=0, maximum=1439)
        if at_min is not None
        else None
    )
    with store.mutation(actor) as who:
        control = get_control(store, reference)
        require_transition(
            f"crowd control {control.reference}", control.status, wanted, _CONTROL_TRANSITIONS
        )
        if wanted == "lifted":
            if minute is None:
                raise ConflictError(
                    "lifting a control needs the minute it lifted", code="crowd_control_no_time"
                )
            if minute < control.starts_min:
                raise ConflictError(
                    "a control cannot lift before it starts", code="crowd_control_before_start"
                )
            store.execute(
                "UPDATE crowd_controls SET status = 'lifted', lifted_min = ? WHERE id = ?",
                (minute, control.id),
            )
        else:
            store.execute("UPDATE crowd_controls SET status = ? WHERE id = ?", (wanted, control.id))
        store.audit(
            who, f"crowd.control.{wanted}", "crowd_control", control.reference, control.kind
        )
    return get_control(store, reference)


def list_controls(
    store: Store,
    *,
    station_code: str | None = None,
    status: str | None = None,
    starts_on: str | None = None,
) -> list[CrowdControl]:
    station = network.station_code_or_none(store, station_code)
    day = values.date_or_none(starts_on, field="starts_on")
    return records.filtered_list(
        store,
        _CONTROL_SELECT,
        ("station_code", "status", "starts_on"),
        (station, choice_or_none(status, CONTROL_STATUSES, field="status"), day),
        "starts_on, starts_min, station_code, area",
        _control_from_row,
    )


def crowd_report(store: Store, from_date: str, to_date: str) -> values.Report:
    """Peak occupancy, critical counts and controls by station and area."""
    first, last = values.year_range_text(from_date, to_date)
    counts = list_counts(store)
    in_range = [count for count in counts if first <= count.counted_on <= last]
    grouped: dict[tuple[str, str], list[CrowdCount]] = {}
    for count in in_range:
        grouped.setdefault((count.station_code, count.area), []).append(count)
    areas: list[values.Report] = []
    for (station, area), items in sorted(grouped.items()):
        peak = max(items, key=lambda item: item.occupancy_percent)
        areas.append(
            {
                "station": station,
                "area": area,
                "counts": len(items),
                "peak_occupancy_percent": peak.occupancy_percent,
                "peak_level": peak.level,
                "critical_counts": sum(1 for item in items if item.level == "critical"),
                "crowded_or_worse": sum(
                    1 for item in items if item.level in ("crowded", "critical")
                ),
            }
        )
    controls = store.query(
        "SELECT station_code AS station, kind AS kind, status AS status, "
        "COUNT(*) AS controls FROM crowd_controls "
        "WHERE starts_on BETWEEN ? AND ? GROUP BY station_code, kind, status "
        "ORDER BY station_code, kind, status",
        (first, last),
        records.dict_factory("station", "kind", "status", "controls", int_fields=("controls",)),
    )
    return {**values.range_fields(first, last), "areas": areas, "controls": controls}
