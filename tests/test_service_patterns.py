"""Service patterns: stops, weekday generation, coverage, cloning."""

from __future__ import annotations

import unittest
from typing import Any

from railora import patterns, timetable
from railora.values import parse_clock
from railora_fixtures import DAY, ServiceTestCase


class ServicePatternTests(ServiceTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.weekday_pattern()

    def create(self, code: str, weekdays: list[int]) -> patterns.ServicePattern:
        return patterns.create_pattern(
            self.store,
            "sam",
            code,
            weekdays=weekdays,
            valid_from="2026-12-21",
            valid_to="2026-12-27",
        )

    def stop(self, code: str, station: str, **kwargs: Any) -> patterns.ServicePattern:
        return patterns.add_pattern_stop(self.store, "sam", code, station, **kwargs)

    def weekday_pattern(self, code: str = "IC9") -> patterns.ServicePattern:
        created = self.create(code, [0, 1, 2, 3, 4])
        self.stop(code, "ALP", departure_min=parse_clock("09:00"), platform=1)
        self.stop(
            code,
            "BRK",
            arrival_min=parse_clock("09:15"),
            departure_min=parse_clock("09:17"),
            platform=1,
        )
        self.stop(code, "CRD", arrival_min=parse_clock("09:30"), platform=2)
        return created

    def generate(
        self, code: str = "IC9", start: str = "2026-12-21", end: str = "2026-12-27"
    ) -> dict[str, object]:
        return patterns.generate_services(self.store, "sam", code, start, end)

    def test_create_and_stop_rules(self) -> None:
        pattern = patterns.get_pattern(self.store, "IC9")
        self.assertEqual(pattern.weekday_set, (0, 1, 2, 3, 4))
        self.assertEqual(
            [stop.station_code for stop in pattern.stops], ["ALP", "BRK", "CRD"]
        )
        with self.assert_error("pattern_exists"):
            self.weekday_pattern()
        with self.assert_error("running_time_too_short"):
            self.create("IC10", [0])
            self.stop("IC10", "ALP", departure_min=parse_clock("09:00"))
            self.stop("IC10", "BRK", arrival_min=parse_clock("09:05"))

    def test_generate_weekdays_and_skip_existing(self) -> None:
        result = self.generate()
        # Mon 21 to Fri 25 Dec 2022; weekend excluded.
        self.assertEqual(result["created_count"], 5)
        self.assertEqual(result["created"][0], "2026-12-21")  # type: ignore[index]
        generated = timetable.get_service(self.store, "IC9", DAY)
        self.assertEqual(generated.status, "draft")
        self.assertEqual(len(generated.stops), 3)
        again = self.generate()
        self.assertEqual(again["created_count"], 0)
        self.assertEqual(len(again["skipped_existing"]), 5)  # type: ignore[arg-type]
        self.assertTrue(again["partial"])

    def test_generate_respects_validity_window(self) -> None:
        result = self.generate("IC9", "2026-12-01", "2027-01-31")
        self.assertEqual(result["created_count"], 5)

    def test_inactive_and_incomplete_patterns_refuse_generation(self) -> None:
        self.create("IC11", [0])
        with self.assert_error("pattern_incomplete"):
            self.generate("IC11")
        patterns.set_pattern_status(self.store, "sam", "IC9", "inactive")
        with self.assert_error("pattern_inactive"):
            self.generate()
        with self.assert_error("pattern_status_unchanged"):
            patterns.set_pattern_status(self.store, "sam", "IC9", "inactive")
        self.assertEqual(len(patterns.list_patterns(self.store, status="inactive")), 1)

    def test_coverage_counts_expected_against_generated(self) -> None:
        before = patterns.pattern_coverage(self.store, "IC9")
        self.assertEqual(before["expected_dates"], 5)
        self.assertEqual(before["missing_dates"], 5)
        self.assertTrue(before["partial"])
        self.generate("IC9", "2026-12-21", "2026-12-23")
        after = patterns.pattern_coverage(self.store, "IC9")
        self.assertEqual(after["generated"], 3)
        self.assertEqual(after["by_status"], {"draft": 3})
        self.assertEqual(after["missing_dates"], 2)

    def test_clone_copies_stops_and_weekdays(self) -> None:
        clone = patterns.clone_pattern(
            self.store,
            "sam",
            "IC9",
            "IC12",
            valid_from="2027-01-04",
            valid_to="2027-01-10",
        )
        self.assertEqual(clone.weekday_set, (0, 1, 2, 3, 4))
        self.assertEqual(
            [stop.station_code for stop in clone.stops], ["ALP", "BRK", "CRD"]
        )
        result = self.generate("IC12", "2027-01-04", "2027-01-10")
        self.assertEqual(result["created_count"], 5)


if __name__ == "__main__":
    unittest.main()
