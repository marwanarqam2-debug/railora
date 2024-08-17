"""Stock formations, crew qualifications, rest rules and readiness."""

from __future__ import annotations

import unittest

from railora import (
    crew,
    crew_reports,
    crew_roster,
    maintenance,
    maintenance_reports,
    stock,
    timetable,
)
from railora.errors import ConflictError, StateError
from railora_fixtures import DAY, ServiceTestCase, build_service


class StockCrewTests(ServiceTestCase):
    def test_unit_power_rules(self) -> None:
        with self.assertRaises(ConflictError):
            stock.add_unit(
                self.store, "sam", "X1", kind="emu", power="diesel", home_station="ALP"
            )
        with self.assertRaises(ConflictError):
            stock.add_unit(
                self.store,
                "sam",
                "X2",
                kind="coach",
                power="diesel",
                home_station="ALP",
            )
        with self.assertRaises(ConflictError):
            stock.add_unit(
                self.store,
                "sam",
                "X3",
                kind="locomotive",
                power="none",
                home_station="ALP",
            )

    def test_assign_formation_and_seats(self) -> None:
        self.add_dmu()
        stock.add_unit(
            self.store,
            "sam",
            "C1",
            kind="coach",
            power="none",
            home_station="ALP",
            seats=64,
        )
        self.assign_unit()
        units = stock.assign_unit(self.store, "sam", "IC1", DAY, "C1")
        self.assertEqual([u.code for u in units], ["C1", "DMU1"])
        service = timetable.get_service(self.store, "IC1", DAY)
        self.assertEqual(stock.formation_seats(self.store, service), 184)
        with self.assertRaises(ConflictError):
            self.assign_unit()
        units = stock.unassign_unit(self.store, "sam", "IC1", DAY, "C1")
        self.assertEqual([u.code for u in units], ["DMU1"])

    def test_electric_unit_refused_on_non_electrified_section(self) -> None:
        stock.add_unit(
            self.store,
            "sam",
            "EMU1",
            kind="emu",
            power="electric",
            home_station="ALP",
            seats=200,
        )
        with self.assert_error("section_not_electrified"):
            stock.assign_unit(self.store, "sam", "IC1", DAY, "EMU1")

    def test_unavailable_and_double_booked_units(self) -> None:
        self.add_dmu()
        self.assign_unit()
        build_service(self.store, "IC2", dep="09:10")
        with self.assert_error("unit_double_booked"):
            stock.assign_unit(self.store, "sam", "IC2", DAY, "DMU1")
        stock.add_unit(
            self.store,
            "sam",
            "DMU2",
            kind="dmu",
            power="diesel",
            home_station="ALP",
            seats=100,
        )
        stock.set_unit_status(self.store, "sam", "DMU2", "maintenance")
        with self.assertRaises(StateError):
            stock.assign_unit(self.store, "sam", "IC2", DAY, "DMU2")
        with self.assertRaises(StateError):
            stock.set_unit_status(self.store, "sam", "DMU2", "failed")

    def test_qualification_required(self) -> None:
        self.add_crew("DRV1", "driver", qualify_all=False)
        crew.qualify(self.store, "sam", "DRV1", "ALP")
        with self.assert_error("crew_not_qualified"):
            self.assign_crew()

    def test_rest_rule_across_days(self) -> None:
        self.add_driver()
        self.assign_crew()
        # Next duty 4 hours after IC1 ends (09:30): inside 12h rest.
        build_service(self.store, "IC9", dep="13:30")
        with self.assert_error("insufficient_rest"):
            crew_roster.assign_crew(self.store, "sam", "IC9", DAY, "DRV1")
        # Next morning is fine.
        build_service(self.store, "IC10", dep="09:00", day="2026-12-25")
        members = crew_roster.assign_crew(
            self.store, "sam", "IC10", "2026-12-25", "DRV1"
        )
        self.assertEqual([m.code for m in members], ["DRV1"])

    def test_readiness_derives_from_roster_and_formation(self) -> None:
        readiness_report = self.ic1_readiness()
        self.assertFalse(readiness_report["ready"])
        self.assertEqual(
            readiness_report["missing"], ["powered unit", "driver", "conductor"]
        )
        self.add_dmu()
        self.assign_unit()
        self.add_driver()
        self.add_crew("CON1", "conductor")
        self.assign_crew()
        crew_roster.assign_crew(self.store, "sam", "IC1", DAY, "CON1")
        readiness_report = self.ic1_readiness()
        self.assertTrue(readiness_report["ready"])
        self.assertEqual(readiness_report["seats"], 120)

    def test_replace_and_unassign_crew(self) -> None:
        self.add_driver()
        self.add_crew("DRV2", "driver")
        self.add_crew("DRV3", "driver", qualify_all=False)
        self.assign_crew()
        # Unqualified replacement is refused and the roster is untouched.
        with self.assert_error("crew_not_qualified"):
            crew_roster.replace_crew(self.store, "sam", "IC1", DAY, "DRV1", "DRV3")
        service = timetable.get_service(self.store, "IC1", DAY)
        self.assertEqual(
            [m.code for m in crew.roster_for(self.store, service)], ["DRV1"]
        )
        members = crew_roster.replace_crew(
            self.store, "sam", "IC1", DAY, "DRV1", "DRV2"
        )
        self.assertEqual([m.code for m in members], ["DRV2"])
        with self.assert_error("crew_not_rostered"):
            crew_roster.unassign_crew(self.store, "sam", "IC1", DAY, "DRV1")
        self.assertEqual(
            crew_roster.unassign_crew(self.store, "sam", "IC1", DAY, "DRV2"), []
        )

    def test_duty_report_rest_and_weekly_totals(self) -> None:
        self.add_driver()
        self.assign_crew()
        build_service(self.store, "IC10", dep="09:00", day="2026-12-25")
        crew_roster.assign_crew(self.store, "sam", "IC10", "2026-12-25", "DRV1")
        report = crew_reports.duty_report(self.store, "DRV1", DAY, "2026-12-31")
        self.assertEqual(report["duty_count"], 2)
        self.assertEqual(report["total_minutes"], 60)
        self.assertEqual(report["longest_duty_min"], 30)
        second = report["duties"][1]
        self.assertEqual(second["rest_before_min"], 23 * 60 + 30)
        self.assertTrue(second["rest_ok"])
        self.assertEqual(sum(report["weekly_minutes"].values()), 60)

    def schedule_maintenance(self, due: str = DAY) -> maintenance.MaintenanceRecord:
        return maintenance.schedule_maintenance(
            self.store,
            "sam",
            "DMU1",
            kind="scheduled",
            description="bogie inspection",
            due_date=due,
        )

    def test_maintenance_due_blocks_assignment_and_readiness(self) -> None:
        self.add_dmu()
        record = self.schedule_maintenance()
        with self.assert_error("maintenance_overdue"):
            self.assign_unit()
        # Assign before the due date is fine; readiness then warns when a
        # later-due record is brought forward by scheduling another one.
        maintenance.cancel_maintenance(self.store, "sam", record.id)
        self.assign_unit()
        self.schedule_maintenance(due="2026-12-24")
        blocked_report = self.ic1_readiness()
        self.assertIn("maintenance due: DMU1", blocked_report["missing"])
        self.assertEqual(blocked_report["maintenance_warnings"][0]["unit"], "DMU1")
        overdue = maintenance_reports.overdue_maintenance(self.store, "2026-12-26")
        self.assertEqual(len(overdue), 1)
        self.assertEqual(overdue[0]["days_overdue"], 2)

    def test_maintenance_lifecycle_moves_unit_status(self) -> None:
        self.add_dmu()
        record = self.schedule_maintenance(due="2026-12-28")
        started = maintenance.start_maintenance(
            self.store, "pat", record.id, on_date="2026-12-27"
        )
        self.assertEqual(started.status, "in_progress")
        self.assertEqual(stock.get_unit(self.store, "DMU1").status, "maintenance")
        with self.assert_error("maintenance_date_order"):
            maintenance.complete_maintenance(
                self.store, "pat", record.id, on_date="2026-12-26"
            )
        completed = maintenance.complete_maintenance(
            self.store, "pat", record.id, on_date="2026-12-28"
        )
        self.assertEqual(completed.completed_on, "2026-12-28")
        self.assertEqual(stock.get_unit(self.store, "DMU1").status, "available")
        self.assertEqual(
            len(
                maintenance.list_maintenance(
                    self.store, unit_code="DMU1", status="completed"
                )
            ),
            1,
        )
        second = self.schedule_maintenance(due="2027-01-10")
        maintenance.start_maintenance(
            self.store, "pat", second.id, on_date="2027-01-09"
        )
        maintenance.cancel_maintenance(self.store, "pat", second.id)
        self.assertEqual(stock.get_unit(self.store, "DMU1").status, "available")

    def test_maintenance_report_groups_and_duration(self) -> None:
        self.add_dmu()
        done = self.schedule_maintenance(due="2026-12-28")
        maintenance.start_maintenance(self.store, "pat", done.id, on_date="2026-12-26")
        maintenance.complete_maintenance(
            self.store, "pat", done.id, on_date="2026-12-28"
        )
        self.schedule_maintenance(due="2026-12-20")
        report = maintenance_reports.maintenance_report(
            self.store, "2026-12-01", "2026-12-31"
        )
        self.assertEqual(report["records"], 2)
        self.assertEqual(report["overdue_at_range_end"], 1)
        completed = next(g for g in report["groups"] if g["status"] == "completed")
        self.assertEqual(completed["mean_duration_days"], 2.0)

    def test_maintenance_due_forecast_and_unit_history(self) -> None:
        self.add_dmu()
        self.assign_unit()
        self.schedule_maintenance(due="2026-12-20")
        self.schedule_maintenance(due="2027-01-05")
        self.schedule_maintenance(due="2027-03-01")
        forecast = maintenance_reports.maintenance_due(self.store, DAY, within_days=14)
        self.assertEqual(forecast["to"], "2027-01-07")
        self.assertEqual(len(forecast["overdue"]), 1)
        self.assertEqual(len(forecast["upcoming"]), 1)
        self.assertEqual(forecast["upcoming"][0]["days_until_due"], 12)
        self.assertEqual(forecast["upcoming_by_home_station"], {"ALP": 1})
        history = stock.unit_history(self.store, "DMU1")
        actions = [entry["action"] for entry in history["entries"]]
        self.assertIn("stock.add", actions)
        self.assertIn("formation.assign", actions)
        self.assertIn("maintenance.schedule", actions)


if __name__ == "__main__":
    unittest.main()
