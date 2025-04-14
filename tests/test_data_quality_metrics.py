"""Coherence gauges in the metrics exposition, zero and non-zero."""

from __future__ import annotations

import unittest

from railora import data_quality
from railora.observability_metrics import metrics_text
from railora_fixtures import ServiceTestCase


class DataQualityMetricsTests(ServiceTestCase):
    def test_clean_database_publishes_zero_series(self) -> None:
        text = metrics_text(self.store)
        self.assertIn('railora_data_quality_issues{severity="error"} 0', text)
        self.assertIn('railora_data_quality_issues{severity="warning"} 0', text)
        for family, _severity, _runner in data_quality.FAMILIES:
            self.assertIn(f'railora_data_quality_by_check{{check="{family}"}} 0', text)
        self.assertIn('railora_data_quality_by_check{check="foreign_key"} 0', text)
        scanned = [
            line for line in text.splitlines() if line.startswith("railora_tables_scanned ")
        ]
        self.assertEqual(len(scanned), 1)
        self.assertGreater(int(scanned[0].split()[1]), 200)

    def test_incoherence_moves_the_error_gauge(self) -> None:
        self.store.execute("PRAGMA foreign_keys = OFF")
        self.store.execute("PRAGMA ignore_check_constraints = ON")
        self.store.execute("UPDATE services SET status = '' WHERE code = 'IC1'")
        text = metrics_text(self.store)
        self.assertIn('railora_data_quality_by_check{check="blank_status"} 1', text)
        error_line = [
            line
            for line in text.splitlines()
            if line.startswith('railora_data_quality_issues{severity="error"}')
        ][0]
        self.assertGreaterEqual(int(error_line.split()[-1]), 1)

    def test_gauges_are_typed_and_helped(self) -> None:
        text = metrics_text(self.store)
        for metric in (
            "railora_data_quality_issues",
            "railora_data_quality_by_check",
            "railora_tables_scanned",
        ):
            self.assertIn(f"# TYPE {metric} gauge", text)
            self.assertIn(f"# HELP {metric} ", text)


if __name__ == "__main__":
    unittest.main()
