"""Possession-aware publishing and whole-service validation."""

from __future__ import annotations

import unittest

from railora import possessions, scheduling, timetable
from railora.values import parse_clock
from railora_fixtures import DAY, RailoraTestCase, ServiceTestCase, build_network


class PossessionAwareTests(RailoraTestCase):
    def setUp(self) -> None:
        super().setUp()
        build_network(self.store)

    def draft_ic2(self) -> timetable.Service:
        timetable.create_service(self.store, "sam", "IC2", DAY)
        timetable.add_stop(self.store, "sam", "IC2", DAY, "ALP", departure_min=parse_clock("10:00"))
        return timetable.add_stop(
            self.store, "sam", "IC2", DAY, "BRK", arrival_min=parse_clock("10:15")
        )

    def approved_possession(self) -> possessions.Possession:
        proposed = possessions.propose_possession(
            self.store,
            "sam",
            "ALP",
            "BRK",
            DAY,
            start_min=parse_clock("09:30"),
            end_min=parse_clock("11:00"),
            reason="rail grinding",
        )
        return possessions.transition_possession(self.store, "pat", proposed.id, "approved")

    def test_publish_into_approved_possession_is_refused(self) -> None:
        self.approved_possession()
        service = self.draft_ic2()
        conflicts = scheduling.find_conflicts(self.store, service)
        self.assertEqual([c["kind"] for c in conflicts], ["possession"])
        self.assert_error_code(
            "timetable_conflict",
            scheduling.transition_service,
            self.store,
            "sam",
            "IC2",
            DAY,
            "published",
        )

    def test_validate_reports_every_problem_at_once(self) -> None:
        self.approved_possession()
        service = self.draft_ic2()
        report = scheduling.validate_service(self.store, service)
        self.assertFalse(report["valid"])
        self.assertTrue(report["partial"])
        self.assertEqual(len(report["conflicts"]), 1)
        self.assertIn("possession", report["problems"][0])

    def test_validate_incomplete_draft(self) -> None:
        timetable.create_service(self.store, "sam", "IC9", DAY)
        service = timetable.get_service(self.store, "IC9", DAY)
        report = scheduling.validate_service(self.store, service)
        self.assertEqual(report["problems"], ["needs at least an origin and a destination stop"])


class ValidatePublishedTests(ServiceTestCase):
    def test_published_service_validates_clean(self) -> None:
        service = timetable.get_service(self.store, "IC1", DAY)
        report = scheduling.validate_service(self.store, service)
        self.assertTrue(report["valid"])
        self.assertEqual(report["problems"], [])
        self.assertFalse(report["partial"])


if __name__ == "__main__":
    unittest.main()
