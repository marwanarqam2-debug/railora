"""Station staffing rosters: who works which station duty, and when.

A station shift rosters one crew member to one duty at one station for
one window. Three cross-entity rules make the roster mean something
rather than merely record intentions: safety-critical duties
(duty manager, dispatcher) require the member to be qualified for
that station, a duty that names a required certificate may only be
given to someone whose live certificate of that kind covers the shift
date, and nobody may be double-booked -- overlapping live shifts for
one member are refused whatever station they are at, because a person
cannot staff two gatelines at once. Coverage is derived from the
roster, never stored: a station-day answer names the duties present,
the duties missing against the stated minimum, and the gaps between
the first and last staffed minute.
"""

from __future__ import annotations

from dataclasses import dataclass

from railora import certifications, crew, network, records, values
from railora.errors import ConflictError, Transitions, require_transition
from railora.store import Store, utc_now_iso
from railora.values import choice_or_none, date_or_none, parse_date, require_choice

STATION_DUTIES = (
    "duty_manager",
    "dispatcher",
    "platform",
    "gateline",
    "assistance",
    "information",
    "cleaning_supervisor",
)
SHIFT_STATUSES = ("planned", "active", "completed", "cancelled", "absent")
# Duties that may only be worked by someone qualified for the station.
QUALIFIED_DUTIES = ("duty_manager", "dispatcher")
# The minimum duty set a staffed station-day is judged against.
MINIMUM_DUTIES = ("duty_manager", "platform", "gateline")
_SHIFT_TRANSITIONS: Transitions = {
    "planned": ("active", "cancelled", "absent"),
    "active": ("completed", "absent"),
    "completed": (),
    "cancelled": (),
    "absent": (),
}


@dataclass(frozen=True)
class StationShift(records.Record):
    id: int
    reference: str
    station_code: str
    crew_code: str
    duty: str
    shift_date: str
    starts_min: int
    ends_min: int
    status: str
    required_cert: str | None
    note: str
    planned_by: str

    presentation_drop = ("id", "starts_min", "ends_min", "shift_date")

    @property
    def minutes(self) -> int:
        return self.ends_min - self.starts_min

    @property
    def live(self) -> bool:
        return self.status in ("planned", "active")

    def presentation_extra(self) -> values.Report:
        return {
            **records.clock_presentation(self.starts_min, self.ends_min, self.shift_date),
            "minutes": self.minutes,
        }


_SHIFT_SELECT = "SELECT * FROM station_shifts "
_shift_from_row = records.row_factory(StationShift)
get_shift = records.reference_getter(
    _SHIFT_SELECT + "WHERE reference = ?", _shift_from_row, "station shift"
)


def _require_certificate(store: Store, member: crew.CrewMember, kind: str, day: str) -> None:
    """A named certificate must be live and cover the shift date."""
    row = store.fetchone(
        "SELECT expires_on FROM crew_certifications WHERE crew_id = ? AND kind = ? "
        "AND status = 'live' AND issued_on <= ? AND expires_on >= ? "
        "ORDER BY expires_on DESC LIMIT 1",
        (member.id, kind, day, day),
    )
    if row is None:
        raise ConflictError(
            f"{member.code} holds no live {kind} certificate covering {day}",
            code="station_shift_certificate",
        )


def _require_no_overlap(
    store: Store, crew_code: str, day: str, starts_min: int, ends_min: int
) -> None:
    clash = store.fetchone(
        "SELECT reference, station_code, duty FROM station_shifts "
        "WHERE crew_code = ? AND shift_date = ? AND status IN ('planned', 'active') "
        "AND starts_min < ? AND ? < ends_min ORDER BY starts_min LIMIT 1",
        (crew_code, day, ends_min, starts_min),
    )
    if clash is not None:
        raise ConflictError(
            f"{crew_code} already works {clash['duty']} at {clash['station_code']} "
            f"then ({clash['reference']})",
            code="station_shift_overlap",
        )


def plan_shift(
    store: Store,
    actor: str | None,
    station_code: str,
    crew_code: str,
    *,
    duty: str,
    shift_date: str,
    starts_min: int,
    ends_min: int,
    required_cert: str | None = None,
    note: str = "",
) -> StationShift:
    """Roster one member to one station duty, enforcing the three rules."""
    chosen_duty = require_choice(duty, STATION_DUTIES, field="duty")
    day = parse_date(shift_date, field="shift_date").isoformat()
    starts, ends = values.validated_window(
        starts_min, ends_min, field="station shift", minimum=30, maximum=960
    )
    cert = (
        require_choice(required_cert, certifications.CERT_KINDS, field="required_cert")
        if required_cert
        else None
    )
    note_text = values.note_text(note)
    with store.mutation(actor) as who:
        station = network.require_station_code(store, station_code)
        member = crew.get_member(store, crew_code)
        if chosen_duty in QUALIFIED_DUTIES and station not in member.qualifications:
            raise ConflictError(
                f"{member.code} is not qualified for {station}, so cannot work {chosen_duty} there",
                code="station_shift_unqualified",
            )
        if cert is not None:
            _require_certificate(store, member, cert, day)
        _require_no_overlap(store, member.code, day, starts, ends)
        reference = records.new_reference(store, "station_shifts", "SS")
        store.execute(
            "INSERT INTO station_shifts(reference, station_code, crew_code, duty, "
            "shift_date, starts_min, ends_min, required_cert, note, planned_by, "
            "created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                reference,
                station,
                member.code,
                chosen_duty,
                day,
                starts,
                ends,
                cert,
                note_text,
                who,
                utc_now_iso(),
            ),
        )
        store.audit(who, "station_shift.plan", "station_shift", reference, chosen_duty)
    return get_shift(store, reference)


def transition_shift(store: Store, actor: str | None, reference: str, target: str) -> StationShift:
    """Move a shift through planned -> active -> completed (or absent)."""
    wanted = require_choice(target, SHIFT_STATUSES, field="status")
    with store.mutation(actor) as who:
        shift = get_shift(store, reference)
        require_transition(
            f"station shift {shift.reference}", shift.status, wanted, _SHIFT_TRANSITIONS
        )
        store.execute("UPDATE station_shifts SET status = ? WHERE id = ?", (wanted, shift.id))
        store.audit(
            who,
            f"station_shift.{wanted}",
            "station_shift",
            shift.reference,
            f"{shift.duty} at {shift.station_code}",
        )
    return get_shift(store, reference)


def list_shifts(
    store: Store,
    *,
    station_code: str | None = None,
    crew_code: str | None = None,
    shift_date: str | None = None,
    status: str | None = None,
    duty: str | None = None,
) -> list[StationShift]:
    station = network.station_code_or_none(store, station_code)
    member = values.code_or_none(crew_code, field="crew code")
    day = date_or_none(shift_date, field="shift_date")
    return records.filtered_list(
        store,
        _SHIFT_SELECT,
        ("station_code", "crew_code", "shift_date", "status", "duty"),
        (
            station,
            member,
            day,
            choice_or_none(status, SHIFT_STATUSES, field="status"),
            choice_or_none(duty, STATION_DUTIES, field="duty"),
        ),
        "shift_date, starts_min, station_code, duty",
        _shift_from_row,
    )


def station_day_coverage(store: Store, station_code: str, on_date: str) -> values.Report:
    """Staffing truth for one station-day, derived from the roster.

    Absent and cancelled shifts do not count toward coverage; the
    answer names which minimum duties are missing and the unstaffed
    gaps inside the staffed span, so a thin roster cannot hide behind
    a headcount.
    """
    station = network.require_station_code(store, station_code)
    day = parse_date(on_date, field="date").isoformat()
    shifts = [
        shift
        for shift in list_shifts(store, station_code=station, shift_date=day)
        if shift.status in ("planned", "active", "completed")
    ]
    duties_present = sorted({shift.duty for shift in shifts})
    gaps: list[values.Report] = []
    cursor: int | None = None
    for shift in sorted(shifts, key=lambda item: item.starts_min):
        if cursor is not None and shift.starts_min > cursor:
            gaps.append(
                {
                    "from": values.format_clock(cursor),
                    "to": values.format_clock(shift.starts_min),
                    "minutes": shift.starts_min - cursor,
                }
            )
        cursor = max(cursor or 0, shift.ends_min)
    return {
        "station": station,
        "date": day,
        "shifts": [shift.to_dict() for shift in shifts],
        "staff": sorted({shift.crew_code for shift in shifts}),
        "duties_present": duties_present,
        "minimum_duties_missing": [duty for duty in MINIMUM_DUTIES if duty not in duties_present],
        "staffed_minutes": sum(shift.minutes for shift in shifts),
        "first_staffed": (
            values.format_clock(min(shift.starts_min for shift in shifts)) if shifts else None
        ),
        "last_staffed": (
            values.format_clock(max(shift.ends_min for shift in shifts)) if shifts else None
        ),
        "unstaffed_gaps": gaps,
        "partial": any(duty not in duties_present for duty in MINIMUM_DUTIES),
    }


def staffing_report(store: Store, from_date: str, to_date: str) -> values.Report:
    """Rostered minutes and absence rate by duty over a range."""
    first, last = values.year_range_text(from_date, to_date)
    rows = store.query(
        "SELECT duty AS duty, status AS status, COUNT(*) AS shifts, "
        "COALESCE(SUM(ends_min - starts_min), 0) AS minutes, "
        "COUNT(DISTINCT crew_code) AS staff, COUNT(DISTINCT station_code) AS stations "
        "FROM station_shifts WHERE shift_date BETWEEN ? AND ? "
        "GROUP BY duty, status ORDER BY duty, status",
        (first, last),
        records.dict_factory(
            "duty",
            "status",
            "shifts",
            "minutes",
            "staff",
            "stations",
            int_fields=("shifts", "minutes", "staff", "stations"),
        ),
    )
    total = sum(records.as_int(row["shifts"]) for row in rows)
    absent = sum(records.as_int(row["shifts"]) for row in rows if row["status"] == "absent")
    return {
        **values.range_fields(first, last),
        "groups": rows,
        "shifts": total,
        "absent": absent,
        "absence_percent": values.ratio_percent(absent, total),
        "staffed_minutes": sum(
            records.as_int(row["minutes"])
            for row in rows
            if row["status"] in ("planned", "active", "completed")
        ),
    }
