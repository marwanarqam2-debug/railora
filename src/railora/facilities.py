"""Station facilities: lifts, waiting rooms, toilets and the rest.

A facility is a named thing at a station with a status, opening hours
and an inspection clock. The rules that matter are cross-entity: a
station advertised as step-free may not lose its last open lift or ramp
to a planned closure (an inspection failure still closes it -- safety
beats advertising -- but the access gap is then reported until it
reopens), inspections move the due date by the facility's own interval,
and overdue inspections are listed oldest first so nothing quietly
rots. Capacity is recorded where it means something (parking bays,
cycle stands, waiting-room seats) and left at zero where it does not.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta

from railora import network, records
from railora.errors import ConflictError, Transitions, require_transition
from railora.store import Store, utc_now_iso
from railora.values import (
    format_clock,
    parse_date,
    require_choice,
    require_code,
    require_int_range,
    require_text,
)

FACILITY_KINDS = (
    "lift",
    "ramp",
    "escalator",
    "hearing_loop",
    "waiting_room",
    "toilets",
    "cafe",
    "ticket_office",
    "parking",
    "cycle_storage",
    "help_point",
    "left_luggage",
)
FACILITY_STATUSES = ("open", "closed", "maintenance")
# Kinds whose absence removes step-free access from a station.
STEP_FREE_KINDS = ("lift", "ramp")
_FACILITY_TRANSITIONS: Transitions = {
    "open": ("closed", "maintenance"),
    "closed": ("open", "maintenance"),
    "maintenance": ("open", "closed"),
}


@dataclass(frozen=True)
class Facility(records.Record):
    id: int
    station_code: str
    code: str
    kind: str
    name: str
    status: str
    capacity: int
    step_free: bool
    opens_min: int | None
    closes_min: int | None
    inspection_interval_days: int
    last_inspected_on: str | None
    next_inspection_due: str | None
    closure_reason: str | None

    presentation_drop = ("id", "opens_min", "closes_min")

    @property
    def ref(self) -> str:
        """Station-qualified identity used in audit rows and messages."""
        return f"{self.station_code}/{self.code}"

    def presentation_extra(self) -> dict[str, object]:
        return {
            "opens": format_clock(self.opens_min) if self.opens_min is not None else None,
            "closes": format_clock(self.closes_min) if self.closes_min is not None else None,
        }


_FACILITY_SELECT = "SELECT * FROM station_facilities "
_from_row = records.row_factory(Facility)


def validated_hours(opens_min: int | None, closes_min: int | None) -> tuple[int | None, int | None]:
    if (opens_min is None) != (closes_min is None):
        raise ConflictError(
            "opening hours need both an opening and a closing time",
            code="facility_hours_incomplete",
        )
    if opens_min is None or closes_min is None:
        return None, None
    opens = require_int_range(opens_min, field="opens", minimum=0, maximum=1439)
    closes = require_int_range(closes_min, field="closes", minimum=1, maximum=1440)
    if closes <= opens:
        raise ConflictError(
            "a facility must close after it opens; overnight facilities "
            "are recorded as open around the clock instead",
            code="facility_hours_reversed",
        )
    return opens, closes


def add_facility(
    store: Store,
    actor: str | None,
    station_code: str,
    code: str,
    *,
    kind: str,
    name: str,
    capacity: int = 0,
    step_free: bool = False,
    opens_min: int | None = None,
    closes_min: int | None = None,
    inspection_interval_days: int = 90,
    last_inspected_on: str | None = None,
) -> Facility:
    chosen_kind = require_choice(kind, FACILITY_KINDS, field="kind")
    facility_code = require_code(code, field="facility code")
    facility_name = require_text(name, field="facility name")
    places = require_int_range(capacity, field="capacity", minimum=0, maximum=100000)
    interval = require_int_range(
        inspection_interval_days, field="inspection_interval_days", minimum=1, maximum=3650
    )
    opens, closes = validated_hours(opens_min, closes_min)
    inspected = (
        parse_date(last_inspected_on, field="last_inspected_on") if last_inspected_on else None
    )
    due = inspected + timedelta(days=interval) if inspected else None
    with store.mutation(actor) as who:
        station_code = network.require_station_code(store, station_code)
        if store.fetchone(
            "SELECT id FROM station_facilities WHERE station_code = ? AND code = ?",
            (station_code, facility_code),
        ):
            raise ConflictError(
                f"facility {facility_code} already exists at {station_code}",
                code="facility_exists",
            )
        store.execute(
            "INSERT INTO station_facilities(station_code, code, kind, name, status, "
            "capacity, step_free, opens_min, closes_min, inspection_interval_days, "
            "last_inspected_on, next_inspection_due, created_by, created_at) "
            "VALUES (?, ?, ?, ?, 'open', ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                station_code,
                facility_code,
                chosen_kind,
                facility_name,
                places,
                int(bool(step_free) or chosen_kind in STEP_FREE_KINDS),
                opens,
                closes,
                interval,
                inspected.isoformat() if inspected else None,
                due.isoformat() if due else None,
                who,
                utc_now_iso(),
            ),
        )
        store.audit(who, "facility.add", "facility", f"{station_code}/{facility_code}", chosen_kind)
    return get_facility(store, station_code, facility_code)


def get_facility(store: Store, station_code: str, code: str) -> Facility:
    station_code = network.require_station_code(store, station_code)
    wanted = require_code(code, field="facility code")
    row = store.fetchone(
        _FACILITY_SELECT + "WHERE station_code = ? AND code = ?", (station_code, wanted)
    )
    return _from_row(
        records.require_found(
            row, f"facility {wanted} at {station_code} does not exist", "facility_not_found"
        )
    )


def list_facilities(
    store: Store,
    *,
    station_code: str | None = None,
    status: str | None = None,
    kind: str | None = None,
) -> list[Facility]:
    station = network.require_station_code(store, station_code) if station_code else None
    wanted_status = require_choice(status, FACILITY_STATUSES, field="status") if status else None
    wanted_kind = require_choice(kind, FACILITY_KINDS, field="kind") if kind else None
    return store.query(
        _FACILITY_SELECT + "WHERE (? IS NULL OR station_code = ?) AND (? IS NULL OR status = ?) "
        "AND (? IS NULL OR kind = ?) ORDER BY station_code, kind, code",
        (station, station, wanted_status, wanted_status, wanted_kind, wanted_kind),
        _from_row,
    )


def _open_step_free_count(store: Store, station_code: str, *, excluding_id: int) -> int:
    return store.scalar_int(
        "SELECT COUNT(*) AS n FROM station_facilities WHERE station_code = ? "
        "AND kind IN ('lift', 'ramp') AND status = 'open' AND id <> ?",
        (station_code, excluding_id),
        "n",
    )


def _require_step_free_survives(store: Store, facility: Facility) -> None:
    """A planned closure may not strand a step-free station without access."""
    if facility.kind not in STEP_FREE_KINDS or facility.status != "open":
        return
    station = network.get_station(store, facility.station_code)
    if (
        station.step_free
        and _open_step_free_count(store, station.code, excluding_id=facility.id) == 0
    ):
        raise ConflictError(
            f"{facility.code} is the last open lift/ramp at step-free station "
            f"{station.code}; closing it would remove step-free access",
            code="step_free_access_removed",
        )


def transition_facility(
    store: Store,
    actor: str | None,
    station_code: str,
    code: str,
    target: str,
    *,
    reason: str = "",
) -> Facility:
    wanted = require_choice(target, FACILITY_STATUSES, field="status")
    why = require_text(reason, field="reason") if wanted != "open" else ""
    with store.mutation(actor) as who:
        facility = get_facility(store, station_code, code)
        require_transition(
            f"facility {facility.ref}",
            facility.status,
            wanted,
            _FACILITY_TRANSITIONS,
        )
        if wanted != "open":
            _require_step_free_survives(store, facility)
        store.execute(
            "UPDATE station_facilities SET status = ?, closure_reason = ? WHERE id = ?",
            (wanted, why or None, facility.id),
        )
        store.audit(
            who,
            f"facility.{wanted}",
            "facility",
            facility.ref,
            why or f"{facility.status}->{wanted}",
        )
    return get_facility(store, station_code, code)


def inspect_facility(
    store: Store,
    actor: str | None,
    station_code: str,
    code: str,
    *,
    on_date: str,
    outcome: str = "pass",
    interval_days: int | None = None,
) -> Facility:
    """Record an inspection; a failure closes the facility for maintenance.

    Unlike a planned closure, a failed inspection is allowed to remove
    the last step-free access -- the lift is unsafe either way -- and
    the gap then shows in the facility report until it reopens. The
    next due date is the inspection date plus the facility's interval
    (or a new interval stated here, which becomes its interval).
    """
    day = parse_date(on_date, field="inspection date")
    result = require_choice(outcome, ("pass", "fail"), field="outcome")
    interval = (
        require_int_range(interval_days, field="interval_days", minimum=1, maximum=3650)
        if interval_days is not None
        else None
    )
    with store.mutation(actor) as who:
        facility = get_facility(store, station_code, code)
        if facility.last_inspected_on and day.isoformat() < facility.last_inspected_on:
            raise ConflictError(
                f"inspection date {day} is before the last inspection {facility.last_inspected_on}",
                code="inspection_before_last",
            )
        effective_interval = interval if interval is not None else facility.inspection_interval_days
        due = day + timedelta(days=effective_interval)
        if result == "fail":
            status = "maintenance"
            reason: str | None = f"failed inspection on {day.isoformat()}"
        elif facility.status == "maintenance" and (facility.closure_reason or "").startswith(
            "failed inspection"
        ):
            status, reason = "open", None
        else:
            status, reason = facility.status, facility.closure_reason
        store.execute(
            "UPDATE station_facilities SET status = ?, closure_reason = ?, "
            "inspection_interval_days = ?, last_inspected_on = ?, "
            "next_inspection_due = ? WHERE id = ?",
            (status, reason, effective_interval, day.isoformat(), due.isoformat(), facility.id),
        )
        store.audit(
            who,
            "facility.inspect",
            "facility",
            facility.ref,
            f"{result} on {day.isoformat()}; next due {due.isoformat()}",
        )
    return get_facility(store, station_code, code)


def overdue_inspections(store: Store, on_date: str) -> list[dict[str, object]]:
    """Facilities whose inspection due date has passed, oldest first."""
    day = parse_date(on_date, field="date")
    rows = store.fetchall(
        "SELECT * FROM station_facilities WHERE next_inspection_due IS NOT NULL "
        "AND next_inspection_due < ? AND status <> 'closed' "
        "ORDER BY next_inspection_due, station_code, code",
        (day.isoformat(),),
    )
    facilities = [_from_row(row) for row in rows]
    return records.overdue_entries(
        facilities, day, lambda facility: str(facility.next_inspection_due)
    )


def station_accessibility(store: Store, station_code: str) -> dict[str, object]:
    """Step-free truth for one station, derived from its facilities."""
    station = network.get_station(store, station_code)
    facilities = list_facilities(store, station_code=station.code)
    open_step_free = [
        item.code for item in facilities if item.kind in STEP_FREE_KINDS and item.status == "open"
    ]
    by_kind = {
        kind: [item.code for item in facilities if item.kind == kind and item.status == "open"]
        for kind in ("escalator", "hearing_loop")
    }
    return {
        "station": station.code,
        "advertised_step_free": station.step_free,
        "open_step_free_facilities": open_step_free,
        "open_escalators": by_kind["escalator"],
        "open_hearing_loops": by_kind["hearing_loop"],
        "access_gap": station.step_free and not open_step_free,
        "facilities_open": sum(1 for item in facilities if item.status == "open"),
        "facilities_total": len(facilities),
        "facilities": [item.to_dict() for item in facilities],
    }


def facility_report(store: Store) -> dict[str, object]:
    """Facilities by kind and status, with step-free access gaps named."""
    groups = store.query(
        "SELECT kind AS kind, status AS status, COUNT(*) AS facilities, "
        "COALESCE(SUM(capacity), 0) AS capacity, "
        "COUNT(DISTINCT station_code) AS stations "
        "FROM station_facilities GROUP BY kind, status ORDER BY kind, status",
        (),
        records.dict_factory(
            "kind",
            "status",
            "facilities",
            "capacity",
            "stations",
            int_fields=("facilities", "capacity", "stations"),
        ),
    )
    gaps = [
        row["code"]
        for row in store.fetchall(
            "SELECT s.code AS code FROM stations s WHERE s.step_free = 1 AND NOT EXISTS ("
            "SELECT 1 FROM station_facilities f WHERE f.station_code = s.code "
            "AND f.kind IN ('lift', 'ramp') AND f.status = 'open') ORDER BY s.code"
        )
    ]
    return {
        "groups": groups,
        "facilities": sum(records.as_int(group["facilities"]) for group in groups),
        "capacity": sum(records.as_int(group["capacity"]) for group in groups),
        "step_free_access_gaps": gaps,
        "partial": bool(gaps),
    }
