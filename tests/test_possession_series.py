"""Possession series proposals and impact reporting."""

from __future__ import annotations

import unittest

from railora_fixtures import TicketingTestCase, build_freight_service

from railora import possession_reports, possessions
from railora.values import parse_clock


class PossessionSeriesTests(TicketingTestCase):
    def series(self, **overrides: object) -> dict[str, object]:
        kwargs: dict[str, object] = {
            "start_date": "2026-12-21",
            "end_date": "2026-12-27",
            "weekdays": (0, 2, 4),
            "start_min": parse_clock("01:00"),
            "end_min": parse_clock("04:00"),
            "reason": "rail grinding",
        }
        kwargs.update(overrides)
        return possessions.propose_series(self.store, "sam", "ALP", "BRK", **kwargs)  # type: ignore[arg-type]

    def test_series_creates_chosen_weekdays_only(self) -> None:
        # 2022-12-21 is a Monday; Mon/Wed/Fri in that week are 21/23/25.
        result = self.series()
        self.assertEqual(result["count"], 3)
        dates = [item["date"] for item in result["possessions"]]  # type: ignore[index,union-attr]
        self.assertEqual(dates, ["2026-12-21", "2026-12-23", "2026-12-25"])
        listed = possessions.list_possessions(self.store, status="proposed")
        self.assertEqual(len(listed), 3)

    def test_series_is_atomic_when_one_occurrence_clashes(self) -> None:
        self.propose_possession("02:00", "03:00", day="2026-12-23", reason="inspection")
        with self.assert_error("possession_series_conflict"):
            self.series()
        # Only the pre-existing proposal stands; no partial series.
        self.assertEqual(len(possessions.list_possessions(self.store)), 1)

    def test_series_rejects_bad_weekdays_and_empty_ranges(self) -> None:
        with self.assert_error("bad_weekdays"):
            self.series(weekdays=(7,))
        with self.assert_error("empty_series"):
            self.series(start_date="2026-12-22", end_date="2026-12-22", weekdays=(0,))

    def test_impact_counts_services_sales_freight_and_crew(self) -> None:
        self.sell()
        build_freight_service(self.store, through_to_crd=True)
        self.book_freight(weight_kg=3000)
        self.add_driver()
        self.assign_crew()
        # IC1 traverses ALP-BRK 09:00-09:15 and BRK-CRD 09:17-09:30;
        # FR1 traverses ALP-BRK 20:00-20:20. A 08:00-10:00 closure of
        # ALP-BRK hits IC1 only.
        possession = self.propose_possession("08:00", "10:00", reason="points renewal")
        impact = possession_reports.possession_impact(self.store, possession.id)
        self.assertEqual(impact["services_affected"], 1)
        self.assertEqual(impact["services"][0]["service"], "IC1")  # type: ignore[index]
        self.assertEqual(impact["tickets_sold"], 1)
        self.assertEqual(impact["freight_kg"], 0)
        self.assertEqual(impact["crew_rostered"], 1)
        self.assertEqual(impact["units_formed"], 1)
        self.assertTrue(impact["partial"])
        quiet = self.propose_possession("01:00", "04:00", reason="night work")
        quiet_impact = possession_reports.possession_impact(self.store, quiet.id)
        self.assertEqual(quiet_impact["services_affected"], 0)
        self.assertFalse(quiet_impact["partial"])


if __name__ == "__main__":
    unittest.main()
