"""Fatigue risk: rostered versus actual hours, components, board."""

from __future__ import annotations

import unittest

from railora import crew_roster, fatigue_risk, running, timetable
from railora.values import parse_clock
from railora_fixtures import DAY, ServiceTestCase


class FatigueRiskTests(ServiceTestCase):
    def duty(self, code: str, day: str, start: str, end_min: int, crew_code: str = "DRV1") -> None:
        timetable.create_service(self.store, "sam", code, day)
        timetable.add_stop(
            self.store, "sam", code, day, "ALP", departure_min=parse_clock(start), platform=1
        )
        timetable.add_stop(self.store, "sam", code, day, "CRD", arrival_min=end_min, platform=2)
        crew_roster.assign_crew(self.store, "sam", code, day, crew_code)

    def test_actual_overrun_raises_score_above_rostered(self) -> None:
        self.add_driver()
        self.duty("NT1", DAY, "20:00", parse_clock("23:30"))
        running.record_actual(
            self.store,
            "sam",
            running.StopEvent("NT1", DAY, 2, "arrival"),
            running.ActualReport(parse_clock("23:30") + 95, reason="signal"),
        )
        risk = fatigue_risk.member_risk(self.store, "DRV1", DAY, DAY)
        self.assertEqual(risk["rostered_minutes"], 210)
        self.assertEqual(risk["actual_minutes"], 305)
        self.assertEqual(risk["overrun_min"], 95)
        self.assertEqual(risk["measured_duties"], 1)
        self.assertEqual(risk["night_duties"], 1)
        actual = risk["actual_risk"]
        rostered = risk["rostered_risk"]
        self.assertGreater(actual["score"], rostered["score"])  # type: ignore[index]
        self.assertEqual(actual["components"]["overrun_hours"], 2)  # type: ignore[index]
        self.assertEqual(actual["components"]["night_duties"], 4)  # type: ignore[index]
        self.assertEqual(risk["duties"][0]["basis"], "actual")  # type: ignore[index]
        self.assertEqual(risk["score_delta"], actual["score"] - rostered["score"])  # type: ignore[index]

    def test_early_long_and_consecutive_components(self) -> None:
        self.add_driver()
        for offset in range(5):
            day = f"2026-12-{21 + offset:02d}"
            self.duty(f"ER{offset}", day, "04:30", parse_clock("04:30") + 11 * 60)
        risk = fatigue_risk.member_risk(self.store, "DRV1", "2026-12-21", "2026-12-25")
        components = risk["actual_risk"]["components"]  # type: ignore[index]
        self.assertEqual(risk["early_starts"], 5)
        self.assertEqual(components["early_starts"], 15)
        self.assertEqual(components["long_duties"], 15)
        self.assertEqual(components["consecutive_days"], 5)
        self.assertEqual(components["duty_hours"], 55)
        self.assertEqual(risk["actual_risk"]["band"], "severe")  # type: ignore[index]
        self.assertTrue(risk["partial"])

    def test_board_ranks_and_filters_by_band_and_role(self) -> None:
        self.add_driver()
        self.add_crew("CON1", "conductor")
        self.duty("DY1", DAY, "09:00", parse_clock("17:00"))
        crew_roster.assign_crew(self.store, "sam", "DY1", DAY, "CON1")
        board = fatigue_risk.risk_board(self.store, DAY, DAY)
        self.assertEqual(board["member_count"], 2)
        self.assertEqual(board["bands"]["low"], 2)  # type: ignore[index]
        drivers = fatigue_risk.risk_board(self.store, DAY, DAY, role="driver")
        self.assertEqual([row["crew"] for row in drivers["members"]], ["DRV1"])  # type: ignore[union-attr]
        severe = fatigue_risk.risk_board(self.store, DAY, DAY, minimum_band="severe")
        self.assertEqual(severe["member_count"], 0)
        with self.assert_error("validation_error"):
            fatigue_risk.risk_board(self.store, DAY, DAY, minimum_band="extreme")
        with self.assert_error("fatigue_band"):
            fatigue_risk.checked_band("extreme")
        self.assertEqual(fatigue_risk.checked_band("high"), "high")

    def test_empty_window_scores_zero_and_unknown_crew_refused(self) -> None:
        self.add_driver()
        risk = fatigue_risk.member_risk(self.store, "DRV1", "2026-12-01", "2026-12-07")
        self.assertEqual(risk["duty_count"], 0)
        self.assertEqual(risk["actual_risk"]["score"], 0)  # type: ignore[index]
        self.assertFalse(risk["partial"])
        with self.assert_error("crew_not_found"):
            fatigue_risk.member_risk(self.store, "NOPE", DAY, DAY)

    def test_band_floors_are_inclusive(self) -> None:
        self.assertEqual(fatigue_risk.risk_band(19), "low")
        self.assertEqual(fatigue_risk.risk_band(20), "moderate")
        self.assertEqual(fatigue_risk.risk_band(35), "high")
        self.assertEqual(fatigue_risk.risk_band(50), "severe")


if __name__ == "__main__":
    unittest.main()
