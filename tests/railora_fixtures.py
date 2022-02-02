"""Shared seeding through domain functions, never raw inserts."""

from __future__ import annotations

from railora import network, timetable
from railora.store import Store
from railora.values import parse_clock

DAY = "2026-12-24"


def build_network(store: Store) -> None:
    """ALP-BRK electrified double track, BRK-CRD non-electrified single track."""
    network.add_station(store, "sam", "ALP", "Alpine Central", platforms=4, zone=1)
    network.add_station(store, "sam", "BRK", "Brookfield", platforms=2, zone=1)
    network.add_station(store, "sam", "CRD", "Carden", platforms=3, zone=2)
    network.add_section(store, "sam", "ALP", "BRK", length_m=18400, tracks=2,
                        max_speed_kmh=120, electrified=True)
    network.add_section(store, "sam", "BRK", "CRD", length_m=12000, tracks=1,
                        max_speed_kmh=100)


def build_service(store: Store, code: str = "IC1", dep: str = "09:00",
                  day: str = DAY, publish: bool = False) -> timetable.Service:
    timetable.create_service(store, "sam", code, day)
    timetable.add_stop(store, "sam", code, day, "ALP",
                       departure_min=parse_clock(dep), platform=1)
    timetable.add_stop(store, "sam", code, day, "BRK",
                       arrival_min=parse_clock(dep) + 15,
                       departure_min=parse_clock(dep) + 17, platform=1)
    service = timetable.add_stop(store, "sam", code, day, "CRD",
                                 arrival_min=parse_clock(dep) + 30, platform=2)
    if publish:
        service = timetable.transition_service(store, "sam", code, day, "published")
    return service
