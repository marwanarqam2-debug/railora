"""Conflict depth: judging frozen path legs against the railway.

Split from :mod:`railora.capacity_paths` (which owns the request
register and its decisions) because judging legs against the
published timetable, approved possessions and already-accepted
paths is a different concern from recording who asked. Every
clash is weighted -- a possession closure or single-track
occupation blocks, an accepted path tightens hard, a headway
squeeze tightens -- and the verdict follows the worst weight:
clear, tight or blocked. The retime search re-times the route
through the request's own window without storing anything, so a
refusal can carry the nearest departure that would run clear.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import TYPE_CHECKING

from railora import capacity, network, records, scheduling_conflicts, values
from railora.store import Store

if TYPE_CHECKING:
    from railora.capacity_paths import PathRequest

_SEVERITY_WEIGHT = {"high": 3, "medium": 2, "low": 1}


def severity_weight(severity: str) -> int:
    """Depth weight of one clash severity."""
    return _SEVERITY_WEIGHT[severity]


@dataclass(frozen=True)
class RequestLeg(records.Record):
    id: int
    request_id: int
    seq: int
    section_id: int
    from_code: str
    to_code: str
    entry_min: int
    exit_min: int

    presentation_drop = ("id", "request_id", "entry_min", "exit_min")

    @property
    def minutes(self) -> int:
        return self.exit_min - self.entry_min

    def presentation_extra(self) -> values.Report:
        return {
            "section": f"{self.from_code}-{self.to_code}",
            "entry": values.format_clock(self.entry_min),
            "exit": values.format_clock(self.exit_min),
            "minutes": self.minutes,
        }


leg_from_row = records.row_factory(RequestLeg)


def judge_legs(
    store: Store,
    *,
    day: str,
    legs: list[RequestLeg],
    exclude_request_id: int | None = None,
) -> list[values.Report]:
    """Every clash the frozen legs make, weighted by severity."""
    sections = {section.id: section for section in network.list_sections(store)}
    published = capacity.day_traversals(store, day)
    possessions = scheduling_conflicts.approved_possessions(store, day)
    accepted_rows = store.fetchall(
        "SELECT l.*, r.reference AS ref, r.kind AS kind FROM path_request_legs l "
        "JOIN path_requests r ON r.id = l.request_id "
        "WHERE r.travel_date = ? AND r.status = 'accepted' AND r.id <> ?",
        (day, exclude_request_id or -1),
    )
    clashes: list[values.Report] = []
    for leg in legs:
        section = sections[leg.section_id]
        standard = capacity.standard_for(
            store,
            section,
            on_date=values.parse_date(day, field="date"),
            window_start_min=leg.entry_min,
        )
        label = f"{leg.from_code}-{leg.to_code}"
        for other in published:
            if other.section_id != leg.section_id:
                continue
            same_way = (other.from_code, other.to_code) == (leg.from_code, leg.to_code)
            overlap = min(leg.exit_min, other.end_min) - max(
                leg.entry_min, other.start_min
            )
            if section.tracks == 1 and overlap > 0:
                clashes.append(
                    _clash(
                        label,
                        "single_track",
                        other.service_code,
                        other.kind,
                        overlap,
                        "high",
                    )
                )
            elif (
                same_way and abs(other.start_min - leg.entry_min) < standard.headway_min
            ):
                squeeze = standard.headway_min - abs(other.start_min - leg.entry_min)
                clashes.append(
                    _clash(
                        label, "headway", other.service_code, other.kind, squeeze, "low"
                    )
                )
        for possession in possessions:
            if possession["section_id"] != leg.section_id:
                continue
            overlap = min(leg.exit_min, possession["end_min"]) - max(
                leg.entry_min, possession["start_min"]
            )
            if overlap > 0:
                clashes.append(
                    _clash(
                        label,
                        "possession",
                        str(possession["id"]),
                        "engineering",
                        overlap,
                        "high",
                    )
                )
        for row in accepted_rows:
            if row["section_id"] != leg.section_id:
                continue
            overlap = min(leg.exit_min, row["exit_min"]) - max(
                leg.entry_min, row["entry_min"]
            )
            same_way = (row["from_code"], row["to_code"]) == (
                leg.from_code,
                leg.to_code,
            )
            if overlap > 0 and (section.tracks == 1 or same_way):
                clashes.append(
                    _clash(
                        label,
                        "accepted_path",
                        str(row["ref"]),
                        str(row["kind"]),
                        overlap,
                        "medium",
                    )
                )
    return clashes


def _clash(
    section: str, kind: str, with_ref: str, with_kind: str, minutes: int, severity: str
) -> values.Report:
    return {
        "section": section,
        "kind": kind,
        "with": with_ref,
        "with_kind": with_kind,
        "overlap_min": minutes,
        "severity": severity,
        "weight": _SEVERITY_WEIGHT[severity],
    }


def verdict(clashes: list[values.Report]) -> str:
    if any(clash["severity"] == "high" for clash in clashes):
        return "blocked"
    return "tight" if clashes else "clear"


def _timed_legs(
    store: Store, request: PathRequest, depart_min: int
) -> list[RequestLeg]:
    """The route re-timed from a departure, storing nothing."""
    route = network.find_route(store, request.origin_code, request.destination_code)
    cursor = depart_min
    legs: list[RequestLeg] = []
    for seq, section in enumerate(route.sections, start=1):
        standard = capacity.standard_for(
            store,
            section,
            on_date=values.parse_date(request.travel_date, field="date"),
            window_start_min=cursor,
        )
        running = math.ceil(section.min_running_minutes) + standard.buffer_min
        legs.append(
            RequestLeg(
                0,
                request.id,
                seq,
                section.id,
                route.stations[seq - 1],
                route.stations[seq],
                cursor,
                cursor + running,
            )
        )
        cursor += running
    return legs


def nearest_departure(store: Store, request: PathRequest) -> values.Report | None:
    candidates = list(range(request.earliest_min, request.latest_min + 1, 3))
    if request.latest_min not in candidates:
        candidates.append(request.latest_min)
    candidates.sort(key=lambda minute: (abs(minute - request.desired_min), minute))
    best_tight: values.Report | None = None
    for minute in candidates:
        if minute == request.desired_min:
            continue
        clashes = judge_legs(
            store,
            day=request.travel_date,
            legs=_timed_legs(store, request, minute),
            exclude_request_id=request.id,
        )
        judged = verdict(clashes)
        if judged == "clear":
            return {
                "departure": values.format_clock(minute),
                "verdict": judged,
                "shift_min": minute - request.desired_min,
            }
        if judged == "tight" and best_tight is None:
            best_tight = {
                "departure": values.format_clock(minute),
                "verdict": judged,
                "shift_min": minute - request.desired_min,
            }
    return best_tight
