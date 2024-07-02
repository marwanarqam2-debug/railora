"""Rest compliance depth and shift-pattern risk flags."""

from __future__ import annotations

import unittest

from railora import crew_roster, fatigue_patterns, running, timetable
from railora.values import parse_clock
from railora_fixtures import DAY, ServiceTestCase


class FatiguePatternTests(ServiceTestCase):
    def duty(self, code: str, day: str, start: str, end_min: int) -> None:
        timetable.create_service(self.store, "sam", code, day)
        timetable.add_stop(
            self.store, "sam", code, day, "ALP", departure_min=parse_clock(start), platform=1
        )
        timetable.add_stop(self.store, "sam", code, day, "CRD", arrival_min=end_min, platform=2)
        crew_roster.assign_crew(self.store, "sam", code, day, "DRV1")

    def test_overrun_eats_rest_into_breach(self) -> None:
        self.add_driver()
        self.duty("LT1", DAY, "14:00", parse_clock("22:00"))
        self.duty("LT2", "2026-12-25", "10:30", parse_clock("18:00"))
        running.record_actual(
            self.store,
            "sam",
            running.StopEvent("LT1", DAY, 2, "arrival"),
            running.ActualReport(parse_clock("22:00") + 90, reason="stock"),
        )
        standing = fatigue_patterns.rest_compliance(self.store, "DRV1", DAY, "2026-12-25")
        self.assertEqual(standing["breach_count"], 1)
        breach = standing["breaches"][0]  # type: ignore[index]
        self.assertEqual(breach["rest_min"], 11 * 60)
        self.assertEqual(breach["deficit_min"], 60)
        self.assertEqual(standing["compliance_percent"], 0.0)
        self.assertTrue(standing["partial"])
        board = fatigue_patterns.rest_board(self.store, DAY, "2026-12-25")
        self.assertEqual(board["total_breaches"], 1)
        self.assertEqual(board["members_in_breach"], 1)

    def test_compliant_week_states_days_off_and_long_rest(self) -> None:
        self.add_driver()
        self.duty("WK1", "2026-12-21", "09:00", parse_clock("17:00"))
        self.duty("WK2", "2026-12-23", "09:00", parse_clock("17:00"))
        standing = fatigue_patterns.rest_compliance(self.store, "DRV1", "2026-12-21", "2026-12-27")
        self.assertEqual(standing["breach_count"], 0)
        self.assertEqual(standing["days_off"], 5)
        self.assertEqual(standing["longest_break_min"], 40 * 60)
        self.assertEqual(standing["weeks_without_long_rest"], [])
        self.assertEqual(standing["compliance_percent"], 100.0)

    def test_backward_rotation_and_shift_classes(self) -> None:
        self.add_driver()
        self.duty("BR1", "2026-12-21", "14:00", parse_clock("22:00"))
        self.duty("BR2", "2026-12-22", "11:00", parse_clock("19:00"))
        self.duty("BR3", "2026-12-23", "04:30", parse_clock("12:00"))
        pattern = fatigue_patterns.shift_pattern(self.store, "DRV1", "2026-12-21", "2026-12-23")
        self.assertEqual(pattern["counts"], {"early": 1, "day": 1, "late": 1, "night": 0})
        self.assertEqual(pattern["backward_rotations"], 2)
        self.assertEqual(pattern["transitions"]["late->day"], 1)  # type: ignore[index]
        self.assertEqual(pattern["earliest_start"], "04:30")
        flags = {item["flag"] for item in pattern["flags"]}  # type: ignore[union-attr]
        self.assertIn("backward_rotation", flags)
        self.assertEqual(pattern["verdict"], "moderate")

    def test_night_run_and_quick_return_flagged(self) -> None:
        self.add_driver()
        for offset in range(3):
            day = f"2026-12-{21 + offset:02d}"
            self.duty(f"NG{offset}", day, "22:00", parse_clock("22:00") + 9 * 60)
        pattern = fatigue_patterns.shift_pattern(self.store, "DRV1", "2026-12-21", "2026-12-23")
        self.assertEqual(pattern["counts"]["night"], 3)  # type: ignore[index]
        self.assertEqual(pattern["longest_night_run"], 3)
        self.assertEqual(pattern["quick_returns"], 2)
        self.assertEqual(pattern["verdict"], "high")
        self.assertTrue(pattern["partial"])
        standing = fatigue_patterns.rest_compliance(self.store, "DRV1", "2026-12-21", "2026-12-23")
        self.assertEqual(standing["rest_after_night_min"], 15 * 60)
        self.assertEqual(standing["nights_followed_by_duty"], 2)

    def test_empty_pattern_is_low(self) -> None:
        self.add_driver()
        pattern = fatigue_patterns.shift_pattern(self.store, "DRV1", DAY, DAY)
        self.assertEqual(pattern["duties"], 0)
        self.assertEqual(pattern["verdict"], "low")
        self.assertIsNone(pattern["earliest_start"])


if __name__ == "__main__":
    unittest.main()
