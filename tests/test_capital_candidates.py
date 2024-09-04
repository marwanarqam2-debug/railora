"""Renewal candidates: proposal, scoring, approval, deferral."""

from __future__ import annotations

from datetime import date

from railora import assets
from railora import capital_candidates as candidates
from railora import capital_scoring as scoring
from railora_fixtures import DAY, CapitalTestCase


class ProposalTest(CapitalTestCase):
    def test_defaults_from_asset_register(self) -> None:
        candidate = self.candidate()
        self.assertEqual(candidate.estimated_cost_cents, 100_000_00)
        self.assertEqual(candidate.asset_kind, "rail")
        self.assertEqual(candidate.condition_grade, "critical")
        self.assertEqual(candidate.judged_points, 160)
        presented = candidate.to_dict()
        self.assertEqual(presented["estimated_cost"], "100000.00")
        self.assertEqual(presented["payback_years_tenths"], 50)

    def test_one_live_candidate_per_asset(self) -> None:
        self.candidate()
        with self.assert_error("candidate_exists"):
            self.candidate()

    def test_target_outside_programme_refused(self) -> None:
        with self.assert_error("candidate_target_outside"):
            self.candidate(target_year=2035)

    def test_retired_asset_refused(self) -> None:
        assets.retire_asset(self.store, "sam", "SIG1")
        with self.assert_error("asset_retired"):
            self.candidate("SIG1", reason="obsolescence")


class ScoringTest(CapitalTestCase):
    def test_critical_past_life_scores_fund(self) -> None:
        candidate = self.candidate()
        score = scoring.score_candidate(self.store, candidate, date.fromisoformat(DAY))
        self.assertEqual(score["condition_points"], 100)
        self.assertEqual(score["age_points"], 100)
        self.assertGreaterEqual(int(str(score["total_points"])), 400)
        self.assertEqual(score["verdict"], "fund")
        self.assertFalse(score["partial"])

    def test_young_good_asset_scores_defer(self) -> None:
        candidate = self.candidate(
            "SIG1",
            reason="obsolescence",
            annual_benefit_cents=0,
            safety_points=0,
            reliability_points=0,
            capacity_points=0,
        )
        score = scoring.score_candidate(self.store, candidate, date.fromisoformat(DAY))
        self.assertEqual(score["condition_points"], 0)
        self.assertEqual(score["verdict"], "defer")
        self.assertTrue(score["partial"])

    def test_assessment_freezes_and_appends(self) -> None:
        candidate = self.candidate()
        first = scoring.assess_candidate(
            self.store, "sam", candidate.reference, on_date=DAY, note="round one"
        )
        second = scoring.assess_candidate(
            self.store, "pat", candidate.reference, on_date="2026-12-25"
        )
        rows = scoring.list_assessments(self.store, candidate_reference=candidate.reference)
        self.assertEqual([row.reference for row in rows], [second.reference, first.reference])
        refreshed = candidates.get_candidate(self.store, candidate.reference)
        self.assertEqual(refreshed.latest_verdict, "fund")
        self.assertEqual(refreshed.latest_total_points, second.total_points)


class ApprovalTest(CapitalTestCase):
    def test_approval_needs_assessment_and_second_person(self) -> None:
        candidate = self.candidate()
        with self.assert_error("candidate_unassessed"):
            candidates.set_candidate_status(self.store, "pat", candidate.reference, "approved")
        scoring.assess_candidate(self.store, "sam", candidate.reference, on_date=DAY)
        with self.assert_error("segregation_of_duties"):
            candidates.set_candidate_status(self.store, "sam", candidate.reference, "approved")
        approved = candidates.set_candidate_status(
            self.store, "pat", candidate.reference, "approved"
        )
        self.assertEqual(approved.status, "approved")

    def test_defer_verdict_refuses_approval(self) -> None:
        candidate = self.candidate(
            "SIG1",
            reason="obsolescence",
            annual_benefit_cents=0,
            safety_points=0,
            reliability_points=0,
            capacity_points=0,
        )
        scoring.assess_candidate(self.store, "sam", candidate.reference, on_date=DAY)
        with self.assert_error("candidate_defer_verdict"):
            candidates.set_candidate_status(self.store, "pat", candidate.reference, "approved")

    def test_completion_renews_the_asset(self) -> None:
        candidate = self.approved_candidate()
        completed = candidates.set_candidate_status(
            self.store,
            "sam",
            candidate.reference,
            "completed",
            on_date="2027-03-05",
        )
        self.assertEqual(completed.completed_on, "2027-03-05")
        asset = assets.get_asset(self.store, "RAIL1")
        self.assertEqual(asset.last_renewed_on, "2027-03-05")
        self.assertEqual(asset.condition_grade, "good")
        with self.assert_error("illegal_transition"):
            candidates.set_candidate_status(self.store, "sam", candidate.reference, "cancelled")


class DeferralTest(CapitalTestCase):
    def test_deferral_moves_year_and_records_risk(self) -> None:
        candidate = self.candidate()
        deferred = candidates.defer_candidate(
            self.store,
            "pat",
            candidate.reference,
            to_year=2028,
            on_date=DAY,
            reason="grant reprofiled",
            risk_points=45,
        )
        self.assertEqual(deferred.status, "deferred")
        self.assertEqual(deferred.target_year, 2028)
        rows = candidates.list_deferrals(self.store, candidate_reference=candidate.reference)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].risk_points, 45)
        self.assertEqual(rows[0].approved_by, "pat")

    def test_deferral_refusals(self) -> None:
        candidate = self.candidate()
        with self.assert_error("segregation_of_duties"):
            candidates.defer_candidate(
                self.store,
                "sam",
                candidate.reference,
                to_year=2028,
                on_date=DAY,
                reason="later",
                risk_points=10,
            )
        with self.assert_error("deferral_not_later"):
            candidates.defer_candidate(
                self.store,
                "pat",
                candidate.reference,
                to_year=2027,
                on_date=DAY,
                reason="same",
                risk_points=10,
            )
        with self.assert_error("candidate_target_outside"):
            candidates.defer_candidate(
                self.store,
                "pat",
                candidate.reference,
                to_year=2035,
                on_date=DAY,
                reason="much later",
                risk_points=10,
            )

    def test_detail_gathers_the_whole_candidate(self) -> None:
        candidate = self.approved_candidate()
        detail = scoring.candidate_detail(self.store, candidate.reference, on_date=DAY)
        self.assertEqual(detail["reference"], candidate.reference)
        self.assertEqual(detail["score"]["verdict"], "fund")  # type: ignore[index]
        self.assertEqual(len(detail["assessments"]), 1)  # type: ignore[arg-type]
