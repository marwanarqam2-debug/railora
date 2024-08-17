"""Fatigue risk scoring from rostered and actual duty hours.

The roster says when a duty was meant to end; the running records
say when the train actually arrived. Fatigue lives in the second
number -- a duty that overruns by ninety minutes eats ninety
minutes of the rest that follows it -- so every duty here carries
both windows and the score is stated twice: as rostered, and as
actually worked where a live final-arrival record exists. The gap
between the two scores is the fatigue the timetable never planned.

Points are transparent arithmetic, each component named in the
answer so a member can argue with the component, not the total:
one per duty hour, four per night duty, three per early start or
long duty, two per late finish, five per consecutive day beyond
four, one per busiest-week hour beyond forty, eight per rest below
the minimum in force, two per near-miss rest, four per quick
return after a night, three per backward rotation, and two per
hour of overrun beyond the rostered finish. Bands keep the
thresholds the older roster fatigue report used, so a score means
the same thing in both places.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from itertools import pairwise

from railora import crew, duty_rules, records, values
from railora.errors import ValidationError
from railora.store import Store

EARLY_START_BEFORE_MIN = 6 * 60
EARLY_START_FROM_MIN = 3 * 60
LATE_FINISH_FROM_MIN = 23 * 60
LONG_DUTY_MIN = 10 * 60
QUICK_RETURN_MIN = 16 * 60
BACKWARD_ROTATION_MIN = 2 * 60
NEAR_MISS_REST_MIN = 60
RISK_BANDS = ("low", "moderate", "high", "severe")
_BAND_FLOORS = (("severe", 50), ("high", 35), ("moderate", 20))


def risk_band(score: int) -> str:
    """The band one score falls in; floors are inclusive."""
    for band_name, floor in _BAND_FLOORS:
        if score >= floor:
            return band_name
    return "low"


@dataclass(frozen=True)
class DutyFact:
    """One rostered duty with its actual finish where recorded."""

    service_code: str
    service_date: str
    kind: str
    rostered_start: int
    rostered_end: int
    actual_end: int
    basis: str  # "actual" when a live final arrival moved the end
    rest_before_min: int | None
    min_rest_min: int

    @property
    def rostered_minutes(self) -> int:
        return self.rostered_end - self.rostered_start

    @property
    def actual_minutes(self) -> int:
        return self.actual_end - self.rostered_start

    @property
    def overrun_min(self) -> int:
        return self.actual_end - self.rostered_end

    @property
    def start_clock_min(self) -> int:
        return self.rostered_start % (24 * 60)

    @property
    def is_night(self) -> bool:
        return duty_rules.is_night_window((self.rostered_start, self.actual_end))

    @property
    def is_early(self) -> bool:
        return EARLY_START_FROM_MIN <= self.start_clock_min < EARLY_START_BEFORE_MIN

    @property
    def is_late_finish(self) -> bool:
        end_clock = self.actual_end % (24 * 60)
        crossed_midnight = self.actual_end // (24 * 60) > self.rostered_start // (
            24 * 60
        )
        return crossed_midnight or end_clock >= LATE_FINISH_FROM_MIN

    def entry(self) -> values.Report:
        """The duty as a report row, clocks stated beside minutes."""
        return {
            "service": self.service_code,
            "date": self.service_date,
            "kind": self.kind,
            "starts": values.format_clock(self.start_clock_min),
            "rostered_minutes": self.rostered_minutes,
            "actual_minutes": self.actual_minutes,
            "overrun_min": self.overrun_min,
            "basis": self.basis,
            "night": self.is_night,
            "early_start": self.is_early,
            "late_finish": self.is_late_finish,
            "rest_before_min": self.rest_before_min,
            "min_rest_min": self.min_rest_min,
            "rest_ok": self.rest_before_min is None
            or self.rest_before_min >= self.min_rest_min,
        }


def _actual_finish(
    store: Store, service_id: int, final_seq: int, planned_end: int
) -> int:
    """Rostered finish moved by the live final-arrival delay, if any."""
    arrival = store.fetchone(
        "SELECT delay_min FROM running_records WHERE service_id = ? "
        "AND stop_seq = ? AND event_kind = 'arrival' AND status = 'live'",
        (service_id, final_seq),
    )
    if arrival is None:
        return planned_end
    return planned_end + int(arrival["delay_min"])


def member_duties(
    store: Store, member: crew.CrewMember, start: date, end: date
) -> list[DutyFact]:
    """Duties in the window, rest judged against the duty before it.

    The preceding duty may sit before the window; it is read for the
    rest calculation and then left out of the totals, so a short
    rest into the first reported duty is never hidden by the
    window edge.
    """
    every_duty = sorted(crew.duties_for(store, member), key=lambda item: item[1][0])
    facts: list[DutyFact] = []
    previous_actual_end: int | None = None
    for service, (window_start, window_end) in every_duty:
        actual_end = _actual_finish(
            store, service.id, service.stops[-1].seq, window_end
        )
        rest_before = (
            None if previous_actual_end is None else window_start - previous_actual_end
        )
        previous_actual_end = actual_end
        duty_day = date.fromisoformat(service.service_date)
        if not start <= duty_day <= end:
            continue
        facts.append(
            DutyFact(
                service_code=service.code,
                service_date=service.service_date,
                kind=service.kind,
                rostered_start=window_start,
                rostered_end=window_end,
                actual_end=actual_end,
                basis="actual" if actual_end != window_end else "rostered",
                rest_before_min=rest_before,
                min_rest_min=duty_rules.rules_for_date(store, duty_day).min_rest_min,
            )
        )
    return facts


def quick_return_count(facts: list[DutyFact]) -> int:
    """Duties starting within sixteen hours of a night finish."""
    return sum(
        1
        for previous, fact in pairwise(facts)
        if previous.is_night
        and fact.rest_before_min is not None
        and fact.rest_before_min < QUICK_RETURN_MIN
    )


def _backward_rotations(facts: list[DutyFact]) -> int:
    """Starts jumping earlier by two hours or more, duty to duty."""
    jumps = 0
    for earlier, later in pairwise(facts):
        moved_earlier = earlier.start_clock_min - later.start_clock_min
        if moved_earlier >= BACKWARD_ROTATION_MIN:
            jumps += 1
    return jumps


def score_components(facts: list[DutyFact], *, actual: bool) -> dict[str, int]:
    """Named point components for one duty set, rostered or actual."""
    minutes = [
        fact.actual_minutes if actual else fact.rostered_minutes for fact in facts
    ]
    ends = [fact.actual_end if actual else fact.rostered_end for fact in facts]
    worked_days = {date.fromisoformat(fact.service_date) for fact in facts}
    longest_run = max(
        (duty_rules.consecutive_run(worked_days, day) for day in worked_days), default=0
    )
    weekly_totals: dict[tuple[int, int], int] = {}
    for fact, duty_minutes in zip(facts, minutes, strict=True):
        week = duty_rules.week_key(date.fromisoformat(fact.service_date))
        weekly_totals[week] = weekly_totals.get(week, 0) + duty_minutes
    busiest_week = max(weekly_totals.values(), default=0)
    short_rests = sum(
        1
        for fact in facts
        if fact.rest_before_min is not None and fact.rest_before_min < fact.min_rest_min
    )
    near_rests = sum(
        1
        for fact in facts
        if fact.rest_before_min is not None
        and fact.min_rest_min
        <= fact.rest_before_min
        < fact.min_rest_min + NEAR_MISS_REST_MIN
    )
    quick_returns = quick_return_count(facts)
    overrun_minutes = sum(max(0, fact.overrun_min) for fact in facts) if actual else 0
    return {
        "duty_hours": sum(minutes) // 60,
        "night_duties": 4 * sum(1 for fact in facts if fact.is_night),
        "early_starts": 3 * sum(1 for fact in facts if fact.is_early),
        "late_finishes": 2
        * sum(
            1
            for fact, duty_end in zip(facts, ends, strict=True)
            if duty_end % (24 * 60) >= LATE_FINISH_FROM_MIN
            or duty_end // (24 * 60) > fact.rostered_start // (24 * 60)
        ),
        "long_duties": 3
        * sum(1 for duty_minutes in minutes if duty_minutes > LONG_DUTY_MIN),
        "consecutive_days": 5 * max(0, longest_run - 4),
        "weekly_excess": max(0, busiest_week // 60 - 40),
        "short_rests": 8 * short_rests,
        "near_miss_rests": 2 * near_rests,
        "quick_returns": 4 * quick_returns,
        "backward_rotations": 3 * _backward_rotations(facts),
        "overrun_hours": 2 * (overrun_minutes // 60),
    }


def _scored(facts: list[DutyFact], *, actual: bool) -> values.Report:
    components = score_components(facts, actual=actual)
    total = sum(components.values())
    return {"score": total, "band": risk_band(total), "components": components}


def _duty_totals(member: crew.CrewMember, facts: list[DutyFact]) -> values.Report:
    """Identity and duty totals member and board views share."""
    return {
        **member.identity_fields(),
        "home_station": member.home_station,
        "actual_minutes": sum(fact.actual_minutes for fact in facts),
        "overrun_min": sum(fact.overrun_min for fact in facts),
        "night_duties": sum(1 for fact in facts if fact.is_night),
        "early_starts": sum(1 for fact in facts if fact.is_early),
    }


def member_risk(
    store: Store, crew_code: str, from_date: str, to_date: str
) -> values.Report:
    """One member's fatigue risk over a window, rostered and actual."""
    member = crew.get_member(store, crew_code)
    start, end = values.year_range(from_date, to_date)
    facts = member_duties(store, member, start, end)
    rostered = _scored(facts, actual=False)
    actual = _scored(facts, actual=True)
    priced_minutes = store.scalar_int(
        "SELECT COALESCE(SUM(duty_minutes), 0) AS priced FROM crew_payslips "
        "WHERE crew_code = ? AND status <> 'void' AND period_start BETWEEN ? AND ?",
        (member.code, start.isoformat(), end.isoformat()),
        "priced",
    )
    return {
        **values.range_fields(start, end),
        **_duty_totals(member, facts),
        "duties": [fact.entry() for fact in facts],
        "duty_count": len(facts),
        "rostered_minutes": sum(fact.rostered_minutes for fact in facts),
        "measured_duties": sum(1 for fact in facts if fact.basis == "actual"),
        "payslip_minutes": priced_minutes,
        "rostered_risk": rostered,
        "actual_risk": actual,
        "score_delta": records.as_int(actual["score"])
        - records.as_int(rostered["score"]),
        "partial": actual["band"] in ("high", "severe"),
    }


def risk_board(
    store: Store,
    from_date: str,
    to_date: str,
    *,
    role: str | None = None,
    minimum_band: str | None = None,
) -> values.Report:
    """Every member's risk over a window, worst actual score first."""
    wanted_role = values.choice_or_none(role, crew.CREW_ROLES, field="role")
    floor = values.choice_or_none(minimum_band, RISK_BANDS, field="minimum band")
    board_start, board_end = values.year_range(from_date, to_date)
    board_rows: list[values.Report] = []
    for member in crew.list_members(store, role=wanted_role):
        facts = member_duties(store, member, board_start, board_end)
        if not facts:
            continue
        actual = _scored(facts, actual=True)
        rostered = _scored(facts, actual=False)
        if floor is not None and RISK_BANDS.index(
            str(actual["band"])
        ) < RISK_BANDS.index(floor):
            continue
        board_rows.append(
            {
                **_duty_totals(member, facts),
                "duties": len(facts),
                "rostered_score": rostered["score"],
                "score": actual["score"],
                "band": actual["band"],
                "components": actual["components"],
            }
        )
    board_rows.sort(key=lambda row: (-records.as_int(row["score"]), str(row["crew"])))
    band_counts = {
        band: sum(1 for row in board_rows if row["band"] == band) for band in RISK_BANDS
    }
    return {
        **values.range_fields(board_start, board_end),
        "role": wanted_role,
        "members": board_rows,
        "member_count": len(board_rows),
        "bands": band_counts,
        "flagged": band_counts["high"] + band_counts["severe"],
        "partial": bool(band_counts["high"] + band_counts["severe"]),
    }


def checked_band(band: str) -> str:
    """A stated band name, refused when it is not one of the four."""
    if band not in RISK_BANDS:
        raise ValidationError(
            f"band must be one of {', '.join(RISK_BANDS)}", code="fatigue_band"
        )
    return band
