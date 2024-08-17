"""Possession costing: estimate approval, overrun cap, variance."""

from __future__ import annotations

import unittest

from railora import possession_costs, possession_reports, possessions
from railora_fixtures import DAY, ServiceTestCase


class PossessionCostTests(ServiceTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.possession = self.propose_possession()

    def estimate(
        self, category: str = "labour", amount: int = 100000, *, approve: bool = True
    ) -> possession_costs.CostEstimate:
        draft = possession_costs.add_estimate(
            self.store,
            "sam",
            self.possession.id,
            category=category,
            amount_cents=amount,
        )
        if approve:
            return possession_costs.approve_estimate(self.store, "pat", draft.id)
        return draft

    def approve_possession(self) -> None:
        possessions.transition_possession(
            self.store, "pat", self.possession.id, "approved"
        )

    def summary(self) -> dict[str, object]:
        return possession_costs.cost_summary(self.store, self.possession.id)

    def record(
        self, category: str = "labour", amount: int = 40000
    ) -> possession_costs.CostEntry:
        return possession_costs.record_cost(
            self.store,
            "sam",
            self.possession.id,
            category=category,
            amount_cents=amount,
            description="night shift crew",
        )

    def test_estimate_approval_needs_second_person(self) -> None:
        draft = self.estimate(approve=False)
        with self.assert_error("segregation_of_duties"):
            possession_costs.approve_estimate(self.store, "sam", draft.id)
        approved = possession_costs.approve_estimate(self.store, "pat", draft.id)
        self.assertEqual(approved.status, "approved")
        self.assertEqual(approved.approved_by, "pat")
        with self.assert_error("estimate_not_draft"):
            possession_costs.approve_estimate(self.store, "pat", draft.id)

    def test_one_live_draft_per_category(self) -> None:
        self.estimate(approve=False)
        with self.assert_error("estimate_draft_exists"):
            self.estimate(amount=50000, approve=False)
        # Another category may draft in parallel.
        self.estimate(category="plant", amount=50000, approve=False)

    def test_new_approved_estimate_supersedes_old(self) -> None:
        first = self.estimate(amount=100000)
        second = self.estimate(amount=150000)
        estimates = possession_costs.list_estimates(self.store, self.possession.id)
        by_id = {item.id: item.status for item in estimates}
        self.assertEqual(by_id[first.id], "superseded")
        self.assertEqual(by_id[second.id], "approved")
        summary = self.summary()
        self.assertEqual(summary["estimate_cents"], 150000)

    def test_record_needs_approved_estimate_and_open_possession(self) -> None:
        self.estimate(approve=False)
        with self.assert_error("possession_not_recordable"):
            self.record()
        self.approve_possession()
        with self.assert_error("estimate_not_approved"):
            self.record()
        possession_costs.approve_estimate(
            self.store,
            "pat",
            possession_costs.list_estimates(self.store, self.possession.id)[0].id,
        )
        entry = self.record()
        self.assertEqual(entry.entry_date, DAY)
        with self.assert_error("estimate_not_approved"):
            self.record(category="materials")

    def test_overrun_cap_and_reestimate_raises_it(self) -> None:
        self.estimate(amount=100000)
        self.approve_possession()
        self.record(amount=110000)
        with self.assert_error("cost_overrun"):
            self.record(amount=20000)
        # Exactly at the 120% cap is allowed.
        self.record(amount=10000)
        with self.assert_error("cost_overrun"):
            self.record(amount=1)
        # Re-estimating and re-approving raises the cap.
        self.estimate(amount=200000)
        self.record(amount=50000)
        cap_summary = self.summary()
        self.assertEqual(cap_summary["actual_cents"], 170000)

    def test_summary_variance_and_overrun_categories(self) -> None:
        self.estimate(category="labour", amount=100000)
        self.estimate(category="plant", amount=50000)
        self.approve_possession()
        self.record(category="labour", amount=110000)
        self.record(category="plant", amount=40000)
        variance_summary = self.summary()
        self.assertEqual(variance_summary["estimate_cents"], 150000)
        self.assertEqual(variance_summary["actual_cents"], 150000)
        self.assertEqual(variance_summary["variance_cents"], 0)
        self.assertEqual(variance_summary["overrun_categories"], ["labour"])
        self.assertTrue(variance_summary["partial"])
        labour = variance_summary["categories"][0]
        self.assertEqual(labour["variance_percent"], 10.0)

    def test_completed_possession_still_records_costs(self) -> None:
        self.estimate()
        self.approve_possession()
        possessions.transition_possession(
            self.store, "sam", self.possession.id, "active"
        )
        possessions.transition_possession(
            self.store, "sam", self.possession.id, "completed"
        )
        self.assertEqual(self.record().amount_cents, 40000)
        with self.assert_error("possession_not_estimable"):
            self.estimate(category="plant", approve=False)

    def test_cancelled_possession_refuses_costs(self) -> None:
        possessions.transition_possession(
            self.store, "sam", self.possession.id, "cancelled"
        )
        with self.assert_error("possession_not_estimable"):
            self.estimate(approve=False)
        with self.assert_error("possession_not_recordable"):
            self.record()

    def test_report_and_impact_carry_costs(self) -> None:
        self.estimate(category="labour", amount=100000)
        self.estimate(category="materials", amount=30000)
        self.approve_possession()
        self.record(category="labour", amount=90000)
        report = possession_costs.cost_report(self.store, DAY, DAY)
        self.assertEqual(report["estimate_cents"], 130000)
        self.assertEqual(report["actual_cents"], 90000)
        self.assertEqual(report["variance_cents"], -40000)
        self.assertEqual(report["possessions_costed"], 2)
        impact = possession_reports.possession_impact(self.store, self.possession.id)
        self.assertEqual(impact["cost_estimate_cents"], 130000)
        self.assertEqual(impact["cost_actual_cents"], 90000)
        entries = possession_costs.list_entries(self.store, self.possession.id)
        self.assertEqual(len(entries), 1)


if __name__ == "__main__":
    unittest.main()
