"""Stations and track sections: the physical network everything else uses.

A section is undirected for routing (trains run both ways unless a later
possession says otherwise) but stored once, in the direction it was entered;
the reverse pair is the same section and is refused as a duplicate. Route
finding is Dijkstra over section lengths, with running time derived from each
section's speed limit so timetable validation can check a schedule is
physically possible.
"""

from __future__ import annotations

import heapq
from dataclasses import dataclass
from typing import ClassVar

from railora import records, values
from railora.errors import ConflictError, NotFoundError, ValidationError
from railora.store import Store
from railora.values import (
    parse_date,
    require_code,
    require_distinct_stations,
    require_int_range,
    require_text,
)


@dataclass(frozen=True)
class Station(records.Record):
    code: str
    name: str
    platforms: int
    zone: int
    step_free: bool
    opened_on: str | None


@dataclass(frozen=True)
class Section(records.Record):
    id: int
    from_code: str
    to_code: str
    length_m: int
    tracks: int
    max_speed_kmh: int
    electrified: bool
    freight_capacity_kg: int = 2000000

    @property
    def label(self) -> str:
        """The section as FROM-TO, the form every register prints."""
        return f"{self.from_code}-{self.to_code}"

    @property
    def min_running_minutes(self) -> float:
        """Fastest possible traversal, ignoring acceleration and dwell."""
        return self.length_m / 1000.0 / self.max_speed_kmh * 60.0

    def other_end(self, code: str) -> str:
        if code == self.from_code:
            return self.to_code
        if code == self.to_code:
            return self.from_code
        raise ValidationError(f"station {code} is not an end of section {self.id}")

    presentation_rename: ClassVar[dict[str, str]] = {"from_code": "from", "to_code": "to"}

    def presentation_extra(self) -> values.Report:
        return {"min_running_minutes": round(self.min_running_minutes, 2)}


_station_from_row = records.row_factory(Station)


_section_from_row = records.row_factory(Section)


def add_station(
    store: Store,
    actor: str | None,
    code: str,
    name: str,
    *,
    platforms: int,
    zone: int = 1,
    step_free: bool = False,
    opened_on: str | None = None,
) -> Station:
    station = Station(
        code=require_code(code, field="station code"),
        name=require_text(name, field="station name"),
        platforms=require_int_range(platforms, field="platforms", minimum=1, maximum=40),
        zone=require_int_range(zone, field="zone", minimum=1, maximum=99),
        step_free=bool(step_free),
        opened_on=parse_date(opened_on, field="opened_on").isoformat() if opened_on else None,
    )
    with store.mutation(actor) as who:
        if store.fetchone("SELECT code FROM stations WHERE code = ?", (station.code,)):
            raise ConflictError(f"station {station.code} already exists", code="station_exists")
        store.insert_audited(
            who,
            "INSERT INTO stations(code, name, platforms, zone, step_free, opened_on, "
            "created_by, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                station.code,
                station.name,
                station.platforms,
                station.zone,
                int(station.step_free),
                station.opened_on,
            ),
            ("station.add", "station", station.code, station.name),
        )
    return station


get_station = records.key_getter(
    "SELECT * FROM stations WHERE code = ?",
    _station_from_row,
    "station",
    prepare=lambda code: require_code(str(code), field="station code"),
)


def require_station_code(store: Store, code: str) -> str:
    """The canonical code of an existing station, for foreign-key use."""
    return get_station(store, code).code


def station_code_or_none(store: Store, code: str | None) -> str | None:
    """An optional station filter, validated when given, None when absent."""
    return records.station_code_or_none(store, code)


def list_stations(store: Store, *, zone: int | None = None) -> list[Station]:
    return store.query(
        "SELECT * FROM stations WHERE (? IS NULL OR zone = ?) ORDER BY code",
        (zone, zone),
        _station_from_row,
    )


def add_section(
    store: Store,
    actor: str | None,
    from_code: str,
    to_code: str,
    *,
    length_m: int,
    tracks: int = 2,
    max_speed_kmh: int = 100,
    electrified: bool = False,
) -> Section:
    start = require_code(from_code, field="from station")
    end = require_code(to_code, field="to station")
    if start == end:
        raise ValidationError("a section cannot start and end at the same station")
    length = require_int_range(length_m, field="length_m", minimum=100, maximum=500000)
    track_count = require_int_range(tracks, field="tracks", minimum=1, maximum=4)
    speed = require_int_range(max_speed_kmh, field="max_speed_kmh", minimum=10, maximum=350)
    with store.mutation(actor) as who:
        # Re-read both ends inside the write lock: a station deleted or never
        # created must fail here, not as a foreign-key surprise later.
        get_station(store, start)
        get_station(store, end)
        duplicate = store.fetchone(
            "SELECT id FROM sections WHERE (from_code = ? AND to_code = ?) "
            "OR (from_code = ? AND to_code = ?)",
            (start, end, end, start),
        )
        if duplicate is not None:
            raise ConflictError(
                f"a section already connects {start} and {end}", code="section_exists"
            )
        section_id = store.insert_audited(
            who,
            "INSERT INTO sections(from_code, to_code, length_m, tracks, max_speed_kmh, "
            "electrified, created_by, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                start,
                end,
                length,
                track_count,
                speed,
                int(bool(electrified)),
            ),
            ("section.add", "section", lambda row_id: str(row_id), f"{start}-{end}"),
        )
    return get_section(store, section_id)


get_section = records.key_getter(
    "SELECT * FROM sections WHERE id = ?", _section_from_row, "section"
)


def list_sections(store: Store, *, station: str | None = None) -> list[Section]:
    code = None
    if station is not None:
        code = require_code(station, field="station code")
        get_station(store, code)
    return store.query(
        "SELECT * FROM sections WHERE (? IS NULL OR from_code = ? OR to_code = ?) "
        "ORDER BY from_code, to_code",
        (code, code, code),
        _section_from_row,
    )


def section_between(store: Store, first: str, second: str) -> Section | None:
    row = store.fetchone(
        "SELECT * FROM sections WHERE (from_code = ? AND to_code = ?) "
        "OR (from_code = ? AND to_code = ?)",
        (first, second, second, first),
    )
    return _section_from_row(row) if row is not None else None


def require_section(store: Store, from_code: str, to_code: str) -> Section:
    """The section between two stations, or a conflict naming the gap.

    Possessions, hazards, assets and restrictions all resolve a named
    pair of stations to their section the same way; one home for the
    lookup keeps the error wording and code identical everywhere.
    """
    first = require_station_code(store, from_code)
    second = require_station_code(store, to_code)
    section = section_between(store, first, second)
    if section is None:
        raise ConflictError(f"no track section connects {first} and {second}", code="no_section")
    return section


def resolve_location(
    store: Store,
    station_code: str | None,
    section_from: str | None,
    section_to: str | None,
    *,
    noun: str,
) -> tuple[Section | None, str | None]:
    """The one location a thing names: a station, or a section's both ends.

    Assets and signals both sit at exactly one place; resolving it
    here keeps the refusal wording and code shape identical.
    """
    named = [part for part in (station_code, section_from, section_to) if part]
    if station_code and len(named) == 1:
        return None, require_station_code(store, station_code)
    if section_from and section_to and not station_code:
        return require_section(store, section_from, section_to), None
    raise ValidationError(
        f"a {noun} must name exactly one station or one section (both ends)",
        code=f"{noun}_location",
    )


def section_filter_id(store: Store, section_from: str | None, section_to: str | None) -> int | None:
    """An optional section filter as its id; one end alone is refused.

    Signal, weather and treatment listings all filter by an optional
    named section; resolving it here keeps the refusal identical.
    """
    if not section_from and not section_to:
        return None
    if not section_from or not section_to:
        raise ValidationError("a section filter needs both ends", code="section_filter")
    return require_section(store, section_from, section_to).id


def sections_by_pair(store: Store) -> dict[tuple[str, str], Section]:
    """Every section keyed by both station orders, loaded in one query.

    Whole-timetable scans (conflict detection, mileage, delay
    propagation) resolve each leg from this map instead of issuing a
    ``section_between`` query per leg.
    """
    pair_map: dict[tuple[str, str], Section] = {}
    for section in list_sections(store):
        pair_map[(section.from_code, section.to_code)] = section
        pair_map[(section.to_code, section.from_code)] = section
    return pair_map


@dataclass(frozen=True)
class Route:
    stations: tuple[str, ...]
    sections: tuple[Section, ...]
    distance_m: int
    min_running_minutes: float

    def to_dict(self) -> values.Report:
        return {
            "stations": list(self.stations),
            "section_ids": [section.id for section in self.sections],
            "distance_m": self.distance_m,
            "min_running_minutes": round(self.min_running_minutes, 2),
        }


def find_route(
    store: Store,
    origin: str,
    destination: str,
    *,
    blocked_section_ids: frozenset[int] = frozenset(),
) -> Route:
    """Shortest route by distance; ties break toward fewer sections.

    ``blocked_section_ids`` are treated as absent from the graph --
    freight routing passes sections closed by a possession or out of
    daily capacity, so one Dijkstra serves both questions.
    """
    start = get_station(store, origin).code
    goal = get_station(store, destination).code
    require_distinct_stations(start, goal)
    adjacency: dict[str, list[Section]] = {}
    for section in list_sections(store):
        if section.id in blocked_section_ids:
            continue
        adjacency.setdefault(section.from_code, []).append(section)
        adjacency.setdefault(section.to_code, []).append(section)
    # (distance, hops, station) heap; parents recorded on first settlement.
    best: dict[str, tuple[int, int]] = {start: (0, 0)}
    parent: dict[str, tuple[str, Section]] = {}
    heap: list[tuple[int, int, str]] = [(0, 0, start)]
    settled: set[str] = set()
    while heap:
        distance, hops, code = heapq.heappop(heap)
        if code in settled:
            continue
        settled.add(code)
        if code == goal:
            break
        for section in adjacency.get(code, []):
            neighbour = section.other_end(code)
            candidate = (distance + section.length_m, hops + 1)
            if neighbour not in best or candidate < best[neighbour]:
                best[neighbour] = candidate
                parent[neighbour] = (code, section)
                heapq.heappush(heap, (candidate[0], candidate[1], neighbour))
    if goal not in parent:
        raise NotFoundError(f"no route from {start} to {goal}", code="route_not_found")
    stations = [goal]
    sections: list[Section] = []
    cursor = goal
    while cursor != start:
        previous, section = parent[cursor]
        sections.append(section)
        stations.append(previous)
        cursor = previous
    sections.reverse()
    stations.reverse()
    return Route(
        stations=tuple(stations),
        sections=tuple(sections),
        distance_m=sum(section.length_m for section in sections),
        min_running_minutes=sum(section.min_running_minutes for section in sections),
    )
