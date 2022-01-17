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
import sqlite3
from dataclasses import dataclass

from railora.errors import ConflictError, NotFoundError, ValidationError, require_actor
from railora.store import Store, utc_now_iso
from railora.values import parse_date, require_code, require_int_range, require_text


@dataclass(frozen=True)
class Station:
    code: str
    name: str
    platforms: int
    zone: int
    step_free: bool
    opened_on: str | None

    def to_dict(self) -> dict[str, object]:
        return {
            "code": self.code,
            "name": self.name,
            "platforms": self.platforms,
            "zone": self.zone,
            "step_free": self.step_free,
            "opened_on": self.opened_on,
        }


@dataclass(frozen=True)
class Section:
    id: int
    from_code: str
    to_code: str
    length_m: int
    tracks: int
    max_speed_kmh: int
    electrified: bool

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

    def to_dict(self) -> dict[str, object]:
        return {
            "id": self.id,
            "from": self.from_code,
            "to": self.to_code,
            "length_m": self.length_m,
            "tracks": self.tracks,
            "max_speed_kmh": self.max_speed_kmh,
            "electrified": self.electrified,
            "min_running_minutes": round(self.min_running_minutes, 2),
        }


def _station_from_row(row: sqlite3.Row) -> Station:
    return Station(
        code=row["code"],
        name=row["name"],
        platforms=row["platforms"],
        zone=row["zone"],
        step_free=bool(row["step_free"]),
        opened_on=row["opened_on"],
    )


def _section_from_row(row: sqlite3.Row) -> Section:
    return Section(
        id=row["id"],
        from_code=row["from_code"],
        to_code=row["to_code"],
        length_m=row["length_m"],
        tracks=row["tracks"],
        max_speed_kmh=row["max_speed_kmh"],
        electrified=bool(row["electrified"]),
    )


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
    who = require_actor(actor)
    station = Station(
        code=require_code(code, field="station code"),
        name=require_text(name, field="station name"),
        platforms=require_int_range(platforms, field="platforms", minimum=1, maximum=40),
        zone=require_int_range(zone, field="zone", minimum=1, maximum=99),
        step_free=bool(step_free),
        opened_on=parse_date(opened_on, field="opened_on").isoformat() if opened_on else None,
    )
    with store.transaction():
        if store.fetchone("SELECT code FROM stations WHERE code = ?", (station.code,)):
            raise ConflictError(f"station {station.code} already exists", code="station_exists")
        store.execute(
            "INSERT INTO stations(code, name, platforms, zone, step_free, opened_on, "
            "created_by, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                station.code,
                station.name,
                station.platforms,
                station.zone,
                int(station.step_free),
                station.opened_on,
                who,
                utc_now_iso(),
            ),
        )
        store.audit(who, "station.add", "station", station.code, station.name)
    return station


def get_station(store: Store, code: str) -> Station:
    wanted = require_code(code, field="station code")
    row = store.fetchone("SELECT * FROM stations WHERE code = ?", (wanted,))
    if row is None:
        raise NotFoundError(f"station {wanted} does not exist", code="station_not_found")
    return _station_from_row(row)


def list_stations(store: Store, *, zone: int | None = None) -> list[Station]:
    rows = store.fetchall(
        "SELECT * FROM stations WHERE (? IS NULL OR zone = ?) ORDER BY code",
        (zone, zone),
    )
    return [_station_from_row(row) for row in rows]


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
    who = require_actor(actor)
    start = require_code(from_code, field="from station")
    end = require_code(to_code, field="to station")
    if start == end:
        raise ValidationError("a section cannot start and end at the same station")
    length = require_int_range(length_m, field="length_m", minimum=100, maximum=500000)
    track_count = require_int_range(tracks, field="tracks", minimum=1, maximum=4)
    speed = require_int_range(max_speed_kmh, field="max_speed_kmh", minimum=10, maximum=350)
    with store.transaction():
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
        cursor = store.execute(
            "INSERT INTO sections(from_code, to_code, length_m, tracks, max_speed_kmh, "
            "electrified, created_by, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (start, end, length, track_count, speed, int(bool(electrified)), who, utc_now_iso()),
        )
        section_id = int(cursor.lastrowid or 0)
        store.audit(who, "section.add", "section", str(section_id), f"{start}-{end}")
    return get_section(store, section_id)


def get_section(store: Store, section_id: int) -> Section:
    row = store.fetchone("SELECT * FROM sections WHERE id = ?", (section_id,))
    if row is None:
        raise NotFoundError(f"section {section_id} does not exist", code="section_not_found")
    return _section_from_row(row)


def list_sections(store: Store, *, station: str | None = None) -> list[Section]:
    if station is None:
        rows = store.fetchall("SELECT * FROM sections ORDER BY from_code, to_code")
    else:
        code = require_code(station, field="station code")
        get_station(store, code)
        rows = store.fetchall(
            "SELECT * FROM sections WHERE from_code = ? OR to_code = ? "
            "ORDER BY from_code, to_code",
            (code, code),
        )
    return [_section_from_row(row) for row in rows]


def section_between(store: Store, first: str, second: str) -> Section | None:
    row = store.fetchone(
        "SELECT * FROM sections WHERE (from_code = ? AND to_code = ?) "
        "OR (from_code = ? AND to_code = ?)",
        (first, second, second, first),
    )
    return _section_from_row(row) if row is not None else None


@dataclass(frozen=True)
class Route:
    stations: tuple[str, ...]
    sections: tuple[Section, ...]
    distance_m: int
    min_running_minutes: float

    def to_dict(self) -> dict[str, object]:
        return {
            "stations": list(self.stations),
            "section_ids": [section.id for section in self.sections],
            "distance_m": self.distance_m,
            "min_running_minutes": round(self.min_running_minutes, 2),
        }


def find_route(store: Store, origin: str, destination: str) -> Route:
    """Shortest route by distance; ties break toward fewer sections."""
    start = get_station(store, origin).code
    goal = get_station(store, destination).code
    if start == goal:
        raise ValidationError("origin and destination are the same station")
    adjacency: dict[str, list[Section]] = {}
    for section in list_sections(store):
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
