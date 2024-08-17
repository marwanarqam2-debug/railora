"""Crossings under possession: engineering work meets the road.

A possession closes a section to trains, but the road at a level
crossing on that section keeps arriving. Barriers may be isolated
for the work, lights covered, the crossing surface dug up, and
every one of those states needs a person or a diversion rather
than a hope. This module reads the possession register beside the
crossing register: which live crossings sit on sections possessed
on a day, how long the road is affected, which of them carry
enough road traffic that a diversion must be signed rather than
improvised, and whether a degraded crossing and a possession are
about to share a section -- the combination that leaves nobody
clearly in charge of the road. It also answers the planning
question in reverse: given a proposed possession window, which
crossings does it touch, so the road authority conversation
happens before approval rather than during the work.
"""

from __future__ import annotations

from railora import crossings, possessions, values
from railora.store import Store

# Road vehicles a day above which an unsigned closure is not a plan:
# a diversion route and advance signing are expected instead.
_DIVERSION_VEHICLES_PER_DAY = 500


def _possession_entry(
    possession: possessions.Possession,
    possessed_crossing: crossings.LevelCrossing,
) -> values.Report:
    """One possessed_crossing under one possession, road impact made explicit."""
    minutes = possession.end_min - possession.start_min
    return {
        "possession_id": possession.id,
        "possession_status": possession.status,
        "section": possessed_crossing.section,
        "date": possession.possession_date,
        "start": values.format_clock(possession.start_min),
        "end": values.format_clock(possession.end_min),
        "minutes": minutes,
        "reason": possession.reason,
        "crossing": possessed_crossing.code,
        "name": possessed_crossing.name,
        "kind": possessed_crossing.kind,
        "protection": possessed_crossing.protection,
        "crossing_status": possessed_crossing.status,
        "road_name": possessed_crossing.road_name,
        "road_vehicles_per_day": possessed_crossing.road_vehicles_per_day,
        "vehicles_affected_estimate": round(
            possessed_crossing.road_vehicles_per_day * minutes / 1440
        ),
        "diversion_signing_expected": (
            possessed_crossing.road_vehicles_per_day >= _DIVERSION_VEHICLES_PER_DAY
        ),
        "attendant_expected": possessed_crossing.status == "degraded"
        or possessed_crossing.kind == "passive",
    }


def possession_crossing_impact(store: Store, on_date: str) -> values.Report:
    """Live crossings on sections possessed on a day, road impact first.

    Proposed possessions are included and named as proposed, because
    the road conversation belongs in the approval, not after it;
    cancelled and completed work no longer touches the road and is
    left out. A degraded crossing sharing its section with a
    possession is flagged separately: the kit is already failing
    and the engineers are about to isolate it anyway.
    """
    possession_day = values.judged_day(on_date)
    todays = [
        possession
        for possession in possessions.list_possessions(
            store, possession_date=possession_day
        )
        if possession.status in ("proposed", "approved", "active")
    ]
    by_section: dict[int, list[crossings.LevelCrossing]] = {}
    for crossing in crossings.list_crossings(store):
        if crossing.status != "closed":
            by_section.setdefault(crossing.section_id, []).append(crossing)
    impact_entries: list[values.Report] = []
    for possession in todays:
        for crossing in by_section.get(possession.section_id, []):
            impact_entries.append(_possession_entry(possession, crossing))
    impact_entries.sort(
        key=lambda entry: (
            -int(str(entry["vehicles_affected_estimate"])),
            str(entry["crossing"]),
        )
    )
    return {
        "on": possession_day,
        "possessions": len(todays),
        "entries": impact_entries,
        "crossings_affected": len({str(e["crossing"]) for e in impact_entries}),
        "diversion_signing_expected": sorted(
            {
                str(e["crossing"])
                for e in impact_entries
                if e["diversion_signing_expected"]
            }
        ),
        "degraded_under_possession": sorted(
            {
                str(e["crossing"])
                for e in impact_entries
                if e["crossing_status"] == "degraded"
            }
        ),
        "total_vehicles_affected_estimate": sum(
            int(str(e["vehicles_affected_estimate"])) for e in impact_entries
        ),
    }


def crossing_possession_history(
    store: Store, crossing_code: str, from_date: str, to_date: str
) -> values.Report:
    """Possessions that touched one crossing over a range.

    The compensation and complaint question: how often, and for how
    many minutes in total, was this road's crossing inside an
    engineering closure, and how much of that was approved work
    rather than proposal? Minutes are summed per possession, so
    overlapping possessions on the same day count their overlap
    twice -- the road experienced both closures' signage even
    where the windows coincided.
    """
    possessed_subject = crossings.get_crossing(store, crossing_code)
    possession_start, possession_end = values.year_range_text(from_date, to_date)
    possession_entries: list[values.Report] = []
    for possession in possessions.list_possessions(store):
        if possession.section_id != possessed_subject.section_id:
            continue
        if not (possession_start <= possession.possession_date <= possession_end):
            continue
        if possession.status in ("cancelled",):
            continue
        possession_entries.append(_possession_entry(possession, possessed_subject))
    possession_entries.sort(key=lambda entry: (str(entry["date"]), str(entry["start"])))
    return {
        **values.range_fields(possession_start, possession_end),
        "crossing": possessed_subject.code,
        "section": possessed_subject.section,
        "possessions": len(possession_entries),
        "total_minutes": sum(int(str(e["minutes"])) for e in possession_entries),
        "entries": possession_entries,
    }
