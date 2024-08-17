"""Maintenance estimate-vs-actual costs: parts/labour split and variance."""

from __future__ import annotations

import unittest

from railora import maintenance, maintenance_reports
from railora_fixtures import DAY, ServiceTestCase


class MaintenanceCostTests(ServiceTestCase):
    def schedule(
        self, estimate: int = 40000, unit: str = "DMU1"
    ) -> maintenance.MaintenanceRecord:
        return maintenance.schedule_maintenance(
            self.store,
            "sam",
            unit,
            kind="scheduled",
            description="bogie overhaul",
            due_date=DAY,
            estimated_cents=estimate,
        )

    def complete(
        self, record_id: int, actual: int | None, parts: int = 0
    ) -> maintenance.MaintenanceRecord:
        maintenance.start_maintenance(self.store, "sam", record_id, on_date=DAY)
        return maintenance.complete_maintenance(
            self.store,
            "sam",
            record_id,
            on_date=DAY,
            actual_cents=actual,
            parts_cents=parts,
        )

    def test_variance_and_labour_are_derived(self) -> None:
        self.add_dmu()
        record = self.schedule()
        done = self.complete(record.id, 51230, parts=20000)
        self.assertEqual(done.labour_cents, 31230)
        self.assertEqual(done.variance_cents, 11230)
        shown = done.to_dict()
        self.assertEqual(shown["estimated"], "400.00")
        self.assertEqual(shown["actual"], "512.30")
        self.assertTrue(shown["over_budget"])

    def test_under_budget_and_unpriced_completion(self) -> None:
        self.add_dmu()
        cheap = self.complete(self.schedule(estimate=40000).id, 30000, parts=30000)
        self.assertEqual(cheap.variance_cents, -10000)
        self.assertEqual(cheap.labour_cents, 0)
        self.assertFalse(cheap.to_dict()["over_budget"])
        unpriced = self.complete(self.schedule(estimate=90000).id, None)
        self.assertIsNone(unpriced.variance_cents)
        self.assertIsNone(unpriced.to_dict()["actual"])

    def test_parts_cannot_exceed_actual_or_stand_alone(self) -> None:
        self.add_dmu()
        record = self.schedule()
        maintenance.start_maintenance(self.store, "sam", record.id, on_date=DAY)
        with self.assert_error("maintenance_parts_exceed_actual"):
            maintenance.complete_maintenance(
                self.store,
                "sam",
                record.id,
                on_date=DAY,
                actual_cents=100,
                parts_cents=101,
            )
        with self.assert_error("maintenance_parts_without_actual"):
            maintenance.complete_maintenance(
                self.store, "sam", record.id, on_date=DAY, parts_cents=100
            )

    def test_report_variance_counts_only_priced_completions(self) -> None:
        self.add_dmu()
        self.complete(self.schedule(estimate=40000).id, 51230, parts=20000)
        self.complete(self.schedule(estimate=90000).id, None)
        report = maintenance_reports.maintenance_report(self.store, DAY, DAY)
        self.assertEqual(report["estimated_cents"], 40000)
        self.assertEqual(report["actual_cents"], 51230)
        self.assertEqual(report["parts_cents"], 20000)
        self.assertEqual(report["labour_cents"], 31230)
        self.assertEqual(report["variance_cents"], 11230)
        self.assertEqual(report["over_budget"], 1)

    def test_costs_by_unit_worst_variance_first(self) -> None:
        self.add_dmu()
        self.add_dmu("DMU2")
        self.complete(self.schedule(estimate=40000).id, 30000)
        self.complete(self.schedule(estimate=10000, unit="DMU2").id, 25000, parts=5000)
        costs = maintenance_reports.maintenance_costs(self.store, DAY, DAY)
        groups = costs["groups"]
        assert isinstance(groups, list)
        self.assertEqual([group["unit"] for group in groups], ["DMU2", "DMU1"])
        self.assertEqual(costs["variance_cents"], 5000)
        self.assertEqual(costs["records"], 2)


if __name__ == "__main__":
    unittest.main()
