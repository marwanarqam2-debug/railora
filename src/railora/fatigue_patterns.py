"""Rest compliance depth and shift-pattern risk.

The duty rules refuse a single illegal rostering; this module
judges the shape of a whole window. Rest compliance states every
gap between duties against the minimum in force for the duty that
follows it -- actual finish to next start, so an overrun that eats
into rest shows as the breach it caused -- with near misses, the
longest break in each week, days off, and rest after nights kept
apart from ordinary rest because they recover differently.

Shift-pattern risk classifies each duty early, day, late or night
and reads the sequence: backward rotations that ask the body clock
to advance, runs of nights and earlies, quick returns, and the
spread of start times a member is asked to absorb. Flags are named
with their counts; the verdict is the worst flag standing, never
an average that lets one bad pattern hide inside a quiet month.
"""

from __future__ import annotations

from datetime import date, timedelta
from itertools import pairwise

from railora import crew, fatigue_risk, records, values
from railora.store import Store

LATE_START_FROM_MIN = 14 * 60
WEEKLY_REST_TARGET_MIN = 36 * 60
SHIFT_KINDS = ("early", "day", "late", "night")


def shift_kind(fact: fatigue_risk.DutyFact) -> str:
    """One duty's pattern class; night outranks early and late."""
    if fact.is_night:
        return "night"
    if fact.is_early:
        return "early"
    if fact.start_clock_min >= LATE_START_FROM_MIN or fact.is_late_finish:
        return "late"
    return "day"


def _window_facts(
    store: Store, crew_code: str, from_date: str, to_date: str
) -> tuple[crew.CrewMember, date, date, list[fatigue_risk.DutyFact]]:
    member = crew.get_member(store, crew_code)
    start, end = values.year_range(from_date, to_date)
    return member, start, end, fatigue_risk.member_duties(store, member, start, end)


def _rest_rows(facts: list[fatigue_risk.DutyFact]) -> list[values.Report]:
    rest_rows: list[values.Report] = []
    for fact in facts:
        if fact.rest_before_min is None:
            continue
        deficit = fact.min_rest_min - fact.rest_before_min
        rest_rows.append(
            {
                "before_service": fact.service_code,
                "before_date": fact.service_date,
                "rest_min": fact.rest_before_min,
                "min_rest_min": fact.min_rest_min,
                "deficit_min": max(0, deficit),
                "state": (
                    "breach"
                    if deficit > 0
                    else "near_miss"
                    if fact.rest_before_min
                    < fact.min_rest_min + fatigue_risk.NEAR_MISS_REST_MIN
                    else "compliant"
                ),
            }
        )
    return rest_rows


def rest_compliance(
    store: Store, crew_code: str, from_date: str, to_date: str
) -> values.Report:
    """Every rest in the window judged, with weekly recovery depth."""
    member, start, end, facts = _window_facts(store, crew_code, from_date, to_date)
    rows = _rest_rows(facts)
    breaches = [row for row in rows if row["state"] == "breach"]
    near_misses = [row for row in rows if row["state"] == "near_miss"]
    rest_minutes = [records.as_int(row["rest_min"]) for row in rows]
    after_night = [
        fact.rest_before_min
        for previous, fact in pairwise(facts)
        if previous.is_night and fact.rest_before_min is not None
    ]
    worked = {date.fromisoformat(fact.service_date) for fact in facts}
    window_days = (end - start).days + 1
    days_off = window_days - len(worked)
    weekly_longest: dict[str, int] = {}
    for fact in facts:
        if fact.rest_before_min is None:
            continue
        iso = date.fromisoformat(fact.service_date).isocalendar()
        week_label = f"{iso.year}-W{iso.week:02d}"
        weekly_longest[week_label] = max(
            weekly_longest.get(week_label, 0), fact.rest_before_min
        )
    short_weeks = [
        week
        for week, longest in sorted(weekly_longest.items())
        if longest < WEEKLY_REST_TARGET_MIN
    ]
    judged = len(rows)
    return {
        **values.range_fields(start, end),
        **member.identity_fields(),
        "duties": len(facts),
        "rests": rows,
        "rests_judged": judged,
        "breaches": breaches,
        "breach_count": len(breaches),
        "near_miss_count": len(near_misses),
        "compliance_percent": values.ratio_percent(judged - len(breaches), judged),
        "min_rest_seen_min": min(rest_minutes) if rest_minutes else None,
        "mean_rest_min": values.mean_or_none(sum(rest_minutes), len(rest_minutes)),
        "longest_break_min": max(rest_minutes) if rest_minutes else None,
        "rest_after_night_min": min(after_night) if after_night else None,
        "nights_followed_by_duty": len(after_night),
        "days_off": days_off,
        "worked_days": len(worked),
        "weekly_longest_rest_min": weekly_longest,
        "weeks_without_long_rest": short_weeks,
        "weekly_rest_target_min": WEEKLY_REST_TARGET_MIN,
        "partial": bool(breaches),
    }


def rest_board(store: Store, from_date: str, to_date: str) -> values.Report:
    """Rest compliance for every member who worked, worst first."""
    board_start, board_end = values.year_range(from_date, to_date)
    board_rows: list[values.Report] = []
    for board_member in crew.list_members(store):
        standing = rest_compliance(
            store, board_member.code, board_start.isoformat(), board_end.isoformat()
        )
        if not standing["duties"]:
            continue
        board_rows.append(
            {
                **board_member.identity_fields(),
                "duties": standing["duties"],
                "breach_count": standing["breach_count"],
                "near_miss_count": standing["near_miss_count"],
                "compliance_percent": standing["compliance_percent"],
                "min_rest_seen_min": standing["min_rest_seen_min"],
                "days_off": standing["days_off"],
                "weeks_without_long_rest": len(standing["weeks_without_long_rest"]),  # type: ignore[arg-type]
            }
        )
    board_rows.sort(
        key=lambda row: (
            -records.as_int(row["breach_count"]),
            -records.as_int(row["near_miss_count"]),
            str(row["crew"]),
        )
    )
    total_breaches = sum(records.as_int(row["breach_count"]) for row in board_rows)
    return {
        **values.range_fields(board_start, board_end),
        "members": board_rows,
        "member_count": len(board_rows),
        "total_breaches": total_breaches,
        "members_in_breach": sum(
            1 for row in board_rows if records.as_int(row["breach_count"])
        ),
        "partial": bool(total_breaches),
    }


def _class_runs(facts: list[fatigue_risk.DutyFact], wanted: str) -> int:
    """Longest run of consecutive worked days in one shift class."""
    best = current = 0
    previous_day: date | None = None
    for fact in facts:
        duty_day = date.fromisoformat(fact.service_date)
        if shift_kind(fact) == wanted and (
            previous_day is None or duty_day - previous_day <= timedelta(days=1)
        ):
            current += 1
        elif shift_kind(fact) == wanted:
            current = 1
        else:
            current = 0
        previous_day = duty_day
        best = max(best, current)
    return best


def shift_pattern(
    store: Store, crew_code: str, from_date: str, to_date: str
) -> values.Report:
    """The sequence shape of one member's shifts and its risk flags."""
    member, start, end, facts = _window_facts(store, crew_code, from_date, to_date)
    kinds = [shift_kind(fact) for fact in facts]
    counts = {kind: kinds.count(kind) for kind in SHIFT_KINDS}
    transitions: dict[str, int] = {}
    for earlier_kind, later_kind in pairwise(kinds):
        label = f"{earlier_kind}->{later_kind}"
        transitions[label] = transitions.get(label, 0) + 1
    backward = sum(
        1
        for earlier, later in pairwise(facts)
        if earlier.start_clock_min - later.start_clock_min
        >= fatigue_risk.BACKWARD_ROTATION_MIN
    )
    forward = sum(
        1
        for earlier, later in pairwise(facts)
        if later.start_clock_min - earlier.start_clock_min
        >= fatigue_risk.BACKWARD_ROTATION_MIN
    )
    quick = fatigue_risk.quick_return_count(facts)
    night_run = _class_runs(facts, "night")
    early_run = _class_runs(facts, "early")
    starts = [fact.start_clock_min for fact in facts]
    flags: list[values.Report] = []

    def flag(name: str, count: int, level: str, detail: str) -> None:
        if count:
            flags.append(
                {"flag": name, "count": count, "level": level, "detail": detail}
            )

    flag(
        "backward_rotation",
        backward,
        "high" if backward >= 3 else "moderate",
        "starts jump earlier by two hours or more",
    )
    flag(
        "quick_return_after_night",
        quick,
        "high",
        "back on duty within sixteen hours of a night finish",
    )
    flag(
        "night_run",
        night_run if night_run >= 3 else 0,
        "severe" if night_run >= 5 else "high",
        "consecutive night duties",
    )
    flag(
        "early_run",
        early_run if early_run >= 4 else 0,
        "moderate",
        "consecutive early starts",
    )
    spread = (max(starts) - min(starts)) if starts else 0
    flag(
        "start_spread",
        1 if spread >= 12 * 60 else 0,
        "moderate",
        "start times span twelve hours or more",
    )
    level_order = ("low", "moderate", "high", "severe")
    verdict = max(
        (str(item["level"]) for item in flags), key=level_order.index, default="low"
    )
    return {
        **values.range_fields(start, end),
        "duties": len(facts),
        **member.identity_fields(),
        "sequence": [
            {
                "service": fact.service_code,
                "date": fact.service_date,
                "shift": kind,
                "starts": values.format_clock(fact.start_clock_min),
            }
            for fact, kind in zip(facts, kinds, strict=True)
        ],
        "counts": counts,
        "transitions": transitions,
        "backward_rotations": backward,
        "forward_rotations": forward,
        "quick_returns": quick,
        "longest_night_run": night_run,
        "longest_early_run": early_run,
        "earliest_start": values.format_clock(min(starts)) if starts else None,
        "latest_start": values.format_clock(max(starts)) if starts else None,
        "start_spread_min": spread,
        "flags": flags,
        "verdict": verdict,
        "partial": verdict in ("high", "severe"),
    }
