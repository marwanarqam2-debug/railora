"""Station operations: staffing, dispatch, crowd, drills, care, gates."""

from __future__ import annotations

import unittest
from typing import Any

from railora import (
    certifications,
    crew,
    disruptions,
    facilities,
    observability,
    retail,
    station_care,
    station_cleaning,
    station_crowd,
    station_dispatch,
    station_evacuation,
    station_gateline,
    station_information,
    station_scorecard,
    station_staffing,
)
from railora.values import parse_clock
from railora_fixtures import DAY, RailoraTestCase, build_network, build_service

RANGE = ("2026-12-01", "2026-12-31")


class StationOpsTestCase(RailoraTestCase):
    def cli_report(self, leaf: str) -> Any:
        return self.cli_ok("station", leaf, "--from", RANGE[0], "--to", RANGE[1])

    def setUp(self) -> None:
        super().setUp()
        build_network(self.store)
        build_service(self.store, "IC1", dep="09:00", publish=True)
        for code, role in (
            ("MGR1", "conductor"),
            ("DSP1", "conductor"),
            ("PLT1", "conductor"),
            ("GAT1", "shunter"),
        ):
            crew.add_member(
                self.store, "sam", code, f"Name {code}", role=role, home_station="ALP"
            )
            crew.qualify(self.store, "sam", code, "ALP")
        crew.add_member(
            self.store,
            "sam",
            "NEW1",
            "New Starter",
            role="conductor",
            home_station="BRK",
        )

    def plan_shift(
        self,
        crew_code: str = "PLT1",
        duty: str = "platform",
        station: str = "ALP",
        **kwargs: Any,
    ) -> Any:
        shift_kwargs = {"shift_date": DAY, "starts_min": 360, "ends_min": 840, **kwargs}
        return station_staffing.plan_shift(
            self.store, "sam", station, crew_code, duty=duty, **shift_kwargs
        )

    def staff_the_day(self) -> None:
        self.plan_shift("MGR1", "duty_manager")
        self.plan_shift("PLT1", "platform")
        self.plan_shift("GAT1", "gateline")

    def schedule_drill(self, scheduled_on: str = DAY, station: str = "ALP") -> Any:
        return station_evacuation.schedule_drill(
            self.store,
            "sam",
            station,
            scheduled_on=scheduled_on,
            muster_point="Forecourt",
        )

    def complete_drill(self, reference: str, **kwargs: Any) -> Any:
        drill_kwargs = {
            "participants": 40,
            "evacuated": 40,
            "duration_min": 6,
            "outcome": "pass",
            **kwargs,
        }
        return station_evacuation.complete_drill(
            self.store, "sam", reference, **drill_kwargs
        )

    def tick_all_steps(self, reference: str) -> Any:
        return station_dispatch.record_checklist(
            self.store,
            "sam",
            reference,
            doors_checked=True,
            platform_clear=True,
            signal_observed=True,
        )

    def gate_count(self, gate: str = "GATE1", **kwargs: Any) -> Any:
        gate_kwargs: dict[str, Any] = {
            "counted_on": DAY,
            "starts_min": parse_clock("08:00"),
            "ends_min": parse_clock("09:00"),
            "entries": 420,
            "exits": 180,
            "rejected": 25,
        }
        return station_gateline.record_gateline_count(
            self.store, "sam", "ALP", gate, **{**gate_kwargs, **kwargs}
        )

    def info_check(self, **kwargs: Any) -> Any:
        info_kwargs: dict[str, Any] = {
            "channel": "display",
            "checked_on": DAY,
            "checked_min": parse_clock("08:50"),
            "subject": "IC1 departure board",
            "accurate": True,
        }
        return station_information.record_information_check(
            self.store, "sam", "ALP", **{**info_kwargs, **kwargs}
        )


class StaffingTests(StationOpsTestCase):
    def test_plan_and_transition_shift(self) -> None:
        shift = self.plan_shift()
        self.assertEqual(shift.status, "planned")
        self.assertEqual(shift.minutes, 480)
        self.assertEqual(shift.to_dict()["starts"], "06:00")
        active = station_staffing.transition_shift(
            self.store, "sam", shift.reference, "active"
        )
        self.assertTrue(active.live)
        done = station_staffing.transition_shift(
            self.store, "sam", shift.reference, "completed"
        )
        self.assertEqual(done.status, "completed")
        with self.assert_error("illegal_transition"):
            station_staffing.transition_shift(
                self.store, "sam", shift.reference, "active"
            )

    def test_safety_duty_needs_station_qualification(self) -> None:
        with self.assert_error("station_shift_unqualified"):
            self.plan_shift("NEW1", "dispatcher")
        # A non-safety duty does not need the qualification.
        shift = self.plan_shift("NEW1", "information")
        self.assertEqual(shift.duty, "information")

    def test_named_certificate_must_cover_the_shift_date(self) -> None:
        with self.assert_error("station_shift_certificate"):
            self.plan_shift(required_cert="safety")
        certifications.grant_certification(
            self.store,
            "sam",
            "PLT1",
            "safety",
            issued_on="2026-01-01",
            valid_days=365,
            issuer="Rail Safety Board",
        )
        shift = self.plan_shift(required_cert="safety")
        self.assertEqual(shift.required_cert, "safety")
        # The same certificate does not cover a shift after it lapses.
        with self.assert_error("station_shift_certificate"):
            self.plan_shift(shift_date="2027-06-01", required_cert="safety")

    def test_double_booking_refused_across_stations(self) -> None:
        self.plan_shift()
        with self.assert_error("station_shift_overlap"):
            self.plan_shift(
                "PLT1", "gateline", station="BRK", starts_min=780, ends_min=1200
            )
        # Back-to-back is not an overlap.
        later = self.plan_shift(
            "PLT1", "gateline", station="BRK", starts_min=840, ends_min=1200
        )
        self.assertEqual(later.station_code, "BRK")

    def test_coverage_names_missing_duties_and_gaps(self) -> None:
        self.plan_shift("MGR1", "duty_manager", ends_min=parse_clock("10:00"))
        self.plan_shift("PLT1", "platform", starts_min=parse_clock("11:00"))
        coverage = station_staffing.station_day_coverage(self.store, "ALP", DAY)
        self.assertEqual(coverage["minimum_duties_missing"], ["gateline"])
        self.assertTrue(coverage["partial"])
        self.assertEqual(coverage["unstaffed_gaps"][0]["minutes"], 60)  # type: ignore[index]
        self.plan_shift("GAT1", "gateline")
        coverage = station_staffing.station_day_coverage(self.store, "ALP", DAY)
        self.assertEqual(coverage["minimum_duties_missing"], [])
        self.assertFalse(coverage["partial"])

    def test_absent_shift_does_not_count_toward_coverage(self) -> None:
        shift = self.plan_shift("MGR1", "duty_manager")
        station_staffing.transition_shift(self.store, "sam", shift.reference, "absent")
        coverage = station_staffing.station_day_coverage(self.store, "ALP", DAY)
        self.assertIn("duty_manager", coverage["minimum_duties_missing"])  # type: ignore[arg-type]
        report = station_staffing.staffing_report(self.store, *RANGE)
        self.assertEqual(report["absent"], 1)
        self.assertEqual(report["absence_percent"], 100.0)

    def test_shift_window_bounds(self) -> None:
        with self.assert_error("validation_error"):
            self.plan_shift(ends_min=parse_clock("06:15"))


class DispatchTests(StationOpsTestCase):
    def plan(self, **kwargs: Any) -> Any:
        dispatch_kwargs: dict[str, Any] = {"platform": 1, "dispatcher_code": "DSP1"}
        return station_dispatch.plan_dispatch(
            self.store, "sam", "ALP", "IC1", DAY, **{**dispatch_kwargs, **kwargs}
        )

    def test_full_dispatch_procedure_and_delay(self) -> None:
        dispatch = self.plan()
        self.assertEqual(dispatch.booked_departure_min, parse_clock("09:00"))
        self.assertEqual(
            dispatch.missing_steps,
            ["doors_checked", "platform_clear", "signal_observed"],
        )
        with self.assert_error("dispatch_checklist_incomplete"):
            station_dispatch.transition_dispatch(
                self.store,
                "sam",
                dispatch.reference,
                "ready",
                at_min=parse_clock("08:58"),
            )
        station_dispatch.record_checklist(
            self.store,
            "sam",
            dispatch.reference,
            doors_checked=True,
            platform_clear=True,
        )
        ready_blocked = station_dispatch.get_dispatch(self.store, dispatch.reference)
        self.assertEqual(ready_blocked.missing_steps, ["signal_observed"])
        station_dispatch.record_checklist(
            self.store, "sam", dispatch.reference, signal_observed=True
        )
        ready = station_dispatch.transition_dispatch(
            self.store, "sam", dispatch.reference, "ready", at_min=parse_clock("08:59")
        )
        self.assertTrue(ready.checklist_complete)
        left = station_dispatch.transition_dispatch(
            self.store,
            "sam",
            dispatch.reference,
            "dispatched",
            at_min=parse_clock("09:04"),
        )
        self.assertEqual(left.delay_min, 4)
        self.assertEqual(left.to_dict()["dispatched_at"], "09:04")
        report = station_dispatch.dispatch_report(self.store, *RANGE)
        station_row = report["stations"][0]  # type: ignore[index]
        self.assertEqual(station_row["on_time_percent"], 0.0)
        self.assertEqual(station_row["mean_delay_min"], 4.0)

    def test_hold_needs_reason_and_recheck_before_ready(self) -> None:
        dispatch = self.plan()
        self.tick_all_steps(dispatch.reference)
        with self.assert_error("dispatch_hold_reason"):
            station_dispatch.transition_dispatch(
                self.store, "sam", dispatch.reference, "held"
            )
        held = station_dispatch.transition_dispatch(
            self.store, "sam", dispatch.reference, "held", reason="passenger alarm"
        )
        self.assertEqual(held.hold_reason, "passenger alarm")
        with self.assert_error("illegal_transition"):
            station_dispatch.transition_dispatch(
                self.store,
                "sam",
                dispatch.reference,
                "dispatched",
                at_min=parse_clock("09:10"),
            )
        ready = station_dispatch.transition_dispatch(
            self.store, "sam", dispatch.reference, "ready", at_min=parse_clock("09:12")
        )
        self.assertEqual(ready.hold_reason, "")

    def test_dispatch_must_match_a_real_departure(self) -> None:
        with self.assert_error("dispatch_platform_unknown"):
            self.plan(platform=9)
        with self.assert_error("dispatch_no_departure"):
            self.plan(platform=2)
        with self.assert_error("dispatch_unqualified"):
            self.plan(dispatcher_code="NEW1")

    def test_one_live_dispatch_per_departure(self) -> None:
        self.plan()
        with self.assert_error("dispatch_exists"):
            self.plan()


class CrowdTests(StationOpsTestCase):
    def count(self, headcount: int, capacity: int = 200, **kwargs: Any) -> Any:
        count_kwargs: dict[str, Any] = {
            "area": "concourse",
            "counted_on": DAY,
            "counted_min": parse_clock("08:30"),
            "headcount": headcount,
            "capacity": capacity,
        }
        return station_crowd.record_count(
            self.store, "sam", "ALP", **{**count_kwargs, **kwargs}
        )

    def test_levels_follow_capacity_thresholds(self) -> None:
        self.assertEqual(self.count(100).level, "normal")
        self.assertEqual(self.count(130).level, "busy")
        self.assertEqual(self.count(180).level, "crowded")
        critical = self.count(240)
        self.assertEqual(critical.level, "critical")
        self.assertEqual(critical.occupancy_percent, 120.0)
        report = station_crowd.crowd_report(self.store, *RANGE)
        area = report["areas"][0]  # type: ignore[index]
        self.assertEqual(area["critical_counts"], 1)
        self.assertEqual(area["peak_level"], "critical")

    def test_platform_counts_name_a_real_platform(self) -> None:
        with self.assert_error("crowd_platform_area"):
            self.count(50, area="platform")
        with self.assert_error("crowd_platform_unknown"):
            self.count(50, area="platform", platform=9)
        with self.assert_error("crowd_platform_area"):
            self.count(50, platform=1)
        platform_count = self.count(50, area="platform", platform=1)
        self.assertEqual(platform_count.platform, 1)

    def test_control_lifecycle_and_overlap(self) -> None:
        disruption = disruptions.declare_disruption(
            self.store,
            "sam",
            cause="signal_failure",
            severity="major",
            title="Signal failure at Alpine",
            declared_on=DAY,
            declared_min=parse_clock("08:00"),
            station="ALP",
        )
        control = station_crowd.plan_control(
            self.store,
            "sam",
            "ALP",
            kind="one_way",
            area="subway",
            starts_on=DAY,
            starts_min=parse_clock("08:15"),
            ends_min=parse_clock("11:00"),
            reason="keep flows apart during disruption",
            disruption_reference=disruption.reference,
            assistance_note="step-free route via footbridge lift",
        )
        self.assertEqual(control.disruption_id, disruption.id)
        with self.assert_error("crowd_control_overlap"):
            station_crowd.plan_control(
                self.store,
                "sam",
                "ALP",
                kind="queue",
                area="subway",
                starts_on=DAY,
                starts_min=parse_clock("09:00"),
                ends_min=parse_clock("10:00"),
                reason="conflicting instruction",
            )
        station_crowd.transition_control(self.store, "sam", control.reference, "active")
        with self.assert_error("crowd_control_no_time"):
            station_crowd.transition_control(
                self.store, "sam", control.reference, "lifted"
            )
        lifted = station_crowd.transition_control(
            self.store, "sam", control.reference, "lifted", at_min=parse_clock("10:40")
        )
        self.assertEqual(lifted.to_dict()["lifted_at"], "10:40")

    def test_unknown_disruption_refused(self) -> None:
        with self.assert_error("disruption_not_found"):
            self.count(10, disruption_reference="D00000000")


class EvacuationTests(StationOpsTestCase):
    def test_drill_pass_sets_next_due(self) -> None:
        drill = station_evacuation.schedule_drill(
            self.store,
            "sam",
            "ALP",
            scheduled_on=DAY,
            muster_point="Station forecourt",
            participants=40,
        )
        done = self.complete_drill(drill.reference)
        self.assertEqual(done.unaccounted, 0)
        self.assertEqual(done.next_due_on, "2027-06-22")

    def test_pass_must_account_for_everyone(self) -> None:
        drill = self.schedule_drill()
        with self.assert_error("evacuation_unaccounted"):
            self.complete_drill(drill.reference, evacuated=37, duration_min=9)
        with self.assert_error("evacuation_findings"):
            self.complete_drill(
                drill.reference, evacuated=37, duration_min=9, outcome="fail"
            )
        failed = self.complete_drill(
            drill.reference,
            evacuated=37,
            duration_min=9,
            outcome="fail",
            findings="subway exit blocked by luggage",
        )
        self.assertEqual(failed.unaccounted, 3)

    def test_drills_due_names_never_and_overdue(self) -> None:
        due = station_evacuation.drills_due(self.store, DAY)
        stations = {entry["station"] for entry in due["due"]}  # type: ignore[union-attr]
        self.assertEqual(stations, {"ALP", "BRK", "CRD"})
        drill = self.schedule_drill("2026-01-10")
        self.complete_drill(
            drill.reference, participants=10, evacuated=10, duration_min=5
        )
        due = station_evacuation.drills_due(self.store, DAY)
        alp = next(entry for entry in due["due"] if entry["station"] == "ALP")  # type: ignore[union-attr]
        self.assertGreater(alp["overdue_days"], 100)


class CareTests(StationOpsTestCase):
    def report_case(self, **kwargs: Any) -> Any:
        case_kwargs: dict[str, Any] = {
            "kind": "lost_child",
            "reported_on": DAY,
            "reported_min": parse_clock("10:00"),
            "description": "red coat, blue backpack",
            "last_seen": "platform 1 footbridge stairs",
            "age_band": "5_11",
        }
        return station_care.report_case(
            self.store, "sam", "ALP", **{**case_kwargs, **kwargs}
        )

    def test_reunion_clock_and_evidence(self) -> None:
        case = self.report_case()
        station_care.transition_case(self.store, "sam", case.reference, "searching")
        with self.assert_error("case_reunion_evidence"):
            station_care.transition_case(self.store, "sam", case.reference, "reunited")
        reunited = station_care.transition_case(
            self.store,
            "sam",
            case.reference,
            "reunited",
            found_min=parse_clock("10:23"),
            reunited_with="mother, ID checked",
        )
        self.assertEqual(reunited.minutes_to_reunion, 23)
        self.assertFalse(reunited.open)
        report = station_care.care_report(self.store, *RANGE)
        self.assertEqual(report["mean_minutes_to_reunion"], 23.0)
        self.assertEqual(report["slowest_reunion_min"], 23)

    def test_escalation_needs_reason_and_stays_open(self) -> None:
        case = self.report_case(kind="vulnerable_adult", age_band="older_adult")
        with self.assert_error("case_escalation"):
            station_care.transition_case(self.store, "sam", case.reference, "escalated")
        escalated = station_care.transition_case(
            self.store,
            "sam",
            case.reference,
            "escalated",
            reason="not found after full station search",
            safeguarding_referral=True,
        )
        self.assertTrue(escalated.open)
        self.assertTrue(escalated.safeguarding_referral)
        self.assertEqual(
            [item.reference for item in station_care.open_cases(self.store, "ALP")],
            [case.reference],
        )

    def test_age_band_and_links_validated(self) -> None:
        with self.assert_error("case_age_band"):
            self.report_case(age_band="adult")
        with self.assert_error("station_care_link"):
            self.report_case(lost_property_reference="LP00000000")


class CleaningTests(StationOpsTestCase):
    def inspect(self, area: str, score: int, **kwargs: Any) -> Any:
        cleaning_kwargs = {"inspector": "Pat", "inspected_on": DAY, **kwargs}
        return station_cleaning.record_cleaning(
            self.store, "sam", "ALP", area=area, score=score, **cleaning_kwargs
        )

    def test_poor_score_creates_remedial(self) -> None:
        inspection = self.inspect(
            "toilets", 55, defects="two cubicles out of order, litter"
        )
        self.assertEqual(inspection.grade, "poor")
        self.assertEqual(inspection.remedial_status, "open")
        self.assertEqual(inspection.remedial_due_on, "2026-12-31")
        done = station_cleaning.complete_remedial(
            self.store, "sam", inspection.reference, done_on="2026-12-28"
        )
        self.assertEqual(done.remedial_status, "done")
        with self.assert_error("cleaning_remedial_state"):
            station_cleaning.complete_remedial(
                self.store, "sam", inspection.reference, done_on="2026-12-29"
            )

    def test_low_score_must_name_defects(self) -> None:
        with self.assert_error("cleaning_defects"):
            self.inspect("concourse", 60)

    def test_facility_and_retail_links(self) -> None:
        facilities.add_facility(
            self.store, "sam", "ALP", "WAIT1", kind="waiting_room", name="Waiting room"
        )
        retail.add_unit(
            self.store, "sam", "ALP", "CAFE1", "cafe", "Station Cafe", area_sqm=40
        )
        facility_score = self.inspect("facility", 92, facility_code="WAIT1")
        self.assertEqual(facility_score.grade, "excellent")
        with self.assert_error("cleaning_retail_area"):
            self.inspect("retail", 80)
        report = station_cleaning.cleaning_report(self.store, *RANGE)
        self.assertEqual(report["stations"][0]["mean_score"], 92.0)  # type: ignore[index]


class GatelineTests(StationOpsTestCase):
    def test_throughput_and_rejection_rate(self) -> None:
        count = self.gate_count()
        self.assertEqual(count.passengers, 600)
        self.assertEqual(count.per_minute, 10.0)
        self.assertEqual(count.rejection_percent, 4.0)
        with self.assert_error("gateline_count_overlap"):
            self.gate_count(
                starts_min=parse_clock("08:30"),
                ends_min=parse_clock("09:30"),
                entries=10,
                exits=10,
                rejected=0,
            )

    def test_failure_crowd_risk_and_repair_clock(self) -> None:
        failure = station_gateline.report_failure(
            self.store,
            "sam",
            "ALP",
            "GATE2",
            kind="stuck_closed",
            failed_on=DAY,
            failed_min=parse_clock("08:10"),
            passengers_affected=90,
        )
        self.assertTrue(failure.crowd_risk)
        repaired = station_gateline.repair_failure(
            self.store, "sam", failure.reference, repaired_min=parse_clock("08:55")
        )
        self.assertEqual(repaired.downtime_min, 45)
        report = station_gateline.gateline_report(self.store, *RANGE)
        row = report["stations"][0]  # type: ignore[index]
        self.assertEqual(row["crowd_risk_failures"], 1)
        self.assertEqual(row["passengers_affected"], 90)

    def test_manual_gate_removes_crowd_risk(self) -> None:
        failure = station_gateline.report_failure(
            self.store,
            "sam",
            "ALP",
            "GATE3",
            kind="power_loss",
            failed_on=DAY,
            failed_min=parse_clock("08:10"),
            passengers_affected=90,
            manual_gate_opened=True,
        )
        self.assertFalse(failure.crowd_risk)


class InformationTests(StationOpsTestCase):
    def test_inaccuracy_wrong_for_clock(self) -> None:
        check = self.info_check(
            platform=1, accurate=False, discrepancy="board showed platform 2"
        )
        self.assertTrue(check.uncorrected)
        corrected = station_information.correct_information(
            self.store, "sam", check.reference, corrected_min=parse_clock("09:05")
        )
        self.assertEqual(corrected.wrong_for_min, 15)
        with self.assert_error("information_state"):
            station_information.correct_information(
                self.store, "sam", check.reference, corrected_min=parse_clock("09:10")
            )

    def test_accuracy_report(self) -> None:
        for accurate in (True, True, False):
            self.info_check(
                channel="pa",
                checked_min=parse_clock("08:00"),
                subject="announcement",
                accurate=accurate,
                discrepancy="" if accurate else "wrong destination announced",
            )
        report = station_information.information_report(self.store, *RANGE)
        row = report["channels"][0]  # type: ignore[index]
        self.assertEqual(row["accuracy_percent"], 66.7)
        self.assertEqual(row["uncorrected"], 1)

    def test_inaccurate_needs_discrepancy(self) -> None:
        with self.assert_error("information_discrepancy"):
            self.info_check(
                channel="pa",
                checked_min=parse_clock("08:00"),
                subject="announcement",
                accurate=False,
            )


class ScorecardTests(StationOpsTestCase):
    def test_unjudged_components_are_not_scored(self) -> None:
        card = station_scorecard.station_scorecard(self.store, "BRK", *RANGE)
        self.assertIsNone(card["components"]["staffing"]["score"])  # type: ignore[index]
        # No drill evidence is unjudged, but flagged overdue.
        self.assertIsNone(card["components"]["evacuation"]["score"])  # type: ignore[index]
        self.assertTrue(card["components"]["evacuation"]["overdue"])  # type: ignore[index]
        self.assertIsNone(card["overall_score"])
        self.assertTrue(card["partial"])

    def test_full_station_scorecard(self) -> None:
        self.staff_the_day()
        dispatch = station_dispatch.plan_dispatch(
            self.store, "sam", "ALP", "IC1", DAY, platform=1, dispatcher_code="DSP1"
        )
        self.tick_all_steps(dispatch.reference)
        station_dispatch.transition_dispatch(
            self.store, "sam", dispatch.reference, "ready", at_min=parse_clock("08:59")
        )
        station_dispatch.transition_dispatch(
            self.store,
            "sam",
            dispatch.reference,
            "dispatched",
            at_min=parse_clock("09:01"),
        )
        station_crowd.record_count(
            self.store,
            "sam",
            "ALP",
            area="concourse",
            counted_on=DAY,
            counted_min=parse_clock("08:30"),
            headcount=80,
            capacity=200,
        )
        drill = self.schedule_drill()
        self.complete_drill(
            drill.reference, participants=20, evacuated=20, duration_min=5
        )
        station_cleaning.record_cleaning(
            self.store,
            "sam",
            "ALP",
            area="concourse",
            score=95,
            inspector="Pat",
            inspected_on=DAY,
        )
        self.gate_count(entries=300, exits=100, rejected=4)
        self.info_check(subject="departure board")
        card = station_scorecard.station_scorecard(self.store, "ALP", *RANGE)
        self.assertEqual(card["judged_weight"], 90)  # care unjudged
        self.assertGreater(card["overall_score"], 90)  # type: ignore[arg-type]
        self.assertEqual(card["overall_grade"], "excellent")
        ranked = station_scorecard.scorecard_report(self.store, *RANGE)
        self.assertEqual(ranked["stations"][0]["station"], "ALP")  # type: ignore[index]

    def test_health_and_metrics_carry_station_ops(self) -> None:
        case = station_care.report_case(
            self.store,
            "sam",
            "ALP",
            kind="lost_child",
            reported_on=DAY,
            reported_min=parse_clock("10:00"),
            description="red coat",
            age_band="5_11",
        )
        station_gateline.report_failure(
            self.store,
            "sam",
            "ALP",
            "GATE9",
            kind="stuck_closed",
            failed_on=DAY,
            failed_min=parse_clock("08:10"),
            passengers_affected=50,
        )
        health = observability.health(self.store, on_date=DAY)
        warnings = health["warnings"]
        self.assertEqual(warnings["open_vulnerable_cases"], 1)  # type: ignore[index]
        self.assertEqual(warnings["crowd_risk_gate_failures"], 1)  # type: ignore[index]
        self.assertEqual(warnings["stations_drill_overdue"], 3)  # type: ignore[index]
        metrics = observability.metrics_text(self.store)
        self.assertIn(
            'railora_vulnerable_cases_by_status{status="reported"} 1', metrics
        )
        self.assertIn("railora_gateline_failures_by_status", metrics)
        self.assertEqual(case.status, "reported")


class HandbookInvariantTests(StationOpsTestCase):
    def test_every_topic_names_a_real_register_or_view(self) -> None:
        from railora import record_lists, station_handbook

        known = set(record_lists.REFERENCE_TABLES) | {
            "station_scorecard",
            "station_digest",
            "station_snapshot",
        }
        topics = station_handbook.list_topics()
        self.assertGreaterEqual(len(topics), 24)
        for topic in topics:
            self.assertIn(topic.register, known, topic.code)
            self.assertGreaterEqual(len(topic.steps), 3, topic.code)
            self.assertTrue(topic.escalation.strip(), topic.code)
        codes = [topic.code for topic in topics]
        self.assertEqual(len(codes), len(set(codes)))

    def test_search_and_register_views_agree(self) -> None:
        from railora import station_handbook

        crowd_topics = station_handbook.topics_for_register("crowd_controls")
        self.assertTrue(crowd_topics)
        for topic in crowd_topics:
            self.assertEqual(topic.register, "crowd_controls")
        with self.assert_error("validation_error"):
            station_handbook.search_topics("ab")


if __name__ == "__main__":
    unittest.main()
