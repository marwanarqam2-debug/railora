"""Signals and their failures: what tells a driver to stop or go.

A signal -- colour-light, semaphore or a cab-signalling zone -- sits
on exactly one section or at exactly one station, optionally linked
to the signalling asset that represents its physical kit, in which
case asset inspections drive its inspection clock. Sighting distance
must give a driver eight seconds of reading time at line speed (with
a floor by kind; a cab zone is read in the cab, so it needs none),
and the overlap beyond a stop signal must exist and fit inside the
section. Failures are recorded by mode with a severity floor --
a wrong-side failure is always critical, a dark signal at least
major -- and stay open until restored, so route setting and
degraded working in :mod:`railora.signalling_routes` can see them.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, timedelta

from railora import asset_inspections, assets, network, records, values
from railora.errors import ConflictError, StateError, ValidationError
from railora.store import Store, utc_now_iso

SIGNAL_KINDS = ("colour_light", "semaphore", "cab_zone")
DIRECTIONS = ("up", "down", "bidirectional")
SIGNAL_STATUSES = ("active", "retired")
# kind -> (default aspects, minimum sighting m, minimum overlap m,
# inspection interval days). A cab zone displays in the cab, so it
# needs neither sighting distance nor a lineside overlap.
_KIND_DEFAULTS: dict[str, tuple[int, int, int, int]] = {
    "colour_light": (3, 200, 50, 30),
    "semaphore": (2, 150, 50, 30),
    "cab_zone": (1, 0, 0, 90),
}


def required_sighting_m(kind: str, line_speed_kmh: int | None) -> int:
    """Sighting a signal needs: eight seconds at line speed, floored by kind."""
    floor = _KIND_DEFAULTS[kind][1]
    if line_speed_kmh is None or kind == "cab_zone":
        return floor
    reading = math.ceil(line_speed_kmh * 1000 / 3600 * 8)
    return max(floor, reading)


@dataclass(frozen=True)
class Signal(records.Record):
    code: str
    kind: str
    name: str
    section_id: int | None
    station_code: str | None
    asset_code: str | None
    direction: str
    position_m: int | None
    aspects: int
    sighting_m: int
    overlap_m: int
    protection_level: int
    installed_on: str
    inspection_interval_days: int
    last_inspected_on: str | None
    status: str
    created_by: str
    section: str | None = None
    asset_last_inspected_on: str | None = None
    open_failures: int = 0

    presentation_drop = ("section_id",)

    @property
    def inspected_anchor(self) -> date:
        """Latest inspection from either clock: own, or the linked asset's."""
        candidates = [
            day for day in (self.last_inspected_on, self.asset_last_inspected_on) if day is not None
        ]
        return (
            date.fromisoformat(max(candidates))
            if candidates
            else date.fromisoformat(self.installed_on)
        )

    @property
    def next_inspection_due_on(self) -> date:
        return self.inspected_anchor + timedelta(days=self.inspection_interval_days)

    def presentation_extra(self) -> dict[str, object]:
        return {"next_inspection_due_on": self.next_inspection_due_on.isoformat()}

    def dated_dict(self, on_day: date) -> dict[str, object]:
        """Presentation as of a day, with the inspection clock judged."""
        return records.inspection_dated(
            self.to_dict(), status=self.status, due_on=self.next_inspection_due_on, on_day=on_day
        )


_SIGNAL_SELECT = (
    "SELECT s.*, CASE WHEN sec.id IS NULL THEN NULL "
    "ELSE sec.from_code || '-' || sec.to_code END AS section, "
    "(SELECT MAX(i.inspected_on) FROM asset_inspections i "
    "WHERE i.asset_code = s.asset_code) AS asset_last_inspected_on, "
    "(SELECT COUNT(*) FROM signal_failures f WHERE f.signal_code = s.code "
    "AND f.status = 'open') AS open_failures "
    "FROM signals s LEFT JOIN sections sec ON sec.id = s.section_id "
)
_signal_from_row = records.row_factory(Signal)

get_signal = records.key_getter(
    _SIGNAL_SELECT + "WHERE s.code = ?",
    _signal_from_row,
    "signal",
    prepare=lambda code: values.require_code(str(code), field="signal code"),
)


def live_signal(store: Store, code: str, action: str) -> Signal:
    """A signal still in service; retired ones are history."""
    signal = get_signal(store, code)
    if signal.status == "retired":
        raise StateError(
            f"signal {signal.code} is retired and cannot be {action}",
            code="signal_retired",
        )
    return signal


def _check_asset_link(
    store: Store, asset_code: str | None, section: network.Section | None, station: str | None
) -> str | None:
    """The linked asset must be live signalling kit at the same place."""
    if not asset_code:
        return None
    asset = assets.live_asset(store, asset_code, "linked to a signal")
    if asset.kind != "signalling":
        raise ConflictError(
            f"asset {asset.code} is {asset.kind}, not signalling kit",
            code="signal_asset_kind",
        )
    same_place = (section is not None and asset.section_id == section.id) or (
        station is not None and asset.station_code == station
    )
    if not same_place:
        raise ConflictError(
            f"asset {asset.code} is not at the signal's section or station",
            code="signal_asset_place",
        )
    backing = store.fetchone(
        "SELECT code FROM signals WHERE asset_code = ? AND status = 'active'",
        (asset.code,),
    )
    if backing is not None:
        raise ConflictError(
            f"asset {asset.code} already backs signal {backing['code']}",
            code="signal_asset_linked",
        )
    return asset.code


def register_signal(
    store: Store,
    actor: str | None,
    code: str,
    *,
    name: str,
    installed_on: str,
    kind: str,
    direction: str = "bidirectional",
    station_code: str | None = None,
    section_from: str | None = None,
    section_to: str | None = None,
    asset_code: str | None = None,
    position_m: int | None = None,
    aspects: int | None = None,
    sighting_m: int | None = None,
    overlap_m: int | None = None,
    protection_level: int = 0,
    inspection_interval_days: int | None = None,
) -> Signal:
    """Register one signal, sighting and overlap judged at the boundary."""
    signal_code = values.require_code(code, field="signal code")
    signal_kind = values.require_choice(kind, SIGNAL_KINDS, field="signal kind")
    heading = values.require_text(name, field="signal name", max_length=200)
    facing = values.require_choice(direction, DIRECTIONS, field="direction")
    installed_day = values.parse_date(installed_on, field="installed_on")
    defaults = _KIND_DEFAULTS[signal_kind]
    aspect_count = values.int_range(defaults[0] if aspects is None else aspects, "aspects", 1, 6)
    if signal_kind == "cab_zone" and aspect_count != 1:
        raise ValidationError(
            "a cab-signalling zone has one cab display, not lineside aspects",
            code="cab_zone_aspects",
        )
    sighting = values.int_range(
        defaults[1] if sighting_m is None else sighting_m, "sighting_m", 0, 5000
    )
    overlap = values.int_range(
        defaults[2] if overlap_m is None else overlap_m, "overlap_m", 0, 2000
    )
    level = values.int_range(protection_level, "protection_level", 0, 3)
    if signal_kind == "cab_zone" and level < 2:
        raise ValidationError(
            "a cab-signalling zone requires protection level 2 or above",
            code="cab_zone_protection",
        )
    interval = values.inspection_interval(defaults[3], inspection_interval_days)
    position = None if position_m is None else values.int_range(position_m, "position_m", 0, 500000)
    with store.mutation(actor) as who:
        section, station = network.resolve_location(
            store, station_code, section_from, section_to, noun="signal"
        )
        if position is not None and section is None:
            raise ValidationError(
                "position_m only means something on a section", code="signal_position"
            )
        needed = required_sighting_m(signal_kind, section.max_speed_kmh if section else None)
        if sighting < needed:
            raise ValidationError(
                f"sighting {sighting}m is under the {needed}m a {signal_kind} "
                "needs here (eight seconds at line speed)",
                code="signal_sighting",
            )
        if overlap < defaults[2]:
            raise ValidationError(
                f"overlap {overlap}m is under the {defaults[2]}m minimum",
                code="signal_overlap",
            )
        if section is not None and position is not None:
            if position > section.length_m:
                raise ValidationError(
                    f"position {position}m is past the {section.length_m}m section",
                    code="signal_position",
                )
            if position + overlap > section.length_m:
                raise ValidationError(
                    "the overlap runs past the end of the section",
                    code="signal_overlap",
                )
            position_clash = store.fetchone(
                "SELECT code FROM signals WHERE section_id = ? AND direction = ? "
                "AND position_m = ? AND status = 'active'",
                (section.id, facing, position),
            )
            if position_clash is not None:
                raise ConflictError(
                    f"signal {position_clash['code']} already stands at {position}m {facing}",
                    code="signal_position_taken",
                )
        asset = _check_asset_link(store, asset_code, section, station)
        if store.fetchone("SELECT code FROM signals WHERE code = ?", (signal_code,)):
            raise ConflictError(f"signal {signal_code} already exists", code="signal_exists")
        store.execute(
            "INSERT INTO signals(code, kind, name, section_id, station_code, "
            "asset_code, direction, position_m, aspects, sighting_m, overlap_m, "
            "protection_level, installed_on, inspection_interval_days, status, "
            "created_by, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, "
            "?, ?, 'active', ?, ?)",
            (
                signal_code,
                signal_kind,
                heading,
                section.id if section else None,
                station,
                asset,
                facing,
                position,
                aspect_count,
                sighting,
                overlap,
                level,
                installed_day.isoformat(),
                interval,
                who,
                utc_now_iso(),
            ),
        )
        where = station or f"section {section.id if section else '?'}"
        store.audit(who, "signal.register", "signal", signal_code, f"{signal_kind} at {where}")
    return get_signal(store, signal_code)


def signal_code_or_none(store: Store, code: str | None) -> str | None:
    """An optional signal filter, validated when given, None when absent."""
    return get_signal(store, code).code if code else None


def list_window_filters(
    store: Store,
    status: str | None,
    statuses: tuple[str, ...],
    on_date: str | None,
    section_from: str | None,
    section_to: str | None,
) -> tuple[tuple[str | None, str | None], int | None]:
    """Status/date/section list filters, shared by routes and degraded."""
    filters = (
        values.choice_or_none(status, statuses, field="status"),
        values.date_or_none(on_date, field="on"),
    )
    return filters, section_filter_id(store, section_from, section_to)


def section_filter_id(store: Store, section_from: str | None, section_to: str | None) -> int | None:
    """An optional section filter as its id; one end alone is refused."""
    if not section_from and not section_to:
        return None
    if not section_from or not section_to:
        raise ValidationError("a section filter needs both ends", code="signal_location")
    return network.require_section(store, section_from, section_to).id


def list_signals(
    store: Store,
    *,
    kind: str | None = None,
    status: str | None = None,
    station_code: str | None = None,
    section_from: str | None = None,
    section_to: str | None = None,
) -> list[Signal]:
    """The signal register, open failures first, optionally filtered."""
    filters = (
        values.choice_or_none(kind, SIGNAL_KINDS, field="signal kind"),
        values.choice_or_none(status, SIGNAL_STATUSES, field="status"),
        network.station_code_or_none(store, station_code),
    )
    section_id = section_filter_id(store, section_from, section_to)
    return records.filtered_list(
        store,
        _SIGNAL_SELECT,
        ("s.kind", "s.status", "s.station_code", "s.section_id"),
        (*filters, section_id),
        "open_failures DESC, s.code",
        _signal_from_row,
    )


def inspect_signal(
    store: Store,
    actor: str | None,
    code: str,
    *,
    inspected_on: str,
    inspector: str,
    condition_grade: str = "good",
    severity: str = "none",
    findings: str = "",
) -> dict[str, object]:
    """Inspect a signal; a linked asset records it as an asset inspection.

    That is the integration point with the asset register: findings,
    work orders and hazards then follow the asset rules, and the
    signal's due date derives from the same record. An unlinked
    signal simply restarts its own inspection clock.
    """
    inspected_day = values.parse_date(inspected_on, field="inspected_on")
    examiner = values.require_text(inspector, field="inspector", max_length=80)
    with store.mutation(actor) as who:
        signal = live_signal(store, code, "inspected")
        if inspected_day.isoformat() < signal.installed_on:
            raise ValidationError(
                f"signal {signal.code} was installed on {signal.installed_on}",
                code="inspection_before_install",
            )
        if signal.asset_code:
            result = asset_inspections.record_inspection(
                store,
                who,
                signal.asset_code,
                inspected_on=inspected_day.isoformat(),
                inspector=examiner,
                condition_grade=condition_grade,
                severity=severity,
                findings=findings,
            )
            store.audit(who, "signal.inspect", "signal", signal.code, str(result["reference"]))
            return {"signal": get_signal(store, signal.code).to_dict(), "inspection": result}
        if inspected_day < signal.inspected_anchor and signal.last_inspected_on:
            raise ConflictError(
                f"signal {signal.code} was last inspected on "
                f"{signal.inspected_anchor}; inspections are recorded in order",
                code="inspection_backdated",
            )
        store.execute(
            "UPDATE signals SET last_inspected_on = ? WHERE code = ?",
            (inspected_day.isoformat(), signal.code),
        )
        store.audit(who, "signal.inspect", "signal", signal.code, f"by {examiner}")
    return {"signal": get_signal(store, code).to_dict(), "inspection": None}


def retire_signal(store: Store, actor: str | None, code: str) -> Signal:
    """Retire a signal once no failure is open and no route is set over it."""
    with store.mutation(actor) as who:
        signal = live_signal(store, code, "retired again")
        set_routes = store.scalar_int(
            "SELECT COUNT(*) AS n FROM interlocking_routes WHERE status = 'set' "
            "AND (from_signal = ? OR to_signal = ?)",
            (signal.code, signal.code),
            "n",
        )
        if signal.open_failures or set_routes:
            raise ConflictError(
                f"signal {signal.code} has {signal.open_failures} open failure(s) "
                f"and {set_routes} set route(s); settle them first",
                code="signal_live_work",
            )
        store.execute("UPDATE signals SET status = 'retired' WHERE code = ?", (signal.code,))
        store.audit(who, "signal.retire", "signal", signal.code, signal.name)
    return get_signal(store, signal.code)
