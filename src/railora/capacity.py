"""Capacity profiles, section utilisation and headway analysis.

A timetable that does not clash can still be full. A capacity
profile states, per section and period kind, the headway paths
are spaced by, the buffer held between them and the utilisation
ceiling beyond which the timetable is fragile; utilisation and
headway analysis then measure the published timetable against
that standard. The arithmetic is stated once here and reused by
path requests, allocations and boards: a window carries
``directions * window_minutes // headway`` paths (one direction
on single track, two on multi-track), utilisation is paths used
over paths available, occupation is traversal minutes inside the
window over the minutes the directions offer, both in integer
basis points. Where no active profile covers a section, the
default planning standard applies and the answer says so.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from itertools import pairwise

from railora import network, observability, records, scheduling_conflicts, timetable, values
from railora.errors import ConflictError, Transitions, require_transition
from railora.store import Store

PERIOD_KINDS = ("peak", "shoulder", "offpeak", "night", "weekend")
LIFECYCLE_STATUSES = ("draft", "active", "retired")
DEFAULT_HEADWAY_MIN = 6
DEFAULT_BUFFER_MIN = 2
DEFAULT_MAX_UTILISATION_BP = 8500
# The day each period kind names when a caller asks by period alone.
PERIOD_WINDOWS: dict[str, tuple[int, int]] = {
    "peak": (420, 600),
    "shoulder": (600, 960),
    "offpeak": (960, 1140),
    "night": (1140, 1440),
    "weekend": (480, 1200),
}

_LIFECYCLE: Transitions = {
    "draft": ("active", "retired"),
    "active": ("retired",),
    "retired": (),
}


def share_bp(part: int, whole: int) -> int | None:
    """``part`` of ``whole`` in basis points; None when whole is zero."""
    if whole <= 0:
        return None
    return (part * 10000 + whole // 2) // whole


def directions(section: network.Section) -> int:
    """Ways of travel a section carries independently."""
    return 1 if section.tracks == 1 else 2


def capacity_paths(section: network.Section, window_minutes: int, headway_min: int) -> int:
    """Paths a window carries at a stated headway, both ways counted."""
    if window_minutes <= 0 or headway_min <= 0:
        return 0
    return directions(section) * window_minutes // headway_min


@dataclass(frozen=True)
class CapacityProfile(records.Record):
    code: str
    section_id: int
    from_code: str
    to_code: str
    period_kind: str
    valid_from: str
    valid_to: str
    window_start_min: int
    window_end_min: int
    headway_min: int
    buffer_min: int
    max_utilisation_bp: int
    status: str
    approved_by: str | None
    created_by: str

    presentation_drop = ("from_code", "to_code", "window_start_min", "window_end_min")

    @property
    def section_label(self) -> str:
        return f"{self.from_code}-{self.to_code}"

    @property
    def window_minutes(self) -> int:
        return self.window_end_min - self.window_start_min

    @property
    def paths_per_hour(self) -> int:
        """Paths an hour carries at this headway, before track count."""
        return 60 // self.headway_min

    def presentation_extra(self) -> values.Report:
        return {
            "section": self.section_label,
            "window_start": values.format_clock(self.window_start_min),
            "window_end": values.format_clock(self.window_end_min),
            "window_minutes": self.window_minutes,
            "paths_per_hour": self.paths_per_hour,
        }


_PROFILE_SELECT = (
    "SELECT p.*, s.from_code AS from_code, s.to_code AS to_code "
    "FROM capacity_profiles p JOIN sections s ON s.id = p.section_id "
)
_profile_from_row = records.row_factory(CapacityProfile)

get_profile = records.key_getter(
    _PROFILE_SELECT + "WHERE p.code = ?",
    _profile_from_row,
    "capacity profile",
    prepare=lambda code: values.require_code(str(code), field="profile code"),
)

list_profiles = records.list_factory(
    _PROFILE_SELECT,
    _profile_from_row,
    "p.code",
    (
        *records.choice_filters(
            ("status", "p.status", LIFECYCLE_STATUSES),
            ("period_kind", "p.period_kind", PERIOD_KINDS, "period"),
        ),
        records.section_filter("p.section_id", network.section_filter_id),
    ),
)


@dataclass(frozen=True)
class ProfileDraft:
    """A capacity profile as the planner states it."""

    code: str
    section_from: str
    section_to: str
    period_kind: str
    valid_from: str
    valid_to: str
    window_start_min: int
    window_end_min: int
    headway_min: int = DEFAULT_HEADWAY_MIN
    buffer_min: int = DEFAULT_BUFFER_MIN
    max_utilisation_bp: int = DEFAULT_MAX_UTILISATION_BP


def create_profile(store: Store, actor: str | None, draft: ProfileDraft) -> CapacityProfile:
    """Draft one capacity profile over a real section."""
    profile_code = values.require_code(draft.code, field="profile code")
    period = values.require_choice(draft.period_kind, PERIOD_KINDS, field="period")
    first = values.parse_date(draft.valid_from, field="valid_from")
    last = values.parse_date(draft.valid_to, field="valid_to")
    if last < first:
        raise ConflictError(
            f"capacity profile ends {last} before it starts {first}",
            code="profile_validity",
        )
    start = values.int_range(draft.window_start_min, "window_start", 0, 2879)
    end = values.int_range(draft.window_end_min, "window_end", 0, 2879)
    if end <= start:
        raise ConflictError("capacity profile window ends before it starts", code="profile_window")
    headway = values.int_range(draft.headway_min, "headway_min", 1, 120)
    buffer = values.int_range(draft.buffer_min, "buffer_min", 0, 60)
    ceiling = values.int_range(draft.max_utilisation_bp, "max_utilisation_bp", 1000, 10000)
    with store.mutation(actor) as who:
        section = network.require_section(store, draft.section_from, draft.section_to)
        if store.fetchone("SELECT code FROM capacity_profiles WHERE code = ?", (profile_code,)):
            raise ConflictError(
                f"capacity profile {profile_code} already exists", code="profile_exists"
            )
        store.insert_audited(
            who,
            "INSERT INTO capacity_profiles(code, section_id, period_kind, valid_from, "
            "valid_to, window_start_min, window_end_min, headway_min, buffer_min, "
            "max_utilisation_bp, status, created_by, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'draft', ?, ?)",
            (
                profile_code,
                section.id,
                period,
                first.isoformat(),
                last.isoformat(),
                start,
                end,
                headway,
                buffer,
                ceiling,
            ),
            (
                "capacity.profile_create",
                "capacity_profile",
                profile_code,
                f"{section.label} {period} headway {headway}min buffer {buffer}min",
            ),
        )
    observability.log_event(
        "capacity.profile_created",
        entity="capacity_profile",
        reference=profile_code,
        actor=actor,
        detail=f"{period} profile drafted",
    )
    return get_profile(store, profile_code)


def _active_overlap(store: Store, profile: CapacityProfile) -> CapacityProfile | None:
    """An active profile already judging this section, period and window."""
    for other in list_profiles(store, status="active", period_kind=profile.period_kind):
        if other.code == profile.code or other.section_id != profile.section_id:
            continue
        dates_overlap = other.valid_from <= profile.valid_to and (
            profile.valid_from <= other.valid_to
        )
        windows_overlap = (
            other.window_start_min < profile.window_end_min
            and profile.window_start_min < other.window_end_min
        )
        if dates_overlap and windows_overlap:
            return other
    return None


def set_profile_status(store: Store, actor: str | None, code: str, target: str) -> CapacityProfile:
    """Activate a stated profile (second person) or retire one.

    Activation refuses its author and refuses a second active
    standard over the same section, period and overlapping window:
    two ceilings judging one window would let a planner quote
    whichever answer suits the meeting.
    """
    wanted = values.require_choice(target, LIFECYCLE_STATUSES, field="status")
    with store.mutation(actor) as who:
        profile = get_profile(store, code)
        require_transition(f"capacity profile {profile.code}", profile.status, wanted, _LIFECYCLE)
        extra: dict[str, object] = {}
        if wanted == "active":
            if who == profile.created_by:
                raise ConflictError(
                    f"capacity profile {profile.code} was stated by {who}; "
                    "activation takes a second person",
                    code="segregation_of_duties",
                )
            clash = _active_overlap(store, profile)
            if clash is not None:
                raise ConflictError(
                    f"capacity profile {clash.code} already judges "
                    f"{profile.section_label} {profile.period_kind} in that window",
                    code="profile_overlap",
                )
            extra = {"approved_by": who}
        columns = {"status": wanted, **extra}
        assignments = ", ".join(f"{column} = ?" for column in columns)
        store.execute(
            f"UPDATE capacity_profiles SET {assignments} WHERE code = ?",  # noqa: S608
            (*columns.values(), profile.code),
        )
        store.audit(
            who,
            f"capacity.profile_{wanted}",
            "capacity_profile",
            profile.code,
            profile.section_label,
        )
    observability.log_event(
        f"capacity.profile_{wanted}",
        entity="capacity_profile",
        reference=code,
        actor=actor,
    )
    return get_profile(store, code)


@dataclass(frozen=True)
class Standard:
    """The headway, buffer and ceiling one judgement works to."""

    headway_min: int
    buffer_min: int
    max_utilisation_bp: int
    profile_code: str | None

    @property
    def stated(self) -> bool:
        return self.profile_code is not None

    def to_dict(self) -> values.Report:
        return {
            "headway_min": self.headway_min,
            "buffer_min": self.buffer_min,
            "max_utilisation_bp": self.max_utilisation_bp,
            "profile": self.profile_code,
            "stated": self.stated,
        }


def standard_for(
    store: Store,
    section: network.Section,
    *,
    on_date: date,
    period_kind: str | None = None,
    window_start_min: int | None = None,
) -> Standard:
    """The active profile covering this section and day, else the default.

    A profile matches when its validity covers the day and, where
    the caller named them, its period kind matches and its window
    contains the window start. The narrowest matching window wins,
    so a peak profile inside an all-day profile judges the peak.
    """
    period = (
        values.require_choice(period_kind, PERIOD_KINDS, field="period") if period_kind else None
    )
    matches = [
        profile
        for profile in list_profiles(store, status="active")
        if profile.section_id == section.id
        and profile.valid_from <= on_date.isoformat() <= profile.valid_to
        and (period is None or profile.period_kind == period)
        and (
            window_start_min is None
            or profile.window_start_min <= window_start_min < profile.window_end_min
        )
    ]
    if not matches:
        return Standard(DEFAULT_HEADWAY_MIN, DEFAULT_BUFFER_MIN, DEFAULT_MAX_UTILISATION_BP, None)
    chosen = min(matches, key=lambda profile: (profile.window_minutes, profile.code))
    return Standard(chosen.headway_min, chosen.buffer_min, chosen.max_utilisation_bp, chosen.code)


@dataclass(frozen=True)
class DayTraversal:
    """One published traversal with the kind of service making it."""

    service_code: str
    kind: str
    section_id: int
    from_code: str
    to_code: str
    start_min: int
    end_min: int

    @property
    def minutes(self) -> int:
        return max(0, self.end_min - self.start_min)


def day_traversals(store: Store, on_date: str) -> list[DayTraversal]:
    """Every traversal the published timetable makes on one date.

    Drafts ask for capacity; published and completed services use
    it. Cancelled services hand their paths back, so they are not
    counted -- utilisation is what the railway committed to run.
    """
    day = values.parse_date(on_date, field="date").isoformat()
    sections = network.sections_by_pair(store)
    result: list[DayTraversal] = []
    for service in timetable.list_services(store, service_date=day):
        if service.status not in ("published", "completed"):
            continue
        for leg in scheduling_conflicts.traversals(store, service, sections):
            result.append(
                DayTraversal(
                    service_code=service.code,
                    kind=service.kind,
                    section_id=leg.section_id,
                    from_code=leg.from_code,
                    to_code=leg.to_code,
                    start_min=leg.start_min,
                    end_min=leg.end_min,
                )
            )
    return sorted(result, key=lambda leg: (leg.section_id, leg.start_min, leg.service_code))


def section_utilisation(
    store: Store,
    section_from: str,
    section_to: str,
    *,
    on_date: str,
    period_kind: str | None = None,
    window_start_min: int | None = None,
    window_end_min: int | None = None,
) -> values.Report:
    """How full one section is in one window on one date.

    The window comes from the caller, else from the period kind's
    stated hours, else the whole operating day. Paths used count
    traversals starting inside the window; occupation counts the
    traversal minutes that fall inside it, so a long freight
    crossing the boundary is neither invisible nor double-counted.
    ``over_ceiling`` judges utilisation against the profile
    ceiling, and ``partial`` marks that judgement failing.
    """
    section = network.require_section(store, section_from, section_to)
    day = values.parse_date(on_date, field="date")
    period = (
        values.require_choice(period_kind, PERIOD_KINDS, field="period") if period_kind else None
    )
    default_start, default_end = PERIOD_WINDOWS[period] if period else (0, 1440)
    start = default_start if window_start_min is None else window_start_min
    end = default_end if window_end_min is None else window_end_min
    start = values.int_range(start, "window_start", 0, 2879)
    end = values.int_range(end, "window_end", 0, 2879)
    if end <= start:
        raise ConflictError("utilisation window ends before it starts", code="profile_window")
    standard = standard_for(store, section, on_date=day, period_kind=period, window_start_min=start)
    legs = [
        leg
        for leg in day_traversals(store, day.isoformat())
        if leg.section_id == section.id and leg.end_min > start and leg.start_min < end
    ]
    used = sum(1 for leg in legs if start <= leg.start_min < end)
    occupied = sum(min(leg.end_min, end) - max(leg.start_min, start) for leg in legs)
    available = capacity_paths(section, end - start, standard.headway_min)
    utilisation = share_bp(used, available)
    by_kind = {
        kind: sum(1 for leg in legs if leg.kind == kind and start <= leg.start_min < end)
        for kind in timetable.SERVICE_KINDS
    }
    over = utilisation is not None and utilisation > standard.max_utilisation_bp
    return {
        "section": section.label,
        "date": day.isoformat(),
        "period": period,
        "window_start": values.format_clock(start),
        "window_end": values.format_clock(end),
        "window_minutes": end - start,
        "tracks": section.tracks,
        "directions": directions(section),
        "standard": standard.to_dict(),
        "paths_available": available,
        "paths_used": used,
        "paths_free": max(0, available - used),
        "paths_by_kind": by_kind,
        "utilisation_bp": utilisation,
        "occupied_minutes": occupied,
        "occupation_bp": share_bp(occupied, (end - start) * directions(section)),
        "over_ceiling": over,
        "partial": over,
    }


def headway_analysis(
    store: Store,
    section_from: str,
    section_to: str,
    *,
    on_date: str,
    period_kind: str | None = None,
) -> values.Report:
    """How tightly successive trains follow on one section and date.

    Gaps are measured between traversal starts in the same
    direction -- on a single-track section both directions share
    the road, so every successive pair counts. A gap below the
    profile headway is a path the timetable squeezes in beyond
    the stated standard; the tightest pairs are named so the
    planner sees which trains, not just a count.
    """
    section = network.require_section(store, section_from, section_to)
    day = values.parse_date(on_date, field="date")
    standard = standard_for(store, section, on_date=day, period_kind=period_kind)
    legs = [leg for leg in day_traversals(store, day.isoformat()) if leg.section_id == section.id]
    groups: dict[str, list[DayTraversal]] = {}
    for leg in legs:
        key = "both" if section.tracks == 1 else f"{leg.from_code}-{leg.to_code}"
        groups.setdefault(key, []).append(leg)
    gaps: list[tuple[int, values.Report]] = []
    for key, group in sorted(groups.items()):
        ordered = sorted(group, key=lambda leg: (leg.start_min, leg.service_code))
        for earlier, later in pairwise(ordered):
            gap = later.start_min - earlier.start_min
            gaps.append(
                (
                    gap,
                    {
                        "direction": key,
                        "first": earlier.service_code,
                        "second": later.service_code,
                        "gap_min": gap,
                        "below_standard": gap < standard.headway_min,
                        "at": values.format_clock(later.start_min),
                    },
                )
            )
    gap_values = sorted(gap for gap, _report in gaps)
    below = [report for _gap, report in gaps if report["below_standard"]]
    return {
        "section": section.label,
        "date": day.isoformat(),
        "period": period_kind,
        "standard": standard.to_dict(),
        "traversals": len(legs),
        "gaps_measured": len(gaps),
        "min_gap_min": gap_values[0] if gap_values else None,
        "median_gap_min": gap_values[len(gap_values) // 2] if gap_values else None,
        "mean_gap_min": (round(sum(gap_values) / len(gap_values), 2) if gap_values else None),
        "below_standard": len(below),
        "tightest": [report for _gap, report in sorted(gaps, key=lambda pair: pair[0])[:5]],
        "partial": bool(below),
    }
