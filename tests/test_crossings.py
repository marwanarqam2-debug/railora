"""Level crossings: register, events, risk, proposals, reports."""

from __future__ import annotations

import unittest
from datetime import date

from railora import assets, crossings, incidents, observability
from railora import crossing_events as events
from railora import crossing_proposals as proposals
from railora import crossing_reports as reports
from railora import crossing_risk as risk
from railora.values import parse_clock
from railora_fixtures import DAY, ServiceTestCase


class CrossingTestCase(ServiceTestCase):
    def add_crossing(
        self, code: str = "LC1", **overrides: object
    ) -> crossings.LevelCrossing:
        crossing_options: dict[str, object] = {
            "name": f"Crossing {code}",
            "section_from": "ALP",
            "section_to": "BRK",
            "position_m": 3000,
            "installed_on": "2020-01-01",
            "kind": "active",
            "lights": True,
            "bells": True,
            "road_name": "Mill Lane",
            "road_speed_kmh": 50,
            "sight_distance_m": 150,
            "trains_per_day": 40,
            "road_vehicles_per_day": 2000,
            **overrides,
        }
        return crossings.register_crossing(self.store, "sam", code, **crossing_options)  # type: ignore[arg-type]

    def add_passive(
        self, code: str = "LC2", **overrides: object
    ) -> crossings.LevelCrossing:
        passive: dict[str, object] = {
            "kind": "passive",
            "lights": False,
            "bells": False,
            "position_m": 9000,
            "trains_per_day": 6,
            "road_vehicles_per_day": 120,
            "sight_distance_m": 320,
            **overrides,
        }
        return self.add_crossing(code, **passive)

    def record(self, code: str = "LC1", **overrides: object) -> events.CrossingEvent:
        event_options: dict[str, object] = {
            "kind": "misuse",
            "severity": "minor",
            "occurred_on": DAY,
            "occurred_min": parse_clock("08:00"),
            "description": "car zigzagged around the lights",
            **overrides,
        }
        return events.record_event(self.store, "sam", code, **event_options)  # type: ignore[arg-type]


class RegisterTests(CrossingTestCase):
    def test_register_derives_protection_exposure_and_sighting(self) -> None:
        crossing = self.add_crossing()
        self.assertEqual(crossing.protection, "lights_and_bells")
        self.assertEqual(crossing.traffic_moment, 80000)
        # 120 km/h for nine seconds is 300m; only 150m is available.
        self.assertEqual(crossing.sighting_shortfall_m, 150)
        payload = crossing.to_dict()
        self.assertEqual(payload["section"], "ALP-BRK")
        self.assertEqual(payload["required_sight_distance_m"], 300)
        self.assertEqual(payload["next_inspection_due_on"], "2020-01-31")
        self.assertNotIn("section_id", payload)

    def test_passive_defaults_and_protection_word(self) -> None:
        passive = self.add_passive()
        self.assertEqual(passive.protection, "passive")
        self.assertEqual(passive.inspection_interval_days, 90)
        self.assertEqual(passive.sighting_shortfall_m, 0)
        dated = passive.dated_dict(date(2026, 12, 24))
        self.assertTrue(dated["inspection_overdue"])

    def test_passive_with_kit_refused(self) -> None:
        with self.assert_error("crossing_passive_kit"):
            self.add_passive(lights=True)

    def test_active_without_warning_refused(self) -> None:
        with self.assert_error("crossing_active_warning"):
            self.add_crossing(lights=False, bells=False, barriers=True)

    def test_position_past_section_and_clash_refused(self) -> None:
        with self.assert_error("crossing_position"):
            self.add_crossing(position_m=18401)
        self.add_crossing()
        with self.assert_error("crossing_position_taken"):
            self.add_crossing("LC9")
        with self.assert_error("crossing_exists"):
            self.add_crossing(position_m=4000)

    def test_list_filters_and_exposure_order(self) -> None:
        self.add_passive()
        self.add_crossing()
        listed = crossings.list_crossings(self.store)
        self.assertEqual([entry.code for entry in listed], ["LC1", "LC2"])
        passive = crossings.list_crossings(self.store, crossing_kind="passive")
        self.assertEqual([entry.code for entry in passive], ["LC2"])
        on_section = crossings.list_crossings(
            self.store, section_from="BRK", section_to="CRD"
        )
        self.assertEqual(on_section, [])

    def test_asset_link_rules_and_inspection_clock(self) -> None:
        assets.register_asset(
            self.store,
            "sam",
            "XKIT1",
            kind="level_crossing",
            name="Mill kit",
            section_from="ALP",
            section_to="BRK",
            installed_on="2019-06-01",
        )
        assets.register_asset(
            self.store,
            "sam",
            "RAIL1",
            kind="rail",
            name="Rail",
            section_from="ALP",
            section_to="BRK",
            installed_on="2019-06-01",
        )
        with self.assert_error("crossing_asset_kind"):
            self.add_crossing(asset_code="RAIL1")
        crossing = self.add_crossing(asset_code="XKIT1")
        self.assertEqual(crossing.asset_code, "XKIT1")
        with self.assert_error("crossing_asset_linked"):
            self.add_crossing("LC9", position_m=4000, asset_code="XKIT1")
        result = crossings.inspect_crossing(
            self.store,
            "sam",
            "LC1",
            examined_on=DAY,
            examiner_name="jo",
            grade="fair",
            finding_severity="minor",
            notes="bell quiet",
        )
        self.assertIsNotNone(result["inspection"])
        refreshed = crossings.get_crossing(self.store, "LC1")
        self.assertEqual(refreshed.asset_last_inspected_on, DAY)
        self.assertEqual(refreshed.next_inspection_due_on.isoformat(), "2027-01-23")

    def test_unlinked_inspection_and_backdating(self) -> None:
        self.add_crossing()
        result = crossings.inspect_crossing(
            self.store, "sam", "LC1", examined_on=DAY, examiner_name="jo"
        )
        self.assertIsNone(result["inspection"])
        with self.assert_error("inspection_backdated"):
            crossings.inspect_crossing(
                self.store, "sam", "LC1", examined_on="2026-12-01", examiner_name="jo"
            )
        with self.assert_error("inspection_before_install"):
            crossings.inspect_crossing(
                self.store, "sam", "LC1", examined_on="2019-01-01", examiner_name="jo"
            )

    def test_degrade_restore_close_state_machine(self) -> None:
        self.add_crossing()
        self.add_passive()
        with self.assert_error("crossing_passive_degrade"):
            crossings.degrade_crossing(self.store, "sam", "LC2", reason="signs faded")
        degraded = crossings.degrade_crossing(
            self.store, "sam", "LC1", reason="lights intermittent"
        )
        self.assertEqual(degraded.status, "degraded")
        with self.assert_error("crossing_degraded"):
            crossings.degrade_crossing(self.store, "sam", "LC1", reason="again")
        restored = crossings.restore_crossing(self.store, "sam", "LC1")
        self.assertEqual(restored.status, "active")
        with self.assert_error("crossing_not_degraded"):
            crossings.restore_crossing(self.store, "sam", "LC1")
        event = self.record()
        with self.assert_error("crossing_open_events"):
            crossings.close_crossing(self.store, "sam", "LC1", reason="road diverted")
        events.clear_event(
            self.store,
            "sam",
            event.reference,
            cleared_on=DAY,
            cleared_min=parse_clock("09:00"),
            note="driver traced",
        )
        closed = crossings.close_crossing(
            self.store, "sam", "LC1", reason="road diverted"
        )
        self.assertEqual(closed.status, "closed")
        with self.assert_error("crossing_closed"):
            crossings.inspect_crossing(
                self.store, "sam", "LC1", examined_on=DAY, examiner_name="jo"
            )


class EventTests(CrossingTestCase):
    def test_severity_floors(self) -> None:
        self.add_crossing()
        with self.assert_error("crossing_event_severity"):
            self.record(kind="collision", severity="major")
        with self.assert_error("crossing_event_severity"):
            self.record(kind="near_miss", severity="minor")
        collision = self.record(kind="collision", severity="critical")
        self.assertEqual(collision.severity, "critical")

    def test_kit_failure_needs_kit_and_degraded_working(self) -> None:
        self.add_crossing()
        with self.assert_error("crossing_kit_absent"):
            self.record(
                kind="barrier_failure",
                severity="major",
                degraded_working="attendant posted",
            )
        with self.assert_error("crossing_degraded_working"):
            self.record(kind="light_failure", severity="major")
        failure = self.record(
            kind="light_failure",
            severity="major",
            degraded_working="attendant posted, trains cautioned",
        )
        self.assertEqual(crossings.get_crossing(self.store, "LC1").status, "degraded")
        with self.assert_error("crossing_kit_open"):
            crossings.restore_crossing(self.store, "sam", "LC1")
        cleared = events.clear_event(
            self.store,
            "sam",
            failure.reference,
            cleared_on=DAY,
            cleared_min=parse_clock("11:30"),
            note="lamp replaced",
        )
        self.assertEqual(cleared.to_dict()["open_minutes"], 210)
        restored = crossings.restore_crossing(self.store, "sam", "LC1")
        self.assertEqual(restored.status, "active")
        with self.assert_error("crossing_event_cleared"):
            events.clear_event(
                self.store,
                "sam",
                failure.reference,
                cleared_on=DAY,
                cleared_min=parse_clock("12:00"),
            )

    def test_clear_before_occurrence_refused(self) -> None:
        self.add_crossing()
        event = self.record()
        with self.assert_error("crossing_event_clearance_time"):
            events.clear_event(
                self.store,
                "sam",
                event.reference,
                cleared_on=DAY,
                cleared_min=parse_clock("07:00"),
            )

    def test_incident_linkage_and_history(self) -> None:
        self.add_crossing()
        incident = incidents.report_incident(
            self.store,
            "sam",
            "IC1",
            DAY,
            category="other",
            severity="major",
            delay_min=25,
            description="near miss at Mill Lane",
        )
        self.record(kind="near_miss", severity="major", incident_id=incident.id)
        self.record()
        history = events.crossing_history(self.store, "LC1")
        self.assertEqual(history["open_events"], 2)
        self.assertEqual(history["near_misses"], 1)
        self.assertEqual(history["misuse_events"], 1)
        listed = events.list_events(
            self.store, event_status="open", event_kind="near_miss"
        )
        self.assertEqual(len(listed), 1)
        self.assertEqual(listed[0].incident_id, incident.id)


class RiskTests(CrossingTestCase):
    def test_score_components_are_named_and_banded(self) -> None:
        scored = risk.score_crossing(
            trains_per_day=40,
            road_vehicles_per_day=2000,
            sight_distance_m=150,
            train_speed_kmh=120,
            road_speed_kmh=50,
            protection="lights_and_bells",
            misuse_events=1,
        )
        components = scored["components"]
        self.assertIsInstance(components, dict)
        self.assertEqual(components["exposure"], 34)  # type: ignore[index]
        self.assertEqual(components["sighting"], 13)  # type: ignore[index]
        self.assertEqual(scored["risk_band"], "high")
        quiet = risk.score_crossing(
            trains_per_day=2,
            road_vehicles_per_day=20,
            sight_distance_m=400,
            train_speed_kmh=60,
            road_speed_kmh=30,
            protection="barriers",
        )
        self.assertEqual(quiet["risk_band"], "low")
        self.assertEqual(risk.risk_band(24), "low")
        self.assertEqual(risk.risk_band(75), "intolerable")

    def test_assessment_defaults_history_and_review_clock(self) -> None:
        self.add_crossing()
        self.record()
        assessment = risk.assess_crossing(
            self.store,
            "sam",
            "LC1",
            assessed_on=DAY,
            assessor="jo",
            recommendation="fit barriers",
        )
        self.assertEqual(assessment.risk_band, "high")
        self.assertEqual(assessment.train_speed_kmh, 120)
        self.assertEqual(assessment.next_review_on, "2027-03-24")
        latest = crossings.get_crossing(self.store, "LC1")
        self.assertEqual(latest.latest_risk_band, "high")
        self.assertEqual(latest.latest_risk_score, assessment.risk_score)

    def test_high_band_needs_recommendation(self) -> None:
        self.add_crossing()
        with self.assert_error("assessment_recommendation"):
            risk.assess_crossing(
                self.store, "sam", "LC1", assessed_on=DAY, assessor="jo"
            )

    def test_preview_what_if(self) -> None:
        self.add_crossing()
        preview = risk.preview_assessment(
            self.store, "LC1", protection="barriers", sight_distance_m=400
        )
        self.assertEqual(preview["risk_band"], "medium")
        self.assertEqual(preview["sighting_shortfall_m"], 0)
        self.assertEqual(risk.list_assessments(self.store), [])


class ProposalTests(CrossingTestCase):
    def propose(
        self, code: str = "LC1", **overrides: object
    ) -> proposals.CrossingProposal:
        proposal_options: dict[str, object] = {
            "kind": "upgrade",
            "title": "Fit barriers at Mill Lane",
            "cost_cents": 50_000_000,
            "annual_benefit_cents": 8_000_000,
            "proposed_on": DAY,
            **overrides,
        }
        return proposals.propose_crossing_change(
            self.store,
            "sam",
            code,
            **proposal_options,  # type: ignore[arg-type]
        )

    def test_cost_benefit_derived(self) -> None:
        self.add_crossing()
        proposal = self.propose()
        self.assertEqual(proposal.payback_years, 6.25)
        self.assertEqual(proposal.benefit_cost_ratio_10y, 1.6)
        payload = proposal.to_dict()
        self.assertEqual(payload["cost"], "500000.00")
        self.assertTrue(payload["pays_back_within_10y"])
        with self.assert_error("crossing_proposal_live"):
            self.propose()

    def test_second_person_decides_and_upgrade_applies(self) -> None:
        self.add_crossing()
        proposal = self.propose()
        with self.assert_error("segregation_of_duties"):
            proposals.decide_proposal(
                self.store,
                "sam",
                proposal.reference,
                decision="approved",
                decided_on=DAY,
            )
        with self.assert_error("crossing_proposal_not_approved"):
            proposals.complete_proposal(
                self.store, "sam", proposal.reference, barriers=True
            )
        proposals.decide_proposal(
            self.store,
            "jo",
            proposal.reference,
            decision="approved",
            decided_on=DAY,
            note="funded",
        )
        with self.assert_error("crossing_upgrade_kit"):
            proposals.complete_proposal(self.store, "sam", proposal.reference)
        completed = proposals.complete_proposal(
            self.store, "sam", proposal.reference, barriers=True
        )
        self.assertEqual(completed.status, "completed")
        self.assertEqual(
            crossings.get_crossing(self.store, "LC1").protection, "barriers"
        )

    def test_closure_proposal_closes_crossing(self) -> None:
        self.add_passive()
        proposal = self.propose(
            "LC2",
            kind="closure",
            title="Close farm crossing",
            cost_cents=2_000_000,
            annual_benefit_cents=500_000,
        )
        proposals.decide_proposal(
            self.store, "jo", proposal.reference, decision="approved", decided_on=DAY
        )
        proposals.complete_proposal(self.store, "sam", proposal.reference)
        self.assertEqual(crossings.get_crossing(self.store, "LC2").status, "closed")

    def test_rejected_proposal_is_history(self) -> None:
        self.add_crossing()
        proposal = self.propose(kind="bridge", title="Bridge over Mill Lane")
        rejected = proposals.decide_proposal(
            self.store,
            "jo",
            proposal.reference,
            decision="rejected",
            decided_on=DAY,
            note="too dear",
        )
        self.assertEqual(rejected.status, "rejected")
        listed = proposals.list_proposals(self.store, proposal_status="rejected")
        self.assertEqual(len(listed), 1)


class ReportTests(CrossingTestCase):
    def test_range_report_plan_and_register(self) -> None:
        self.add_crossing()
        self.add_passive()
        failure = self.record(
            kind="light_failure",
            severity="major",
            degraded_working="attendant posted",
        )
        events.clear_event(
            self.store,
            "sam",
            failure.reference,
            cleared_on=DAY,
            cleared_min=parse_clock("10:00"),
        )
        self.record(kind="near_miss", severity="major")
        risk.assess_crossing(
            self.store,
            "pat",
            "LC1",
            assessed_on=DAY,
            assessor="sam",
            recommendation="barriers and hedge clearance",
        )
        report = reports.crossing_report(self.store, "2026-12-01", "2026-12-31")
        self.assertEqual(report["crossings"], 2)
        self.assertEqual(report["total_events"], 2)
        self.assertEqual(report["kit_failure_minutes_cleared"], 120)
        self.assertEqual(report["passive_live"], 1)
        plan = reports.inspection_plan(self.store, DAY, horizon_days=30)
        self.assertEqual(plan["overdue_inspections"], 2)
        register = reports.risk_register(self.store, DAY)
        self.assertEqual(register["unassessed"], ["LC2"])
        self.assertEqual(register["high_or_worse"], ["LC1"])
        self.assertEqual(register["bands"], {"high": 1, "unassessed": 1})

    def test_health_and_metrics_name_crossings(self) -> None:
        self.add_crossing()
        self.record(kind="collision", severity="critical")
        health = observability.health(self.store, on_date=DAY)
        warnings = health["warnings"]
        self.assertIsInstance(warnings, dict)
        self.assertEqual(warnings["open_critical_crossing_events"], 1)  # type: ignore[index]
        self.assertEqual(warnings["unassessed_crossings"], 1)  # type: ignore[index]
        self.assertEqual(warnings["overdue_crossing_inspections"], 1)  # type: ignore[index]
        metrics = observability.metrics_text(self.store)
        self.assertIn('railora_crossings_by_status{status="active"} 1', metrics)
        self.assertIn('railora_crossing_events_by_status{status="open"} 1', metrics)


if __name__ == "__main__":
    unittest.main()
