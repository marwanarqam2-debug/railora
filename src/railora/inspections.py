"""Revenue protection shifts: who inspects what, and when.

An inspector is a conductor whose role certificates are current on
the shift date and who is qualified at the station the shift starts
from; a shift is either onboard one published passenger service or
at one station (gateline work included), never both, and one
inspector cannot hold two overlapping shifts. Checks recorded on a
shift live in :mod:`railora.inspection_checks`, device faults in
:mod:`railora.inspection_faults` and coverage reporting in
:mod:`railora.inspection_reports`.

Repeat offending is derived, never stored as a flag: prior invalid
checks for the same passenger inside the window count, except one
whose penalty was cancelled on appeal -- the appeal outcome feeds
back, so a vindicated passenger is not a repeat offender.

Planning a shift is deliberately stricter than rostering a conductor
onto a service. The inspector must be qualified at the station where
the shift begins, because that is where they join the train or take
up the gateline position, and every certificate their role requires
must be current on the shift date itself rather than on the day the
shift happens to be planned. A certificate expiring between planning
and working therefore blocks the shift at planning time only when
the expiry already falls before the shift; renewals after planning
are the roster office's concern, exactly as with crew duties.

Overlap is judged on the clock window, not on the target: an onboard
shift and a station shift for the same inspector still clash when
their windows intersect, while back-to-back shifts that merely touch
at the endpoints are allowed so an inspector can step off a train
and straight onto the gateline. Cancelled shifts release their
window immediately, and a completed shift keeps its window in the
record because the checks recorded against it remain evidence.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import cast

from railora import certifications, crew, network, records, tickets, values
from railora.errors import ConflictError, StateError, Transitions, require_transition
from railora.store import Store, utc_now_iso

SHIFT_KINDS = ("onboard", "station", "gateline")
SHIFT_STATUSES = ("planned", "active", "completed", "cancelled")
REPEAT_WINDOW_DAYS = 180
WARNING_LIMIT = 2
_SHIFT_TRANSITIONS: Transitions = {
    "planned": ("active", "cancelled"),
    "active": ("completed", "cancelled"),
    "completed": (),
    "cancelled": (),
}


@dataclass(frozen=True)
class InspectionShift(records.Record):
    id: int
    reference: str
    inspector_code: str
    kind: str
    status: str
    shift_date: str
    starts_min: int
    ends_min: int
    service_code: str | None
    service_date: str | None
    station_code: str | None
    planned_by: str
    note: str

    presentation_drop = ("starts_min", "ends_min")

    def presentation_extra(self) -> dict[str, object]:
        return {
            "starts": values.format_clock(self.starts_min),
            "ends": values.format_clock(self.ends_min),
            "minutes": self.ends_min - self.starts_min,
        }


_shift_from_row = records.row_factory(InspectionShift)
_SHIFT_SELECT = (
    "SELECT h.*, s.code AS service_code, s.service_date AS service_date "
    "FROM inspection_shifts h LEFT JOIN services s ON s.id = h.service_id "
)


get_shift = records.reference_getter(
    _SHIFT_SELECT + "WHERE h.reference = ?", _shift_from_row, "shift"
)


def audit_inspection(
    store: Store, who: str, action: str, entity: str, ref: str, detail: str
) -> None:
    store.audit(who, f"inspection.{action}", entity, ref, detail)


def _require_inspector(store: Store, code: str, day: date, station: str) -> crew.CrewMember:
    member = crew.get_member(store, code)
    if member.role != "conductor":
        raise ConflictError(
            f"{member.code} is a {member.role}; inspectors are conductors",
            code="inspector_not_conductor",
        )
    standing = certifications.member_compliance(store, member.code, on_date=day.isoformat())
    if not standing["compliant"]:
        gap_rows = cast("list[dict[str, object]]", standing["gaps"])
        gaps = ", ".join(str(gap["kind"]) for gap in gap_rows)
        raise ConflictError(
            f"{member.code} lacks current {gaps} certification on {day}",
            code="inspector_not_certified",
        )
    if station not in member.qualifications:
        raise ConflictError(
            f"{member.code} is not qualified at {station}", code="inspector_not_qualified"
        )
    return member


def plan_shift(
    store: Store,
    actor: str | None,
    inspector_code: str,
    *,
    starts_min: int,
    ends_min: int,
    service_code: str | None = None,
    service_date: str | None = None,
    station_code: str | None = None,
    shift_date: str | None = None,
    kind: str | None = None,
    note: str = "",
) -> InspectionShift:
    """Plan one onboard or station shift for a certified conductor."""
    start = values.require_int_range(starts_min, field="starts_min", minimum=0, maximum=1439)
    end = values.require_int_range(ends_min, field="ends_min", minimum=1, maximum=1440)
    if not 15 <= end - start <= 720:
        raise ConflictError(
            "an inspection shift runs between 15 minutes and 12 hours",
            code="inspection_shift_window",
        )
    if bool(service_code) == bool(station_code) or bool(service_code) != bool(service_date):
        raise ConflictError(
            "a shift targets one dated service or one station, not both",
            code="inspection_shift_target",
        )
    chosen_kind = values.choice_or_none(kind, SHIFT_KINDS, field="kind")
    if service_code and chosen_kind not in (None, "onboard"):
        raise ConflictError("a service shift is onboard work", code="inspection_shift_kind")
    if station_code and chosen_kind == "onboard":
        raise ConflictError("a station shift is not onboard work", code="inspection_shift_kind")
    remark = values.optional_text(note, field="note", max_length=500)
    with store.mutation(actor) as who:
        service_id: int | None = None
        station: str | None = None
        if service_code and service_date:
            service = tickets.published_passenger_service(
                store, service_code, service_date, "inspection shifts"
            )
            day = date.fromisoformat(service.service_date)
            if shift_date and shift_date != service.service_date:
                raise ConflictError(
                    "an onboard shift falls on its service date",
                    code="inspection_shift_date",
                )
            service_id, anchor = service.id, service.origin or ""
            final_kind = "onboard"
        else:
            station = network.require_station_code(store, station_code or "")
            day = values.parse_date(shift_date or "", field="shift date")
            anchor, final_kind = station, chosen_kind or "station"
        inspector = _require_inspector(store, inspector_code, day, anchor)
        clash = store.scalar_int(
            "SELECT COUNT(*) AS n FROM inspection_shifts WHERE inspector_code = ? "
            "AND shift_date = ? AND status IN ('planned', 'active') "
            "AND starts_min < ? AND ? < ends_min",
            (inspector.code, day.isoformat(), end, start),
            "n",
        )
        if clash:
            raise ConflictError(
                f"{inspector.code} already holds a shift overlapping that window",
                code="inspection_shift_overlap",
            )
        reference = records.new_reference(store, "inspection_shifts", "INS")
        store.execute(
            "INSERT INTO inspection_shifts(reference, inspector_code, kind, shift_date, "
            "starts_min, ends_min, service_id, station_code, planned_by, note, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                reference,
                inspector.code,
                final_kind,
                day.isoformat(),
                start,
                end,
                service_id,
                station,
                who,
                remark,
                utc_now_iso(),
            ),
        )
        audit_inspection(store, who, "shift_plan", "inspection_shift", reference, inspector.code)
    return get_shift(store, reference)


def list_shifts(
    store: Store,
    *,
    status: str | None = None,
    inspector_code: str | None = None,
    on_date: str | None = None,
    station_code: str | None = None,
    service_code: str | None = None,
) -> list[InspectionShift]:
    wanted = values.choice_or_none(status, SHIFT_STATUSES, field="status")
    inspector = values.code_or_none(inspector_code, field="inspector code")
    day = values.date_or_none(on_date, field="date")
    station = network.station_code_or_none(store, station_code)
    service = values.code_or_none(service_code, field="service code")
    return store.query(
        _SHIFT_SELECT + "WHERE (? IS NULL OR h.status = ?) AND (? IS NULL OR h.inspector_code = ?) "
        "AND (? IS NULL OR h.shift_date = ?) AND (? IS NULL OR h.station_code = ?) "
        "AND (? IS NULL OR s.code = ?) ORDER BY h.shift_date, h.starts_min, h.reference",
        records.nullable_params(wanted, inspector, day, station, service),
        _shift_from_row,
    )


def transition_shift(
    store: Store, actor: str | None, reference: str, target: str
) -> InspectionShift:
    wanted = values.require_choice(target, SHIFT_STATUSES, field="status")
    with store.mutation(actor) as who:
        shift = get_shift(store, reference)
        require_transition(f"shift {shift.reference}", shift.status, wanted, _SHIFT_TRANSITIONS)
        if wanted == "cancelled" and store.scalar_int(
            "SELECT COUNT(*) AS n FROM ticket_inspections WHERE shift_id = ?", (shift.id,), "n"
        ):
            raise StateError(
                "a shift with recorded checks cannot be cancelled; complete it",
                code="inspection_shift_has_checks",
            )
        store.execute("UPDATE inspection_shifts SET status = ? WHERE id = ?", (wanted, shift.id))
        audit_inspection(
            store, who, f"shift_{wanted}", "inspection_shift", shift.reference, shift.kind
        )
    return get_shift(store, reference)


def prior_offences(store: Store, passenger_name: str, on_day: date) -> int:
    """Invalid checks in the window, appeal-cancelled penalties excluded."""
    since = (on_day - timedelta(days=REPEAT_WINDOW_DAYS)).isoformat()
    return store.scalar_int(
        "SELECT COUNT(*) AS n FROM ticket_inspections c "
        "LEFT JOIN penalty_notices p ON p.reference = c.penalty_reference "
        "WHERE UPPER(c.passenger_name) = UPPER(?) AND c.result != 'valid' "
        "AND c.checked_on BETWEEN ? AND ? AND COALESCE(p.status, '') != 'cancelled'",
        (passenger_name, since, on_day.isoformat()),
        "n",
    )
