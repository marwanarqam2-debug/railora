"""Welfare CLI: the whole group, v60 upgrade, health signals."""

from __future__ import annotations

import tempfile
import unittest

from railora import competence, crew_welfare, observability
from railora_fixtures import DAY, ServiceTestCase, table_names, upgraded_store


class WelfareCliTests(ServiceTestCase):
    def seed_driver(self) -> None:
        self.add_driver()
        self.assign_crew()

    def file_report_cli(
        self, severity: str, description: str, *, with_service: bool = False
    ) -> dict[str, object]:
        argv = [
            "welfare",
            "report-file",
            "DRV1",
            "--source",
            "self",
            "--severity",
            severity,
            "--on",
            DAY,
            "--description",
            description,
        ]
        if with_service:
            argv += ["--service", "IC1", "--date", DAY]
        return self.cli_ok(*argv)

    def test_risk_rest_pattern_leaves(self) -> None:
        self.seed_driver()
        risk = self.cli_ok("welfare", "risk", "DRV1", "--from", DAY, "--to", DAY)
        self.assertEqual(risk["duty_count"], 1)
        board = self.cli_ok("welfare", "risk-board", "--from", DAY, "--to", DAY)
        self.assertEqual(board["member_count"], 1)
        rest = self.cli_ok("welfare", "rest", "DRV1", "--from", DAY, "--to", DAY)
        self.assertEqual(rest["breach_count"], 0)
        rest_board = self.cli_ok("welfare", "rest-board", "--from", DAY, "--to", DAY)
        self.assertEqual(rest_board["total_breaches"], 0)
        pattern = self.cli_ok("welfare", "pattern", "DRV1", "--from", DAY, "--to", DAY)
        self.assertEqual(pattern["counts"]["day"], 1)  # type: ignore[index]

    def test_report_and_mitigation_flow(self) -> None:
        self.seed_driver()
        filed = self.file_report_cli(
            "high", "Third early after two nights", with_service=True
        )
        reference = str(filed["reference"])
        code, _payload = self.run_cli("welfare", "report-triage", reference)
        self.assertEqual(code, 1)  # reporter cannot triage their own report
        # Triage as a second actor through the domain-facing CLI framing.
        code, payload = self.run_cli(
            "welfare",
            "report-triage",
            reference,
            "--note",
            "Pattern confirmed",
            actor="pat",
        )
        self.assertEqual(code, 0, payload)
        step = self.cli_ok(
            "welfare",
            "mitigation-add",
            reference,
            "--kind",
            "rest_day",
            "--title",
            "Rest day",
            "--owner",
            "pat",
            "--due",
            "2026-12-27",
        )
        self.cli_ok(
            "welfare",
            "mitigation-done",
            str(step["reference"]),
            "--evidence",
            "Rest day rostered",
        )
        shown = self.cli_ok("welfare", "report-show", reference)
        self.assertEqual(shown["open_mitigations"], 0)
        closed = self.cli_ok(
            "welfare", "report-close", reference, "--note", "Member rested"
        )
        self.assertEqual(closed["status"], "closed")
        listed = self.cli_ok("welfare", "reports", "--crew", "DRV1")
        self.assertEqual(len(listed), 1)  # type: ignore[arg-type]
        overdue = self.cli_ok("welfare", "overdue", "--on", DAY)
        self.assertFalse(overdue["partial"])

    def test_case_check_and_competence_flow(self) -> None:
        self.seed_driver()
        incident = self.report("signal", "major", 40, "Driver shaken")
        case = self.cli_ok(
            "welfare",
            "case-open",
            "DRV1",
            "--trigger",
            "incident",
            "--incident",
            str(incident.id),
            "--on",
            DAY,
            "--coordinator",
            "pat",
        )
        case_ref = str(case["reference"])
        check = self.cli_ok(
            "welfare",
            "check-schedule",
            "DRV1",
            "--kind",
            "post_incident",
            "--due",
            "2026-12-26",
            "--case",
            case_ref,
        )
        self.cli_ok("welfare", "case-support", case_ref)
        completed = self.cli_ok(
            "welfare",
            "check-complete",
            str(check["reference"]),
            "--outcome",
            "fit_with_adjustments",
            "--on",
            "2026-12-26",
        )
        self.assertEqual(completed["outcome"], "fit_with_adjustments")
        returned = self.cli_ok(
            "welfare",
            "case-return",
            case_ref,
            "--date",
            "2027-01-04",
            "--phased-days",
            "14",
        )
        self.assertEqual(returned["phased_return_days"], 14)
        shown = self.cli_ok("welfare", "case-show", case_ref)
        self.assertEqual(shown["checks_completed"], 1)
        assessed = self.cli_ok(
            "welfare",
            "assess",
            "DRV1",
            "--kind",
            "route",
            "--subject",
            "ALP-CRD",
            "--on",
            "2026-12-01",
            "--valid-days",
            "365",
            "--assessor",
            "pat",
            "--result",
            "competent",
            "--score",
            "88",
        )
        self.assertEqual(assessed["subject"], "ALP-CRD")
        currency = self.cli_partial("welfare", "currency", "DRV1", "--on", DAY)
        self.assertEqual(currency["crew"], "DRV1")
        knowledge = self.cli_ok("welfare", "knowledge", "DRV1", "--on", DAY)
        self.assertEqual(knowledge["stale_routes"], [])
        medical = self.cli_partial("welfare", "medical", "--on", DAY)
        self.assertEqual(medical["counts"], {"missing": 1})
        reassessment = self.cli_ok("welfare", "reassessment", "--on", DAY)
        self.assertEqual(reassessment["count"], 0)
        board = self.cli_ok("welfare", "board", "--on", DAY)
        self.assertEqual(len(board["open_cases"]), 1)  # type: ignore[arg-type]

    def test_digest_trend_export_reference_leaves(self) -> None:
        self.seed_driver()
        digest = self.cli_partial(
            "welfare",
            "digest",
            "--from",
            "2026-12-21",
            "--to",
            "2026-12-27",
            "--on",
            DAY,
        )
        self.assertIn("attention", digest)
        trend = self.cli_ok(
            "welfare", "trend", "--from", "2026-12-21", "--to", "2026-12-27"
        )
        self.assertEqual(len(trend["weeks"]), 1)  # type: ignore[arg-type]
        snapshot = self.cli_ok("welfare", "snapshot")
        self.assertEqual(snapshot["schema_version"], 64)
        handbook = self.cli_ok("welfare", "handbook", "--topic", "scoring_fatigue_risk")
        self.assertIn("title", handbook)
        glossary = self.cli_ok("welfare", "glossary", "--term", "quick_return")
        self.assertIn("definition", glossary)
        standards = self.cli_ok("welfare", "standards", "--standard", "pass_mark")
        self.assertEqual(standards["value"], 70)

    def test_schema_v60_upgrade(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            upgraded = upgraded_store(tmp, upto=59)
            try:
                self.assertEqual(upgraded.schema_version, 64)
                names = table_names(upgraded)
                for table in (
                    "fatigue_reports",
                    "fatigue_mitigations",
                    "crew_support_cases",
                    "welfare_checks",
                    "competence_assessments",
                ):
                    self.assertIn(table, names)
            finally:
                upgraded.close()

    def test_health_and_metrics_carry_welfare_signals(self) -> None:
        self.seed_driver()
        self.file_report_cli("critical", "Not fit to work")
        crew_welfare.schedule_check(
            self.store, "pat", crew_welfare.CheckDraft("DRV1", "routine", "2026-12-27")
        )
        draft = competence.AssessmentDraft(
            "DRV1",
            "route",
            "2026-12-01",
            365,
            "pat",
            "competent",
            subject="ALP-BRK",
            score_percent=88,
        )
        competence.record_assessment(self.store, "sam", draft)
        health = observability.health(self.store, on_date=DAY)
        warnings = health["warnings"]
        assert isinstance(warnings, dict)
        self.assertEqual(warnings["untriaged_severe_fatigue_reports"], 1)
        self.assertIn("overdue_welfare_checks", warnings)
        self.assertIn("medical_certificates_expiring_30", warnings)
        metrics = observability.metrics_text(self.store)
        self.assertIn("railora_fatigue_reports_by_severity", metrics)
        self.assertIn("railora_welfare_checks_by_kind", metrics)
        self.assertIn("railora_competence_by_result", metrics)


if __name__ == "__main__":
    unittest.main()
