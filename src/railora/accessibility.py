"""Station accessibility: profiles and audits.

Facility outages live in :mod:`railora.accessibility_outages`, split
at that seam; this module keeps the audited profile/audit record.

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


_profile_from_row = records.row_factory(AccessibilityProfile)
_audit_from_row = records.row_factory(AccessibilityAudit)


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


def list_filtered(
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
    sql = "SELECT * FROM station_accessibility_profiles WHERE station_code = ?"
    row = store.fetchone(sql, (network.require_station_code(store, station_code),))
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
    return list_filtered(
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
