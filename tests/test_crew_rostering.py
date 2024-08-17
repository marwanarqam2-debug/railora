"""Crew rostering depth: periods, templates, swaps, fatigue, escalation."""

from __future__ import annotations

import unittest
from datetime import date, timedelta

from railora import (
    certifications,
    crew,
    crew_roster,
    duty_rules,
    payroll,
    roster_swaps,
    rostering,
    timetable,
)
from railora.values import parse_clock
from railora_fixtures import DAY, ServiceTestCase, build_service

WEEK_START = "2026-12-21"  # a Monday; DAY (2026-12-24) is its Thursday


class RosteringTests(ServiceTestCase):
    def period(self, code: str = "RP1", **limits: object) -> rostering.RosterPeriod:
        return rostering.create_period(
            self.store,
            "sam",
            code,
            "Christmas week",
            starts_on=WEEK_START,
            ends_on="2026-12-27",
            **limits,  # type: ignore[arg-type]
        )

    def grant(
        self, code: str, kind: str, issued: str = "2026-01-01", days: int = 730
    ) -> None:
        certifications.grant_certification(
            self.store,
            "sam",
            code,
            kind,
            issued_on=issued,
            valid_days=days,
            issuer="Board",
        )

    def add_second_driver(self) -> crew.CrewMember:
        return self.add_crew("DRV2", "driver")

    def add_conductor(self) -> crew.CrewMember:
        return self.add_crew("CON1", "conductor")

    def certify(self, code: str = "DRV1") -> None:
        for kind in ("medical", "traction", "safety"):
            self.grant(code, kind)

    def test_period_lifecycle_and_lock_freezes_roster(self) -> None:
        self.add_driver()
        self.add_second_driver()
        created = self.period()
        self.assertEqual(
            (created.status, created.days, created.max_duty_min), ("draft", 7, 720)
        )
        with self.assert_error("period_exists"):
            self.period()
        with self.assert_error("period_bad_transition"):
            rostering.lock_period(self.store, "sam", "RP1")
        self.assign_crew()
        published = rostering.publish_period(self.store, "pat", "RP1")
        self.assertEqual(
            (published.status, published.published_by), ("published", "pat")
        )
        locked = rostering.lock_period(self.store, "pat", "RP1")
        self.assertEqual(locked.status, "locked")
        for change in (
            lambda: crew_roster.assign_crew(self.store, "sam", "IC1", DAY, "DRV2"),
            lambda: crew_roster.unassign_crew(self.store, "sam", "IC1", DAY, "DRV1"),
            lambda: crew_roster.replace_crew(
                self.store, "sam", "IC1", DAY, "DRV1", "DRV2"
            ),
        ):
            with self.assert_error("roster_locked"):
                change()
        detail = rostering.period_detail(self.store, "RP1")
        self.assertEqual(detail["uncovered_roles"], 1)  # the conductor
        self.assertEqual(
            [item.code for item in rostering.list_periods(self.store)], ["RP1"]
        )
        self.assertEqual(rostering.list_periods(self.store, status="draft"), [])

    def test_period_limits_tighten_assignment_rules(self) -> None:
        self.add_driver()
        self.period(max_consecutive_days=1)
        self.assign_crew()
        build_service(self.store, "IC2", dep="09:00", day="2026-12-25", publish=True)
        with self.assert_error("consecutive_duty_limit"):
            crew_roster.assign_crew(self.store, "sam", "IC2", "2026-12-25", "DRV1")
        check = roster_swaps.roster_check(self.store, "IC2", "2026-12-25", "DRV1")
        self.assertFalse(check["eligible"])
        self.assertEqual(check["rules"]["period"], "RP1")  # type: ignore[index]
        with self.assert_error("unknown_roster_limit"):
            self.period("RP2", bogus_limit=3)
        with self.assert_error("period_not_found"):
            rostering.get_period(self.store, "NOPE")

    def test_certifying_period_and_expired_certificate_block_duty(self) -> None:
        self.add_driver()
        self.period(require_certificates=True)
        with self.assert_error("crew_certificate_lapsed"):
            self.assign_crew()
        self.certify()
        self.assertEqual([m.code for m in self.assign_crew()], ["DRV1"])

    def test_expired_certificate_blocks_without_a_period(self) -> None:
        self.add_driver()
        self.grant("DRV1", "medical", issued="2025-01-01", days=30)
        with self.assert_error("crew_certificate_lapsed"):
            self.assign_crew()
        gaps = duty_rules.certificate_gaps(
            self.store, 1, "driver", date(2026, 12, 24), require_all=False
        )
        self.assertEqual(gaps, [{"kind": "medical", "state": "expired"}])

    def test_roster_check_reports_every_violation(self) -> None:
        self.add_crew("DRV9", "driver", qualify_all=False)
        self.grant("DRV9", "safety", issued="2025-01-01", days=30)
        check = roster_swaps.roster_check(self.store, "IC1", DAY, "DRV9")
        codes = [item["code"] for item in check["violations"]]  # type: ignore[union-attr]
        self.assertEqual(codes, ["crew_not_qualified", "crew_certificate_lapsed"])
        self.assertTrue(check["partial"])

    def test_consecutive_and_night_limits_by_default_and_period(self) -> None:
        self.add_driver()
        monday = date(2026, 12, 21)
        for offset in range(6):
            day = (monday + timedelta(days=offset)).isoformat()
            build_service(self.store, f"DC{offset}", dep="09:00", day=day)
            crew_roster.assign_crew(self.store, "sam", f"DC{offset}", day, "DRV1")
        build_service(self.store, "DC6", dep="09:00", day="2026-12-27")
        with self.assert_error("consecutive_duty_limit"):
            crew_roster.assign_crew(self.store, "sam", "DC6", "2026-12-27", "DRV1")
        self.add_second_driver()
        self.period(max_night_duties=0)
        timetable.create_service(self.store, "sam", "NT1", DAY)
        timetable.add_stop(
            self.store,
            "sam",
            "NT1",
            DAY,
            "ALP",
            departure_min=parse_clock("23:30"),
            platform=1,
        )
        timetable.add_stop(
            self.store,
            "sam",
            "NT1",
            DAY,
            "BRK",
            arrival_min=parse_clock("23:55"),
            platform=1,
        )
        with self.assert_error("night_duty_limit"):
            crew_roster.assign_crew(self.store, "sam", "NT1", DAY, "DRV2")
        window = (date(2026, 12, 24).toordinal() * 1440 + 1410,) * 2
        self.assertTrue(duty_rules.is_night_window((window[0], window[0] + 25)))

    def test_templates_assign_and_adherence(self) -> None:
        self.add_driver()
        self.add_conductor()
        self.period()
        template = rostering.create_template(
            self.store, "sam", "WK1", "Weekdays", role="driver", pattern="DDDDDOO"
        )
        shown = template.to_dict()
        self.assertEqual((shown["day_duties"], shown["off_days"]), (5, 2))
        with self.assert_error("bad_roster_pattern"):
            rostering.create_template(
                self.store, "sam", "WK2", "Bad", role="driver", pattern="DDDXOOO"
            )
        with self.assert_error("template_exists"):
            rostering.create_template(
                self.store, "sam", "WK1", "Again", role="driver", pattern="DDDDDOO"
            )
        with self.assert_error("template_role_mismatch"):
            rostering.assign_template(self.store, "sam", "RP1", "WK1", "CON1")
        assigned = rostering.assign_template(self.store, "sam", "RP1", "WK1", "DRV1")
        self.assertEqual(assigned["pattern"], "DDDDDOO")
        with self.assert_error("template_already_assigned"):
            rostering.assign_template(self.store, "sam", "RP1", "WK1", "DRV1")
        self.assign_crew()  # Thursday only, against a Mon-Fri pattern
        adherence = rostering.template_adherence(self.store, "RP1")
        member = adherence["members"][0]  # type: ignore[index]
        self.assertEqual((member["planned_days"], member["matched_days"]), (7, 3))
        self.assertEqual(adherence["mismatch_count"], 4)
        self.assertEqual(len(rostering.list_templates(self.store, role="driver")), 1)
        with self.assert_error("template_not_found"):
            rostering.get_template(self.store, "NOPE")

    def swap_stage(self) -> dict[str, object]:
        self.add_driver()
        self.add_second_driver()
        self.assign_crew()
        return roster_swaps.request_swap(
            self.store, "sam", "IC1", DAY, "DRV1", "DRV2", reason="family event"
        )

    def test_swap_approval_revalidates_and_segregates(self) -> None:
        request = self.swap_stage()
        reference = str(request["reference"])
        self.assertTrue(request["approvable"])
        with self.assert_error("segregation_of_duties"):
            roster_swaps.approve_swap(self.store, "sam", reference)
        absence = crew.add_unavailability(
            self.store,
            "sam",
            "DRV2",
            kind="leave",
            from_date=DAY,
            to_date=DAY,
            reason="booked holiday",
        )
        with self.assert_error("crew_unavailable"):
            roster_swaps.approve_swap(self.store, "pat", reference)
        crew.cancel_unavailability(self.store, "sam", absence.id)
        approved = roster_swaps.approve_swap(
            self.store, "pat", reference, note="covered"
        )
        self.assertEqual(approved["status"], "approved")
        roster = crew.roster_for(
            self.store, timetable.get_service(self.store, "IC1", DAY)
        )
        self.assertEqual([member.code for member in roster], ["DRV2"])
        with self.assert_error("swap_closed"):
            roster_swaps.reject_swap(self.store, "pat", reference)

    def test_swap_request_guards_and_reject_cancel(self) -> None:
        self.add_driver()
        self.add_second_driver()
        self.add_conductor()
        with self.assert_error("crew_not_rostered"):
            roster_swaps.request_swap(
                self.store, "sam", "IC1", DAY, "DRV1", "DRV2", reason="x"
            )
        self.assign_crew()
        with self.assert_error("swap_role_mismatch"):
            roster_swaps.request_swap(
                self.store, "sam", "IC1", DAY, "DRV1", "CON1", reason="x"
            )
        with self.assert_error("swap_with_self"):
            roster_swaps.request_swap(
                self.store, "sam", "IC1", DAY, "DRV1", "DRV1", reason="x"
            )
        first = roster_swaps.request_swap(
            self.store, "sam", "IC1", DAY, "DRV1", "DRV2", reason="swap please"
        )
        with self.assert_error("swap_already_requested"):
            roster_swaps.request_swap(
                self.store, "sam", "IC1", DAY, "DRV1", "DRV2", reason="again"
            )
        rejected = roster_swaps.reject_swap(self.store, "pat", str(first["reference"]))
        self.assertEqual(rejected["status"], "rejected")
        second = roster_swaps.request_swap(
            self.store, "sam", "IC1", DAY, "DRV1", "DRV2", reason="retry"
        )
        cancelled = roster_swaps.cancel_swap(
            self.store, "sam", str(second["reference"])
        )
        self.assertEqual(cancelled["status"], "cancelled")
        listed = roster_swaps.list_swaps(self.store, crew_code="DRV1")
        self.assertEqual(len(listed), 2)
        with self.assert_error("swap_not_found"):
            roster_swaps.get_swap(self.store, "SW00000000")

    def test_fatigue_and_escalation_reports(self) -> None:
        self.add_driver()
        self.add_conductor()
        self.assign_crew()
        payroll.add_rate(
            self.store, "sam", "driver", hourly_cents=2000, effective_from="2026-12-01"
        )
        payroll.generate_payslip(self.store, "sam", "DRV1", WEEK_START, DAY)
        fatigue = roster_swaps.fatigue_report(self.store, WEEK_START, "2026-12-27")
        entry = fatigue["members"][0]  # type: ignore[index]
        self.assertEqual(entry["crew"], "DRV1")
        self.assertEqual((entry["duty_minutes"], entry["payslip_minutes"]), (30, 30))
        self.assertEqual((entry["fatigue_score"], entry["band"]), (0, "low"))
        self.assertFalse(fatigue["partial"])
        escalation = roster_swaps.escalation_report(self.store, DAY, DAY, on_date=DAY)
        gap = escalation["entries"][0]  # type: ignore[index]
        self.assertEqual(gap["escalation"], "critical")
        self.assertTrue(gap["fillable"])  # CON1 is qualified and free
        self.assertEqual(escalation["by_escalation"]["critical"], 1)  # type: ignore[index]
        later = roster_swaps.escalation_report(
            self.store, DAY, DAY, on_date="2026-12-01"
        )
        self.assertEqual(later["entries"][0]["escalation"], "low")  # type: ignore[index]


if __name__ == "__main__":
    unittest.main()
