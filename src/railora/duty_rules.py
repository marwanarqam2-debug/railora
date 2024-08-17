"""Duty rules engine: typed violations over plain duty data.

The rostering rules used to live as a chain of raises inside
:mod:`railora.crew`, which could only ever report the first problem.
Here every rule is evaluated and returned as a typed
:class:`Violation`, so assignment still refuses on the first violation
(in the historical priority order) while planners can ask for the full
list before committing. The engine is a leaf: it takes plain tuples --
member code, qualifications, duty windows, absences, certificate gaps
-- and never imports crew, so crew can enforce it without a cycle.

Limits default to the long-standing railway-wide values. A roster
period covering the duty date may tighten (or, within sanity bounds,
relax) them and may require current certificates; the period lookup
reads the period table directly for the same leaf reason. An expired
or revoked required certificate blocks a duty even without a period:
holding a lapsed medical is a positive fact about the member, unlike
never having been granted one, which only a certifying period judges.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from railora import values
from railora.store import Store

REQUIRED_CERTS: dict[str, tuple[str, ...]] = {
    "driver": ("medical", "traction", "safety"),
    "conductor": ("medical", "safety", "first_aid"),
    "shunter": ("safety", "route"),
}
NIGHT_START_MIN = 23 * 60
NIGHT_END_MIN = 29 * 60  # 05:00 next morning, in start-day minutes
_DAY_MIN = 24 * 60


@dataclass(frozen=True)
class DutyRules:
    """The limits one duty is judged against, period-tuned or default."""

    max_duty_min: int = 12 * 60
    min_rest_min: int = 12 * 60
    weekly_cap_min: int = 60 * 60
    max_consecutive_days: int = 6
    max_night_duties_per_week: int = 3
    require_certificates: bool = False
    period_code: str | None = None
    period_status: str | None = None

    def to_dict(self) -> values.Report:
        return {
            "max_duty_min": self.max_duty_min,
            "min_rest_min": self.min_rest_min,
            "weekly_cap_min": self.weekly_cap_min,
            "max_consecutive_days": self.max_consecutive_days,
            "max_night_duties_per_week": self.max_night_duties_per_week,
            "require_certificates": self.require_certificates,
            "period": self.period_code,
            "period_status": self.period_status,
        }


DEFAULT_RULES = DutyRules()


@dataclass(frozen=True)
class Violation:
    """One broken rostering rule, stable-coded for scripts and ranking."""

    rule: str
    code: str
    message: str

    def to_dict(self) -> values.Report:
        return {"rule": self.rule, "code": self.code, "message": self.message}


def week_key(day: date) -> tuple[int, int]:
    iso = day.isocalendar()
    return iso.year, iso.week


def is_night_window(window: tuple[int, int]) -> bool:
    """Whether an absolute-minute duty window touches 23:00-05:00."""
    first_day = window[0] // _DAY_MIN - 1
    last_day = window[1] // _DAY_MIN
    return any(
        window[0] < day * _DAY_MIN + NIGHT_END_MIN
        and day * _DAY_MIN + NIGHT_START_MIN < window[1]
        for day in range(first_day, last_day + 1)
    )


def consecutive_run(worked: set[date], candidate: date) -> int:
    """Length of the unbroken worked-day run the candidate would join."""
    run = 1
    for step in (-1, 1):
        neighbour = candidate + timedelta(days=step)
        while neighbour in worked:
            run += 1
            neighbour += timedelta(days=step)
    return run


def rules_for_date(store: Store, day: date) -> DutyRules:
    """Period rules covering a date, else the railway-wide defaults.

    Locked beats published beats draft when periods overlap, and the
    newest period wins inside a status: the most committed plan that
    covers the day is the one its duties are judged by.
    """
    period_row = store.fetchone(
        "SELECT code, status, max_duty_min, min_rest_min, weekly_cap_min, "
        "max_consecutive_days, max_night_duties, require_certificates "
        "FROM roster_periods WHERE starts_on <= ? AND ends_on >= ? "
        "ORDER BY CASE status WHEN 'locked' THEN 0 WHEN 'published' THEN 1 "
        "ELSE 2 END, id DESC LIMIT 1",
        (day.isoformat(), day.isoformat()),
    )
    if period_row is None:
        return DEFAULT_RULES
    return DutyRules(
        max_duty_min=int(period_row["max_duty_min"]),
        min_rest_min=int(period_row["min_rest_min"]),
        weekly_cap_min=int(period_row["weekly_cap_min"]),
        max_consecutive_days=int(period_row["max_consecutive_days"]),
        max_night_duties_per_week=int(period_row["max_night_duties"]),
        require_certificates=bool(period_row["require_certificates"]),
        period_code=str(period_row["code"]),
        period_status=str(period_row["status"]),
    )


def locked_period_for(store: Store, day: date) -> str | None:
    """Code of a locked period covering the date, if the roster is frozen."""
    locked_row = store.fetchone(
        "SELECT code FROM roster_periods WHERE status = 'locked' "
        "AND starts_on <= ? AND ends_on >= ? ORDER BY id DESC LIMIT 1",
        (day.isoformat(), day.isoformat()),
    )
    return str(locked_row["code"]) if locked_row is not None else None


def certificate_gaps(
    store: Store, crew_id: int, role: str, on_day: date, *, require_all: bool
) -> list[dict[str, str]]:
    """Required certificates expired/revoked on the day (missing if asked).

    ``require_all`` is the certifying-period judgement: every required
    kind must be held and current. Without it only positive lapses --
    a live certificate that has expired, or a revoked one with no live
    replacement -- are gaps.
    """
    gaps: list[dict[str, str]] = []
    for kind in REQUIRED_CERTS.get(role, ()):
        live = store.fetchone(
            "SELECT expires_on FROM crew_certifications WHERE crew_id = ? "
            "AND kind = ? AND status = 'live' ORDER BY expires_on DESC LIMIT 1",
            (crew_id, kind),
        )
        if live is not None and str(live["expires_on"]) >= on_day.isoformat():
            continue
        if live is not None:
            gaps.append({"kind": kind, "state": "expired"})
            continue
        revoked = store.fetchone(
            "SELECT id FROM crew_certifications WHERE crew_id = ? AND kind = ? "
            "AND status = 'revoked' LIMIT 1",
            (crew_id, kind),
        )
        if revoked is not None:
            gaps.append({"kind": kind, "state": "revoked"})
        elif require_all:
            gaps.append({"kind": kind, "state": "missing"})
    return gaps


def evaluate(
    *,
    crew_code: str,
    qualifications: tuple[str, ...],
    stations: set[str],
    service_code: str,
    service_date: date,
    window: tuple[int, int] | None,
    other_duties: list[tuple[str, date, tuple[int, int]]],
    absences: list[tuple[str, str, str]],
    cert_gaps: list[dict[str, str]],
    rules: DutyRules,
) -> list[Violation]:
    """Every rule one prospective duty breaks, in refusal priority order.

    Priority preserves the historical assignment errors -- qualification,
    certificates, duty span, absence, weekly cap, overlap, rest -- with
    consecutive-day and night limits judged after them, so existing
    callers keep seeing the code they always saw for the old rules.
    """
    found: list[Violation] = []

    def add(rule: str, code: str, message: str) -> None:
        found.append(Violation(rule, code, message))

    missing = sorted(stations - set(qualifications))
    if missing:
        add(
            "qualification",
            "crew_not_qualified",
            f"{crew_code} is not qualified for {', '.join(missing)}",
        )
    if cert_gaps:
        named = ", ".join(f"{gap['kind']} ({gap['state']})" for gap in cert_gaps)
        add(
            "certificates",
            "crew_certificate_lapsed",
            f"{crew_code} may not work {service_date}: {named}",
        )
    if window is None:
        return found
    span = window[1] - window[0]
    if span > rules.max_duty_min:
        add(
            "duty_span",
            "duty_too_long",
            f"service {service_code} runs {span} minutes, over the "
            f"{rules.max_duty_min}-minute duty limit",
        )
    day_text = service_date.isoformat()
    for kind, from_date, to_date in absences:
        if from_date <= day_text <= to_date:
            add(
                "unavailability",
                "crew_unavailable",
                f"{crew_code} is on {kind} {from_date} to {to_date}",
            )
            break
    week = week_key(service_date)
    same_week = [item for item in other_duties if week_key(item[1]) == week]
    weekly = span + sum(item[2][1] - item[2][0] for item in same_week)
    if weekly > rules.weekly_cap_min:
        add(
            "weekly_cap",
            "weekly_duty_limit",
            f"{crew_code} would reach {weekly} duty minutes that week; "
            f"{rules.weekly_cap_min} allowed",
        )
    for other_code, other_day, other_window in other_duties:
        if window[0] < other_window[1] and other_window[0] < window[1]:
            add(
                "overlap",
                "crew_double_booked",
                f"{crew_code} already works {other_code} on {other_day} at an overlapping time",
            )
            break
    for other_code, other_day, other_window in other_duties:
        gap = max(window[0] - other_window[1], other_window[0] - window[1])
        if gap < rules.min_rest_min:
            add(
                "rest",
                "insufficient_rest",
                f"{crew_code} would have only {gap} minutes rest around "
                f"{other_code} on {other_day}; {rules.min_rest_min} required",
            )
            break
    run = consecutive_run({item[1] for item in other_duties}, service_date)
    if run > rules.max_consecutive_days:
        add(
            "consecutive_days",
            "consecutive_duty_limit",
            f"{crew_code} would work {run} consecutive days; {rules.max_consecutive_days} allowed",
        )
    if is_night_window(window):
        nights = 1 + sum(1 for item in same_week if is_night_window(item[2]))
        if nights > rules.max_night_duties_per_week:
            add(
                "night_duties",
                "night_duty_limit",
                f"{crew_code} would reach {nights} night duties that week; "
                f"{rules.max_night_duties_per_week} allowed",
            )
    return found
