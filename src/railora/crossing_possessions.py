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
    crossing: crossings.LevelCrossing,
) -> values.Report:
    """One crossing under one possession, road impact made explicit."""
    minutes = possession.end_min - possession.start_min
    return {
        "possession_id": possession.id,
        "possession_status": possession.status,
        "section": crossing.section,
        "date": possession.possession_date,
        "start": values.format_clock(possession.start_min),
        "end": values.format_clock(possession.end_min),
        "minutes": minutes,
        "reason": possession.reason,
        "crossing": crossing.code,
        "name": crossing.name,
        "kind": crossing.kind,
        "protection": crossing.protection,
        "crossing_status": crossing.status,
        "road_name": crossing.road_name,
        "road_vehicles_per_day": crossing.road_vehicles_per_day,
        "vehicles_affected_estimate": round(crossing.road_vehicles_per_day * minutes / 1440),
        "diversion_signing_expected": (
            crossing.road_vehicles_per_day >= _DIVERSION_VEHICLES_PER_DAY
        ),
        "attendant_expected": crossing.status == "degraded" or crossing.kind == "passive",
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
    day = values.judged_day(on_date)
    todays = [
        possession
        for possession in possessions.list_possessions(store, possession_date=day)
        if possession.status in ("proposed", "approved", "active")
    ]
    by_section: dict[int, list[crossings.LevelCrossing]] = {}
    for crossing in crossings.list_crossings(store):
        if crossing.status != "closed":
            by_section.setdefault(crossing.section_id, []).append(crossing)
    entries: list[values.Report] = []
    for possession in todays:
        for crossing in by_section.get(possession.section_id, []):
            entries.append(_possession_entry(possession, crossing))
    entries.sort(
        key=lambda entry: (
            -int(str(entry["vehicles_affected_estimate"])),
            str(entry["crossing"]),
        )
    )
    return {
        "on": day,
        "possessions": len(todays),
        "entries": entries,
        "crossings_affected": len({str(e["crossing"]) for e in entries}),
        "diversion_signing_expected": sorted(
            {str(e["crossing"]) for e in entries if e["diversion_signing_expected"]}
        ),
        "degraded_under_possession": sorted(
            {str(e["crossing"]) for e in entries if e["crossing_status"] == "degraded"}
        ),
        "total_vehicles_affected_estimate": sum(
            int(str(e["vehicles_affected_estimate"])) for e in entries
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
    crossing = crossings.get_crossing(store, crossing_code)
    start, end = values.year_range_text(from_date, to_date)
    entries: list[values.Report] = []
    for possession in possessions.list_possessions(store):
        if possession.section_id != crossing.section_id:
            continue
        if not (start <= possession.possession_date <= end):
            continue
        if possession.status in ("cancelled",):
            continue
        entries.append(_possession_entry(possession, crossing))
    entries.sort(key=lambda entry: (str(entry["date"]), str(entry["start"])))
    return {
        **values.range_fields(start, end),
        "crossing": crossing.code,
        "section": crossing.section,
        "possessions": len(entries),
        "total_minutes": sum(int(str(e["minutes"])) for e in entries),
        "entries": entries,
    }
