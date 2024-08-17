"""Section utilisation and headway analysis, measured live.

Beside :mod:`railora.capacity_profiles` (which owns capacity
profiles and the planning standard) because measuring the published
timetable against that standard is a different concern from
stating it. Paths used count traversals starting inside the
window; occupation counts traversal minutes falling inside it,
so a long freight crossing the boundary is neither invisible
nor double-counted. Headway gaps are measured between traversal
starts in the same direction -- on single track both directions
share the road, so every successive pair counts. The names are
re-exported from :mod:`railora.capacity`, so callers keep one
import surface.
"""

from __future__ import annotations

from dataclasses import dataclass
from itertools import pairwise

from railora import capacity_profiles as profiles
from railora import network, scheduling_conflicts, timetable, values
from railora.errors import ConflictError
from railora.store import Store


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
    return sorted(
        result, key=lambda leg: (leg.section_id, leg.start_min, leg.service_code)
    )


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
        values.require_choice(period_kind, profiles.PERIOD_KINDS, field="period")
        if period_kind
        else None
    )
    default_start, default_end = (
        profiles.PERIOD_WINDOWS[period] if period else (0, 1440)
    )
    start = default_start if window_start_min is None else window_start_min
    end = default_end if window_end_min is None else window_end_min
    start = values.int_range(start, "window_start", 0, 2879)
    end = values.int_range(end, "window_end", 0, 2879)
    if end <= start:
        raise ConflictError(
            "utilisation window ends before it starts", code="profile_window"
        )
    standard = profiles.standard_for(
        store, section, on_date=day, period_kind=period, window_start_min=start
    )
    legs = [
        leg
        for leg in day_traversals(store, day.isoformat())
        if leg.section_id == section.id and leg.end_min > start and leg.start_min < end
    ]
    used = sum(1 for leg in legs if start <= leg.start_min < end)
    occupied = sum(min(leg.end_min, end) - max(leg.start_min, start) for leg in legs)
    available = profiles.capacity_paths(section, end - start, standard.headway_min)
    utilisation = profiles.share_bp(used, available)
    by_kind = {
        kind: sum(
            1 for leg in legs if leg.kind == kind and start <= leg.start_min < end
        )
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
        "directions": profiles.directions(section),
        "standard": standard.to_dict(),
        "paths_available": available,
        "paths_used": used,
        "paths_free": max(0, available - used),
        "paths_by_kind": by_kind,
        "utilisation_bp": utilisation,
        "occupied_minutes": occupied,
        "occupation_bp": profiles.share_bp(
            occupied, (end - start) * profiles.directions(section)
        ),
        "over_ceiling": over,
        "partial": over,
    }


def headway_analysis(
    store: Store,
    section_from: str,
    section_to: str,
    *,
    on_date: str,
    period: str | None = None,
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
    standard = profiles.standard_for(store, section, on_date=day, period_kind=period)
    legs = [
        leg
        for leg in day_traversals(store, day.isoformat())
        if leg.section_id == section.id
    ]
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
        "period": period,
        "standard": standard.to_dict(),
        "traversals": len(legs),
        "gaps_measured": len(gaps),
        "min_gap_min": gap_values[0] if gap_values else None,
        "median_gap_min": gap_values[len(gap_values) // 2] if gap_values else None,
        "mean_gap_min": (
            round(sum(gap_values) / len(gap_values), 2) if gap_values else None
        ),
        "below_standard": len(below),
        "tightest": [
            report for _gap, report in sorted(gaps, key=lambda pair: pair[0])[:5]
        ],
        "partial": bool(below),
    }
