"""Coherence gauges in the metrics exposition, zero and non-zero."""

from __future__ import annotations

import unittest

from railora_fixtures import ServiceTestCase

from railora import data_quality
from railora.observability_metrics import metrics_text


class DataQualityMetricsTests(ServiceTestCase):
    def assert_gauges(self, exposition: str, expected: dict[str, int]) -> None:
        for check, value in expected.items():
            self.assertIn(f'railora_data_quality_by_check{{check="{check}"}} {value}', exposition)

    def test_clean_database_publishes_zero_series(self) -> None:
        text = metrics_text(self.store)
        self.assertIn('railora_data_quality_issues{severity="error"} 0', text)
        self.assertIn('railora_data_quality_issues{severity="warning"} 0', text)
        for family, _severity, _runner in data_quality.FAMILIES:
            self.assertIn(f'railora_data_quality_by_check{{check="{family}"}} 0', text)
        self.assertIn('railora_data_quality_by_check{check="foreign_key"} 0', text)
        scanned = [line for line in text.splitlines() if line.startswith("railora_tables_scanned ")]
        self.assertEqual(len(scanned), 1)
        self.assertGreater(int(scanned[0].split()[1]), 200)

    def test_incoherence_moves_the_error_gauge(self) -> None:
        self.corrupt()
        self.store.execute("UPDATE services SET status = '' WHERE code = 'IC1'")
        text = metrics_text(self.store)
        self.assertIn('railora_data_quality_by_check{check="blank_status"} 1', text)
        error_line = next(
            line
            for line in text.splitlines()
            if line.startswith('railora_data_quality_issues{severity="error"}')
        )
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

    # One scenario per coherence leaf: a scratch register
    # carrying one warning and one error finding, with the
    # blank neighbour stated at zero. Stated as a table so
    # a new leaf adds a row, not a restated method.
    LEAF_GAUGE_SCENARIOS = (
        (
            "links",
            "CREATE TABLE scratch_gauges (ticket_reference TEXT, priority INTEGER)",
            "INSERT INTO scratch_gauges VALUES (' TKT-1', 0), ('TKT-2', 5)",
            {
                "padded_linked_reference": 1,
                "priority_out_of_range": 1,
                "malformed_checksum": 0,
            },
        ),
        (
            "spans",
            "CREATE TABLE scratch_span_gauges (sight_distance_m INTEGER, system TEXT)",
            "INSERT INTO scratch_span_gauges VALUES (50000, ' aws'), (800, 'aws')",
            {"sight_distance_out_of_range": 1, "padded_system": 1, "blank_system": 0},
        ),
        (
            "ranges",
            "CREATE TABLE scratch_range_gauges (chainage_m INTEGER, condition_grade TEXT)",
            "INSERT INTO scratch_range_gauges VALUES (5000000, ' poor'), (900, 'fair')",
            {
                "chainage_out_of_range": 1,
                "padded_condition_grade": 1,
                "blank_condition_grade": 0,
            },
        ),
        (
            "extents",
            "CREATE TABLE scratch_extent_gauges (width_mm INTEGER, side TEXT)",
            "INSERT INTO scratch_extent_gauges VALUES (30, ' up'), (4500, 'up')",
            {"width_out_of_range": 1, "padded_side": 1, "blank_side": 0},
        ),
        (
            "magnitudes",
            "CREATE TABLE scratch_magnitude_gauges (arrival_min INTEGER, required_cert TEXT)",
            "INSERT INTO scratch_magnitude_gauges VALUES (28800, ' traction'), (600, 'medical')",
            {
                "service_minute_out_of_range": 1,
                "padded_required_cert": 1,
                "blank_required_cert": 0,
            },
        ),
        (
            "readings",
            "CREATE TABLE scratch_reading_gauges (gust_kmh INTEGER, mitigation TEXT)",
            "INSERT INTO scratch_reading_gauges VALUES (3500, ' step_up'), (120, 'none')",
            {"wind_out_of_range": 1, "padded_mitigation": 1, "blank_mitigation": 0},
        ),
        (
            "gauges",
            "CREATE TABLE scratch_gauge_gauges (entries INTEGER, phenomenon TEXT)",
            "INSERT INTO scratch_gauge_gauges VALUES (1000001, ' fog'), (900, 'rain')",
            {"tally_out_of_range": 1, "padded_phenomenon": 1, "blank_phenomenon": 0},
        ),
        (
            "amounts",
            "CREATE TABLE scratch_amount_gauges (budget_cents INTEGER, target_measure TEXT)",
            "INSERT INTO scratch_amount_gauges VALUES (100000000001, ' ppm'), (900, 'ppm')",
            {
                "money_amount_out_of_range": 1,
                "padded_target_measure": 1,
                "blank_target_measure": 0,
            },
        ),
        (
            "residuals",
            "CREATE TABLE scratch_residual_gauges (adjustment_bp INTEGER, cause TEXT)",
            "INSERT INTO scratch_residual_gauges VALUES (0, ' fault'), (100, 'fault')",
            {
                "adjustment_bp_out_of_range": 1,
                "padded_vocabulary_spelling": 1,
                "blank_vocabulary_spelling": 0,
            },
        ),
        (
            "counts",
            "CREATE TABLE scratch_count_gauges (capacity INTEGER, scenario TEXT)",
            "INSERT INTO scratch_count_gauges VALUES (1000001, ' fog'), (900, 'rain')",
            {"capacity_out_of_range": 1, "padded_scenario": 1, "blank_scenario": 0},
        ),
        (
            "implications",
            (
                "CREATE TABLE scratch_implication_gauges (status TEXT, escalation_reason TEXT, "
                "consignment_id INTEGER, flow_id INTEGER, lease_id INTEGER)"
            ),
            (
                "INSERT INTO scratch_implication_gauges VALUES ('escalated', NULL, 1, 2, NULL), "
                "('open', NULL, 1, NULL, NULL)"
            ),
            {
                "status_reason_missing": 1,
                "exactly_one_link": 1,
                "at_least_one_link": 0,
            },
        ),
        (
            "correspondences",
            (
                "CREATE TABLE scratch_correspondence_gauges (kind TEXT, voltage_v INTEGER, "
                "quantity_kg INTEGER)"
            ),
            (
                "INSERT INTO scratch_correspondence_gauges VALUES ('delivery', 0, -5), "
                "('neutral', 0, 800)"
            ),
            {
                "neutral_voltage_mismatch": 1,
                "movement_sign_mismatch": 1,
                "vegetation_measure_mismatch": 0,
            },
        ),
        (
            "conditions",
            "CREATE TABLE scratch_condition_gauges (status TEXT, closed_on TEXT, approved_by TEXT)",
            (
                "INSERT INTO scratch_condition_gauges VALUES ('closed', NULL, NULL), "
                "('approved', NULL, NULL)"
            ),
            {
                "status_date_mismatch": 1,
                "approval_without_approver": 1,
                "status_actor_mismatch": 0,
            },
        ),
    )

    def test_leaf_family_gauges_move_with_their_findings(self) -> None:
        for leaf, ddl, rows, expected in self.LEAF_GAUGE_SCENARIOS:
            with self.subTest(leaf=leaf):
                self.tearDown()
                self.setUp()
                self.store.execute(ddl)
                self.store.execute(rows)
                self.assert_gauges(metrics_text(self.store), expected)


if __name__ == "__main__":
    unittest.main()
