"""Service building, validation, conflicts and state transitions."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from railora import network, timetable
from railora.errors import ConflictError, StateError, ValidationError
from railora.store import Store
from railora.values import parse_clock

DAY = "2026-12-24"


class TimetableTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.tmp.name) / "network.db")
        for code, name, platforms in (("ALP", "Alpine", 4), ("BRK", "Brookfield", 2),
                                      ("CRD", "Carden", 3)):
            network.add_station(self.store, "sam", code, name, platforms=platforms)
        # ALP-BRK single track, 18.4km at 120km/h = 9.2 min minimum.
        network.add_section(self.store, "sam", "ALP", "BRK", length_m=18400,
                            tracks=1, max_speed_kmh=120)
        network.add_section(self.store, "sam", "BRK", "CRD", length_m=12000,
                            tracks=2, max_speed_kmh=100)

    def tearDown(self) -> None:
        self.store.close()
        self.tmp.cleanup()

    def build(self, code: str, dep: str = "09:00", platform: int = 1) -> timetable.Service:
        timetable.create_service(self.store, "sam", code, DAY)
        timetable.add_stop(self.store, "sam", code, DAY, "ALP",
                           departure_min=parse_clock(dep), platform=platform)
        timetable.add_stop(self.store, "sam", code, DAY, "BRK",
                           arrival_min=parse_clock(dep) + 15,
                           departure_min=parse_clock(dep) + 17, platform=1)
        return timetable.add_stop(self.store, "sam", code, DAY, "CRD",
                                  arrival_min=parse_clock(dep) + 30, platform=2)

    def test_build_and_publish(self) -> None:
        service = self.build("IC1")
        self.assertEqual(service.origin, "ALP")
        self.assertEqual(service.destination, "CRD")
        published = timetable.transition_service(self.store, "sam", "IC1", DAY, "published")
        self.assertEqual(published.status, "published")
        self.assertEqual(published.stops[1].to_dict()["arrival"], "09:15")

    def test_running_time_below_speed_limit_is_refused(self) -> None:
        timetable.create_service(self.store, "sam", "IC2", DAY)
        timetable.add_stop(self.store, "sam", "IC2", DAY, "ALP",
                           departure_min=parse_clock("09:00"))
        with self.assertRaises(ConflictError) as caught:
            timetable.add_stop(self.store, "sam", "IC2", DAY, "BRK",
                               arrival_min=parse_clock("09:05"))
        self.assertEqual(caught.exception.code, "running_time_too_short")

    def test_stop_validation(self) -> None:
        timetable.create_service(self.store, "sam", "IC3", DAY)
        with self.assertRaises(ValidationError):
            timetable.add_stop(self.store, "sam", "IC3", DAY, "ALP")
        with self.assertRaises(ValidationError):
            timetable.add_stop(self.store, "sam", "IC3", DAY, "ALP",
                               departure_min=parse_clock("09:00"), platform=9)
        timetable.add_stop(self.store, "sam", "IC3", DAY, "ALP",
                           departure_min=parse_clock("09:00"))
        with self.assertRaises(ValidationError):
            timetable.add_stop(self.store, "sam", "IC3", DAY, "ALP",
                               arrival_min=parse_clock("09:10"))
        with self.assertRaises(ConflictError) as caught:
            timetable.add_stop(self.store, "sam", "IC3", DAY, "CRD",
                               arrival_min=parse_clock("09:40"))
        self.assertEqual(caught.exception.code, "no_section")

    def test_platform_conflict_blocks_publishing(self) -> None:
        self.build("IC1", dep="09:00", platform=1)
        timetable.transition_service(self.store, "sam", "IC1", DAY, "published")
        self.build("IC4", dep="09:01", platform=1)
        conflicts = timetable.find_conflicts(
            self.store, timetable.get_service(self.store, "IC4", DAY)
        )
        self.assertTrue(any(c["kind"] == "platform" for c in conflicts))
        with self.assertRaises(ConflictError) as caught:
            timetable.transition_service(self.store, "sam", "IC4", DAY, "published")
        self.assertEqual(caught.exception.code, "timetable_conflict")

    def test_single_track_opposing_conflict(self) -> None:
        self.build("IC1", dep="09:00")
        timetable.transition_service(self.store, "sam", "IC1", DAY, "published")
        timetable.create_service(self.store, "sam", "IC5", DAY)
        timetable.add_stop(self.store, "sam", "IC5", DAY, "BRK",
                           departure_min=parse_clock("09:05"), platform=2)
        timetable.add_stop(self.store, "sam", "IC5", DAY, "ALP",
                           arrival_min=parse_clock("09:25"), platform=3)
        conflicts = timetable.find_conflicts(
            self.store, timetable.get_service(self.store, "IC5", DAY)
        )
        self.assertTrue(any(c["kind"] == "section" for c in conflicts))

    def test_state_machine(self) -> None:
        self.build("IC1")
        with self.assertRaises(StateError):
            timetable.transition_service(self.store, "sam", "IC1", DAY, "completed")
        timetable.transition_service(self.store, "sam", "IC1", DAY, "published")
        with self.assertRaises(StateError):
            timetable.add_stop(self.store, "sam", "IC1", DAY, "CRD",
                               arrival_min=parse_clock("10:00"))
        done = timetable.transition_service(self.store, "sam", "IC1", DAY, "completed")
        self.assertEqual(done.status, "completed")
        with self.assertRaises(StateError):
            timetable.transition_service(self.store, "sam", "IC1", DAY, "cancelled")

    def test_incomplete_service_cannot_publish(self) -> None:
        timetable.create_service(self.store, "sam", "IC6", DAY)
        timetable.add_stop(self.store, "sam", "IC6", DAY, "ALP",
                           departure_min=parse_clock("09:00"))
        with self.assertRaises(StateError) as caught:
            timetable.transition_service(self.store, "sam", "IC6", DAY, "published")
        self.assertEqual(caught.exception.code, "service_incomplete")

    def test_duplicate_service_and_overnight_times(self) -> None:
        timetable.create_service(self.store, "sam", "NT1", DAY, kind="passenger")
        with self.assertRaises(ConflictError):
            timetable.create_service(self.store, "sam", "NT1", DAY)
        timetable.add_stop(self.store, "sam", "NT1", DAY, "ALP",
                           departure_min=parse_clock("23:50"))
        service = timetable.add_stop(self.store, "sam", "NT1", DAY, "BRK",
                                     arrival_min=24 * 60 + 10)
        self.assertEqual(service.stops[-1].to_dict()["arrival"], "00:10+1d")


if __name__ == "__main__":
    unittest.main()
