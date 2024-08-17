"""Journey planning over published passenger services.

An itinerary is one direct leg or two legs with one change. A change
is only offered when the connection respects a minimum connection
time at the interchange station, so the planner never sells a sprint
across the footbridge as a connection. Results are ordered by arrival,
then by number of changes, then by departure -- earliest home first,
and a direct train beats a change arriving at the same minute.

Only published passenger services are planned on: a draft timetable is
not a promise, and freight does not carry passengers however fast it
runs. Times are minutes since midnight of the service date and may
exceed 1440 for overnight services; comparisons stay in that frame.
"""

from __future__ import annotations

from dataclasses import dataclass

from railora import network, timetable, values
from railora.store import Store
from railora.values import (
    format_clock,
    parse_date,
    require_distinct_stations,
    require_int_range,
)

DEFAULT_MIN_CONNECTION_MIN = 10
MAX_ITINERARIES = 10


@dataclass(frozen=True)
class Leg:
    service: str
    date: str
    origin: str
    destination: str
    departure_min: int
    arrival_min: int
    departure_platform: int
    arrival_platform: int

    @property
    def duration_min(self) -> int:
        return self.arrival_min - self.departure_min

    def to_dict(self) -> values.Report:
        return {
            "service": self.service,
            "date": self.date,
            "origin": self.origin,
            "destination": self.destination,
            "departure": format_clock(self.departure_min),
            "arrival": format_clock(self.arrival_min),
            "departure_platform": self.departure_platform,
            "arrival_platform": self.arrival_platform,
            "duration_min": self.duration_min,
        }


@dataclass(frozen=True)
class Itinerary:
    legs: tuple[Leg, ...]

    @property
    def changes(self) -> int:
        return len(self.legs) - 1

    @property
    def departure_min(self) -> int:
        return self.legs[0].departure_min

    @property
    def arrival_min(self) -> int:
        return self.legs[-1].arrival_min

    @property
    def connection_min(self) -> int | None:
        if len(self.legs) < 2:
            return None
        return self.legs[1].departure_min - self.legs[0].arrival_min

    def to_dict(self) -> values.Report:
        legs = [leg.to_dict() for leg in self.legs]
        return {
            "origin": legs[0]["origin"],
            "destination": legs[-1]["destination"],
            "departure": legs[0]["departure"],
            "arrival": legs[-1]["arrival"],
            "duration_min": self.arrival_min - self.departure_min,
            "changes": self.changes,
            "connection_min": self.connection_min,
            "legs": legs,
        }


def published_passenger_services(
    store: Store, service_date: str
) -> list[timetable.Service]:
    """The day's published passenger services with stops, time order."""
    services = timetable.list_services(
        store, service_date=service_date, status="published"
    )
    return [
        service for service in services if service.kind == "passenger" and service.stops
    ]


def _leg(service: timetable.Service, origin: str, destination: str) -> Leg | None:
    """The leg of ``service`` from origin to destination, if it serves it."""
    stops = service.stops
    start = next(
        (i for i, stop in enumerate(stops) if stop.station_code == origin), None
    )
    if start is None:
        return None
    end = next(
        (
            i
            for i in range(start + 1, len(stops))
            if stops[i].station_code == destination
        ),
        None,
    )
    if end is None:
        return None
    first, last = stops[start], stops[end]
    if first.departure_min is None or last.arrival_min is None:
        return None
    return Leg(
        service=service.code,
        date=service.service_date,
        origin=origin,
        destination=destination,
        departure_min=first.departure_min,
        arrival_min=last.arrival_min,
        departure_platform=first.platform,
        arrival_platform=last.platform,
    )


def plan_journey(
    store: Store,
    origin: str,
    destination: str,
    service_date: str,
    *,
    earliest_min: int = 0,
    max_changes: int = 1,
    min_connection_min: int = DEFAULT_MIN_CONNECTION_MIN,
    limit: int = MAX_ITINERARIES,
) -> values.Report:
    """Direct and one-change itineraries between two stations on a date."""
    start_station = network.get_station(store, origin)
    end_station = network.get_station(store, destination)
    require_distinct_stations(start_station.code, end_station.code)
    day = parse_date(service_date, field="date").isoformat()
    earliest = require_int_range(
        earliest_min, field="earliest", minimum=0, maximum=2879
    )
    changes_allowed = require_int_range(
        max_changes, field="max_changes", minimum=0, maximum=1
    )
    connection = require_int_range(
        min_connection_min, field="min_connection", minimum=0, maximum=240
    )
    cap = require_int_range(limit, field="limit", minimum=1, maximum=50)
    services = published_passenger_services(store, day)
    itineraries: list[Itinerary] = []
    for service in services:
        direct = _leg(service, start_station.code, end_station.code)
        if direct is not None and direct.departure_min >= earliest:
            itineraries.append(Itinerary((direct,)))
    if changes_allowed:
        for first_service in services:
            for stop in first_service.stops:
                interchange = stop.station_code
                if interchange in (start_station.code, end_station.code):
                    continue
                first_leg = _leg(first_service, start_station.code, interchange)
                if first_leg is None or first_leg.departure_min < earliest:
                    continue
                for second_service in services:
                    if second_service.id == first_service.id:
                        continue
                    second_leg = _leg(second_service, interchange, end_station.code)
                    if second_leg is None:
                        continue
                    if second_leg.departure_min - first_leg.arrival_min >= connection:
                        itineraries.append(Itinerary((first_leg, second_leg)))
    itineraries.sort(
        key=lambda item: (item.arrival_min, item.changes, item.departure_min)
    )
    shown = itineraries[:cap]
    return {
        "origin": start_station.code,
        "destination": end_station.code,
        "date": day,
        "earliest": format_clock(earliest),
        "min_connection_min": connection,
        "itineraries": [item.to_dict() for item in shown],
        "partial": len(itineraries) > cap,
    }


def departure_entry(service: timetable.Service, stop: timetable.Stop) -> values.Report:
    """One departure-board row for a stop, shared with the board report."""
    return {
        "service": service.code,
        "kind": service.kind,
        "departure": format_clock(stop.departure_min or 0),
        "platform": stop.platform,
        "destination": service.destination,
    }
