"""Bridge strikes and scour/flood watches: threats from outside.

A bridge strike is a road vehicle meeting the structure; the
clearance on the day is frozen onto the record, damage is graded,
and the incident and level crossing it involved are linked rather
than restated. A strike that damages the structure raises a defect
in the same transaction, so the remedial clock starts when the
lorry hits, not when someone files the paperwork. Watches put a
structure over water on scour or flood watch against a stated
river level, usually under a weather reading; a river at or above
its threshold escalates the watch level by derivation, and only a
named stand-down ends it.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from railora import records, structure_inspections, structures, values
from railora.errors import ConflictError, Transitions, require_transition
from railora.store import Store, utc_now_iso

VEHICLE_KINDS = ("lorry", "bus", "car", "plant", "other")
DAMAGE_GRADES = ("none", "minor", "major", "critical")
STRIKE_STATUSES = ("open", "investigating", "closed")
WATCH_KINDS = ("scour", "flood", "ice", "wind", "heat")
WATCH_LEVELS = ("normal", "watch", "warning", "alarm")
WATCH_STATUSES = ("active", "stood_down")
_STRIKE_TRANSITIONS: Transitions = {
    "open": ("investigating", "closed"),
    "investigating": ("closed",),
    "closed": (),
}
# Defect grade a damaging strike raises, by damage: a critical
# strike is a failed element until an examination says otherwise.
_DAMAGE_DEFECT_GRADE = {"minor": 2, "major": 4, "critical": 5}
_LEVEL_RANK = {level: rank for rank, level in enumerate(WATCH_LEVELS)}


@dataclass(frozen=True)
class BridgeStrike(records.Record):
    id: int
    reference: str
    structure_code: str
    occurred_on: str
    occurred_min: int
    vehicle_kind: str
    vehicle_height_mm: int
    clearance_mm: int
    damage: str
    incident_id: int | None
    crossing_code: str | None
    road_closed: bool
    delay_min: int
    status: str
    description: str
    reported_by: str

    presentation_drop = ("id", "occurred_min")

    @property
    def over_height_mm(self) -> int:
        """How far the vehicle stood above the available clearance."""
        return self.vehicle_height_mm - self.clearance_mm

    def presentation_extra(self) -> values.Report:
        return {
            "occurred_at": values.format_clock(self.occurred_min),
            "over_height_mm": self.over_height_mm,
        }


@dataclass(frozen=True)
class StructureWatch(records.Record):
    id: int
    reference: str
    structure_code: str
    kind: str
    level: str
    starts_on: str
    ends_on: str
    weather_reading_id: int | None
    weather_reference: str | None
    river_level_mm: int | None
    threshold_mm: int | None
    action: str
    status: str
    stood_down_on: str | None
    stood_down_by: str | None
    created_by: str

    presentation_drop = ("id", "weather_reading_id")

    @property
    def threshold_breached(self) -> bool:
        return (
            self.river_level_mm is not None
            and self.threshold_mm is not None
            and self.river_level_mm >= self.threshold_mm
        )

    @property
    def effective_level(self) -> str:
        """Stated level, escalated to alarm on a breached threshold."""
        if self.threshold_breached and _LEVEL_RANK[self.level] < _LEVEL_RANK["alarm"]:
            return "alarm"
        return self.level

    def presentation_extra(self) -> values.Report:
        return {
            "threshold_breached": self.threshold_breached,
            "effective_level": self.effective_level,
        }

    def in_force_on(self, day: date) -> bool:
        return self.status == "active" and self.starts_on <= str(day) <= self.ends_on


_STRIKE_SELECT = "SELECT * FROM bridge_strikes "
_WATCH_SELECT = (
    "SELECT w.*, r.reference AS weather_reference FROM structure_watches w "
    "LEFT JOIN weather_readings r ON r.id = w.weather_reading_id "
)
_strike_from_row = records.row_factory(BridgeStrike)
_watch_from_row = records.row_factory(StructureWatch)
get_strike = records.reference_getter(
    _STRIKE_SELECT + "WHERE reference = ?", _strike_from_row, "bridge strike"
)
get_watch = records.reference_getter(
    _WATCH_SELECT + "WHERE w.reference = ?", _watch_from_row, "structure watch"
)


def record_strike(
    store: Store,
    actor: str | None,
    structure_code: str,
    *,
    occurred_on: str,
    occurred_min: int,
    vehicle_kind: str,
    vehicle_height_mm: int,
    damage: str,
    incident_id: int | None = None,
    crossing_code: str | None = None,
    road_closed: bool = False,
    delay_min: int = 0,
    description: str = "",
) -> BridgeStrike:
    """Record one bridge strike, raising its defect where damaged."""
    day = values.parse_date(occurred_on, field="occurred_on")
    minute = values.int_range(occurred_min, "occurred_at", 0, 1439)
    vehicle = values.require_choice(vehicle_kind, VEHICLE_KINDS, field="vehicle_kind")
    height = values.int_range(vehicle_height_mm, "vehicle_height_mm", 1000, 10000)
    harm = values.require_choice(damage, DAMAGE_GRADES, field="damage")
    delay = values.int_range(delay_min, "delay_min", 0, 10000)
    text = values.optional_text(description, field="description", max_length=1000)
    if harm != "none" and not text:
        raise ConflictError("a damaging strike must describe the damage", code="strike_description")
    with store.mutation(actor) as who:
        structure = structures.live_structure(store, structure_code, "struck")
        if structure.kind not in ("bridge", "viaduct"):
            raise ConflictError(
                f"{structure.code} is a {structure.kind}; strikes belong to bridges and viaducts",
                code="strike_not_bridge",
            )
        clearance = structure.clearance_mm or 0
        incident = None
        if incident_id is not None:
            wanted = values.int_range(incident_id, "incident_id", 1, 10**9)
            row = store.fetchone("SELECT id FROM incidents WHERE id = ?", (wanted,))
            if row is None:
                raise ConflictError(f"incident {wanted} does not exist", code="incident_not_found")
            incident = wanted
        crossing = None
        if crossing_code:
            wanted_code = values.require_code(crossing_code, field="crossing code")
            row = store.fetchone(
                "SELECT section_id FROM level_crossings WHERE code = ?", (wanted_code,)
            )
            if row is None:
                raise ConflictError(
                    f"crossing {wanted_code} does not exist",
                    code="crossing_not_found",
                )
            if int(row["section_id"]) != structure.section_id:
                raise ConflictError(
                    f"crossing {wanted_code} is not on {structure.code}'s section",
                    code="strike_crossing_section",
                )
            crossing = wanted_code
        reference = records.new_reference(store, "bridge_strikes", "BS")
        store.execute(
            "INSERT INTO bridge_strikes(reference, structure_code, occurred_on, "
            "occurred_min, vehicle_kind, vehicle_height_mm, clearance_mm, "
            "damage, incident_id, crossing_code, road_closed, delay_min, "
            "status, description, reported_by, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'open', ?, ?, ?)",
            (
                reference,
                structure.code,
                day.isoformat(),
                minute,
                vehicle,
                height,
                clearance,
                harm,
                incident,
                crossing,
                int(road_closed),
                delay,
                text,
                who,
                utc_now_iso(),
            ),
        )
        detail = f"{vehicle} {height}mm vs {clearance}mm damage {harm}"
        store.audit(who, "structure.strike", "structure", structure.code, detail)
        if harm in _DAMAGE_DEFECT_GRADE:
            structure_inspections.insert_defect(
                store,
                who,
                structure,
                inspection_id=None,
                category="deformation" if harm != "minor" else "other",
                grade=_DAMAGE_DEFECT_GRADE[harm],
                description=f"Bridge strike {reference}: {text}",
                reported=day,
                possession_id=None,
            )
            if harm == "critical":
                store.execute(
                    "UPDATE structures SET condition_grade = 'critical' WHERE code = ?",
                    (structure.code,),
                )
    return get_strike(store, reference)


def list_strikes(
    store: Store,
    *,
    structure_code: str | None = None,
    status: str | None = None,
    damage: str | None = None,
) -> list[BridgeStrike]:
    """Strikes, newest first, optionally for one structure."""
    return records.filtered_list(
        store,
        _STRIKE_SELECT,
        ("structure_code", "status", "damage"),
        (
            structures.structure_code_or_none(store, structure_code),
            values.choice_or_none(status, STRIKE_STATUSES, field="status"),
            values.choice_or_none(damage, DAMAGE_GRADES, field="damage"),
        ),
        "occurred_on DESC, occurred_min DESC, reference",
        _strike_from_row,
    )


def transition_strike(store: Store, actor: str | None, reference: str, target: str) -> BridgeStrike:
    """Investigate or close a strike; closing needs its defect settled."""
    wanted = values.require_choice(target, STRIKE_STATUSES, field="status")
    with store.mutation(actor) as who:
        strike = get_strike(store, reference)
        require_transition(f"strike {strike.reference}", strike.status, wanted, _STRIKE_TRANSITIONS)
        if wanted == "closed" and strike.damage in ("major", "critical"):
            open_defects = store.scalar_int(
                "SELECT COUNT(*) AS n FROM structure_defects "
                "WHERE structure_code = ? AND status <> 'closed' AND grade >= 4",
                (strike.structure_code,),
                "n",
            )
            if open_defects:
                raise ConflictError(
                    f"strike {strike.reference} cannot close while "
                    f"{open_defects} grade-4+ defect(s) stand open on "
                    f"{strike.structure_code}",
                    code="strike_open_defects",
                )
        store.execute("UPDATE bridge_strikes SET status = ? WHERE id = ?", (wanted, strike.id))
        store.audit(
            who,
            f"structure.strike_{wanted}",
            "structure",
            strike.structure_code,
            strike.reference,
        )
    return get_strike(store, reference)


def raise_watch(
    store: Store,
    actor: str | None,
    structure_code: str,
    *,
    kind: str,
    level: str,
    starts_on: str,
    ends_on: str,
    action: str,
    weather_reference: str | None = None,
    river_level_mm: int | None = None,
    threshold_mm: int | None = None,
) -> StructureWatch:
    """Put a structure on scour, flood or weather watch."""
    chosen_kind = values.require_choice(kind, WATCH_KINDS, field="kind")
    chosen_level = values.require_choice(level, WATCH_LEVELS, field="level")
    starts = values.parse_date(starts_on, field="starts_on")
    ends = values.parse_date(ends_on, field="ends_on")
    if ends < starts:
        raise ConflictError("a watch cannot end before it starts", code="watch_window")
    plan = values.require_text(action, field="action", max_length=500)
    river = (
        values.int_range(river_level_mm, "river_level_mm", 0, 50000)
        if river_level_mm is not None
        else None
    )
    threshold = (
        values.int_range(threshold_mm, "threshold_mm", 0, 50000)
        if threshold_mm is not None
        else None
    )
    if chosen_kind in ("scour", "flood") and (river is None or threshold is None):
        raise ConflictError(
            f"a {chosen_kind} watch states the river level and its threshold",
            code="watch_levels",
        )
    with store.mutation(actor) as who:
        structure = structures.live_structure(store, structure_code, "watched")
        if chosen_kind in ("scour", "flood") and not structure.over_water:
            raise ConflictError(
                f"{structure.code} does not stand over water; a {chosen_kind} watch does not apply",
                code="watch_not_over_water",
            )
        reading_id = records.linked_reference_id(
            store,
            "weather_readings",
            weather_reference,
            "weather reading",
            "weather_reading_not_found",
        )
        if reading_id is not None:
            row = store.fetchone(
                "SELECT section_id, phenomenon, status FROM weather_readings WHERE id = ?",
                (reading_id,),
            )
            if row is None or row["status"] != "active":
                raise ConflictError(
                    "the linked weather reading is not active",
                    code="watch_weather_state",
                )
            if row["section_id"] not in (None, structure.section_id):
                raise ConflictError(
                    "the linked weather reading covers another section",
                    code="watch_weather_section",
                )
        clash = store.fetchone(
            "SELECT reference FROM structure_watches WHERE structure_code = ? "
            "AND kind = ? AND status = 'active' AND starts_on <= ? AND ? <= ends_on",
            (structure.code, chosen_kind, ends.isoformat(), starts.isoformat()),
        )
        if clash is not None:
            raise ConflictError(
                f"{chosen_kind} watch {clash['reference']} already covers {structure.code} then",
                code="watch_overlap",
            )
        reference = records.new_reference(store, "structure_watches", "WA")
        store.execute(
            "INSERT INTO structure_watches(reference, structure_code, kind, "
            "level, starts_on, ends_on, weather_reading_id, river_level_mm, "
            "threshold_mm, action, status, created_by, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?)",
            (
                reference,
                structure.code,
                chosen_kind,
                chosen_level,
                starts.isoformat(),
                ends.isoformat(),
                reading_id,
                river,
                threshold,
                plan,
                who,
                utc_now_iso(),
            ),
        )
        detail = f"{chosen_kind} {chosen_level} until {ends.isoformat()}"
        store.audit(who, "structure.watch_raise", "structure", structure.code, detail)
    return get_watch(store, reference)


def list_watches(
    store: Store,
    *,
    structure_code: str | None = None,
    status: str | None = None,
    kind: str | None = None,
    on_date: str | None = None,
) -> list[StructureWatch]:
    """Watches by start date; a dated listing keeps those in force."""
    rows = records.filtered_list(
        store,
        _WATCH_SELECT,
        ("w.structure_code", "w.status", "w.kind"),
        (
            structures.structure_code_or_none(store, structure_code),
            values.choice_or_none(status, WATCH_STATUSES, field="status"),
            values.choice_or_none(kind, WATCH_KINDS, field="kind"),
        ),
        "w.starts_on, w.reference",
        _watch_from_row,
    )
    if on_date:
        day = values.on_day(on_date)
        rows = [row for row in rows if row.in_force_on(day)]
    return rows


def stand_down_watch(
    store: Store, actor: str | None, reference: str, *, on_date: str
) -> StructureWatch:
    """Stand a watch down by name, on a stated date."""
    day = values.on_day(on_date)
    with store.mutation(actor) as who:
        watch = get_watch(store, reference)
        if watch.status != "active":
            raise ConflictError(
                f"watch {watch.reference} is already stood down", code="watch_state"
            )
        if day.isoformat() < watch.starts_on:
            raise ConflictError("a watch cannot stand down before it starts", code="watch_order")
        store.execute(
            "UPDATE structure_watches SET status = 'stood_down', "
            "stood_down_on = ?, stood_down_by = ? WHERE id = ?",
            (day.isoformat(), who, watch.id),
        )
        store.audit(
            who,
            "structure.watch_stand_down",
            "structure",
            watch.structure_code,
            watch.reference,
        )
    return get_watch(store, reference)


def watch_board(store: Store, on_date: str) -> values.Report:
    """Every watch in force on a day, worst effective level first."""
    day = values.on_day(on_date)
    live = list_watches(store, on_date=day.isoformat())
    live.sort(key=lambda watch: (-_LEVEL_RANK[watch.effective_level], watch.structure_code))
    return {
        "on": day.isoformat(),
        "watches": [watch.to_dict() for watch in live],
        "alarms": sum(1 for watch in live if watch.effective_level == "alarm"),
        "partial": any(watch.effective_level == "alarm" for watch in live),
    }
