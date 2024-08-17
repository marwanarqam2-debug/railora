"""Fatigue reports: triage segregation, mitigations, judged closure."""

from __future__ import annotations

import unittest

from railora import fatigue_reports
from railora_fixtures import DAY, ServiceTestCase


class FatigueReportTests(ServiceTestCase):
    def draft(self, source: str, severity: str, text: str, **links: object):  # type: ignore[no-untyped-def]
        return fatigue_reports.ReportDraft("DRV1", source, severity, DAY, text, **links)  # type: ignore[arg-type]

    def rest_day(self) -> fatigue_reports.MitigationDraft:
        return fatigue_reports.MitigationDraft(
            "rest_day", "Rest day", "pat", "2026-12-27"
        )

    def file(self, severity: str = "high") -> fatigue_reports.FatigueReport:
        return fatigue_reports.file_report(
            self.store,
            "sam",
            fatigue_reports.ReportDraft(
                "DRV1",
                "self",
                severity,
                DAY,
                "Third early start after two nights",
                service_code="IC1",
                service_date=DAY,
            ),
        )

    def test_report_lifecycle_to_closed(self) -> None:
        self.add_driver()
        report = self.file()
        self.assertTrue(report.reference.startswith("FTR"))
        self.assertEqual(report.service, f"IC1 {DAY}")
        with self.assert_error("segregation_of_duties"):
            fatigue_reports.transition_report(
                self.store, "sam", report.reference, "triaged"
            )
        with self.assert_error("fatigue_not_triaged"):
            fatigue_reports.add_mitigation(
                self.store, "pat", report.reference, self.rest_day()
            )
        triaged = fatigue_reports.transition_report(
            self.store,
            "pat",
            report.reference,
            "triaged",
            note="Roster confirms pattern",
        )
        self.assertEqual(triaged.triaged_by, "pat")
        step = fatigue_reports.add_mitigation(
            self.store, "pat", report.reference, self.rest_day()
        )
        self.assertEqual(
            fatigue_reports.get_report(self.store, report.reference).status,
            "mitigating",
        )
        with self.assert_error("fatigue_mitigations_open"):
            fatigue_reports.transition_report(
                self.store, "pat", report.reference, "closed", note="Done"
            )
        with self.assert_error("fatigue_evidence"):
            fatigue_reports.transition_mitigation(
                self.store, "pat", step.reference, "done"
            )
        fatigue_reports.transition_mitigation(
            self.store, "pat", step.reference, "in_progress"
        )
        done = fatigue_reports.transition_mitigation(
            self.store,
            "pat",
            step.reference,
            "done",
            evidence="Rest day rostered 27 Dec",
        )
        self.assertEqual(done.status, "done")
        with self.assert_error("fatigue_outcome"):
            fatigue_reports.transition_report(
                self.store, "pat", report.reference, "closed"
            )
        closed = fatigue_reports.transition_report(
            self.store,
            "pat",
            report.reference,
            "closed",
            note="Pattern broken, member rested",
        )
        self.assertEqual((closed.status, closed.closed_by), ("closed", "pat"))
        detail = fatigue_reports.report_detail(self.store, report.reference)
        self.assertEqual(detail["open_mitigations"], 0)
        self.assertEqual(len(detail["mitigations"]), 1)  # type: ignore[arg-type]

    def test_links_and_values_validated(self) -> None:
        self.add_driver()
        with self.assert_error("fatigue_duty_link"):
            fatigue_reports.file_report(
                self.store,
                "sam",
                self.draft("self", "low", "Tired", service_code="IC1"),
            )
        with self.assert_error("incident_not_found"):
            fatigue_reports.file_report(
                self.store,
                "sam",
                fatigue_reports.ReportDraft(
                    "DRV1", "system", "low", DAY, "Tired", incident_id=999
                ),
            )
        incident = self.report("crew", "minor", 5, "Driver reported fatigue")
        linked = fatigue_reports.file_report(
            self.store,
            "sam",
            self.draft(
                "supervisor", "moderate", "Looked exhausted", incident_id=incident.id
            ),
        )
        self.assertEqual(linked.incident_id, incident.id)
        with self.assert_error("validation_error"):
            fatigue_reports.file_report(
                self.store,
                "sam",
                fatigue_reports.ReportDraft("DRV1", "rumour", "low", DAY, "Tired"),
            )

    def test_withdraw_and_overdue_board(self) -> None:
        self.add_driver()
        severe = self.file("critical")
        board = fatigue_reports.overdue_mitigations(self.store, "2026-12-28")
        waiting = board["untriaged_severe_reports"]
        self.assertEqual(waiting[0]["reference"], severe.reference)  # type: ignore[index]
        self.assertEqual(waiting[0]["days_waiting"], 4)  # type: ignore[index]
        self.assertEqual(board["partial"], True)
        fatigue_reports.transition_report(
            self.store, "pat", severe.reference, "triaged"
        )
        step = fatigue_reports.add_mitigation(
            self.store,
            "pat",
            severe.reference,
            fatigue_reports.MitigationDraft(
                "monitoring", "Watch roster", "pat", "2026-12-26"
            ),
        )
        board = fatigue_reports.overdue_mitigations(self.store, "2026-12-28")
        overdue = board["overdue_mitigations"]
        self.assertEqual(overdue[0]["reference"], step.reference)  # type: ignore[index]
        self.assertEqual(overdue[0]["days_overdue"], 2)  # type: ignore[index]
        other = self.file("low")
        withdrawn = fatigue_reports.transition_report(
            self.store, "sam", other.reference, "withdrawn", note="Wrong member named"
        )
        self.assertEqual(withdrawn.status, "withdrawn")
        listed = fatigue_reports.list_reports(
            self.store, crew_code="DRV1", status="mitigating"
        )
        self.assertEqual([item.reference for item in listed], [severe.reference])

    def test_mitigation_due_before_report_refused(self) -> None:
        self.add_driver()
        report = self.file("moderate")
        fatigue_reports.transition_report(
            self.store, "pat", report.reference, "triaged"
        )
        with self.assert_error("fatigue_mitigation_due"):
            fatigue_reports.add_mitigation(
                self.store,
                "pat",
                report.reference,
                fatigue_reports.MitigationDraft(
                    "other", "Too soon", "pat", "2026-12-20"
                ),
            )


if __name__ == "__main__":
    unittest.main()
