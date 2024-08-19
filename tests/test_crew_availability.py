"""Crew unavailability and the weekly duty cap."""

from __future__ import annotations

import unittest

from railora_fixtures import DAY, ServiceTestCase

from railora import crew, crew_reports, crew_roster, scheduling, timetable
from railora.values import parse_clock


class CrewAvailabilityTests(ServiceTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.add_driver()

    def test_absence_blocks_rostering_until_cancelled(self) -> None:
        record = crew.add_unavailability(
            self.store,
            "sam",
            "DRV1",
            kind="leave",
            from_date=DAY,
            to_date="2026-12-26",
            reason="annual leave",
        )
        self.assertEqual(record.days, 3)
        with self.assert_error("crew_unavailable"):
            self.assign_crew()
        cancelled = crew.cancel_unavailability(self.store, "sam", record.id)
        self.assertEqual(cancelled.status, "cancelled")
        self.assertEqual([m.code for m in self.assign_crew()], ["DRV1"])
        with self.assert_error("unavailability_closed"):
            crew.cancel_unavailability(self.store, "sam", record.id)

    def test_absence_refused_over_rostered_duty_and_overlap(self) -> None:
        self.assign_crew()
        with self.assert_error("crew_rostered_during_absence"):
            crew.add_unavailability(
                self.store,
                "sam",
                "DRV1",
                kind="sick",
                from_date=DAY,
                to_date=DAY,
                reason="flu",
            )
        crew.add_unavailability(
            self.store,
            "sam",
            "DRV1",
            kind="training",
            from_date="2026-12-28",
            to_date="2026-12-29",
            reason="refresher",
        )
        with self.assert_error("unavailability_overlap"):
            crew.add_unavailability(
                self.store,
                "sam",
                "DRV1",
                kind="leave",
                from_date="2026-12-29",
                to_date="2026-12-30",
                reason="trip",
            )
        listed = crew.list_unavailability(self.store, crew_code="DRV1", status="active")
        self.assertEqual([item.kind for item in listed], ["training"])
        report = crew_reports.duty_report(self.store, "DRV1", DAY, "2026-12-31")
        self.assertEqual(report["max_weekly_min"], 3600)
        self.assertEqual(len(report["unavailability"]), 1)  # type: ignore[arg-type]

    def build_long_duty(self, code: str, day: str) -> None:
        """A published 06:00-16:30 service: a 10.5-hour duty window."""
        timetable.create_service(self.store, "sam", code, day)
        stops = (
            ("ALP", None, "06:00", 1),
            ("BRK", "11:00", "11:05", 1),
            ("CRD", "16:30", None, 2),
        )
        for station, arrival, departure, platform in stops:
            timetable.add_stop(
                self.store,
                "sam",
                code,
                day,
                station,
                arrival_min=parse_clock(arrival) if arrival else None,
                departure_min=parse_clock(departure) if departure else None,
                platform=platform,
            )
        scheduling.transition_service(self.store, "sam", code, day, "published")

    def test_weekly_duty_cap_refuses_the_duty_that_crosses_it(self) -> None:
        # Five 10.5-hour duties reach 52.5 hours; the sixth would reach
        # 63, crossing the 60-hour cap. Rest is 13.5 hours between
        # duties, so only the weekly cap can bite. 2022-12-14 is a
        # Monday, so all six duties share one ISO week.
        for index in range(5):
            day = f"2026-12-{14 + index:02d}"
            self.build_long_duty(f"WK{index}", day)
            crew_roster.assign_crew(self.store, "sam", f"WK{index}", day, "DRV1")
        self.build_long_duty("WK5", "2026-12-19")
        with self.assert_error("weekly_duty_limit"):
            crew_roster.assign_crew(self.store, "sam", "WK5", "2026-12-19", "DRV1")


if __name__ == "__main__":
    unittest.main()
