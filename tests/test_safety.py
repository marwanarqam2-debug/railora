"""Safety management: hazards, actions, assessments, possession gate."""

from __future__ import annotations

import sqlite3
import tempfile
import unittest
from io import StringIO
from json import loads as json_loads
from pathlib import Path

from railora import (
    incident_reviews,
    incidents,
    observability,
    possessions,
    safety,
    safety_actions,
    safety_assessments,
)
from railora.cli import main
from railora.errors import RailoraError
from railora.migrations import MIGRATIONS
from railora.possession_reports import possession_impact
from railora.store import Store
from railora.values import parse_clock
from railora_fixtures import DAY, ServiceTestCase


def _merged(defaults: dict[str, object], over: dict[str, object]) -> dict[str, object]:
    return {**defaults, **over}


class SafetyTestCase(ServiceTestCase):
    def hazard(self, **over: object) -> safety.Hazard:
        terms = _merged(
            {
                "title": "Broken rail risk",
                "category": "infrastructure",
                "scope": "section",
                "section_from": "ALP",
                "section_to": "BRK",
                "likelihood": 4,
                "severity": 5,
                "controls": "weekly inspection",
                "residual_likelihood": 2,
                "residual_severity": 5,
                "owner": "pat",
                "review_due_on": "2027-01-31",
            },
            over,
        )
        return safety.register_hazard(self.store, "sam", **terms)  # type: ignore[arg-type]

    def action(
        self, hazard: safety.Hazard, due: str = "2027-01-15", **over: object
    ) -> safety_actions.SafetyAction:
        terms = _merged(
            {
                "title": "Replace rail",
                "owner": "pat",
                "due_on": due,
                "hazard_reference": hazard.reference,
            },
            over,
        )
        return safety_actions.add_action(self.store, "sam", **terms)  # type: ignore[arg-type]

    def assessment(
        self, hazard: safety.Hazard, possession_id: int | None = None, **over: object
    ) -> safety_assessments.RiskAssessment:
        terms = _merged(
            {
                "kind": "possession" if possession_id else "service_change",
                "title": "Grinding under lookouts",
                "hazard_references": (hazard.reference,),
                "residual_likelihood": 1,
                "residual_severity": 5,
                "possession_id": possession_id,
                "controls": "lookouts and reduced speed",
            },
            over,
        )
        return safety_assessments.create_assessment(self.store, "sam", **terms)  # type: ignore[arg-type]

    def raw_action(self, **over: object) -> safety_actions.SafetyAction:
        terms = _merged({"title": "Orphan", "owner": "pat", "due_on": "2027-01-10"}, over)
        return safety_actions.add_action(self.store, "sam", **terms)  # type: ignore[arg-type]

    def network_hazard(self, **over: object) -> safety.Hazard:
        return self.hazard(scope="network", section_from=None, section_to=None, **over)

    def decide(
        self,
        assessment: safety_assessments.RiskAssessment,
        actor: str = "pat",
        decision: str = "approved",
        note: str = "",
    ) -> safety_assessments.RiskAssessment:
        return safety_assessments.decide_assessment(
            self.store, actor, assessment.reference, decision=decision, note=note
        )

    def submit(self, assessment: safety_assessments.RiskAssessment) -> None:
        safety_assessments.submit_assessment(self.store, "sam", assessment.reference)

    def approve_possession(self, possession_id: int) -> possessions.Possession:
        return possessions.transition_possession(self.store, "pat", possession_id, "approved")


class HazardRegisterTests(SafetyTestCase):
    def test_scores_bands_and_presentation(self) -> None:
        scored = self.hazard()
        self.assertEqual((scored.risk_score, scored.residual_score), (20, 10))
        presented = scored.to_dict()
        self.assertEqual((presented["risk_band"], presented["residual_band"]), ("extreme", "high"))
        self.assertEqual(presented["section"], "ALP-BRK")
        self.assertNotIn("section_id", presented)
        bands = [
            (1, "low"),
            (4, "low"),
            (5, "medium"),
            (9, "medium"),
            (10, "high"),
            (16, "high"),
            (17, "extreme"),
            (25, "extreme"),
        ]
        for score, band in bands:
            self.assertEqual(safety.risk_band(score), band)

    def test_residual_defaults_and_cannot_exceed_risk(self) -> None:
        hazard = self.network_hazard(residual_likelihood=None, residual_severity=None)
        self.assertEqual(hazard.residual_score, hazard.risk_score)
        with self.assert_error("residual_exceeds_risk"):
            self.hazard(likelihood=1, severity=2, residual_likelihood=5, residual_severity=5)

    def test_scope_location_rules(self) -> None:
        station = self.hazard(
            scope="station", station_code="ALP", section_from=None, section_to=None
        )
        self.assertEqual(station.station_code, "ALP")
        for over in (
            {"scope": "station"},
            {"scope": "network"},
            {"scope": "section", "station_code": "ALP"},
            {"scope": "section", "section_to": None},
        ):
            with self.assert_error("hazard_scope_location"):
                self.hazard(**over)
        with self.assert_error("no_section"):
            self.hazard(section_from="ALP", section_to="CRD")
        with self.assert_error("station_not_found"):
            self.hazard(scope="station", station_code="ZZZ", section_from=None, section_to=None)

    def test_validation_of_scores_category_and_dates(self) -> None:
        for over in ({"likelihood": 6}, {"category": "aliens"}, {"review_due_on": "31-01-2027"}):
            with self.assertRaises(RailoraError):
                self.hazard(**over)

    def test_list_filters_order_and_expired_review_flag(self) -> None:
        low = self.hazard(
            title="Trip hazard",
            scope="station",
            station_code="BRK",
            section_from=None,
            section_to=None,
            likelihood=2,
            severity=2,
            residual_likelihood=1,
            residual_severity=2,
            review_due_on="2026-12-01",
        )
        self.hazard()
        register = safety.list_hazards(self.store, on_date=DAY)
        self.assertEqual([e["residual_score"] for e in register], [10, 2])
        self.assertEqual([e["review_overdue"] for e in register], [False, True])
        by_station = safety.list_hazards(
            self.store, on_date=DAY, scope="station", station_code="BRK"
        )
        self.assertEqual([e["reference"] for e in by_station], [low.reference])
        self.assertEqual(
            len(safety.list_hazards(self.store, on_date=DAY, category="infrastructure")), 2
        )

    def test_mitigate_review_close_reopen(self) -> None:
        mitigated_hazard = self.hazard()
        with self.assert_error("mitigation_not_lower"):
            safety.mitigate_hazard(
                self.store,
                "sam",
                mitigated_hazard.reference,
                controls="same",
                residual_likelihood=2,
                residual_severity=5,
            )
        mitigated = safety.mitigate_hazard(
            self.store,
            "sam",
            mitigated_hazard.reference,
            controls="rail replacement",
            residual_likelihood=1,
            residual_severity=5,
        )
        self.assertEqual((mitigated.status, mitigated.residual_score), ("mitigated", 5))
        with self.assert_error("review_order"):
            safety.review_hazard(
                self.store, "sam", mitigated_hazard.reference, on_date=DAY, next_review_on=DAY
            )
        reviewed = safety.review_hazard(
            self.store, "pat", mitigated_hazard.reference, on_date=DAY, next_review_on="2027-06-30"
        )
        self.assertEqual(reviewed.last_reviewed_on, DAY)
        action = self.action(mitigated_hazard)
        with self.assert_error("hazard_open_actions"):
            safety.close_hazard(self.store, "sam", mitigated_hazard.reference)
        safety_actions.transition_action(self.store, "pat", action.reference, "done")
        self.assertEqual(
            safety.close_hazard(self.store, "sam", mitigated_hazard.reference).status, "closed"
        )
        with self.assert_error("hazard_closed"):
            safety.review_hazard(
                self.store,
                "sam",
                mitigated_hazard.reference,
                on_date=DAY,
                next_review_on="2027-06-30",
            )
        reopened = safety.reopen_hazard(
            self.store, "sam", mitigated_hazard.reference, review_due_on="2027-03-31"
        )
        self.assertEqual(reopened.status, "open")
        with self.assert_error("hazard_not_closed"):
            safety.reopen_hazard(
                self.store, "sam", mitigated_hazard.reference, review_due_on="2027-03-31"
            )
        with self.assert_error("hazard_not_found"):
            safety.get_hazard(self.store, "HZ00000000")


class SafetyActionTests(SafetyTestCase):
    def test_links_to_hazard_incident_and_review(self) -> None:
        linked_hazard = self.hazard()
        incident = self.report("track", "major", 20, "broken rail found")
        incidents.transition_incident(self.store, "sam", incident.id, "investigating")
        review = incident_reviews.open_review(self.store, "sam", incident.id)
        action = self.action(
            linked_hazard, incident_id=incident.id, review_id=review.id, title="Ultrasonic testing"
        )
        self.assertEqual((action.incident_id, action.review_id), (incident.id, review.id))
        self.assertEqual(safety.get_hazard(self.store, linked_hazard.reference).open_actions, 1)
        listed = safety_actions.list_actions(self.store, hazard_reference=linked_hazard.reference)
        self.assertEqual([i.reference for i in listed], [action.reference])
        self.assertEqual(
            len(safety_actions.list_actions(self.store, owner="pat", status="open")), 1
        )

    def test_unlinked_and_closed_links_refused(self) -> None:
        with self.assert_error("safety_action_unlinked"):
            self.raw_action()
        with self.assert_error("review_not_found"):
            self.raw_action(title="Ghost", review_id=999)
        incident = self.report("signal", "minor", 5, "signal flicker")
        incidents.transition_incident(self.store, "sam", incident.id, "resolved")
        with self.assert_error("incident_resolved"):
            self.raw_action(title="Late", incident_id=incident.id)
        closed_hazard = self.hazard()
        safety.close_hazard(self.store, "sam", closed_hazard.reference)
        with self.assert_error("hazard_closed"):
            self.action(closed_hazard)

    def test_overdue_escalation_ladder(self) -> None:
        overdue_hazard = self.hazard()
        for due in ("2026-12-20", "2026-12-10", "2026-11-01", "2027-01-01"):
            self.action(overdue_hazard, due=due, title=f"Due {due}")
        overdue = safety_actions.overdue_actions(self.store, DAY)
        self.assertEqual(
            [(e["days_overdue"], e["escalation_level"], e["escalate_to"]) for e in overdue],
            [(53, 3, "executive"), (14, 2, "manager"), (4, 1, "supervisor")],
        )
        done = safety_actions.transition_action(
            self.store, "pat", str(overdue[0]["reference"]), "done"
        )
        with self.assert_error("safety_action_closed"):
            safety_actions.transition_action(self.store, "pat", done.reference, "cancelled")
        self.assertEqual(len(safety_actions.overdue_actions(self.store, DAY)), 2)


class AssessmentTests(SafetyTestCase):
    def test_possession_gate_blocks_then_approved_assessment_clears(self) -> None:
        hazard, possession = self.hazard(), self.propose_possession()
        impact = possession_impact(self.store, possession.id)
        blocking = impact["safety_blocking_hazards"]  # type: ignore[assignment]
        self.assertEqual([h["reference"] for h in blocking], [hazard.reference])  # type: ignore[index]
        with self.assert_error("safety_hazard_blocking"):
            self.approve_possession(possession.id)
        assessment = self.assessment(hazard, possession.id)
        self.submit(assessment)
        with self.assert_error("segregation_of_duties"):
            self.decide(assessment, actor="sam")
        decided = self.decide(assessment)
        self.assertEqual(decided.to_dict()["hazards"], [hazard.reference])
        self.assertEqual(self.approve_possession(possession.id).status, "approved")

    def test_station_hazard_blocks_but_network_and_low_do_not(self) -> None:
        self.network_hazard(likelihood=5, severity=5, residual_likelihood=5, residual_severity=5)
        self.hazard(title="Minor", residual_likelihood=1, residual_severity=4)
        self.assertEqual(self.approve_possession(self.propose_possession().id).status, "approved")
        self.hazard(scope="station", station_code="BRK", section_from=None, section_to=None)
        second = possessions.propose_possession(
            self.store,
            "sam",
            "BRK",
            "CRD",
            DAY,
            start_min=parse_clock("22:00"),
            end_min=parse_clock("23:00"),
            reason="work",
        )
        with self.assert_error("safety_hazard_blocking"):
            self.approve_possession(second.id)

    def test_extreme_residual_cannot_be_approved(self) -> None:
        extreme_assessment = self.assessment(
            self.hazard(), residual_likelihood=5, residual_severity=4
        )
        self.submit(extreme_assessment)
        with self.assert_error("safety_residual_too_high"):
            self.decide(extreme_assessment)
        with self.assert_error("assessment_refusal_note_required"):
            self.decide(extreme_assessment, decision="refused")
        refused = self.decide(extreme_assessment, decision="refused", note="redesign the change")
        self.assertEqual(refused.status, "refused")
        with self.assert_error("assessment_not_submitted"):
            self.decide(extreme_assessment, decision="refused", note="again")

    def test_assessment_validation_and_listing(self) -> None:
        assessed_hazard = self.hazard()
        with self.assert_error("assessment_no_hazards"):
            self.assessment(assessed_hazard, hazard_references=())
        with self.assert_error("assessment_possession_link"):
            self.assessment(assessed_hazard, kind="possession")
        with self.assert_error("assessment_duplicate"):
            self.assessment(
                assessed_hazard,
                hazard_references=(assessed_hazard.reference, assessed_hazard.reference),
            )
        draft = self.assessment(assessed_hazard)
        with self.assert_error("assessment_not_submitted"):
            self.decide(draft)
        self.submit(draft)
        with self.assert_error("assessment_not_draft"):
            self.submit(draft)
        listed = safety_assessments.list_assessments(
            self.store, status="submitted", kind="service_change"
        )
        self.assertEqual([a.reference for a in listed], [draft.reference])
        closed = self.propose_possession()
        possessions.transition_possession(self.store, "sam", closed.id, "cancelled")
        with self.assert_error("possession_closed"):
            self.assessment(assessed_hazard, closed.id)


class PerformanceReportTests(SafetyTestCase):
    def test_report_bands_overdue_and_incident_rate(self) -> None:
        hazard = self.hazard(review_due_on="2026-12-01")
        self.network_hazard(
            title="Extreme", likelihood=5, severity=5, residual_likelihood=5, residual_severity=4
        )
        self.action(hazard, due="2026-11-01", title="Old")
        self.report("track", "major", 15, "rail defect")
        report = safety_assessments.performance_report(self.store, DAY, DAY, on_date=DAY)
        self.assertEqual(report["open_hazards"], 2)
        self.assertEqual(
            report["hazards_by_residual_band"], {"low": 0, "medium": 0, "high": 1, "extreme": 1}
        )
        self.assertEqual(report["hazards_review_overdue"], 1)
        self.assertEqual(report["overdue_by_escalation"], {"executive": 1})
        self.assertEqual(report["service_km"], 30.4)  # IC1: 18.4 + 12 km of sections
        self.assertEqual(report["incidents_per_100k_service_km"], round(100000 / 30.4, 3))
        self.assertTrue(report["partial"])

    def test_report_without_services_has_no_rate(self) -> None:
        report = safety_assessments.performance_report(
            self.store, "2027-02-01", "2027-02-28", on_date="2027-02-28"
        )
        self.assertEqual(report["service_km"], 0.0)
        self.assertIsNone(report["incidents_per_100k_service_km"])
        self.assertFalse(report["partial"])

    def test_health_and_metrics_carry_safety(self) -> None:
        stale_hazard = self.hazard(review_due_on="2026-12-01")
        self.action(stale_hazard, due="2026-12-01", title="Old")
        warnings = observability.health(self.store, on_date=DAY)["warnings"]
        self.assertEqual(warnings["overdue_safety_actions"], 1)  # type: ignore[index]
        self.assertEqual(warnings["hazards_review_overdue"], 1)  # type: ignore[index]
        self.assertEqual(warnings["high_residual_hazards"], 1)  # type: ignore[index]
        metrics = observability.metrics_text(self.store)
        self.assertIn('railora_safety_hazards_by_status{status="open"} 1', metrics)
        self.assertIn('railora_safety_actions_by_status{status="open"} 1', metrics)


class SafetyCliTests(SafetyTestCase):
    def run_cli(self, *argv: str) -> tuple[int, object]:
        out = StringIO()
        code = main(["--db", str(Path(self.tmp.name) / "network.db"), "--json", *argv], out=out)
        text = out.getvalue().strip()
        return code, json_loads(text) if text else None

    def cli_ok(self, *argv: str) -> object:
        code, payload = self.run_cli(*argv)
        self.assertEqual(code, 0, argv)
        return payload

    def test_cli_round_trip(self) -> None:
        hazard = self.cli_ok(
            "--actor",
            "sam",
            "safety",
            "hazard-add",
            "--title",
            "Broken rail",
            "--category",
            "infrastructure",
            "--scope",
            "section",
            "--section-from",
            "ALP",
            "--section-to",
            "BRK",
            "--likelihood",
            "4",
            "--severity",
            "5",
            "--residual-likelihood",
            "2",
            "--residual-severity",
            "5",
            "--owner",
            "pat",
            "--review-due",
            "2027-01-31",
        )
        reference = hazard["reference"]  # type: ignore[index]
        self.cli_ok(
            "--actor",
            "sam",
            "safety",
            "action-add",
            "--title",
            "Inspect",
            "--owner",
            "pat",
            "--due",
            "2026-12-01",
            "--hazard",
            reference,
        )
        code, overdue = self.run_cli("safety", "overdue", "--on", DAY)
        self.assertEqual((code, len(overdue)), (0, 1))  # type: ignore[arg-type]
        assessment = self.cli_ok(
            "--actor",
            "sam",
            "safety",
            "assessment-create",
            "--kind",
            "service_change",
            "--title",
            "New timetable",
            "--hazard",
            reference,
            "--residual-likelihood",
            "1",
            "--residual-severity",
            "5",
        )
        assessed = assessment["reference"]  # type: ignore[index]
        self.assertEqual(
            self.run_cli("--actor", "sam", "safety", "assessment-submit", assessed)[0], 0
        )
        code, decided = self.run_cli(
            "--actor", "pat", "safety", "assessment-decide", assessed, "--decision", "approved"
        )
        self.assertEqual((code, decided["status"]), (0, "approved"))  # type: ignore[index]
        code, report = self.run_cli("safety", "report", "--from", DAY, "--to", DAY, "--on", DAY)
        self.assertEqual((code, report["open_hazards"]), (1, 1))  # type: ignore[index]
        code, listing = self.run_cli("safety", "hazard-list", "--on", DAY)
        self.assertEqual((code, listing[0]["reference"]), (0, reference))  # type: ignore[index]


class SafetyMigrationTests(unittest.TestCase):
    def test_schema_41_upgrade_from_40(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "old.db"
            connection = sqlite3.connect(path)
            connection.execute("PRAGMA foreign_keys = ON")
            for version, statements in MIGRATIONS:
                if version > 40:
                    break
                for statement in statements:
                    connection.execute(statement)
                connection.execute(f"PRAGMA user_version = {version}")
            connection.commit()
            connection.close()
            store = Store(path)
            self.assertEqual(store.schema_version, len(MIGRATIONS))
            tables = {
                row["name"]
                for row in store.fetchall("SELECT name FROM sqlite_master WHERE type = 'table'")
            }
            self.assertTrue(
                {
                    "safety_hazards",
                    "safety_actions",
                    "safety_assessments",
                    "safety_assessment_hazards",
                }
                <= tables
            )
            store.close()


if __name__ == "__main__":
    unittest.main()
