"""Exact value parsing and formatting: money, clock times, dates, codes.

Money is always integer USD cents. Parsing goes through ``Decimal`` so a
fractional cent is refused rather than rounded away. Clock times are minutes
since midnight; a value past 24:00 is refused here and expressed in the
timetable with an explicit day offset instead, so overnight trains never
smuggle ambiguity into a bare number.
"""

from __future__ import annotations

import functools
import inspect
import re
from collections.abc import Callable
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from typing import cast, overload

from railora.errors import ValidationError

#: A report envelope: named values a CLI leaf or report returns.
Report = dict[str, object]
#: An optional text filter or field.
MaybeStr = str | None

_CODE_RE = re.compile(r"^[A-Z][A-Z0-9-]{1,11}$")
_TIME_RE = re.compile(r"^(\d{1,2}):([0-5]\d)$")
_MONEY_RE = re.compile(r"^-?\d+(\.\d{1,2})?$")
_MILLI_RE = re.compile(r"^\d+(\.\d{1,3})?$")


def parse_money_cents(text: str, *, field: str = "amount") -> int:
    """Parse a decimal amount into integer cents, refusing fractional cents."""
    cleaned = text.strip()
    if not _MONEY_RE.match(cleaned):
        raise ValidationError(f"{field} must be an amount like 12.50, got {text!r}")
    try:
        value = Decimal(cleaned)
    except InvalidOperation as exc:  # pragma: no cover - regex already guards
        raise ValidationError(f"{field} is not a valid amount: {text!r}") from exc
    cents = value * 100
    if cents != cents.to_integral_value():
        raise ValidationError(f"{field} has fractional cents: {text!r}")
    return int(cents)


def parse_milli(text: str, *, field: str = "quantity") -> int:
    """Parse a decimal quantity into integer milli-units (kWh, litres).

    Energy and fuel quantities are stored as milli-units so a reading
    of 1234.500 kWh is exact; a fourth decimal place is refused
    rather than rounded, the same rule money applies to cents.
    """
    cleaned = text.strip()
    if not _MILLI_RE.match(cleaned):
        raise ValidationError(f"{field} must be a quantity like 12.500, got {text!r}")
    return int(Decimal(cleaned) * 1000)


def format_milli(milli: int) -> str:
    """Format integer milli-units as a decimal string, e.g. ``12.500``."""
    sign = "-" if milli < 0 else ""
    whole, remainder = divmod(abs(milli), 1000)
    return f"{sign}{whole}.{remainder:03d}"


def format_money(cents: int) -> str:
    """Format integer cents as a plain decimal string, e.g. ``-3.05``."""
    sign = "-" if cents < 0 else ""
    whole, remainder = divmod(abs(cents), 100)
    return f"{sign}{whole}.{remainder:02d}"


def parse_clock(text: str, *, field: str = "time") -> int:
    """Parse ``HH:MM`` into minutes since midnight (0..1439)."""
    match = _TIME_RE.match(text.strip())
    if not match:
        raise ValidationError(f"{field} must be HH:MM, got {text!r}")
    hours, minutes = int(match.group(1)), int(match.group(2))
    if hours > 23:
        raise ValidationError(
            f"{field} hour must be 0-23, got {text!r}; use a day offset for overnight times"
        )
    return hours * 60 + minutes


def format_clock(minutes: int) -> str:
    """Format minutes since midnight, marking next-day times with ``+1d``."""
    if minutes < 0:
        raise ValidationError(f"minutes must not be negative, got {minutes}")
    days, rest = divmod(minutes, 24 * 60)
    hours, mins = divmod(rest, 60)
    suffix = f"+{days}d" if days else ""
    return f"{hours:02d}:{mins:02d}{suffix}"


def clock_window(starts_min: int, ends_min: int) -> dict[str, object]:
    """A dated clock window presented as start/end clocks plus minutes.

    Inspection shifts and shunt moves both present their window this
    way; deriving it here keeps the two presentations identical.
    """
    return {
        "starts": format_clock(starts_min),
        "ends": format_clock(ends_min),
        "minutes": ends_min - starts_min,
    }


def parse_date(text: str, *, field: str = "date") -> date:
    """Parse an ISO ``YYYY-MM-DD`` date, refusing anything looser."""
    try:
        parsed = date.fromisoformat(text.strip())
    except ValueError as exc:
        raise ValidationError(f"{field} must be YYYY-MM-DD, got {text!r}") from exc
    if parsed.isoformat() != text.strip():
        raise ValidationError(f"{field} must be YYYY-MM-DD, got {text!r}")
    return parsed


def as_int(value: object) -> int:
    """A report value as an int, zero where it is not numeric."""
    return value if isinstance(value, int) else 0


def as_float(value: object) -> float:
    """A report value as a float, zero where it is not numeric."""
    return float(value) if isinstance(value, (int, float)) else 0.0


def report_rows(value: object) -> list[Report]:
    """A report value as its list of row dicts, empty where absent."""
    if isinstance(value, list):
        return [row for row in value if isinstance(row, dict)]
    return []


def text_rows(value: object) -> list[str]:
    """A report value as its list of text rows, empty where absent."""
    if isinstance(value, list):
        return [row for row in value if isinstance(row, str)]
    return []


def next_day(day: str) -> str:
    """The ISO day after ``day``, for walking a report range."""
    return (parse_date(day) + timedelta(days=1)).isoformat()


def judged_day(on_date: str) -> str:
    """A dated answer's day, validated and normalised to ISO text."""
    return parse_date(on_date, field="on").isoformat()


def parse_date_range(
    from_date: str, to_date: str, *, max_days: int | None = None
) -> tuple[date, date]:
    """Parse an inclusive report range, refusing reversed or oversized spans."""
    start = parse_date(from_date, field="from date")
    end = parse_date(to_date, field="to date")
    if end < start:
        raise ValidationError("to date must not be before from date")
    if max_days is not None and (end - start).days > max_days:
        raise ValidationError(f"report range must be at most {max_days} days")
    return start, end


def range_fields(start: date | str, end: date | str) -> dict[str, object]:
    """The ``from``/``to`` envelope every range report carries."""
    return {
        "from": start.isoformat() if isinstance(start, date) else start,
        "to": end.isoformat() if isinstance(end, date) else end,
    }


def range_entry(start: date | str, end: date | str, **extra: object) -> dict[str, object]:
    """Range envelope plus report fields, as one dict."""
    return {**range_fields(start, end), **extra}


def range_report(build: Callable[..., Report]) -> Callable[..., Report]:
    """A report over a year-capped range, envelope stated once.

    Range boards all opened by validating the same from/to span
    and closed by restating it as the ``from``/``to`` envelope.
    The wrapped builder's bound parameters -- the adjacent pair
    named ``first``/``last``, ``start``/``end`` or ``*_start`` /
    ``*_end`` -- receive the validated bounds as ``date``
    objects or ISO text, as it declares them, and it returns
    its fields; this adds the envelope. Callers still pass
    ``from_date``/``to_date`` in the bounds' place.
    """
    parameters = list(inspect.signature(build).parameters.values())
    starts = [
        index
        for index, param in enumerate(parameters)
        if param.name in ("first", "start", "start_day") or param.name.endswith("_start")
    ]
    # Fail at decoration time, not at call time: a renamed bound
    # parameter must break import loudly rather than silently
    # rebind the range onto the wrong argument.
    if len(starts) != 1 or starts[0] + 1 >= len(parameters):
        raise TypeError(
            f"range_report builder {build.__qualname__} must declare exactly one "
            "adjacent first/last, start/end or *_start/*_end parameter pair"
        )
    bound_index = starts[0]
    first_name, last_name = parameters[bound_index].name, parameters[bound_index + 1].name
    if last_name not in ("last", "end", "end_day") and not last_name.endswith("_end"):
        raise TypeError(
            f"range_report builder {build.__qualname__} bound pair "
            f"{first_name}/{last_name} is not a recognised range pair"
        )
    if str(parameters[bound_index].annotation) not in ("date", "str"):
        raise TypeError(
            f"range_report builder {build.__qualname__} bound parameter "
            f"{first_name} must be annotated date or str"
        )
    as_dates = "date" in str(parameters[bound_index].annotation)

    @functools.wraps(build)
    def ranged(*args: object, **kwargs: object) -> Report:
        if len(args) > bound_index + 1:
            start_day, end_day = year_range(str(args[bound_index]), str(args[bound_index + 1]))
            bounds: tuple[object, object] = (
                (start_day, end_day) if as_dates else (start_day.isoformat(), end_day.isoformat())
            )
            args = (*args[:bound_index], *bounds, *args[bound_index + 2 :])
            return {
                "from": start_day.isoformat(),
                "to": end_day.isoformat(),
                **build(*args, **kwargs),
            }
        start_day, end_day = year_range(str(kwargs.pop("from_date")), str(kwargs.pop("to_date")))
        bounds = (start_day, end_day) if as_dates else (start_day.isoformat(), end_day.isoformat())
        return {
            "from": start_day.isoformat(),
            "to": end_day.isoformat(),
            **build(*args, **{first_name: bounds[0], last_name: bounds[1]}, **kwargs),
        }

    return ranged


def validated_window(
    starts_min: int, ends_min: int, *, field: str, minimum: int = 1, maximum: int = 1440
) -> tuple[int, int]:
    """A same-day clock window: forward, and long enough to mean something.

    Shifts, crowd controls, gateline windows and facility hours all
    state a start and an end inside one day; the bounds differ, the
    refusal shape does not, so it is stated once here.
    """
    start = require_int_range(starts_min, field=f"{field} start", minimum=0, maximum=1439)
    end = require_int_range(ends_min, field=f"{field} end", minimum=1, maximum=1440)
    if not minimum <= end - start <= maximum:
        raise ValidationError(
            f"{field} must last between {minimum} and {maximum} minutes, got {end - start}"
        )
    return start, end


def require_code(text: str, *, field: str = "code") -> str:
    """Validate a short speakable code such as a station or service code."""
    cleaned = text.strip().upper()
    if not _CODE_RE.match(cleaned):
        raise ValidationError(
            f"{field} must be 2-12 characters of A-Z, 0-9 and hyphens, starting with a letter; "
            f"got {text!r}"
        )
    return cleaned


def normalise_reference(reference: str) -> str:
    """Canonical form of a customer-facing reference: trimmed, upper case."""
    return reference.strip().upper()


def require_distinct_stations(origin_code: str, destination_code: str) -> None:
    """Refuse a journey, fare or route from a station to itself."""
    if origin_code == destination_code:
        raise ValidationError("origin and destination are the same station")


def require_passenger_name(text: str) -> str:
    """A passenger name as printed on notices and waitlist entries."""
    return require_text(text, field="passenger_name", max_length=120)


def require_text(text: str, *, field: str, max_length: int = 200) -> str:
    cleaned = " ".join(text.split())
    if not cleaned:
        raise ValidationError(f"{field} must not be blank")
    if len(cleaned) > max_length:
        raise ValidationError(f"{field} must be at most {max_length} characters")
    return cleaned


def optional_text(text: str, *, field: str, max_length: int = 200) -> str:
    """Optional free text: validated when given, empty when absent."""
    return require_text(text, field=field, max_length=max_length) if text else ""


def require_int_range(value: int, *, field: str, minimum: int, maximum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValidationError(f"{field} must be a whole number, got {value!r}")
    if value < minimum or value > maximum:
        raise ValidationError(f"{field} must be between {minimum} and {maximum}, got {value}")
    return value


def int_range(value: int, field: str, minimum: int, maximum: int) -> int:
    """Positional shorthand for :func:`require_int_range` at dense call sites."""
    return require_int_range(value, field=field, minimum=minimum, maximum=maximum)


def require_choice(value: str, choices: tuple[str, ...], *, field: str) -> str:
    cleaned = value.strip().lower()
    if cleaned not in choices:
        raise ValidationError(f"{field} must be one of {', '.join(choices)}, got {value!r}")
    return cleaned


def choice_or_none(value: str | None, choices: tuple[str, ...], *, field: str) -> str | None:
    """An optional list filter: validated when given, None when absent.

    List functions bind the result twice into a nullable-parameter
    WHERE clause instead of assembling SQL per filter combination.
    """
    return require_choice(value, choices, field=field) if value else None


def date_or_none(value: str | None, *, field: str) -> str | None:
    """An optional date filter as ISO text, or None when absent."""
    return parse_date(value, field=field).isoformat() if value else None


def choice_validator(choices: tuple[str, ...], *, field: str) -> Callable[[str | None], str | None]:
    """A list-filter validator bound to one choice set, for factories."""
    return lambda value: choice_or_none(value, choices, field=field)


def date_validator(*, field: str) -> Callable[[str | None], str | None]:
    """A list-filter validator bound to one date field, for factories."""
    return lambda value: date_or_none(value, field=field)


def code_validator(*, field: str) -> Callable[[str | None], str | None]:
    """A list-filter validator bound to one code field, for factories."""
    return lambda value: code_or_none(value, field=field)


def date_or_today(value: str | None, *, field: str) -> date:
    """An optional as-of date, today when absent: the report-day shape."""
    return parse_date(value, field=field) if value else date.today()


def on_day(on_date: str) -> date:
    """An as-of ``--on`` date, parsed with its field name stated once."""
    return parse_date(on_date, field="on_date")


def plan_window(on_date: str, horizon_days: int, *, max_days: int = 3650) -> tuple[date, int]:
    """The as-of day and validated horizon every dated plan shares."""
    return on_day(on_date), int_range(horizon_days, "horizon_days", 0, max_days)


def inspection_interval(default_days: int, stated_days: int | None) -> int:
    """An inspection interval in days, defaulted by kind, bounded once."""
    days = default_days if stated_days is None else stated_days
    return int_range(days, "inspection_interval_days", 1, 3650)


@overload
def dated_report(build: Callable[..., Report]) -> Callable[..., Report]: ...


@overload
def dated_report(
    build: None = None, *, key: str = "on_date"
) -> Callable[[Callable[..., Report]], Callable[..., Report]]: ...


def dated_report(
    build: Callable[..., Report] | None = None, *, key: str = "on_date"
) -> Callable[..., Report] | Callable[[Callable[..., Report]], Callable[..., Report]]:
    """A report judged on one as-of day, envelope stated once.

    Dated boards all opened by parsing the same ``--on`` date and
    closed by restating it in the answer envelope. The wrapped
    builder's date parameter receives the parsed day -- named
    ``day``, ``_day`` where the board judges registers rather
    than the date itself, or its own ``*_day`` name -- and it
    returns its fields; this adds the envelope under ``key``, so
    a board states only what it judges. Callers still pass
    ``on_date`` exactly as before.
    """
    if build is None:
        return cast(
            "Callable[[Callable[..., Report]], Callable[..., Report]]",
            lambda builder: dated_report(builder, key=key),
        )
    parameters = list(inspect.signature(build).parameters.values())
    candidates = [
        param
        for param in parameters
        if "date" in str(param.annotation) or param.name.endswith("day")
    ]
    # As range_report: a renamed day parameter breaks import
    # loudly instead of silently rebinding the as-of day.
    if len(candidates) != 1:
        raise TypeError(
            f"dated_report builder {build.__qualname__} must declare exactly one "
            "day parameter (annotated date, or named *day)"
        )
    day_param = candidates[0]
    if str(day_param.annotation) not in ("date", "str"):
        raise TypeError(
            f"dated_report builder {build.__qualname__} day parameter "
            f"{day_param.name} must be annotated date or str"
        )
    day_name = day_param.name
    day_index = parameters.index(day_param)
    as_text = str(day_param.annotation) == "str"

    @functools.wraps(build)
    def dated(*args: object, **kwargs: object) -> Report:
        if len(args) > day_index:
            day = on_day(str(args[day_index]))
            passed: object = day.isoformat() if as_text else day
            args = (*args[:day_index], passed, *args[day_index + 1 :])
            return {key: day.isoformat(), **build(*args, **kwargs)}
        day = on_day(str(kwargs.pop("on_date")))
        passed = day.isoformat() if as_text else day
        return {key: day.isoformat(), **build(*args, **{day_name: passed}, **kwargs)}

    return dated


def dated_entry(day: date, **extra: object) -> dict[str, object]:
    """The ``on`` envelope every dated answer carries, plus its fields."""
    return {"on": day.isoformat(), **extra}


def plan_fields(day: date, horizon: int, **extra: object) -> dict[str, object]:
    """The ``on``/``horizon_days`` envelope a dated plan answer carries."""
    return {"on": day.isoformat(), "horizon_days": horizon, **extra}


def note_text(note: str, *, max_length: int = 500) -> str:
    """An optional operator note, validated when given."""
    return optional_text(note, field="note", max_length=max_length)


def code_or_none(value: str | None, *, field: str) -> str | None:
    """An optional code filter, canonicalised, or None when absent."""
    return require_code(value, field=field) if value else None


def year_range(from_date: str, to_date: str) -> tuple[date, date]:
    """A report range capped at a year, the span every analytics answer allows."""
    return parse_date_range(from_date, to_date, max_days=366)


def year_range_text(from_date: str, to_date: str) -> tuple[str, str]:
    """A year-capped report range as ISO text, ready for SQL and answers."""
    first_day, last_day = year_range(from_date, to_date)
    return first_day.isoformat(), last_day.isoformat()


def score_grade(score: float) -> str:
    """Excellent/good/fair/poor band for a 0-100 score, stated once.

    Cleaning inspections and station scorecards judge different
    things on the same scale; sharing the band keeps a 74 from being
    good in one report and fair in another.
    """
    if score >= 90:
        return "excellent"
    if score >= 75:
        return "good"
    if score >= 60:
        return "fair"
    return "poor"


def mean_or_none(total: int, count: int) -> float | None:
    """A one-decimal mean, or None when there is nothing to average."""
    return round(total / count, 1) if count else None


_SEVERITY_WEIGHTS = {"minor": 1, "major": 3, "critical": 9}


def severity_weight(severity: str) -> int:
    """Minor/major/critical weighted 1/3/9 for Pareto-style ranking."""
    return _SEVERITY_WEIGHTS[severity]


def ratio_percent(part: int, whole: int) -> float | None:
    """Part as a one-decimal percent of whole; None when unjudged."""
    return round(part * 100 / whole, 1) if whole else None


def percent_of(cents: int, percent: int) -> int:
    """Return ``percent`` of a cent amount (may exceed 100 for multipliers),
    rounding half up to a whole cent.

    Refund and discount arithmetic must be reproducible by hand, so the
    rounding rule is stated once here instead of being rediscovered at each
    call site with float arithmetic.
    """
    if percent < 0 or percent > 1000:
        raise ValidationError(f"percent must be between 0 and 1000, got {percent}")
    numerator = cents * percent
    if numerator >= 0:
        return (numerator + 50) // 100
    return -((-numerator + 50) // 100)


def moment_or_now(now: datetime | None) -> datetime:
    """The injected instant for tests, or the real clock in production."""
    return now if now is not None else datetime.now(timezone.utc)


def moment(day: str, minute: int) -> int:
    """Absolute minute of a date/clock pair, past-midnight minutes included.

    Disruptions and weather windows both order dated clocks this way;
    one home keeps the arithmetic identical.
    """
    return date.fromisoformat(day).toordinal() * 1440 + minute


def minutes_between(later: datetime, earlier: datetime) -> int:
    """Whole minutes from earlier to later, for departure ladders."""
    return int((later - earlier).total_seconds() // 60)


def month_windows(first: date, last: date) -> list[tuple[date, date]]:
    """Calendar-month windows covering a range, first to last.

    Trend reports chunk a window into months; the chunking --
    partial first and last months included whole -- is stated
    once here so monthly boards agree on month boundaries.
    """
    windows: list[tuple[date, date]] = []
    year, month = first.year, first.month
    while (year, month) <= (last.year, last.month):
        following = date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)
        windows.append((date(year, month, 1), following - timedelta(days=1)))
        year, month = following.year, following.month
    return windows
