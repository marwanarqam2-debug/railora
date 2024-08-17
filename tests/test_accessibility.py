"""Accessibility profiles, audits, outages, journeys, SLA and compliance."""

from __future__ import annotations

import io
import json
import tempfile
from pathlib import Path
from typing import Any

from railora import (
    accessibility,
    accessibility_outages,
    accessibility_reports,
    assistance,
    assistance_reports,
    facilities,
    observability,
)
from railora.cli import main
from railora.values import parse_clock
from railora_fixtures import DAY, TicketingTestCase


class AccessibilityTests(TicketingTestCase):
    seats = 10

    def profile(self, station: str = "ALP", route: str = "full", **kw: Any) -> Any:
        options: dict[str, Any] = {
            "tactile_paving": True,
            "hearing_loops": True,
            "accessible_toilets": True,
            "staffed_from_min": parse_clock("06:00"),
            "staffed_to_min": parse_clock("22:00"),
        }
        options.update(kw)
        return accessibility.set_profile(
            self.store, "sam", station, step_free_route=route, **options
        )

    def lift(
        self, station: str = "ALP", code: str = "LIFT1", kind: str = "lift"
    ) -> Any:
        return facilities.add_facility(
            self.store, "sam", station, code, kind=kind, name=f"{kind} {code}"
        )

    def audit(self, station: str = "ALP", **kw: Any) -> Any:
        options: dict[str, Any] = {
            "audited_on": "2026-12-01",
            "auditor": "Inspector",
            "outcome": "pass",
            "score": 92,
        }
        options.update(kw)
        return accessibility.record_audit(self.store, "sam", station, **options)

    def book_assistance(self, requested_on: str = "2026-12-20") -> Any:
        return assistance.request_assistance(
            self.store,
            "sam",
            self.sell().reference,
            "ramp",
            passenger_name="Mina Member",
            from_station="ALP",
            to_station="CRD",
            requested_on=requested_on,
        )

    def outage(self, code: str = "LIFT1", station: str = "ALP", **kw: Any) -> Any:
        options: dict[str, Any] = {"cause": "fault", "started_on": DAY}
        options.update(kw)
        return accessibility_outages.open_outage(
            self.store, "sam", station, code, **options
        )

    def make_step_free(self, station: str) -> None:
        self.profile(station)
        self.lift(station)
        self.audit(station)

    def test_profile_upsert_hours_and_verdict(self) -> None:
        created = self.profile(assistance_point="Concourse desk")
        self.assertEqual(created.to_dict()["staffed_from"], "06:00")
        updated = self.profile(route="partial", tactile_paving=False)
        self.assertEqual(updated.step_free_route, "partial")
        self.assertFalse(updated.tactile_paving)
        with self.assert_error("facility_hours_incomplete"):
            self.profile(staffed_to_min=None)
        with self.assert_error("facility_hours_reversed"):
            self.profile(
                staffed_from_min=parse_clock("22:00"),
                staffed_to_min=parse_clock("06:00"),
            )
        view = accessibility_reports.station_profile(self.store, "ALP", on_date=DAY)
        self.assertEqual(view["profile"]["step_free_route"], "partial")  # type: ignore[index]
        self.assertFalse(view["step_free_now"])
        self.assertTrue(any("partial" in w for w in view["warnings"]))  # type: ignore[union-attr]
        self.assertTrue(any("audit is none" in w for w in view["warnings"]))  # type: ignore[union-attr]
        bare = accessibility_reports.station_profile(self.store, "BRK", on_date=DAY)
        self.assertTrue(bare["partial"])
        self.assertIn("BRK is not advertised step-free", bare["blockers"])  # type: ignore[operator]

    def test_audit_score_bands_supersede_and_expiry(self) -> None:
        with self.assert_error("audit_score_outcome_mismatch"):
            self.audit(score=40)
        first = self.audit(validity_days=30)
        self.assertEqual(first.expires_on, "2026-12-31")
        with self.assert_error("audit_before_latest"):
            self.audit(audited_on="2026-11-01")
        second = self.audit(audited_on="2026-12-10", outcome="conditional", score=65)
        self.assertEqual(
            accessibility.get_audit(self.store, first.reference).status, "superseded"
        )
        active = accessibility.list_audits(
            self.store, station_code="ALP", status="active"
        )
        self.assertEqual([a.reference for a in active], [second.reference])
        due = accessibility.audits_due(self.store, "2027-12-20", within_days=90)
        self.assertEqual(due["expired"], 1)
        self.assertTrue(due["partial"])
        view = accessibility_reports.station_profile(
            self.store, "ALP", on_date="2027-12-20"
        )
        self.assertEqual(view["audit_state"], "expired")
        failed = self.audit(
            "BRK", outcome="fail", score=20, findings="Lift shaft flooded"
        )
        self.assertEqual(failed.outcome, "fail")
        verdict = accessibility_reports.station_profile(self.store, "BRK", on_date=DAY)
        self.assertTrue(any("audit failed" in b for b in verdict["blockers"]))  # type: ignore[union-attr]

    def test_outage_lifecycle_flags_bookings_and_reopens(self) -> None:
        self.make_step_free("ALP")
        booking = self.book_assistance()
        with self.assert_error("step_free_access_removed"):
            self.outage(cause="planned")
        self.lift("ALP", "CAFE1", kind="cafe")
        with self.assert_error("outage_kind_not_accessibility"):
            self.outage("CAFE1")
        with self.assert_error("outage_restore_before_start"):
            self.outage(expected_restore_on="2026-12-20")
        outage = self.outage(expected_restore_on="2026-12-27", note="Motor burnt out")
        self.assertEqual(outage["affected_count"], 1)
        self.assertEqual(outage["affected_bookings"][0]["reference"], booking.reference)  # type: ignore[index]
        self.assertTrue(outage["partial"])
        self.assertEqual(
            facilities.get_facility(self.store, "ALP", "LIFT1").status, "maintenance"
        )
        view = accessibility_reports.station_profile(self.store, "ALP", on_date=DAY)
        self.assertFalse(view["step_free_now"] and not view["access_gap"])
        with self.assert_error("outage_facility_not_open"):
            self.outage(cause="power")
        restored = accessibility_outages.restore_outage(
            self.store, "pat", str(outage["reference"]), restored_on="2026-12-26"
        )
        self.assertEqual(restored["status"], "restored")
        self.assertEqual(
            facilities.get_facility(self.store, "ALP", "LIFT1").status, "open"
        )
        with self.assert_error("outage_not_open"):
            accessibility_outages.restore_outage(
                self.store, "pat", str(outage["reference"]), restored_on="2026-12-26"
            )
        listed = accessibility_outages.list_outages(
            self.store, station_code="ALP", status="restored"
        )
        self.assertEqual(len(listed), 1)
        detail = accessibility_outages.outage_detail(
            self.store, str(outage["reference"])
        )
        self.assertEqual(detail["facility_kind"], "lift")

    def test_escalator_and_hearing_loop_facilities(self) -> None:
        self.lift("ALP", "ESC1", kind="escalator")
        self.lift("ALP", "LOOP1", kind="hearing_loop")
        access = facilities.station_accessibility(self.store, "ALP")
        self.assertEqual(access["open_escalators"], ["ESC1"])
        self.assertEqual(access["open_hearing_loops"], ["LOOP1"])
        outage = self.outage("ESC1", cause="inspection")
        self.assertEqual(outage["facility_kind"], "escalator")

    def test_step_free_journey_feasible_warnings_and_blockers(self) -> None:
        self.make_step_free("ALP")
        blocked = accessibility_reports.step_free_journey(self.store, "ALP", "CRD", DAY)
        self.assertEqual(blocked["feasible"], 0)
        self.assertTrue(blocked["partial"])
        self.assertEqual(blocked["itineraries"][0]["step_free"], "not_feasible")  # type: ignore[index]
        self.profile("CRD", route="partial")
        warned = accessibility_reports.step_free_journey(self.store, "ALP", "CRD", DAY)
        self.assertEqual(warned["feasible"], 1)
        self.assertEqual(
            warned["itineraries"][0]["step_free"], "feasible_with_warnings"
        )  # type: ignore[index]
        self.make_step_free("CRD")
        clean = accessibility_reports.step_free_journey(
            self.store, "ALP", "CRD", DAY, earliest_min=parse_clock("08:00")
        )
        self.assertIn(
            clean["itineraries"][0]["step_free"], ("feasible", "feasible_with_warnings")
        )  # type: ignore[index]
        night = accessibility_reports.step_free_journey(self.store, "ALP", "CRD", DAY)
        warnings = night["itineraries"][0]["warnings"]  # type: ignore[index]
        self.assertFalse(any("unstaffed" in w for w in warnings))

    def test_missed_assistance_compensation_and_sla(self) -> None:
        booking = self.book_assistance()
        assistance.transition_booking(
            self.store, "pat", booking.reference, status="confirmed", staff="Team 2"
        )
        with self.assert_error("validation_error"):
            assistance.transition_booking(
                self.store, "pat", booking.reference, status="missed"
            )
        missed = assistance.transition_booking(
            self.store,
            "pat",
            booking.reference,
            status="missed",
            reason="No staff at platform",
        )
        self.assertEqual(missed.compensation_status, "due")
        self.assertGreater(missed.compensation_cents, 0)
        self.assertEqual(
            missed.to_dict()["compensation_cents"], missed.compensation_cents
        )
        with self.assert_error("assistance_compensation_same_person"):
            assistance.settle_compensation(
                self.store, "pat", booking.reference, outcome="paid"
            )
        with self.assert_error("validation_error"):
            assistance.settle_compensation(
                self.store, "sam", booking.reference, outcome="waived"
            )
        paid = assistance.settle_compensation(
            self.store, "sam", booking.reference, outcome="paid", note="Bank transfer"
        )
        self.assertEqual(paid.compensation_status, "paid")
        with self.assert_error("assistance_compensation_not_due"):
            assistance.settle_compensation(
                self.store, "sam", booking.reference, outcome="paid"
            )
        done = self.book_assistance(requested_on=DAY)
        assistance.transition_booking(
            self.store, "pat", done.reference, status="confirmed", staff="Team 2"
        )
        assistance.transition_booking(
            self.store, "pat", done.reference, status="completed"
        )
        sla = accessibility_reports.assistance_sla(self.store, DAY, DAY)
        self.assertEqual(sla["missed"], 1)
        self.assertEqual(sla["fulfilment_percent"], 50.0)
        self.assertEqual(sla["lead_time_buckets"]["same_day"], 1)  # type: ignore[index]
        self.assertEqual(sla["lead_time_buckets"]["two_to_six_days"], 1)  # type: ignore[index]
        self.assertEqual(sla["compensation_paid_cents"], missed.compensation_cents)
        self.assertEqual(sla["by_station"][0]["station"], "ALP")  # type: ignore[index]
        report = assistance_reports.assistance_report(self.store, DAY, DAY)
        self.assertEqual(report["completed"], 1)
        self.assertEqual(report["missed"], 1)

    def test_compliance_by_station_and_route(self) -> None:
        self.make_step_free("ALP")
        # ALP is not advertised step-free in the fixture: attention, not compliant.
        report = accessibility_reports.compliance_report(
            self.store, DAY, station_code="ALP"
        )
        self.assertEqual(report["stations"][0]["level"], "attention")  # type: ignore[index]
        route = accessibility_reports.compliance_report(
            self.store, DAY, service_code="IC1", service_date=DAY
        )
        self.assertEqual(route["route"]["stations"], ["ALP", "BRK", "CRD"])  # type: ignore[index]
        self.assertEqual(route["non_compliant"], 2)
        self.assertTrue(route["partial"])
        with self.assert_error("validation_error"):
            accessibility_reports.compliance_report(self.store, DAY, service_code="IC1")
        health = observability.health(self.store, on_date=DAY)
        self.assertEqual(health["warnings"]["open_accessibility_outages"], 0)  # type: ignore[index]
        self.assertIn("railora_stations", observability.metrics_text(self.store))

    def test_cli_accessibility_commands(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = str(Path(tmp) / "cli.db")

            def run(command: str, actor: str | None = None) -> Any:
                argv = ["--db", db, "--json"]
                if actor:
                    argv += ["--actor", actor]
                out, err = io.StringIO(), io.StringIO()
                code = main([*argv, *command.split()], out=out, err=err)
                self.assertEqual(code, 0, f"{command}: {err.getvalue()}")
                return json.loads(out.getvalue()) if out.getvalue() else {}

            run("station add ALP Alpine --platforms 2 --step-free", actor="sam")
            run("station facility-add ALP LIFT1 --kind lift --name Lift1", actor="sam")
            run(
                "station access-profile-set ALP --route full --tactile-paving "
                "--hearing-loops --accessible-toilets --staffed-from 06:00 --staffed-to 22:00",
                actor="sam",
            )
            run(
                "station access-audit-record ALP --on 2022-12-01 --auditor Inspector "
                "--outcome pass --score 92",
                actor="sam",
            )
            profile = run(f"station access-profile ALP --on {DAY}")
            self.assertTrue(profile["step_free_now"])
            compliance = run(f"station access-compliance --on {DAY} --station ALP")
            self.assertEqual(compliance["compliant"], 1)
            outage = run(
                f"station access-outage-open ALP LIFT1 --cause fault --on {DAY}",
                actor="sam",
            )
            shown = run(f"station access-outage-show {outage['reference']}")
            self.assertEqual(shown["status"], "open")
            restored = run(
                f"station access-outage-restore {outage['reference']} --on {DAY}",
                actor="pat",
            )
            self.assertEqual(restored["status"], "restored")
            self.assertEqual(len(run("station access-audit-list --station ALP")), 1)
            self.assertEqual(
                run(f"station assist-sla --from {DAY} --to {DAY}")["bookings"], 0
            )
