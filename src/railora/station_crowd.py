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
from railora.errors import ConflictError, Transitions
from railora.records import insert_register
from railora.store import Store, utc_now_iso
from railora.values import parse_date, require_choice, require_int_range

CROWD_AREAS = (
    "concourse",
    "platform",
    "gateline",
    "subway",
    "footbridge",
    "ticket_hall",
)
COUNT_SOURCES = ("manual", "sensor", "gateline", "cctv_estimate")
CONTROL_KINDS = (
    "queue",
    "one_way",
    "holding",
    "entry_metering",
    "platform_closure",
    "exit_only",
)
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
class CrowdCount(records.ReferencedRecord):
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

    presentation_drop_extra = ("counted_min",)

    @property
    def occupancy_percent(self) -> float:
        return round(self.headcount * 100 / self.capacity, 1)

    @property
    def level(self) -> str:
        return crowd_level(self.headcount, self.capacity)

    presentation_computed = (
        ("occupancy_percent", "occupancy_percent"),
        ("level", "level"),
    )
    presentation_clocks = (("counted_at", "counted_min"),)


@dataclass(frozen=True)
class CrowdControl(records.ReferencedRecord):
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

    presentation_drop_extra = ("starts_min", "ends_min", "starts_on", "lifted_min")

    def presentation_extra(self) -> values.Report:
        return {
            **records.clock_presentation(
                self.starts_min, self.ends_min, self.starts_on
            ),
            "lifted_at": values.format_clock(self.lifted_min)
            if self.lifted_min
            else None,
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
        raise ConflictError(
            "a platform count must name its platform", code="crowd_platform_area"
        )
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
        count_station = network.require_station_code(store, station_code)
        platform_no = _platform_for_area(store, count_station, chosen_area, platform)
        disruption = records.linked_reference_id(
            store,
            "disruptions",
            disruption_reference,
            "disruption",
            "disruption_not_found",
        )
        reference = records.new_reference(store, "crowd_counts", "CC")
        store.execute(
            "INSERT INTO crowd_counts(reference, station_code, area, platform, "
            "counted_on, counted_min, headcount, capacity, source, disruption_id, "
            "counted_by, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                reference,
                count_station,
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
        detail = f"{chosen_area} {heads}/{room} {crowd_level(heads, room)}"
        store.audit(who, "crowd.count", "crowd_count", reference, detail)
    return get_count(store, reference)


list_counts = records.station_list_factory(
    _COUNT_SELECT,
    _count_from_row,
    "counted_on DESC, counted_min DESC, station_code, area",
    (
        ("counted_on", "counted_on", values.date_validator(field="counted_on")),
        ("area", "area", values.choice_validator(CROWD_AREAS, field="area")),
    ),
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
        control_station = network.require_station_code(store, station_code)
        disruption = records.linked_reference_id(
            store,
            "disruptions",
            disruption_reference,
            "disruption",
            "disruption_not_found",
        )
        clash = records.overlap_clash(
            store,
            "crowd_controls",
            ("reference", "kind"),
            (
                ("station_code", control_station),
                ("area", chosen_area),
                ("starts_on", day),
            ),
            starts,
            ends,
            live_statuses=("planned", "active"),
        )
        if clash is not None:
            raise ConflictError(
                f"{clash['kind']} control {clash['reference']} already claims "
                f"the {chosen_area} then",
                code="crowd_control_overlap",
            )
        reference = records.new_reference(store, "crowd_controls", "CT")
        insert_register(
            store,
            who,
            "crowd_controls",
            ("crowd.control.plan", "crowd_control", reference, chosen_kind),
            reference,
            station_code=control_station,
            kind=chosen_kind,
            area=chosen_area,
            starts_on=day,
            starts_min=starts,
            ends_min=ends,
            reason=why,
            disruption_id=disruption,
            assistance_note=note,
        )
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

    def guard(_who: str, control: CrowdControl, move: str) -> None:
        if move == "lifted":
            if minute is None:
                raise ConflictError(
                    "lifting a control needs the minute it lifted",
                    code="crowd_control_no_time",
                )
            if minute < control.starts_min:
                raise ConflictError(
                    "a control cannot lift before it starts",
                    code="crowd_control_before_start",
                )

    control_spec = records.TransitionSpec(
        statuses=CONTROL_STATUSES,
        transitions=_CONTROL_TRANSITIONS,
        table="crowd_controls",
        label="crowd control",
        action_prefix="crowd.control.{wanted}",
        entity="crowd_control",
    )
    return control_spec.move(
        store,
        actor,
        wanted,
        lambda: get_control(store, reference),
        lambda row, _move: row.kind,
        guard,
        lambda _who, _row, move: {"lifted_min": minute} if move == "lifted" else {},
    )


list_controls = records.station_list_factory(
    _CONTROL_SELECT,
    _control_from_row,
    "starts_on, starts_min, station_code, area",
    (
        ("status", "status", values.choice_validator(CONTROL_STATUSES, field="status")),
        ("starts_on", "starts_on", values.date_validator(field="starts_on")),
    ),
)


def crowd_report(store: Store, from_date: str, to_date: str) -> values.Report:
    """Peak occupancy, critical counts and controls by station and area."""
    first, last, in_range = records.range_filter(
        list_counts(store), "counted_on", from_date, to_date
    )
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
        records.dict_factory(
            "station", "kind", "status", "controls", int_fields=("controls",)
        ),
    )
    return {**values.range_fields(first, last), "areas": areas, "controls": controls}
