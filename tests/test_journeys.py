"""Journey planning: direct, one change, connection minimum, ordering."""

from __future__ import annotations

import unittest

from railora import journeys, network, scheduling, timetable
from railora.values import parse_clock
from railora_fixtures import DAY, ServiceTestCase


class JourneyTests(ServiceTestCase):
    def add_service(
        self, code: str, stops: list[tuple[str, str | None, str | None]]
    ) -> None:
        timetable.create_service(self.store, "sam", code, DAY)
        for station, arrival, departure in stops:
            timetable.add_stop(
                self.store,
                "sam",
                code,
                DAY,
                station,
                arrival_min=parse_clock(arrival) if arrival else None,
                departure_min=parse_clock(departure) if departure else None,
                platform=1,
            )
        scheduling.transition_service(self.store, "sam", code, DAY, "published")

    def setUp(self) -> None:
        super().setUp()
        # IC1 (fixture): ALP 09:00 -> BRK 09:15/09:17 -> CRD 09:30.
        # Local ALP->BRK only, then a BRK->CRD shuttle 32 minutes later.
        self.add_service("LO1", [("ALP", None, "08:00"), ("BRK", "08:20", None)])
        self.add_service("SH1", [("BRK", None, "08:52"), ("CRD", "09:07", None)])
        # Tight shuttle 5 minutes after LO1 arrives: below the minimum.
        self.add_service("SH2", [("BRK", None, "08:25"), ("CRD", "08:40", None)])

    def plan(self, **kwargs: object) -> dict[str, object]:
        return journeys.plan_journey(self.store, "ALP", "CRD", DAY, **kwargs)  # type: ignore[arg-type]

    def test_direct_and_change_ordered_by_arrival(self) -> None:
        result = self.plan()
        itineraries = result["itineraries"]
        assert isinstance(itineraries, list)
        self.assertEqual(len(itineraries), 3)
        first, second = itineraries[0], itineraries[1]
        self.assertEqual(first["changes"], 1)
        self.assertEqual(first["arrival"], "09:07")
        self.assertEqual(first["connection_min"], 32)
        self.assertEqual([leg["service"] for leg in first["legs"]], ["LO1", "SH1"])
        self.assertEqual(second["changes"], 0)
        self.assertEqual(second["arrival"], "09:30")

    def test_tight_connection_needs_lower_minimum(self) -> None:
        relaxed = self.plan(min_connection_min=5)
        itineraries = relaxed["itineraries"]
        assert isinstance(itineraries, list)
        self.assertEqual(itineraries[0]["arrival"], "08:40")
        self.assertEqual(itineraries[0]["connection_min"], 5)

    def test_direct_only_and_earliest_filter(self) -> None:
        direct = self.plan(max_changes=0)
        itineraries = direct["itineraries"]
        assert isinstance(itineraries, list)
        self.assertEqual([item["changes"] for item in itineraries], [0])
        late = self.plan(earliest_min=parse_clock("08:30"))
        late_items = late["itineraries"]
        assert isinstance(late_items, list)
        self.assertEqual([item["departure"] for item in late_items], ["09:00"])

    def test_same_station_and_unknown_station_refused(self) -> None:
        with self.assertRaises(Exception) as caught:
            journeys.plan_journey(self.store, "ALP", "ALP", DAY)
        self.assertEqual(getattr(caught.exception, "code", ""), "validation_error")
        with self.assert_error("station_not_found"):
            journeys.plan_journey(self.store, "ALP", "ZZZ", DAY)

    def test_draft_and_freight_services_not_planned(self) -> None:
        network.add_station(self.store, "sam", "DLT", "Delta", platforms=2, zone=3)
        network.add_section(
            self.store, "sam", "CRD", "DLT", length_m=9000, tracks=2, max_speed_kmh=100
        )
        timetable.create_service(self.store, "sam", "DR1", DAY)
        timetable.add_stop(
            self.store,
            "sam",
            "DR1",
            DAY,
            "CRD",
            departure_min=parse_clock("09:45"),
            platform=1,
        )
        timetable.add_stop(
            self.store,
            "sam",
            "DR1",
            DAY,
            "DLT",
            arrival_min=parse_clock("10:05"),
            platform=1,
        )
        result = journeys.plan_journey(self.store, "ALP", "DLT", DAY)
        self.assertEqual(result["itineraries"], [])


if __name__ == "__main__":
    unittest.main()
