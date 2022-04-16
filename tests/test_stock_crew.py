"""Stock formations, crew qualifications, rest rules and readiness."""

from __future__ import annotations

import unittest

from railora import crew, stock, timetable
from railora.errors import ConflictError, StateError
from railora_fixtures import DAY, ServiceTestCase, build_service


class StockCrewTests(ServiceTestCase):
    def test_unit_power_rules(self) -> None:
        with self.assertRaises(ConflictError):
            stock.add_unit(self.store, "sam", "X1", kind="emu", power="diesel", home_station="ALP")
        with self.assertRaises(ConflictError):
            stock.add_unit(
                self.store, "sam", "X2", kind="coach", power="diesel", home_station="ALP"
            )
        with self.assertRaises(ConflictError):
            stock.add_unit(
                self.store, "sam", "X3", kind="locomotive", power="none", home_station="ALP"
            )

    def test_assign_formation_and_seats(self) -> None:
        self.add_dmu()
        stock.add_unit(
            self.store, "sam", "C1", kind="coach", power="none", home_station="ALP", seats=64
        )
        stock.assign_unit(self.store, "sam", "IC1", DAY, "DMU1")
        units = stock.assign_unit(self.store, "sam", "IC1", DAY, "C1")
        self.assertEqual([u.code for u in units], ["C1", "DMU1"])
        service = timetable.get_service(self.store, "IC1", DAY)
        self.assertEqual(stock.formation_seats(self.store, service), 184)
        with self.assertRaises(ConflictError):
            stock.assign_unit(self.store, "sam", "IC1", DAY, "DMU1")
        units = stock.unassign_unit(self.store, "sam", "IC1", DAY, "C1")
        self.assertEqual([u.code for u in units], ["DMU1"])

    def test_electric_unit_refused_on_non_electrified_section(self) -> None:
        stock.add_unit(
            self.store, "sam", "EMU1", kind="emu", power="electric", home_station="ALP", seats=200
        )
        self.assert_error_code(
            "section_not_electrified",
            lambda: stock.assign_unit(self.store, "sam", "IC1", DAY, "EMU1"),
        )

    def test_unavailable_and_double_booked_units(self) -> None:
        self.add_dmu()
        stock.assign_unit(self.store, "sam", "IC1", DAY, "DMU1")
        build_service(self.store, "IC2", dep="09:10")
        self.assert_error_code(
            "unit_double_booked", lambda: stock.assign_unit(self.store, "sam", "IC2", DAY, "DMU1")
        )
        stock.add_unit(
            self.store, "sam", "DMU2", kind="dmu", power="diesel", home_station="ALP", seats=100
        )
        stock.set_unit_status(self.store, "sam", "DMU2", "maintenance")
        with self.assertRaises(StateError):
            stock.assign_unit(self.store, "sam", "IC2", DAY, "DMU2")
        with self.assertRaises(StateError):
            stock.set_unit_status(self.store, "sam", "DMU2", "failed")

    def add_crew(self, code: str, role: str, qualify_all: bool = True) -> crew.CrewMember:
        member = crew.add_member(
            self.store, "sam", code, f"Name {code}", role=role, home_station="ALP"
        )
        if qualify_all:
            for station in ("ALP", "BRK", "CRD"):
                member = crew.qualify(self.store, "sam", code, station)
        return member

    def test_qualification_required(self) -> None:
        self.add_crew("DRV1", "driver", qualify_all=False)
        crew.qualify(self.store, "sam", "DRV1", "ALP")
        self.assert_error_code(
            "crew_not_qualified", lambda: crew.assign_crew(self.store, "sam", "IC1", DAY, "DRV1")
        )

    def test_rest_rule_across_days(self) -> None:
        self.add_crew("DRV1", "driver")
        crew.assign_crew(self.store, "sam", "IC1", DAY, "DRV1")
        # Next duty 4 hours after IC1 ends (09:30): inside 12h rest.
        build_service(self.store, "IC9", dep="13:30")
        self.assert_error_code(
            "insufficient_rest", lambda: crew.assign_crew(self.store, "sam", "IC9", DAY, "DRV1")
        )
        # Next morning is fine.
        build_service(self.store, "IC10", dep="09:00", day="2026-12-25")
        members = crew.assign_crew(self.store, "sam", "IC10", "2026-12-25", "DRV1")
        self.assertEqual([m.code for m in members], ["DRV1"])

    def test_readiness_derives_from_roster_and_formation(self) -> None:
        service = timetable.get_service(self.store, "IC1", DAY)
        report = crew.readiness(self.store, service)
        self.assertFalse(report["ready"])
        self.assertEqual(report["missing"], ["powered unit", "driver", "conductor"])
        self.add_dmu()
        stock.assign_unit(self.store, "sam", "IC1", DAY, "DMU1")
        self.add_crew("DRV1", "driver")
        self.add_crew("CON1", "conductor")
        crew.assign_crew(self.store, "sam", "IC1", DAY, "DRV1")
        crew.assign_crew(self.store, "sam", "IC1", DAY, "CON1")
        report = crew.readiness(self.store, service)
        self.assertTrue(report["ready"])
        self.assertEqual(report["seats"], 120)

    def test_replace_and_unassign_crew(self) -> None:
        self.add_crew("DRV1", "driver")
        self.add_crew("DRV2", "driver")
        self.add_crew("DRV3", "driver", qualify_all=False)
        crew.assign_crew(self.store, "sam", "IC1", DAY, "DRV1")
        # Unqualified replacement is refused and the roster is untouched.
        self.assert_error_code(
            "crew_not_qualified",
            lambda: crew.replace_crew(self.store, "sam", "IC1", DAY, "DRV1", "DRV3"),
        )
        service = timetable.get_service(self.store, "IC1", DAY)
        self.assertEqual([m.code for m in crew.roster_for(self.store, service)], ["DRV1"])
        members = crew.replace_crew(self.store, "sam", "IC1", DAY, "DRV1", "DRV2")
        self.assertEqual([m.code for m in members], ["DRV2"])
        self.assert_error_code(
            "crew_not_rostered", lambda: crew.unassign_crew(self.store, "sam", "IC1", DAY, "DRV1")
        )
        self.assertEqual(crew.unassign_crew(self.store, "sam", "IC1", DAY, "DRV2"), [])

    def test_duty_report_rest_and_weekly_totals(self) -> None:
        self.add_crew("DRV1", "driver")
        crew.assign_crew(self.store, "sam", "IC1", DAY, "DRV1")
        build_service(self.store, "IC10", dep="09:00", day="2026-12-25")
        crew.assign_crew(self.store, "sam", "IC10", "2026-12-25", "DRV1")
        report = crew.duty_report(self.store, "DRV1", DAY, "2026-12-31")
        self.assertEqual(report["duty_count"], 2)
        self.assertEqual(report["total_minutes"], 60)
        self.assertEqual(report["longest_duty_min"], 30)
        second = report["duties"][1]
        self.assertEqual(second["rest_before_min"], 23 * 60 + 30)
        self.assertTrue(second["rest_ok"])
        self.assertEqual(sum(report["weekly_minutes"].values()), 60)


if __name__ == "__main__":
    unittest.main()
