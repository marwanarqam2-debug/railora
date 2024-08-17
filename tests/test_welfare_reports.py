"""Welfare analytics: digest attention list, trend, register export."""

from __future__ import annotations

import unittest

from railora import crew_welfare, fatigue_reports, welfare_reports
from railora_fixtures import DAY, ServiceTestCase


class WelfareReportTests(ServiceTestCase):
    def seed(self) -> None:
        self.add_driver()
        fatigue_reports.file_report(
            self.store,
            "sam",
            fatigue_reports.ReportDraft(
                "DRV1", "self", "critical", DAY, "Not fit after third night"
            ),
        )
        crew_welfare.schedule_check(
            self.store,
            "pat",
            crew_welfare.CheckDraft("DRV1", "routine", "2026-12-20"),
        )

    def test_digest_attention_names_open_items(self) -> None:
        self.seed()
        digest = welfare_reports.digest(
            self.store, "2026-12-21", "2026-12-27", on_date=DAY
        )
        self.assertEqual(digest["fatigue_reports"]["filed"], 1)  # type: ignore[index]
        self.assertEqual(digest["fatigue_reports"]["by_severity"], {"critical": 1})  # type: ignore[index]
        self.assertEqual(digest["overdue_welfare_checks"], 1)
        items = [entry["item"] for entry in digest["attention"]]  # type: ignore[union-attr]
        self.assertTrue(any(item.startswith("untriaged report") for item in items))
        self.assertTrue(any(item.startswith("overdue welfare check") for item in items))
        self.assertTrue(any(item.startswith("medical fitness") for item in items))
        levels = [entry["level"] for entry in digest["attention"]]  # type: ignore[union-attr]
        self.assertEqual(levels[0], "severe")
        self.assertTrue(digest["partial"])

    def test_trend_chunks_weeks(self) -> None:
        self.seed()
        trend = welfare_reports.trend(self.store, "2026-12-14", "2026-12-27")
        self.assertEqual(len(trend["weeks"]), 2)  # type: ignore[arg-type]
        self.assertEqual(trend["total_reports"], 1)
        second = trend["weeks"][1]  # type: ignore[index]
        self.assertEqual(second["reports_filed"], 1)
        self.assertEqual(second["severe_reports"], 1)
        due_pair = (trend["weeks"][0]["checks_due"], second["checks_due"])  # type: ignore[index]
        self.assertEqual(due_pair, (1, 0))

    def test_register_export_csv_and_snapshot(self) -> None:
        self.seed()
        csv_text = welfare_reports.export_csv(self.store, "fatigue_reports")
        self.assertIn("reference,crew_code", csv_text)
        self.assertIn("DRV1", csv_text)
        snapshot = welfare_reports.snapshot(self.store)
        self.assertEqual(snapshot["format"], "railora-welfare")
        self.assertEqual(snapshot["counts"]["fatigue_reports"], 1)  # type: ignore[index]
        self.assertEqual(snapshot["counts"]["welfare_checks"], 1)  # type: ignore[index]
        self.assertEqual(snapshot["schema_version"], 64)
        with self.assert_error("validation_error"):
            welfare_reports.export_csv(self.store, "payroll")


if __name__ == "__main__":
    unittest.main()
