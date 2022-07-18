"""Station facilities: step-free guard, inspections, access reporting."""

from __future__ import annotations

import unittest

from railora import facilities, network
from railora.values import parse_clock
from railora_fixtures import RailoraTestCase


class FacilityTests(RailoraTestCase):
    def setUp(self) -> None:
        super().setUp()
        network.add_station(self.store, "sam", "ALP", "Alpine Central", platforms=4, step_free=True)
        network.add_station(self.store, "sam", "BRK", "Brookfield", platforms=2)

    def add_lift(self, code: str = "LIFT1", station: str = "ALP") -> facilities.Facility:
        return facilities.add_facility(
            self.store,
            "sam",
            station,
            code,
            kind="lift",
            name=f"Lift {code}",
            inspection_interval_days=30,
            last_inspected_on="2026-12-01",
        )

    def test_add_facility_derives_due_date_and_step_free(self) -> None:
        lift = self.add_lift()
        self.assertTrue(lift.step_free)
        self.assertEqual(lift.next_inspection_due, "2026-12-31")
        self.assertEqual(lift.status, "open")
        shown = lift.to_dict()
        self.assertEqual(shown["station_code"], "ALP")
        self.assertIsNone(shown["opens"])

    def test_duplicate_code_at_station_refused_but_other_station_ok(self) -> None:
        self.add_lift()
        with self.assert_error("facility_exists"):
            self.add_lift()
        other = self.add_lift(station="BRK")
        self.assertEqual(other.station_code, "BRK")

    def test_hours_must_be_complete_and_forward(self) -> None:
        with self.assert_error("facility_hours_incomplete"):
            facilities.add_facility(
                self.store,
                "sam",
                "ALP",
                "CAFE1",
                kind="cafe",
                name="Cafe",
                opens_min=parse_clock("07:00"),
            )
        with self.assert_error("facility_hours_reversed"):
            facilities.add_facility(
                self.store,
                "sam",
                "ALP",
                "CAFE1",
                kind="cafe",
                name="Cafe",
                opens_min=parse_clock("18:00"),
                closes_min=parse_clock("07:00"),
            )
        cafe = facilities.add_facility(
            self.store,
            "sam",
            "ALP",
            "CAFE1",
            kind="cafe",
            name="Cafe",
            capacity=24,
            opens_min=parse_clock("07:00"),
            closes_min=parse_clock("18:30"),
        )
        self.assertEqual(cafe.to_dict()["opens"], "07:00")
        self.assertEqual(cafe.to_dict()["closes"], "18:30")

    def test_last_step_free_lift_cannot_close_planned(self) -> None:
        self.add_lift()
        with self.assert_error("step_free_access_removed"):
            facilities.transition_facility(
                self.store, "sam", "ALP", "LIFT1", "maintenance", reason="motor swap"
            )
        # A second open ramp means the lift may close.
        facilities.add_facility(
            self.store, "sam", "ALP", "RAMP1", kind="ramp", name="Platform ramp"
        )
        closed = facilities.transition_facility(
            self.store, "sam", "ALP", "LIFT1", "maintenance", reason="motor swap"
        )
        self.assertEqual(closed.status, "maintenance")
        self.assertEqual(closed.closure_reason, "motor swap")
        reopened = facilities.transition_facility(self.store, "sam", "ALP", "LIFT1", "open")
        self.assertIsNone(reopened.closure_reason)

    def test_non_step_free_station_lift_may_close(self) -> None:
        self.add_lift(station="BRK")
        closed = facilities.transition_facility(
            self.store, "sam", "BRK", "LIFT1", "closed", reason="refurbishment"
        )
        self.assertEqual(closed.status, "closed")

    def test_close_requires_reason_and_legal_transition(self) -> None:
        facilities.add_facility(
            self.store, "sam", "ALP", "WAIT1", kind="waiting_room", name="Waiting room", capacity=40
        )
        with self.assert_error("validation_error"):
            facilities.transition_facility(self.store, "sam", "ALP", "WAIT1", "closed")
        facilities.transition_facility(
            self.store, "sam", "ALP", "WAIT1", "closed", reason="deep clean"
        )
        with self.assert_error("illegal_transition"):
            facilities.transition_facility(
                self.store, "sam", "ALP", "WAIT1", "closed", reason="again"
            )

    def test_failed_inspection_closes_and_pass_reopens(self) -> None:
        self.add_lift()
        failed = facilities.inspect_facility(
            self.store, "sam", "ALP", "LIFT1", on_date="2026-12-20", outcome="fail"
        )
        self.assertEqual(failed.status, "maintenance")
        self.assertEqual(failed.next_inspection_due, "2027-01-19")
        access = facilities.station_accessibility(self.store, "ALP")
        self.assertTrue(access["access_gap"])
        passed = facilities.inspect_facility(
            self.store, "sam", "ALP", "LIFT1", on_date="2026-12-22", outcome="pass"
        )
        self.assertEqual(passed.status, "open")
        self.assertFalse(facilities.station_accessibility(self.store, "ALP")["access_gap"])

    def test_inspection_interval_can_change_and_dates_must_not_go_backwards(self) -> None:
        self.add_lift()
        with self.assert_error("inspection_before_last"):
            facilities.inspect_facility(self.store, "sam", "ALP", "LIFT1", on_date="2026-11-30")
        inspected = facilities.inspect_facility(
            self.store, "sam", "ALP", "LIFT1", on_date="2026-12-10", interval_days=60
        )
        self.assertEqual(inspected.inspection_interval_days, 60)
        self.assertEqual(inspected.next_inspection_due, "2027-02-08")

    def test_overdue_inspections_oldest_first_closed_excluded(self) -> None:
        self.add_lift()
        facilities.add_facility(
            self.store,
            "sam",
            "BRK",
            "PARK1",
            kind="parking",
            name="Car park",
            capacity=80,
            inspection_interval_days=10,
            last_inspected_on="2026-12-01",
        )
        facilities.add_facility(
            self.store,
            "sam",
            "BRK",
            "CAFE1",
            kind="cafe",
            name="Cafe",
            inspection_interval_days=10,
            last_inspected_on="2026-12-01",
        )
        facilities.transition_facility(
            self.store, "sam", "BRK", "CAFE1", "closed", reason="lease ended"
        )
        overdue = facilities.overdue_inspections(self.store, "2027-01-15")
        self.assertEqual([item["code"] for item in overdue], ["PARK1", "LIFT1"])
        self.assertEqual(overdue[0]["days_overdue"], 35)
        self.assertEqual(overdue[1]["days_overdue"], 15)

    def test_report_groups_capacity_and_access_gaps(self) -> None:
        facilities.add_facility(
            self.store, "sam", "BRK", "PARK1", kind="parking", name="Car park", capacity=80
        )
        facilities.add_facility(
            self.store, "sam", "ALP", "WAIT1", kind="waiting_room", name="Waiting room", capacity=40
        )
        report = facilities.facility_report(self.store)
        self.assertEqual(report["facilities"], 2)
        self.assertEqual(report["capacity"], 120)
        # ALP advertises step-free but has no lift/ramp at all.
        self.assertEqual(report["step_free_access_gaps"], ["ALP"])
        self.assertTrue(report["partial"])
        self.add_lift()
        report = facilities.facility_report(self.store)
        self.assertEqual(report["step_free_access_gaps"], [])
        self.assertFalse(report["partial"])

    def test_list_filters_and_unknown_facility(self) -> None:
        self.add_lift()
        facilities.add_facility(
            self.store, "sam", "BRK", "PARK1", kind="parking", name="Car park", capacity=80
        )
        self.assertEqual(len(facilities.list_facilities(self.store, station_code="ALP")), 1)
        self.assertEqual(len(facilities.list_facilities(self.store, kind="parking")), 1)
        self.assertEqual(len(facilities.list_facilities(self.store, status="open")), 2)
        with self.assert_error("facility_not_found"):
            facilities.get_facility(self.store, "ALP", "NOPE1")
        with self.assert_error("validation_error"):
            facilities.list_facilities(self.store, kind="helipad")


if __name__ == "__main__":
    unittest.main()
