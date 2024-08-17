"""Level crossings: where the road crosses the railway at grade.

A crossing sits at a measured position on exactly one section and is
either passive -- signs and sighting only, the road user judges the
gap -- or active, with lights or bells and optionally barriers doing
the judging. The register keeps the exposure facts beside the kit:
trains a day against road vehicles a day is the traffic moment every
risk judgement starts from, and the sight distance a road user
actually gets is set against the distance a train at line speed
covers while a vehicle clears, so a shortfall is visible in the
register itself rather than only in an assessment. A crossing may
link to its level-crossing asset, in which case asset inspections
drive its inspection clock, exactly as signals do. Events, risk
assessments and closure proposals live in
:mod:`railora.crossing_events` and :mod:`railora.crossing_risk`;
trends and the cross-register audit read the whole domain back.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, timedelta

from railora import asset_inspections, network, records, values
from railora import assets as asset_register
from railora.errors import ConflictError, StateError, ValidationError
from railora.store import Store, utc_now_iso

CROSSING_KINDS = ("passive", "active")
CROSSING_STATUSES = ("active", "degraded", "closed")
# Active kit is examined monthly like signalling; a passive crossing
# has no powered kit to fail, so its signs and sighting are walked
# quarterly unless the register states a tighter interval.
_INTERVAL_DEFAULTS = {"active": 30, "passive": 90}
# Seconds a road vehicle needs from the decision point to clear the
# far rail; a train at line speed must still be visible that far out.
_CLEARING_SECONDS = 9


def required_sight_distance_m(line_speed_kmh: int) -> int:
    """Sighting a road user needs: nine seconds of train approach."""
    return math.ceil(line_speed_kmh * 1000 / 3600 * _CLEARING_SECONDS)


@dataclass(frozen=True)
class LevelCrossing(records.Record):
    code: str
    name: str
    section_id: int
    position_m: int
    kind: str
    barriers: bool
    lights: bool
    bells: bool
    road_name: str
    road_speed_kmh: int
    sight_distance_m: int
    trains_per_day: int
    road_vehicles_per_day: int
    asset_code: str | None
    installed_on: str
    inspection_interval_days: int
    last_inspected_on: str | None
    status: str
    created_by: str
    section: str = ""
    section_max_speed_kmh: int = 0
    asset_last_inspected_on: str | None = None
    open_events: int = 0
    latest_risk_band: str | None = None
    latest_risk_score: int | None = None

    presentation_drop = ("section_id",)

    @property
    def protection(self) -> str:
        """The kit in one word: passive, lights, bells, or barriers."""
        if self.barriers:
            return "barriers"
        if self.lights and self.bells:
            return "lights_and_bells"
        if self.lights:
            return "lights"
        if self.bells:
            return "bells"
        return "passive"

    @property
    def traffic_moment(self) -> int:
        """Trains times road vehicles a day: the exposure product."""
        return self.trains_per_day * self.road_vehicles_per_day

    @property
    def sighting_shortfall_m(self) -> int:
        needed = required_sight_distance_m(self.section_max_speed_kmh)
        return max(0, needed - self.sight_distance_m)

    @property
    def inspected_anchor(self) -> date:
        """Latest inspection from either clock: own, or the asset's."""
        anchor = self.installed_on
        for inspected in (self.last_inspected_on, self.asset_last_inspected_on):
            if inspected is not None and inspected > anchor:
                anchor = inspected
        return date.fromisoformat(anchor)

    @property
    def next_inspection_due_on(self) -> date:
        return self.inspected_anchor + timedelta(days=self.inspection_interval_days)

    def presentation_extra(self) -> values.Report:
        return {
            "protection": self.protection,
            "traffic_moment": self.traffic_moment,
            "required_sight_distance_m": required_sight_distance_m(
                self.section_max_speed_kmh
            ),
            "sighting_shortfall_m": self.sighting_shortfall_m,
            "next_inspection_due_on": self.next_inspection_due_on.isoformat(),
        }

    def dated_dict(self, on_day: date) -> values.Report:
        """Presentation as of a day, with the inspection clock judged."""
        entry = self.to_dict()
        overdue = self.status != "closed" and self.next_inspection_due_on < on_day
        entry["inspection_overdue"] = overdue
        entry["inspection_overdue_days"] = max(
            0, (on_day - self.next_inspection_due_on).days
        )
        return entry


_CROSSING_SELECT = (
    "SELECT c.*, sec.from_code || '-' || sec.to_code AS section, "
    "sec.max_speed_kmh AS section_max_speed_kmh, "
    "(SELECT MAX(i.inspected_on) FROM asset_inspections i "
    "WHERE i.asset_code = c.asset_code) AS asset_last_inspected_on, "
    "(SELECT COUNT(*) FROM crossing_events e WHERE e.crossing_code = c.code "
    "AND e.status = 'open') AS open_events, "
    "(SELECT a.risk_band FROM crossing_assessments a "
    "WHERE a.crossing_code = c.code ORDER BY a.assessed_on DESC, a.id DESC "
    "LIMIT 1) AS latest_risk_band, "
    "(SELECT a.risk_score FROM crossing_assessments a "
    "WHERE a.crossing_code = c.code ORDER BY a.assessed_on DESC, a.id DESC "
    "LIMIT 1) AS latest_risk_score "
    "FROM level_crossings c JOIN sections sec ON sec.id = c.section_id "
)
_crossing_from_row = records.row_factory(LevelCrossing)

get_crossing = records.key_getter(
    _CROSSING_SELECT + "WHERE c.code = ?",
    _crossing_from_row,
    "level crossing",
    prepare=lambda code: values.require_code(str(code), field="crossing code"),
)


def live_crossing(store: Store, code: str, action: str) -> LevelCrossing:
    """A crossing still open to the road; closed ones are history."""
    crossing = get_crossing(store, code)
    if crossing.status == "closed":
        raise StateError(
            f"crossing {crossing.code} is closed and cannot be {action}",
            code="crossing_closed",
        )
    return crossing


def crossing_code_or_none(store: Store, code: str | None) -> str | None:
    """An optional crossing filter, validated when given."""
    return get_crossing(store, code).code if code else None


def _check_protection(kind: str, *, barriers: bool, lights: bool, bells: bool) -> None:
    """Passive means no powered kit; active must warn somehow."""
    if kind == "passive" and (barriers or lights or bells):
        raise ValidationError(
            "a passive crossing has signs and sighting only; "
            "barriers, lights or bells make it active",
            code="crossing_passive_kit",
        )
    if kind == "active" and not (lights or bells):
        raise ValidationError(
            "an active crossing needs lights or bells to warn the road",
            code="crossing_active_warning",
        )


def _check_asset_link(
    store: Store, asset_code: str | None, section_id: int
) -> str | None:
    """The linked asset must be live crossing kit on the same section."""
    if not asset_code:
        return None
    asset = asset_register.live_asset(store, asset_code, "linked to a crossing")
    if asset.kind != "level_crossing":
        raise ConflictError(
            f"asset {asset.code} is {asset.kind}, not level-crossing kit",
            code="crossing_asset_kind",
        )
    if asset.section_id != section_id:
        raise ConflictError(
            f"asset {asset.code} is not on the crossing's section",
            code="crossing_asset_place",
        )
    backing = store.fetchone(
        "SELECT code FROM level_crossings WHERE asset_code = ? AND status != 'closed'",
        (asset.code,),
    )
    if backing is not None:
        raise ConflictError(
            f"asset {asset.code} already backs crossing {backing['code']}",
            code="crossing_asset_linked",
        )
    return asset.code


def register_crossing(
    store: Store,
    actor: str | None,
    code: str,
    *,
    name: str,
    section_from: str,
    section_to: str,
    position_m: int,
    installed_on: str,
    kind: str = "passive",
    barriers: bool = False,
    lights: bool = False,
    bells: bool = False,
    road_name: str = "",
    road_speed_kmh: int = 50,
    sight_distance_m: int = 0,
    trains_per_day: int = 0,
    road_vehicles_per_day: int = 0,
    asset_code: str | None = None,
    inspection_interval_days: int | None = None,
) -> LevelCrossing:
    """Register one crossing, kit and exposure judged at the boundary."""
    crossing_code = values.require_code(code, field="crossing code")
    crossing_kind = values.require_choice(kind, CROSSING_KINDS, field="crossing kind")
    heading = values.require_text(name, field="crossing name", max_length=200)
    road = values.optional_text(road_name, field="road_name", max_length=200)
    installed_day = values.parse_date(installed_on, field="installed_on")
    _check_protection(crossing_kind, barriers=barriers, lights=lights, bells=bells)
    position = values.int_range(position_m, "position_m", 0, 500000)
    road_speed = values.int_range(road_speed_kmh, "road_speed_kmh", 5, 130)
    sighting = values.int_range(sight_distance_m, "sight_distance_m", 0, 5000)
    trains = values.int_range(trains_per_day, "trains_per_day", 0, 2000)
    vehicles = values.int_range(
        road_vehicles_per_day, "road_vehicles_per_day", 0, 200000
    )
    interval = values.inspection_interval(
        _INTERVAL_DEFAULTS[crossing_kind], inspection_interval_days
    )
    with store.mutation(actor) as who:
        section = network.require_section(store, section_from, section_to)
        if position > section.length_m:
            raise ValidationError(
                f"position {position}m is past the {section.length_m}m section",
                code="crossing_position",
            )
        existing_crossing = store.fetchone(
            "SELECT code FROM level_crossings WHERE section_id = ? "
            "AND position_m = ? AND status != 'closed'",
            (section.id, position),
        )
        if existing_crossing is not None:
            raise ConflictError(
                f"crossing {existing_crossing['code']} already stands "
                f"at {position}m on {section.label}",
                code="crossing_position_taken",
            )
        asset = _check_asset_link(store, asset_code, section.id)
        if store.fetchone(
            "SELECT code FROM level_crossings WHERE code = ?", (crossing_code,)
        ):
            raise ConflictError(
                f"crossing {crossing_code} already exists", code="crossing_exists"
            )
        registered_at = utc_now_iso()
        store.execute(
            "INSERT INTO level_crossings(code, name, section_id, position_m, kind, "
            "barriers, lights, bells, road_name, road_speed_kmh, sight_distance_m, "
            "trains_per_day, road_vehicles_per_day, asset_code, installed_on, "
            "inspection_interval_days, status, created_by, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?)",
            (
                crossing_code,
                heading,
                section.id,
                position,
                crossing_kind,
                int(barriers),
                int(lights),
                int(bells),
                road,
                road_speed,
                sighting,
                trains,
                vehicles,
                asset,
                installed_day.isoformat(),
                interval,
                who,
                registered_at,
            ),
        )
        store.audit(
            who,
            "crossing.register",
            "level_crossing",
            crossing_code,
            f"{crossing_kind} at {section.label} {position}m",
        )
    return get_crossing(store, crossing_code)


def list_crossings(
    store: Store,
    *,
    crossing_kind: str | None = None,
    crossing_status: str | None = None,
    section_from: str | None = None,
    section_to: str | None = None,
) -> list[LevelCrossing]:
    """The crossing register, busiest exposure first, optionally filtered."""
    filters = (
        values.choice_or_none(crossing_kind, CROSSING_KINDS, field="crossing kind"),
        values.choice_or_none(crossing_status, CROSSING_STATUSES, field="status"),
    )
    section_id = network.section_filter_id(store, section_from, section_to)
    crossing_listing = records.filtered_list
    return crossing_listing(
        store,
        _CROSSING_SELECT,
        ("c.kind", "c.status", "c.section_id"),
        (*filters, section_id),
        "c.trains_per_day * c.road_vehicles_per_day DESC, c.code",
        _crossing_from_row,
    )


def inspect_crossing(
    store: Store,
    actor: str | None,
    code: str,
    *,
    examined_on: str,
    examiner_name: str,
    grade: str = "good",
    finding_severity: str = "none",
    notes: str = "",
) -> values.Report:
    """Inspect a crossing; a linked asset records it as an asset inspection.

    That is the integration point with the asset register: findings,
    work orders and hazards then follow the asset rules, and the
    crossing's due date derives from the same record. An unlinked
    crossing simply restarts its own inspection clock.
    """
    inspected_day = values.parse_date(examined_on, field="inspected_on")
    examiner = values.require_text(examiner_name, field="inspector", max_length=80)
    with store.mutation(actor) as who:
        crossing = live_crossing(store, code, "inspected")
        if inspected_day.isoformat() < crossing.installed_on:
            raise ValidationError(
                f"crossing {crossing.code} was installed on {crossing.installed_on}",
                code="inspection_before_install",
            )
        if crossing.asset_code:
            result = asset_inspections.record_inspection(
                store,
                who,
                crossing.asset_code,
                inspected_on=inspected_day.isoformat(),
                inspector=examiner,
                condition_grade=grade,
                severity=finding_severity,
                findings=notes,
            )
            store.audit(
                who,
                "crossing.inspect",
                "level_crossing",
                crossing.code,
                str(result["reference"]),
            )
            return {
                "crossing": get_crossing(store, crossing.code).to_dict(),
                "inspection": result,
            }
        if crossing.last_inspected_on and inspected_day < crossing.inspected_anchor:
            raise ConflictError(
                f"crossing {crossing.code} was last inspected on "
                f"{crossing.inspected_anchor}; inspections are recorded in order",
                code="inspection_backdated",
            )
        store.execute(
            "UPDATE level_crossings SET last_inspected_on = ? WHERE code = ?",
            (inspected_day.isoformat(), crossing.code),
        )
        store.audit(
            who, "crossing.inspect", "level_crossing", crossing.code, f"by {examiner}"
        )
    return {"crossing": get_crossing(store, code).to_dict(), "inspection": None}


def degrade_crossing(
    store: Store, actor: str | None, code: str, *, reason: str
) -> LevelCrossing:
    """Put a crossing into degraded working until its kit is restored."""
    note = values.require_text(reason, field="reason", max_length=500)
    with store.mutation(actor) as who:
        crossing = live_crossing(store, code, "degraded")
        if crossing.status == "degraded":
            raise StateError(
                f"crossing {crossing.code} is already in degraded working",
                code="crossing_degraded",
            )
        if crossing.kind == "passive":
            raise StateError(
                f"crossing {crossing.code} is passive; there is no powered "
                "kit to degrade, record the event instead",
                code="crossing_passive_degrade",
            )
        store.execute(
            "UPDATE level_crossings SET status = 'degraded' WHERE code = ?",
            (crossing.code,),
        )
        store.audit(who, "crossing.degrade", "level_crossing", crossing.code, note)
    return get_crossing(store, code)


def restore_crossing(store: Store, actor: str | None, code: str) -> LevelCrossing:
    """Return a degraded crossing to normal working, kit failures cleared."""
    with store.mutation(actor) as who:
        crossing = live_crossing(store, code, "restored")
        if crossing.status != "degraded":
            raise StateError(
                f"crossing {crossing.code} is not in degraded working",
                code="crossing_not_degraded",
            )
        open_kit = store.scalar_int(
            "SELECT COUNT(*) AS n FROM crossing_events WHERE crossing_code = ? "
            "AND status = 'open' AND kind IN "
            "('barrier_failure', 'light_failure', 'bell_failure')",
            (crossing.code,),
            "n",
        )
        if open_kit:
            raise ConflictError(
                f"crossing {crossing.code} has {open_kit} open kit failure(s); "
                "clear them before restoring normal working",
                code="crossing_kit_open",
            )
        store.execute(
            "UPDATE level_crossings SET status = 'active' WHERE code = ?",
            (crossing.code,),
        )
        store.audit(who, "crossing.restore", "level_crossing", crossing.code, "")
    return get_crossing(store, code)


def close_crossing(
    store: Store, actor: str | None, code: str, *, reason: str
) -> LevelCrossing:
    """Close a crossing to the road once no event is still open on it."""
    note = values.require_text(reason, field="reason", max_length=500)
    with store.mutation(actor) as who:
        crossing = live_crossing(store, code, "closed again")
        if crossing.open_events:
            raise ConflictError(
                f"crossing {crossing.code} has {crossing.open_events} open "
                "event(s); clear them before closing",
                code="crossing_open_events",
            )
        store.execute(
            "UPDATE level_crossings SET status = 'closed' WHERE code = ?",
            (crossing.code,),
        )
        store.audit(who, "crossing.close", "level_crossing", crossing.code, note)
    return get_crossing(store, code)
