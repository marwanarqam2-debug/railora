"""Stations, sections and routing outcomes."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from railora import network
from railora.errors import ConflictError, NotFoundError, ValidationError
from railora.store import Store


class NetworkTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.tmp.name) / "network.db")
        network.add_station(self.store, "sam", "ALP", "Alpine Central", platforms=4, zone=1)
        network.add_station(self.store, "sam", "BRK", "Brookfield", platforms=2, zone=1)
        network.add_station(self.store, "sam", "CRD", "Carden", platforms=3, zone=2)
        network.add_station(self.store, "sam", "DUN", "Dunmore", platforms=1, zone=3)

    def tearDown(self) -> None:
        self.store.close()
        self.tmp.cleanup()

    def test_station_round_trip_and_zone_filter(self) -> None:
        station = network.get_station(self.store, "alp")
        self.assertEqual(station.name, "Alpine Central")
        self.assertEqual([s.code for s in network.list_stations(self.store, zone=1)], ["ALP", "BRK"])
        self.assertEqual(len(network.list_stations(self.store)), 4)

    def test_duplicate_station_is_a_conflict(self) -> None:
        with self.assertRaises(ConflictError) as caught:
            network.add_station(self.store, "sam", "ALP", "Again", platforms=1)
        self.assertEqual(caught.exception.code, "station_exists")
        self.assertEqual(caught.exception.exit_status, 1)

    def test_invalid_station_values_fail_loudly(self) -> None:
        with self.assertRaises(ValidationError):
            network.add_station(self.store, "sam", "EAST", "East", platforms=0)
        with self.assertRaises(ValidationError):
            network.add_station(self.store, "  ", "EAST", "East", platforms=1)
        with self.assertRaises(ValidationError):
            network.add_station(self.store, "sam", "EAST", "East", platforms=1, opened_on="x")
        with self.assertRaises(NotFoundError):
            network.get_station(self.store, "ZZZ")

    def test_section_is_undirected_and_unique(self) -> None:
        section = network.add_section(
            self.store, "sam", "ALP", "BRK", length_m=18400, tracks=2, max_speed_kmh=120
        )
        self.assertAlmostEqual(section.min_running_minutes, 9.2)
        self.assertEqual(section.other_end("BRK"), "ALP")
        found = network.section_between(self.store, "BRK", "ALP")
        assert found is not None
        self.assertEqual(found.id, section.id)
        with self.assertRaises(ConflictError):
            network.add_section(self.store, "sam", "BRK", "ALP", length_m=1000)

    def test_section_requires_real_stations(self) -> None:
        with self.assertRaises(NotFoundError):
            network.add_section(self.store, "sam", "ALP", "ZZZ", length_m=1000)
        with self.assertRaises(ValidationError):
            network.add_section(self.store, "sam", "ALP", "ALP", length_m=1000)

    def test_route_prefers_shorter_distance(self) -> None:
        network.add_section(self.store, "sam", "ALP", "BRK", length_m=10000, max_speed_kmh=100)
        network.add_section(self.store, "sam", "BRK", "CRD", length_m=10000, max_speed_kmh=100)
        network.add_section(self.store, "sam", "ALP", "CRD", length_m=30000, max_speed_kmh=100)
        route = network.find_route(self.store, "ALP", "CRD")
        self.assertEqual(route.stations, ("ALP", "BRK", "CRD"))
        self.assertEqual(route.distance_m, 20000)
        self.assertAlmostEqual(route.min_running_minutes, 12.0)

    def test_unreachable_route_is_a_negative_answer(self) -> None:
        network.add_section(self.store, "sam", "ALP", "BRK", length_m=10000)
        with self.assertRaises(NotFoundError) as caught:
            network.find_route(self.store, "ALP", "DUN")
        self.assertEqual(caught.exception.code, "route_not_found")

    def test_mutations_are_audited_with_actor(self) -> None:
        network.add_section(self.store, "pat", "ALP", "BRK", length_m=10000)
        entries = self.store.audit_entries(entity="section")
        self.assertEqual(entries[0]["actor"], "pat")
        self.assertEqual(entries[0]["action"], "section.add")


if __name__ == "__main__":
    unittest.main()
