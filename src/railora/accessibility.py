"""Station accessibility: profiles, audits and facility outages.

The station record says whether a station is *advertised* step-free and
the facilities say which lifts and ramps exist; this module is the
audited truth between the two. A profile records the step-free route
(full, partial or none), tactile paving, hearing loops, accessible
toilets and staffing hours. Audits are dated, scored, supersede the
previous audit for the station and expire, so compliance can never
rest on a stale inspection. An outage over a lift, ramp, escalator,
hearing loop, accessible toilet or help point closes that facility for
its duration: a planned outage may not remove the last step-free
access from an advertised station (the facility guard), an unplanned
one may -- and then the live assistance bookings it strands are named
on the outage itself.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta
from typing import TypeVar

from railora import facilities, network, records, values
from railora.errors import ConflictError, StateError
from railora.records import get_by_reference
from railora.store import Store, utc_now_iso

STEP_FREE_ROUTES = ("full", "partial", "none")
AUDIT_OUTCOMES = ("pass", "conditional", "fail")
OUTAGE_CAUSES = ("fault", "planned", "inspection", "power", "vandalism")
# Facility kinds whose outage is an accessibility event, not just a closure.
ACCESS_KINDS = ("lift", "ramp", "escalator", "hearing_loop", "toilets", "help_point")
# Score bands an audit outcome must sit in; the outcome is not free text.
_OUTCOME_SCORES = {"pass": (80, 100), "conditional": (50, 79), "fail": (0, 49)}


@dataclass(frozen=True)
class AccessibilityProfile(records.Record):
    station_code: str
    step_free_route: str
    tactile_paving: bool
    hearing_loops: bool
    accessible_toilets: bool
    staffed_from_min: int | None
    staffed_to_min: int | None
    assistance_point: str
    notes: str
    updated_by: str

    presentation_drop = ("staffed_from_min", "staffed_to_min")

    def presentation_extra(self) -> dict[str, object]:
        return {
            "staffed_from": (
                values.format_clock(self.staffed_from_min)
                if self.staffed_from_min is not None
                else None
            ),
            "staffed_to": (
                values.format_clock(self.staffed_to_min)
                if self.staffed_to_min is not None
                else None
            ),
        }


@dataclass(frozen=True)
class AccessibilityAudit(records.Record):
    id: int
    reference: str
    station_code: str
    audited_on: str
    auditor: str
    outcome: str
    score: int
    findings: str
    expires_on: str
    status: str
    recorded_by: str

    presentation_drop = ("id",)


@dataclass(frozen=True)
class AccessibilityOutage(records.Record):
    id: int
    reference: str
    facility_id: int
    station_code: str
    facility_code: str
    facility_kind: str
    cause: str
    started_on: str
    expected_restore_on: str | None
    restored_on: str | None
    note: str
    status: str
    reported_by: str
    restored_by: str | None

    presentation_drop = ("id", "facility_id")


_profile_from_row = records.row_factory(AccessibilityProfile)
_audit_from_row = records.row_factory(AccessibilityAudit)
_outage_from_row = records.row_factory(AccessibilityOutage)
_OUTAGE_SELECT = (
    "SELECT o.id, o.reference, o.facility_id, o.station_code, "
    "f.code AS facility_code, f.kind AS facility_kind, o.cause, "
    "o.started_on, o.expected_restore_on, o.restored_on, o.note, "
    "o.status, o.reported_by, o.restored_by FROM accessibility_outages o "
    "JOIN station_facilities f ON f.id = o.facility_id "
)


def set_profile(
    store: Store,
    actor: str | None,
    station_code: str,
    *,
    step_free_route: str,
    tactile_paving: bool = False,
    hearing_loops: bool = False,
    accessible_toilets: bool = False,
    staffed_from_min: int | None = None,
    staffed_to_min: int | None = None,
    assistance_point: str = "",
    notes: str = "",
) -> AccessibilityProfile:
    """Record or replace a station's accessibility profile."""
    route = values.require_choice(step_free_route, STEP_FREE_ROUTES, field="step_free_route")
    staffed_from, staffed_to = facilities.validated_hours(staffed_from_min, staffed_to_min)
    point = values.optional_text(assistance_point, field="assistance_point")
    note_text = values.optional_text(notes, field="notes", max_length=500)
    with store.mutation(actor) as who:
        station = network.require_station_code(store, station_code)
        store.execute(
            "INSERT INTO station_accessibility_profiles(station_code, "
            "step_free_route, tactile_paving, hearing_loops, accessible_toilets, "
            "staffed_from_min, staffed_to_min, assistance_point, notes, "
            "updated_by, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(station_code) DO UPDATE SET step_free_route = excluded.step_free_route, "
            "tactile_paving = excluded.tactile_paving, "
            "hearing_loops = excluded.hearing_loops, "
            "accessible_toilets = excluded.accessible_toilets, "
            "staffed_from_min = excluded.staffed_from_min, "
            "staffed_to_min = excluded.staffed_to_min, "
            "assistance_point = excluded.assistance_point, notes = excluded.notes, "
            "updated_by = excluded.updated_by, updated_at = excluded.updated_at",
            (
                station,
                route,
                int(tactile_paving),
                int(hearing_loops),
                int(accessible_toilets),
                staffed_from,
                staffed_to,
                point,
                note_text,
                who,
                utc_now_iso(),
            ),
        )
        store.audit(who, "accessibility.profile", "station", station, route)
    profile = profile_for(store, station)
    if profile is None:  # pragma: no cover - just written above
        raise StateError(f"profile for {station} was not stored", code="profile_missing")
    return profile


def _station_filter(store: Store, station_code: str | None) -> str | None:
    return network.require_station_code(store, station_code) if station_code else None


_T = TypeVar("_T")


def _list_filtered(
    store: Store,
    select: str,
    station_column: str,
    status_column: str,
    order: str,
    station_code: str | None,
    status: str | None,
    statuses: tuple[str, ...],
    factory: Callable[[sqlite3.Row], _T],
) -> list[_T]:
    station = _station_filter(store, station_code)
    wanted = values.choice_or_none(status, statuses, field="status")
    sql = (
        select
        + "WHERE (? IS NULL OR "
        + station_column
        + " = ?) AND (? IS NULL OR "
        + status_column
        + " = ?) ORDER BY "
        + order
    )
    return store.query(sql, (station, station, wanted, wanted), factory)


def profile_for(store: Store, station_code: str) -> AccessibilityProfile | None:
    station = network.require_station_code(store, station_code)
    sql = "SELECT * FROM station_accessibility_profiles WHERE station_code = ?"
    row = store.fetchone(sql, (station,))
    return _profile_from_row(row) if row is not None else None


def active_audit(store: Store, station_code: str) -> AccessibilityAudit | None:
    sql = "SELECT * FROM accessibility_audits WHERE station_code = ? AND status = 'active'"
    row = store.fetchone(sql, (station_code,))
    return _audit_from_row(row) if row is not None else None


def record_audit(
    store: Store,
    actor: str | None,
    station_code: str,
    *,
    audited_on: str,
    auditor: str,
    outcome: str,
    score: int,
    findings: str = "",
    validity_days: int = 365,
) -> AccessibilityAudit:
    """Record an audit, superseding the station's previous active audit."""
    day = values.parse_date(audited_on, field="audited_on")
    who_audited = values.require_text(auditor, field="auditor", max_length=120)
    result = values.require_choice(outcome, AUDIT_OUTCOMES, field="outcome")
    points = values.require_int_range(score, field="score", minimum=0, maximum=100)
    low, high = _OUTCOME_SCORES[result]
    if not low <= points <= high:
        raise ConflictError(
            f"a {result} audit scores {low}-{high}, not {points}",
            code="audit_score_outcome_mismatch",
        )
    validity = values.require_int_range(
        validity_days, field="validity_days", minimum=30, maximum=1825
    )
    finding_text = values.optional_text(findings, field="findings", max_length=1000)
    expires = day + timedelta(days=validity)
    with store.mutation(actor) as who:
        station = network.require_station_code(store, station_code)
        previous = active_audit(store, station)
        if previous is not None and day.isoformat() < previous.audited_on:
            raise ConflictError(
                f"audit date {day} is before the active audit {previous.audited_on} "
                f"for {station}; audits are not backdated",
                code="audit_before_latest",
            )
        if previous is not None:
            store.execute(
                "UPDATE accessibility_audits SET status = 'superseded' WHERE id = ?",
                (previous.id,),
            )
        reference = records.new_reference(store, "accessibility_audits", "AA")
        store.insert_id(
            "INSERT INTO accessibility_audits(reference, station_code, audited_on, "
            "auditor, outcome, score, findings, expires_on, recorded_by, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                reference,
                station,
                day.isoformat(),
                who_audited,
                result,
                points,
                finding_text,
                expires.isoformat(),
                who,
                utc_now_iso(),
            ),
        )
        store.audit(
            who, "accessibility.audit", "station", station, f"{result} {points} until {expires}"
        )
    return get_audit(store, reference)


def get_audit(store: Store, reference: str) -> AccessibilityAudit:
    sql = "SELECT * FROM accessibility_audits WHERE reference = ?"
    return get_by_reference(store, sql, reference, _audit_from_row, "accessibility audit")


def list_audits(
    store: Store, *, station_code: str | None = None, status: str | None = None
) -> list[AccessibilityAudit]:
    return _list_filtered(
        store,
        "SELECT * FROM accessibility_audits ",
        "station_code",
        "status",
        "station_code, audited_on, id",
        station_code,
        status,
        ("active", "superseded"),
        _audit_from_row,
    )


def audits_due(store: Store, on_date: str, *, within_days: int = 90) -> dict[str, object]:
    """Active audits expired or expiring inside the horizon, oldest first."""
    day = values.parse_date(on_date, field="date")
    horizon = values.require_int_range(within_days, field="within_days", minimum=0, maximum=730)
    cutoff = (day + timedelta(days=horizon)).isoformat()
    due = [audit for audit in list_audits(store, status="active") if audit.expires_on <= cutoff]
    entries = []
    for audit in sorted(due, key=lambda item: (item.expires_on, item.station_code)):
        entry = audit.to_dict()
        entry["days_until_expiry"] = (date.fromisoformat(audit.expires_on) - day).days
        entry["expired"] = audit.expires_on < day.isoformat()
        entries.append(entry)
    return {
        "on_date": day.isoformat(),
        "within_days": horizon,
        "audits": entries,
        "expired": sum(1 for entry in entries if entry["expired"]),
        "partial": any(entry["expired"] for entry in entries),
    }


def _affected_bookings(store: Store, outage: AccessibilityOutage) -> list[dict[str, object]]:
    """Live assistance at the outage station inside its window."""
    window_end = outage.restored_on or outage.expected_restore_on
    rows = store.fetchall(
        "SELECT reference, passenger_name, kind, service_date, status, "
        "from_station, to_station FROM assistance_bookings "
        "WHERE status IN ('requested', 'confirmed') AND service_date >= ? "
        "AND (? IS NULL OR service_date <= ?) "
        "AND (from_station = ? OR to_station = ?) "
        "ORDER BY service_date, reference",
        (outage.started_on, window_end, window_end, outage.station_code, outage.station_code),
    )
    return [dict(row) for row in rows]


def _outage_entry(store: Store, outage: AccessibilityOutage) -> dict[str, object]:
    affected = _affected_bookings(store, outage)
    return {
        **outage.to_dict(),
        "affected_bookings": affected,
        "affected_count": len(affected),
        "partial": outage.status == "open" and bool(affected),
    }


def open_outage(
    store: Store,
    actor: str | None,
    station_code: str,
    facility_code: str,
    *,
    cause: str,
    started_on: str,
    expected_restore_on: str | None = None,
    note: str = "",
) -> dict[str, object]:
    """Open an outage over an accessibility facility, closing it meanwhile."""
    reason = values.require_choice(cause, OUTAGE_CAUSES, field="cause")
    started = values.parse_date(started_on, field="started_on")
    expected = (
        values.parse_date(expected_restore_on, field="expected_restore_on")
        if expected_restore_on
        else None
    )
    if expected is not None and expected < started:
        raise ConflictError(
            "expected restore is before the outage start", code="outage_restore_before_start"
        )
    note_text = values.optional_text(note, field="note", max_length=500)
    with store.mutation(actor) as who:
        facility = facilities.get_facility(store, station_code, facility_code)
        if facility.kind not in ACCESS_KINDS:
            raise ConflictError(
                f"{facility.ref} is a {facility.kind}; outages track accessibility "
                f"facilities ({', '.join(ACCESS_KINDS)})",
                code="outage_kind_not_accessibility",
            )
        if facility.status != "open":
            raise StateError(
                f"{facility.ref} is already {facility.status}; no outage to open",
                code="outage_facility_not_open",
            )
        if reason == "planned":
            facilities.require_step_free_survives(store, facility)
            profile = profile_for(store, facility.station_code)
            others_open = [
                item
                for item in facilities.list_facilities(
                    store, station_code=facility.station_code, status="open"
                )
                if item.kind in facilities.STEP_FREE_KINDS and item.id != facility.id
            ]
            if (
                profile is not None
                and profile.step_free_route == "full"
                and facility.kind in facilities.STEP_FREE_KINDS
                and not others_open
            ):
                raise ConflictError(
                    f"{facility.code} is the last open lift/ramp on the full "
                    f"step-free route at {facility.station_code}; a planned "
                    "outage would remove step-free access",
                    code="step_free_access_removed",
                )
        reference = records.new_reference(store, "accessibility_outages", "AO")
        store.insert_id(
            "INSERT INTO accessibility_outages(reference, facility_id, station_code, "
            "cause, started_on, expected_restore_on, note, reported_by, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                reference,
                facility.id,
                facility.station_code,
                reason,
                started.isoformat(),
                expected.isoformat() if expected else None,
                note_text,
                who,
                utc_now_iso(),
            ),
        )
        closed_as = "closed" if reason == "planned" else "maintenance"
        store.execute(
            "UPDATE station_facilities SET status = ?, closure_reason = ? WHERE id = ?",
            (closed_as, f"accessibility outage {reference}: {reason}", facility.id),
        )
        store.audit(who, "accessibility.outage_open", "facility", facility.ref, reference)
    return outage_detail(store, reference)


def get_outage(store: Store, reference: str) -> AccessibilityOutage:
    return get_by_reference(
        store,
        _OUTAGE_SELECT + "WHERE o.reference = ?",
        reference,
        _outage_from_row,
        "accessibility outage",
    )


def outage_detail(store: Store, reference: str) -> dict[str, object]:
    return _outage_entry(store, get_outage(store, reference))


def restore_outage(
    store: Store, actor: str | None, reference: str, *, restored_on: str
) -> dict[str, object]:
    """Restore an outage and reopen its facility."""
    restored = values.parse_date(restored_on, field="restored_on")
    with store.mutation(actor) as who:
        outage = get_outage(store, reference)
        if outage.status != "open":
            raise StateError(
                f"outage {outage.reference} is already {outage.status}",
                code="outage_not_open",
            )
        if restored.isoformat() < outage.started_on:
            raise ConflictError(
                "restore date is before the outage start", code="outage_restore_before_start"
            )
        store.execute(
            "UPDATE accessibility_outages SET status = 'restored', restored_on = ?, "
            "restored_by = ? WHERE id = ?",
            (restored.isoformat(), who, outage.id),
        )
        store.execute(
            "UPDATE station_facilities SET status = 'open', closure_reason = NULL "
            "WHERE id = ? AND status <> 'open'",
            (outage.facility_id,),
        )
        store.audit(
            who,
            "accessibility.outage_restored",
            "facility",
            f"{outage.station_code}/{outage.facility_code}",
            outage.reference,
        )
    return outage_detail(store, reference)


def list_outages(
    store: Store, *, station_code: str | None = None, status: str | None = None
) -> list[AccessibilityOutage]:
    return _list_filtered(
        store,
        _OUTAGE_SELECT,
        "o.station_code",
        "o.status",
        "o.started_on, o.reference",
        station_code,
        status,
        ("open", "restored"),
        _outage_from_row,
    )
