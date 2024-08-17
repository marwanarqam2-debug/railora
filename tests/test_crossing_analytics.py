"""Crossing analytics and cross-register audit."""

from __future__ import annotations

import unittest

from railora import crossing_analytics as analytics
from railora import crossing_audit as audit_module
from railora import crossing_events as events
from railora import crossing_proposals as proposals
from railora import crossing_risk as risk
from railora import crossings, lineside
from railora.values import parse_clock
from railora_fixtures import DAY
from test_crossings import CrossingTestCase


class AnalyticsTests(CrossingTestCase):
    def seed_events(self) -> None:
        self.add_crossing()
        self.record()
        self.record(
            kind="near_miss", severity="major", occurred_min=parse_clock("17:30")
        )
        failure = self.record(
            kind="light_failure", severity="major", degraded_working="attendant posted"
        )
        events.clear_event(
            self.store,
            "sam",
            failure.reference,
            cleared_on=DAY,
            cleared_min=parse_clock("10:00"),
        )
        lineside.report_trespass(
            self.store,
            "sam",
            "ALP",
            "BRK",
            position_m=3100,
            kind="trespass",
            reported_on=DAY,
            reported_min=parse_clock("07:45"),
            description="shortcut",
            crossing_code="LC1",
        )

    def test_monthly_trend_joins_events_and_trespass(self) -> None:
        self.seed_events()
        trend = analytics.monthly_trend(self.store, "2026-12-01", "2026-12-31")
        months = trend["months"]
        self.assertIsInstance(months, list)
        self.assertEqual(months[0]["month"], "2026-12")  # type: ignore[index]
        self.assertEqual(months[0]["events"], 3)  # type: ignore[index]
        self.assertEqual(months[0]["kit_failures"], 1)  # type: ignore[index]
        self.assertEqual(months[0]["trespass_reports"], 1)  # type: ignore[index]

    def test_misuse_profile_by_crossing_and_hour(self) -> None:
        self.seed_events()
        profile = analytics.misuse_profile(self.store, "2026-12-01", "2026-12-31")
        self.assertEqual(profile["total_misuse"], 1)
        rows = profile["by_crossing"]
        self.assertIsInstance(rows, list)
        self.assertEqual(rows[0]["protection"], "lights_and_bells")  # type: ignore[index]
        self.assertEqual(rows[0]["near_misses"], 1)  # type: ignore[index]
        self.assertIn(profile["peak_hour"], (8, 17))

    def test_kit_reliability_restoration_mean(self) -> None:
        self.seed_events()
        reliability = analytics.kit_reliability(self.store, "2026-12-01", "2026-12-31")
        self.assertEqual(reliability["total_failures"], 1)
        rows = reliability["by_crossing"]
        self.assertTrue(isinstance(rows, list))
        self.assertEqual(rows[0]["light_failures"], 1)  # type: ignore[index]
        self.assertEqual(rows[0]["mean_restore_minutes"], 120.0)  # type: ignore[index]

    def test_proposal_pipeline_values_queue(self) -> None:
        self.add_crossing()
        proposals.propose_crossing_change(
            self.store,
            "sam",
            "LC1",
            kind="upgrade",
            title="Barriers",
            cost_cents=50_000_000,
            annual_benefit_cents=8_000_000,
            proposed_on="2026-11-24",
        )
        pipeline = analytics.proposal_pipeline(self.store, DAY)
        self.assertEqual(pipeline["live_cost_cents"], 50_000_000)
        self.assertEqual(pipeline["longest_waiting_days"], 30)
        live = pipeline["live"]
        self.assertIsInstance(live, list)
        self.assertEqual(live[0]["payback_years"], 6.25)  # type: ignore[index]

    def test_band_movement_tracks_improvement(self) -> None:
        self.add_crossing()
        risk.assess_crossing(
            self.store,
            "pat",
            "LC1",
            assessed_on="2026-06-01",
            assessor="jo",
            recommendation="fit barriers and clear hedge",
        )
        risk.assess_crossing(
            self.store,
            "sam",
            "LC1",
            assessed_on=DAY,
            assessor="jo",
            sight_distance_m=400,
            recommendation="barriers fitted, keep watching",
        )
        movement = analytics.band_movement(self.store)
        self.assertEqual(movement["improved"], 1)
        rows = movement["crossings"]
        self.assertEqual(type(rows), list)
        self.assertLess(rows[0]["score_change"], 0)  # type: ignore[index]

    def test_remedial_ageing_buckets(self) -> None:
        lineside.record_inspection(
            self.store,
            "sam",
            "ALP",
            "BRK",
            inspection_kind="fencing",
            from_m=100,
            to_m=900,
            condition_grade="critical",
            inspected_on="2026-08-01",
            inspector="jo",
            defects="fence down",
        )
        lineside.record_inspection(
            self.store,
            "sam",
            "ALP",
            "BRK",
            inspection_kind="boundary",
            from_m=1000,
            to_m=1800,
            condition_grade="fair",
            inspected_on=DAY,
            inspector="jo",
            defects="marker posts leaning",
        )
        ageing = analytics.remedial_ageing(self.store, DAY)
        self.assertEqual(ageing["open_items"], 2)
        self.assertEqual(ageing["overdue_beyond_90"], 1)


class AuditTests(CrossingTestCase):
    def rules(self, on_date: str = DAY) -> list[str]:
        answer = audit_module.crossing_audit(self.store, on_date)
        findings = answer["findings"]
        self.assertIsInstance(findings, list)
        return [str(f["rule"]) for f in findings]  # type: ignore[index]

    def test_clean_register_has_no_findings(self) -> None:
        self.add_passive()
        risk.assess_crossing(self.store, "sam", "LC2", assessed_on=DAY, assessor="jo")
        answer = audit_module.crossing_audit(self.store, DAY)
        self.assertTrue(answer["clean"])
        self.assertEqual(answer["finding_count"], 0)

    def test_unassessed_busy_and_high_risk_without_proposal(self) -> None:
        self.add_crossing()
        self.assertIn("unassessed_busy_crossing", self.rules())
        risk.assess_crossing(
            self.store,
            "sam",
            "LC1",
            assessed_on=DAY,
            assessor="jo",
            recommendation="fit barriers",
        )
        found = self.rules()
        self.assertIn("high_risk_without_live_proposal", found)
        self.assertNotIn("unassessed_busy_crossing", found)
        proposals.propose_crossing_change(
            self.store,
            "jo",
            "LC1",
            kind="upgrade",
            title="Barrier machines",
            cost_cents=51_000_000,
            annual_benefit_cents=8_200_000,
            proposed_on=DAY,
        )
        self.assertNotIn("high_risk_without_live_proposal", self.rules())

    def test_degraded_without_failure_and_stale_critical(self) -> None:
        self.add_crossing()
        crossings.degrade_crossing(
            self.store, "sam", "LC1", reason="lights intermittent"
        )
        self.record(kind="collision", severity="critical", occurred_on="2026-11-01")
        found = self.rules()
        self.assertIn("degraded_without_open_kit_failure", found)
        self.assertIn("critical_event_open_over_30_days", found)

    def test_obstructed_sighting_overdue_is_critical(self) -> None:
        self.add_crossing()
        lineside.record_inspection(
            self.store,
            "sam",
            "ALP",
            "BRK",
            inspection_kind="vegetation",
            from_m=2800,
            to_m=3400,
            condition_grade="critical",
            inspected_on="2026-12-01",
            inspector="jo",
            defects="hedge across sighting",
            vegetation_height_cm=260,
            crossing_code="LC1",
            sighting_obstructed=True,
        )
        answer = audit_module.crossing_audit(self.store, DAY)
        self.assertGreaterEqual(int(str(answer["critical"])), 1)
        self.assertIn("obstructed_sighting_remedial_overdue", self.rules())

    def test_cli_analytics_and_audit_leaves(self) -> None:
        self.add_crossing()
        code, trend = self.run_cli(
            "crossing-analytics",
            "monthly-trend",
            "--from",
            "2026-12-01",
            "--to",
            "2026-12-31",
        )
        self.assertEqual(code, 0)
        self.assertEqual(trend["months"], [])  # type: ignore[index]
        code, answer = self.run_cli("crossing-analytics", "audit", "--on", DAY)
        self.assertEqual(code, 0)
        self.assertFalse(answer["clean"])  # type: ignore[index]


if __name__ == "__main__":
    unittest.main()
