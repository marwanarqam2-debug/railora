"""Crew payroll: versioned rates, overtime split, payslip lifecycle."""

from __future__ import annotations

import unittest
from datetime import date

from railora import crew_roster, payroll, timetable
from railora.values import parse_clock
from railora_fixtures import DAY, ServiceTestCase


class CrewPayrollTests(ServiceTestCase):
    def rate(
        self, hourly: int = 2000, effective: str = "2026-12-01"
    ) -> payroll.PayRate:
        return payroll.add_rate(
            self.store, "sam", "driver", hourly_cents=hourly, effective_from=effective
        )

    def long_duty(self, code: str, day: str) -> None:
        timetable.create_service(self.store, "sam", code, day)
        timetable.add_stop(
            self.store,
            "sam",
            code,
            day,
            "ALP",
            departure_min=parse_clock("06:00"),
            platform=1,
        )
        timetable.add_stop(
            self.store,
            "sam",
            code,
            day,
            "BRK",
            arrival_min=parse_clock("11:00"),
            departure_min=parse_clock("11:10"),
            platform=1,
        )
        timetable.add_stop(
            self.store,
            "sam",
            code,
            day,
            "CRD",
            arrival_min=parse_clock("17:00"),
            platform=2,
        )
        crew_roster.assign_crew(self.store, "sam", code, day, "DRV1")

    def rostered_driver(self) -> None:
        self.add_driver()
        self.assign_crew()
        self.rate()

    def draft_slip(self) -> payroll.Payslip:
        self.rostered_driver()
        return self.generate()

    def generate(self) -> payroll.Payslip:
        return payroll.generate_payslip(self.store, "sam", "DRV1", "2026-12-21", DAY)

    def test_rate_versioning_and_lookup(self) -> None:
        self.rate()
        with self.assert_error("pay_rate_exists"):
            self.rate()
        payroll.add_rate(
            self.store, "sam", "driver", hourly_cents=2200, effective_from="2027-01-01"
        )
        self.assertEqual(
            payroll.rate_on(self.store, "driver", date(2026, 12, 24)).hourly_cents, 2000
        )
        self.assertEqual(
            payroll.rate_on(self.store, "driver", date(2027, 1, 2)).hourly_cents, 2200
        )
        with self.assert_error("pay_rate_missing"):
            payroll.rate_on(self.store, "conductor", date(2026, 12, 24))
        self.assertEqual(len(payroll.list_rates(self.store, role="driver")), 2)

    def test_payslip_prices_rostered_duty(self) -> None:
        slip = self.draft_slip()
        self.assertEqual(slip.duty_minutes, 30)
        self.assertEqual(slip.overtime_minutes, 0)
        self.assertEqual(slip.gross_cents, 1000)
        detail = payroll.payslip_detail(self.store, slip.id)
        self.assertEqual(detail["lines"][0]["service"], "IC1")  # type: ignore[index]

    def test_overtime_split_across_week(self) -> None:
        self.add_driver()
        for code, day in (
            ("LD1", "2026-12-21"),
            ("LD2", "2026-12-22"),
            ("LD3", "2026-12-23"),
            ("LD4", DAY),
        ):
            self.long_duty(code, day)
        self.rate()
        weekly_slip = self.generate()
        self.assertEqual(weekly_slip.duty_minutes, 2640)
        self.assertEqual(weekly_slip.overtime_minutes, 240)
        # 40h at 20.00 plus 4h at 30.00.
        self.assertEqual(weekly_slip.gross_cents, 92000)
        lines = payroll.payslip_detail(self.store, weekly_slip.id)["lines"]
        self.assertEqual(lines[-1]["base_minutes"], 420)  # type: ignore[index]
        self.assertEqual(lines[-1]["overtime_minutes"], 240)  # type: ignore[index]

    def test_no_duties_and_missing_rate_refused(self) -> None:
        self.add_driver()
        with self.assert_error("payslip_no_duties"):
            self.generate()
        self.assign_crew()
        with self.assert_error("pay_rate_missing"):
            self.generate()

    def test_lifecycle_segregation_and_regeneration(self) -> None:
        slip = self.draft_slip()
        regenerated = self.generate()
        self.assertEqual(regenerated.id, slip.id)
        with self.assert_error("segregation_of_duties"):
            payroll.approve_payslip(self.store, "sam", slip.id)
        with self.assert_error("payslip_bad_transition"):
            payroll.pay_payslip(self.store, "pat", slip.id)
        approved = payroll.approve_payslip(self.store, "pat", slip.id)
        self.assertEqual(approved.status, "approved")
        with self.assert_error("payslip_not_draft"):
            self.generate()
        paid = payroll.pay_payslip(self.store, "pat", slip.id)
        self.assertEqual((paid.status, paid.paid_by), ("paid", "pat"))

    def test_void_draft_and_report(self) -> None:
        voided_slip = self.draft_slip()
        voided = payroll.void_payslip(self.store, "sam", voided_slip.id)
        self.assertEqual(voided.status, "void")
        report = payroll.payroll_report(self.store, "2026-12-21", DAY)
        self.assertEqual(report["payslips"], 1)
        self.assertEqual(report["gross_cents"], 1000)
        self.assertEqual(report["paid_cents"], 0)
        self.assertFalse(report["partial"])
        self.assertEqual(len(payroll.list_payslips(self.store, status="void")), 1)


if __name__ == "__main__":
    unittest.main()
