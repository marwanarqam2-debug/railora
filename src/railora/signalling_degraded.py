"""Degraded working: pilotman and single-line authorisations.

Split from :mod:`railora.signalling_routes` at the degraded seam:
route setting owns locking a section, this module owns the fallback
when signalling cannot be trusted. Pilotman working belongs on
single track, single-line working where a second track exists to
run both ways on; authorising takes a second person (never the
requester, never the pilotman), a stated reason and a justification
on record -- an open failure on the section or a possession closing
it in the window -- and only one authorisation covers a section at
a time.
"""

from __future__ import annotations

from dataclasses import dataclass

from railora import network, records, signalling_routes, values
from railora.errors import (
    ConflictError,
    Transitions,
    ValidationError,
    require_second_person,
    require_transition,
)
from railora.store import Store, utc_now_iso

DEGRADED_KINDS = ("pilotman", "single_line")
DEGRADED_STATUSES = ("active", "completed", "cancelled")
_DEGRADED_TRANSITIONS: Transitions = {
    "active": ("completed", "cancelled"),
    "completed": (),
    "cancelled": (),
}


@dataclass(frozen=True)
class DegradedAuthorisation(records.Record):
    id: int
    reference: str
    section_id: int
    kind: str
    auth_date: str
    start_min: int
    end_min: int
    pilotman: str
    requested_by: str
    authorised_by: str
    failure_reference: str | None
    reason: str
    status: str
    completed_end_min: int | None
    section: str | None = None

    presentation_drop = ("id", "section_id", "start_min", "end_min", "completed_end_min")

    @property
    def minutes(self) -> int:
        """Degraded minutes worked; a cancelled authorisation worked none."""
        if self.status == "cancelled":
            return 0
        return (self.completed_end_min or self.end_min) - self.start_min

    def presentation_extra(self) -> dict[str, object]:
        return {
            **values.clock_window(self.start_min, self.end_min),
            "date": self.auth_date,
            "minutes": self.minutes,
        }


_DEGRADED_SELECT = (
    "SELECT d.*, sec.from_code || '-' || sec.to_code AS section "
    "FROM degraded_authorisations d JOIN sections sec ON sec.id = d.section_id "
)
_degraded_from_row = records.row_factory(DegradedAuthorisation)

get_degraded = records.reference_getter(
    _DEGRADED_SELECT + "WHERE d.reference = ?",
    _degraded_from_row,
    "degraded authorisation",
)


def _justification(
    store: Store,
    section: network.Section,
    day: str,
    start: int,
    end: int,
    failure_reference: str | None,
) -> str | None:
    """An open failure on the section, or a possession closing it then."""
    if failure_reference:
        row = store.fetchone(
            "SELECT f.reference, f.status, s.section_id, s.station_code "
            "FROM signal_failures f JOIN signals s ON s.code = f.signal_code "
            "WHERE f.reference = ?",
            (values.normalise_reference(failure_reference),),
        )
        if row is None:
            raise ConflictError(
                f"signal failure {failure_reference} does not exist",
                code="failure_not_found",
            )
        at_end = row["station_code"] in (section.from_code, section.to_code)
        if row["section_id"] != section.id and not at_end:
            raise ConflictError(
                f"failure {row['reference']} is not on {section.from_code}-{section.to_code}",
                code="degraded_failure_section",
            )
        if row["status"] != "open":
            raise ConflictError(
                f"failure {row['reference']} is already restored",
                code="degraded_failure_restored",
            )
        return str(row["reference"])
    closing = [
        clash
        for clash in signalling_routes.route_conflicts(store, section.id, day, start, end)
        if clash["kind"] == "possession"
    ]
    if not closing:
        raise ConflictError(
            "degraded working needs an open signal failure on the section "
            "or a possession closing it in the window",
            code="degraded_unjustified",
        )
    return None


def authorise_degraded(
    store: Store,
    actor: str | None,
    section_from: str,
    section_to: str,
    *,
    kind: str,
    auth_date: str,
    start_min: int,
    end_min: int,
    pilotman: str,
    requested_by: str,
    reason: str,
    failure_reference: str | None = None,
) -> DegradedAuthorisation:
    """Authorise pilotman or single-line working, by a second person."""
    working = values.require_choice(kind, DEGRADED_KINDS, field="degraded kind")
    day = values.parse_date(auth_date, field="auth_date").isoformat()
    start, end = signalling_routes.window(start_min, end_min, what="degraded working")
    pilot = values.require_text(pilotman, field="pilotman", max_length=80)
    requester = values.require_text(requested_by, field="requested_by", max_length=80)
    why = values.require_text(reason, field="reason", max_length=500)
    with store.mutation(actor) as who:
        require_second_person(
            who,
            requester,
            "degraded working must be authorised by someone other than its requester",
        )
        require_second_person(
            who, pilot, "the pilotman cannot authorise their own degraded working"
        )
        section = network.require_section(store, section_from, section_to)
        if working == "pilotman" and section.tracks != 1:
            raise ConflictError(
                f"pilotman working is for single track; "
                f"{section.from_code}-{section.to_code} has {section.tracks} tracks "
                "(use single_line)",
                code="degraded_kind_tracks",
            )
        if working == "single_line" and section.tracks < 2:
            raise ConflictError(
                f"single-line working needs a second track; "
                f"{section.from_code}-{section.to_code} has one (use pilotman)",
                code="degraded_kind_tracks",
            )
        covering = signalling_routes.degraded_covering(store, section.id, day, start, end)
        if covering is not None:
            raise ConflictError(
                f"degraded authorisation {covering} already covers this section then",
                code="degraded_overlap",
            )
        failure = _justification(store, section, day, start, end, failure_reference)
        reference = records.new_reference(store, "degraded_authorisations", "DG")
        store.execute(
            "INSERT INTO degraded_authorisations(reference, section_id, kind, "
            "auth_date, start_min, end_min, pilotman, requested_by, "
            "authorised_by, failure_reference, reason, status, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?)",
            (
                reference,
                section.id,
                working,
                day,
                start,
                end,
                pilot,
                requester,
                who,
                failure,
                why,
                utc_now_iso(),
            ),
        )
        store.audit(
            who,
            "signal.degraded_authorise",
            "section",
            f"{section.from_code}-{section.to_code}",
            f"{reference} {working} pilotman {pilot}",
        )
    return get_degraded(store, reference)


def transition_degraded(
    store: Store,
    actor: str | None,
    reference: str,
    target: str,
    *,
    completed_end_min: int | None = None,
) -> DegradedAuthorisation:
    """Complete (stating when working actually ended) or cancel."""
    wanted = values.require_choice(target, DEGRADED_STATUSES, field="status")
    actual_end = (
        None
        if completed_end_min is None
        else values.int_range(completed_end_min, "completed_end_min", 0, 2879)
    )
    with store.mutation(actor) as who:
        authorisation = get_degraded(store, reference)
        require_transition(
            f"degraded authorisation {authorisation.reference}",
            authorisation.status,
            wanted,
            _DEGRADED_TRANSITIONS,
        )
        if (
            wanted == "completed"
            and actual_end is not None
            and actual_end <= authorisation.start_min
        ):
            raise ValidationError(
                "degraded working cannot end before it started",
                code="window_order",
            )
        store.execute(
            "UPDATE degraded_authorisations SET status = ?, "
            "completed_end_min = CASE WHEN ? = 'completed' THEN ? "
            "ELSE completed_end_min END WHERE reference = ?",
            (wanted, wanted, actual_end, authorisation.reference),
        )
        store.audit(
            who,
            f"signal.degraded_{wanted}",
            "section",
            authorisation.section or str(authorisation.section_id),
            authorisation.reference,
        )
    return get_degraded(store, reference)


def list_degraded(
    store: Store,
    *,
    status: str | None = None,
    on_date: str | None = None,
    section_from: str | None = None,
    section_to: str | None = None,
) -> list[DegradedAuthorisation]:
    """Degraded-working authorisations, active first, optionally filtered."""
    section_id: int | None = None
    if section_from or section_to:
        if not section_from or not section_to:
            raise ValidationError("a section filter needs both ends", code="signal_location")
        section_id = network.require_section(store, section_from, section_to).id
    filters = (
        values.choice_or_none(status, DEGRADED_STATUSES, field="status"),
        values.date_or_none(on_date, field="on"),
    )
    return store.query(
        _DEGRADED_SELECT + "WHERE (? IS NULL OR d.status = ?) AND (? IS NULL OR d.auth_date = ?) "
        "AND (? IS NULL OR d.section_id = ?) ORDER BY CASE d.status "
        "WHEN 'active' THEN 0 ELSE 1 END, d.auth_date, d.start_min, d.id",
        (*records.nullable_params(*filters), section_id, section_id),
        _degraded_from_row,
    )
