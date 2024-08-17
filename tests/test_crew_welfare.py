"""Welfare checks and support cases after incidents."""

from __future__ import annotations

import unittest

from railora import crew_welfare
from railora_fixtures import DAY, ServiceTestCase


class CrewWelfareTests(ServiceTestCase):
    def open(self, trigger: str, **links: object):  # type: ignore[no-untyped-def]
        draft = crew_welfare.CaseDraft("DRV1", trigger, DAY, "pat", **links)  # type: ignore[arg-type]
        return crew_welfare.open_case(self.store, "sam", draft)

    def schedule(self, kind: str, due: str, crew_code: str = "DRV1", **links: object):  # type: ignore[no-untyped-def]
        draft = crew_welfare.CheckDraft(crew_code, kind, due, **links)  # type: ignore[arg-type]
        return crew_welfare.schedule_check(self.store, "pat", draft)

    def open_incident_case(self) -> crew_welfare.SupportCase:
        incident = self.report("signal", "major", 40, "Signal failure, driver shaken")
        return crew_welfare.open_case(
            self.store,
            "sam",
            crew_welfare.CaseDraft(
                "DRV1", "incident", DAY, "pat", incident_id=incident.id
            ),
        )

    def test_case_lifecycle_with_phased_return(self) -> None:
        self.add_driver()
        case = self.open_incident_case()
        self.assertTrue(case.reference.startswith("SUP"))
        with self.assert_error("support_case_open"):
            crew_welfare.open_case(
                self.store,
                "sam",
                crew_welfare.CaseDraft(
                    "DRV1", "incident", DAY, "pat", incident_id=case.incident_id
                ),
            )
        check = crew_welfare.schedule_check(
            self.store,
            "pat",
            crew_welfare.CheckDraft(
                "DRV1",
                "post_incident",
                "2026-12-26",
                support_case_reference=case.reference,
            ),
        )
        crew_welfare.transition_support_case(
            self.store, "pat", case.reference, "supporting"
        )
        with self.assert_error("support_return_date"):
            crew_welfare.transition_support_case(
                self.store, "pat", case.reference, "returned"
            )
        returned = crew_welfare.transition_support_case(
            self.store,
            "pat",
            case.reference,
            "returned",
            return_to_work_on="2027-01-04",
            phased_return_days=14,
        )
        self.assertEqual(returned.phased_return_days, 14)
        completed = crew_welfare.transition_check(
            self.store,
            "pat",
            check.reference,
            "completed",
            outcome="fit_with_adjustments",
            on_date="2026-12-26",
            note="Day duties only for a fortnight",
        )
        self.assertEqual(completed.checker, "pat")
        closed = crew_welfare.transition_support_case(
            self.store, "pat", case.reference, "closed"
        )
        self.assertEqual((closed.status, closed.closed_by), ("closed", "pat"))
        detail = crew_welfare.case_detail(self.store, case.reference)
        self.assertEqual(detail["checks_completed"], 1)
        self.assertEqual(detail["checks_outstanding"], 0)

    def test_trigger_links_required(self) -> None:
        self.add_driver()
        with self.assert_error("support_incident_link"):
            crew_welfare.open_case(
                self.store,
                "sam",
                crew_welfare.CaseDraft("DRV1", "incident", DAY, "pat"),
            )
        with self.assert_error("support_spad_link"):
            self.open("spad")
        assault = self.open("assault")
        with self.assert_error("support_outcome"):
            crew_welfare.transition_support_case(
                self.store, "pat", assault.reference, "closed"
            )
        closed = crew_welfare.transition_support_case(
            self.store,
            "pat",
            assault.reference,
            "closed",
            note="Member declined support, signposted to counselling",
        )
        self.assertEqual((closed.status, closed.outcome_note[:6]), ("closed", "Member"))

    def test_check_outcomes_missed_and_board(self) -> None:
        self.add_driver()
        routine = self.schedule("routine", "2026-12-20")
        with self.assert_error("welfare_not_missed"):
            crew_welfare.transition_check(
                self.store, "pat", routine.reference, "missed", on_date="2026-12-20"
            )
        missed = crew_welfare.transition_check(
            self.store,
            "pat",
            routine.reference,
            "missed",
            on_date=DAY,
            note="Member on leave, rebooked",
        )
        self.assertEqual(missed.status, "missed")
        medical = self.schedule("medical_review", DAY)
        with self.assert_error("validation_error"):
            crew_welfare.transition_check(
                self.store, "pat", medical.reference, "completed", on_date=DAY
            )
        crew_welfare.transition_check(
            self.store,
            "pat",
            medical.reference,
            "completed",
            outcome="temporarily_unfit",
            on_date=DAY,
        )
        overdue = self.schedule("fatigue_follow_up", "2026-12-22")
        board = crew_welfare.welfare_board(self.store, DAY)
        self.assertEqual(board["overdue_checks"][0]["reference"], overdue.reference)  # type: ignore[index]
        self.assertEqual(board["overdue_checks"][0]["days_overdue"], 2)  # type: ignore[index]
        self.assertEqual(len(board["unfit_or_referred"]), 1)  # type: ignore[arg-type]
        self.assertEqual(board["partial"], True)

    def test_check_case_member_mismatch_refused(self) -> None:
        self.add_driver()
        self.add_crew("CON1", "conductor")
        case = self.open_incident_case()
        with self.assert_error("welfare_case_member"):
            crew_welfare.schedule_check(
                self.store,
                "pat",
                crew_welfare.CheckDraft(
                    "CON1",
                    "post_incident",
                    "2026-12-26",
                    support_case_reference=case.reference,
                ),
            )
        listed = crew_welfare.list_cases(self.store, crew_code="DRV1", status="open")
        self.assertEqual([item.reference for item in listed], [case.reference])


if __name__ == "__main__":
    unittest.main()
