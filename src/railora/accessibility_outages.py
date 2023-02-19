"""Accessibility facility outages: open, restore and stranded bookings.

Split from :mod:`railora.accessibility` (profiles and audits) because
an outage is a live operational event over a facility, not part of the
audited record: it closes the facility meanwhile, a planned outage may
not remove the last step-free access from an advertised station, and an
unplanned one names the live assistance bookings it strands.
"""

from __future__ import annotations

from dataclasses import dataclass

from railora import accessibility, facilities, records, values
from railora.errors import ConflictError, StateError
from railora.records import get_by_reference
from railora.store import Store, utc_now_iso

OUTAGE_CAUSES = ("fault", "planned", "inspection", "power", "vandalism")
# Facility kinds whose outage is an accessibility event, not just a closure.
ACCESS_KINDS = ("lift", "ramp", "escalator", "hearing_loop", "toilets", "help_point")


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


_outage_from_row = records.row_factory(AccessibilityOutage)
_OUTAGE_SELECT = (
    "SELECT o.id, o.reference, o.facility_id, o.station_code, "
    "f.code AS facility_code, f.kind AS facility_kind, o.cause, "
    "o.started_on, o.expected_restore_on, o.restored_on, o.note, "
    "o.status, o.reported_by, o.restored_by FROM accessibility_outages o "
    "JOIN station_facilities f ON f.id = o.facility_id "
)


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
            profile = accessibility.profile_for(store, facility.station_code)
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
    store: Store, *, status: str | None = None, station_code: str | None = None
) -> list[AccessibilityOutage]:
    return accessibility.list_filtered(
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
