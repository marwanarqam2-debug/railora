"""Improvement plans: baselines, actions, judged completion."""

from __future__ import annotations

import unittest

from railora import performance_plans as plans
from railora import performance_regimes as regimes
from railora import punctuality
from railora_fixtures import DAY, ServiceTestCase, build_service


class PlanTests(ServiceTestCase):
    def _draft(self, **overrides: object) -> plans.PlanDraft:
        fields: dict[str, object] = {
            "title": "Recover Brookfield punctuality",
            "scope": punctuality.Scope("route", "ALP-CRD"),
            "owner": "pat",
            "starts_on": DAY,
            "due_on": "2026-12-31",
            "target_measure": "ppm",
            "target_tenths": 900,
        }
        fields.update(overrides)
        return plans.PlanDraft(**fields)  # type: ignore[arg-type]

    def _create(self, **overrides: object) -> plans.ImprovementPlan:
        return plans.create_plan(self.store, "sam", self._draft(**overrides))

    def setUp(self) -> None:
        super().setUp()
        # The default Brookfield plan most tests then act on.
        self.plan = self._create()

    def test_baseline_frozen_from_preceding_window(self) -> None:
        build_service(self.store, "IC0", dep="09:00", day="2026-12-17", publish=True)
        from railora import running
        from railora.values import parse_clock

        running.record_actual(
            self.store,
            "sam",
            running.StopEvent("IC0", "2026-12-17", 3, "arrival"),
            running.ActualReport(parse_clock("09:50"), reason="signal"),
        )
        plan = self._create()
        self.assertEqual(plan.baseline_tenths, 0)
        presented = plan.to_dict()
        self.assertEqual(presented["baseline"], 0.0)
        self.assertEqual(presented["target"], 90.0)
        self.assertEqual(presented["scope"], "route:ALP-CRD")

    def test_baseline_unstated_when_nothing_measured(self) -> None:
        plan = self._create(starts_on="2027-03-01", due_on="2027-03-31")
        self.assertIsNone(plan.baseline_tenths)

    def test_plan_links_regime_and_validates_target(self) -> None:
        regime = regimes.create_regime(
            self.store,
            "sam",
            regimes.RegimeDraft(
                name="December",
                scope=punctuality.Scope("route", "ALP-CRD"),
                period_from="2026-12-01",
                period_to="2026-12-31",
                target_right_time_tenths=500,
                target_ppm_tenths=900,
                max_cancellation_tenths=50,
                max_mean_delay_tenths=30,
            ),
        )
        plan = self._create(regime_reference=regime.reference)
        self.assertEqual(plan.regime_reference, regime.reference)
        with self.assert_error("plan_target_range"):
            self._create(target_tenths=1001)
        with self.assert_error("performance_regime_not_found"):
            self._create(regime_reference="REG00000000")

    def test_progress_reads_live_measure_and_gap(self) -> None:
        self.record_actual(3, "arrival", "09:50", reason="signal")
        progress = plans.plan_progress(self.store, self.plan.reference)
        self.assertEqual(progress["current"], 0.0)
        self.assertEqual(progress["gap"], 90.0)
        self.assertFalse(progress["target_reached"])

    def test_completion_is_judged_not_declared(self) -> None:
        self.record_actual(3, "arrival", "09:50", reason="signal")
        plans.transition_plan(self.store, "sam", self.plan.reference, "active")
        with self.assert_error("plan_target_not_reached"):
            plans.transition_plan(self.store, "sam", self.plan.reference, "completed")
        with self.assert_error("plan_outcome_required"):
            plans.transition_plan(self.store, "sam", self.plan.reference, "abandoned")
        abandoned = plans.transition_plan(
            self.store,
            "sam",
            self.plan.reference,
            "abandoned",
            outcome_note="signal renewal slipped to spring",
        )
        self.assertEqual(abandoned.status, "abandoned")
        self.assertIn("spring", abandoned.outcome_note)

    def test_completion_lands_when_target_reached_and_actions_closed(self) -> None:
        self.record_actual(3, "arrival", "09:31")
        plans.transition_plan(self.store, "sam", self.plan.reference, "active")
        action = plans.add_action(
            self.store,
            "sam",
            self.plan.reference,
            title="Extra Brookfield platform staff",
            owner="pat",
            due_on="2026-12-28",
        )
        with self.assert_error("plan_actions_open"):
            plans.transition_plan(self.store, "sam", self.plan.reference, "completed")
        with self.assert_error("action_evidence_required"):
            plans.transition_action(self.store, "pat", action.reference, "done")
        done = plans.transition_action(
            self.store,
            "pat",
            action.reference,
            "done",
            evidence="roster published, two staff added",
        )
        self.assertEqual(done.closed_by, "pat")
        completed = plans.transition_plan(
            self.store, "sam", self.plan.reference, "completed"
        )
        self.assertEqual(completed.status, "completed")

    def test_action_due_after_plan_is_refused(self) -> None:
        with self.assert_error("action_after_plan"):
            plans.add_action(
                self.store,
                "sam",
                self.plan.reference,
                title="Too late",
                owner="pat",
                due_on="2027-01-05",
            )

    def test_actions_belong_to_live_plans_only(self) -> None:
        plans.transition_plan(
            self.store,
            "sam",
            self.plan.reference,
            "abandoned",
            outcome_note="superseded",
        )
        with self.assert_error("plan_not_live"):
            plans.add_action(
                self.store,
                "sam",
                self.plan.reference,
                title="Orphan step",
                owner="pat",
                due_on="2026-12-28",
            )

    def test_action_lifecycle_and_listing(self) -> None:
        first = plans.add_action(
            self.store,
            "sam",
            self.plan.reference,
            title="One",
            owner="pat",
            due_on="2026-12-27",
        )
        plans.add_action(
            self.store,
            "sam",
            self.plan.reference,
            title="Two",
            owner="sam",
            due_on="2026-12-26",
        )
        plans.transition_action(self.store, "pat", first.reference, "in_progress")
        listed = plans.list_actions(self.store, self.plan.reference)
        self.assertEqual([action.title for action in listed], ["Two", "One"])
        self.assertEqual(
            len(plans.list_actions(self.store, self.plan.reference, status="open")), 1
        )
        with self.assert_error("illegal_transition"):
            plans.transition_action(self.store, "pat", first.reference, "open")

    def test_overdue_plans_and_actions(self) -> None:
        plans.transition_plan(self.store, "sam", self.plan.reference, "active")
        plans.add_action(
            self.store,
            "sam",
            self.plan.reference,
            title="Late step",
            owner="pat",
            due_on="2026-12-26",
        )
        report = plans.overdue_plans(self.store, "2027-01-02")
        self.assertEqual(report["overdue_plan_count"], 1)
        self.assertEqual(report["overdue_action_count"], 1)
        early = plans.overdue_plans(self.store, DAY)
        self.assertEqual(early["overdue_plan_count"], 0)

    def test_ceiling_measure_progress(self) -> None:
        self.record_actual(3, "arrival", "09:32")
        plan = self._create(target_measure="mean_delay", target_tenths=30)
        progress = plans.plan_progress(self.store, plan.reference)
        self.assertEqual(progress["current"], 2.0)
        self.assertTrue(progress["target_reached"])
        self.assertEqual(progress["gap"], -1.0)


if __name__ == "__main__":
    unittest.main()
