"""Real-time running records and predictions: fact, forecast, accuracy."""

from __future__ import annotations

import unittest

from railora import (
    disruption_alterations,
    disruptions,
    predictions,
    running,
    running_reports,
    scheduling,
    timetable,
)
from railora.values import parse_clock
from railora_fixtures import DAY, ServiceTestCase


class RunningRecordTests(ServiceTestCase):
    def record(self, seq: int, event: str, actual: str, **kwargs: object) -> running.RunningRecord:
        return running.record_actual(
            self.store,
            "sam",
            "IC1",
            DAY,
            stop_seq=seq,
            event_kind=event,
            actual_min=parse_clock(actual),
            **kwargs,  # type: ignore[arg-type]
        )

    def test_record_freezes_plan_and_derives_delay(self) -> None:
        record = self.record(2, "arrival", "09:21", reason="signal", source="signalling")
        self.assertEqual(record.planned_min, parse_clock("09:15"))
        self.assertEqual(record.delay_min, 6)
        self.assertTrue(record.late)
        presented = record.to_dict()
        self.assertEqual(presented["planned"], "09:15")
        self.assertEqual(presented["actual"], "09:21")
        self.assertEqual(presented["station"], "BRK")
        self.assertNotIn("service_id", presented)

    def test_early_and_on_time_need_no_reason(self) -> None:
        early = self.record(1, "departure", "08:58")
        self.assertEqual(early.delay_min, -2)
        self.assertFalse(early.late)

    def test_late_without_reason_is_refused(self) -> None:
        with self.assert_error("running_reason_required"):
            self.record(2, "arrival", "09:25")

    def test_duplicate_live_record_is_refused(self) -> None:
        self.record(1, "departure", "09:01")
        with self.assert_error("running_exists"):
            self.record(1, "departure", "09:02")

    def test_correction_supersedes_and_keeps_history(self) -> None:
        first = self.record(2, "arrival", "09:21", reason="signal")
        corrected = running.correct_record(
            self.store, "sam", first.reference, actual_min=parse_clock("09:18")
        )
        self.assertEqual(corrected.delay_min, 3)
        self.assertEqual(corrected.supersedes_reference, first.reference)
        self.assertEqual(running.get_record(self.store, first.reference).status, "superseded")
        live = running.list_records(self.store, status="live")
        self.assertEqual([record.reference for record in live], [corrected.reference])
        with self.assert_error("running_not_live"):
            running.correct_record(
                self.store, "sam", first.reference, actual_min=parse_clock("09:19")
            )

    def test_actual_times_may_not_run_backwards(self) -> None:
        self.record(2, "departure", "09:30", reason="congestion")
        with self.assert_error("running_out_of_order"):
            self.record(1, "departure", "09:35", reason="crew")

    def test_draft_and_cancelled_services_have_no_running(self) -> None:
        timetable.create_service(self.store, "sam", "IC9", DAY)
        timetable.add_stop(self.store, "sam", "IC9", DAY, "ALP", departure_min=parse_clock("10:00"))
        with self.assert_error("running_service_not_published"):
            running.record_actual(
                self.store,
                "sam",
                "IC9",
                DAY,
                stop_seq=1,
                event_kind="departure",
                actual_min=parse_clock("10:01"),
            )

    def test_unknown_stop_and_unplanned_event_are_refused(self) -> None:
        with self.assert_error("running_no_stop"):
            self.record(9, "arrival", "09:40")
        with self.assert_error("running_no_planned_event"):
            self.record(1, "arrival", "08:59")

    def test_service_running_and_delay_report(self) -> None:
        self.record(1, "departure", "09:06", reason="crew", source="crew")
        self.record(2, "arrival", "09:21", reason="signal")
        self.record(3, "arrival", "09:33")
        detail = running_reports.service_running(self.store, "IC1", DAY)
        self.assertEqual(detail["reported_events"], 3)
        self.assertEqual(detail["planned_events"], 4)
        self.assertEqual(detail["max_delay_min"], 6)
        self.assertEqual(detail["late_events"], 2)
        report = running_reports.delay_report(self.store, DAY, DAY)
        self.assertEqual(report["records"], 3)
        self.assertEqual(report["late_records"], 2)
        self.assertEqual(report["max_delay_min"], 6)
        reasons = {row["reason"] for row in report["by_reason"]}  # type: ignore[union-attr]
        self.assertEqual(reasons, {"crew", "signal", "none"})
        worst = report["worst_services"]
        assert isinstance(worst, list)
        self.assertEqual(worst[0]["service"], "IC1")

    def test_list_filters_validate(self) -> None:
        self.record(1, "departure", "09:01")
        self.assertEqual(len(running.list_records(self.store, on_date=DAY)), 1)
        self.assertEqual(running.list_records(self.store, station_code="CRD"), [])
        with self.assert_error("validation_error"):
            running.list_records(self.store, reason="bogus")


class PredictionTests(ServiceTestCase):
    def test_propagation_from_running_delay(self) -> None:
        running.record_actual(
            self.store,
            "sam",
            "IC1",
            DAY,
            stop_seq=1,
            event_kind="departure",
            actual_min=parse_clock("09:08"),
            reason="late_inbound",
        )
        issued = predictions.predict_service(
            self.store, "sam", "IC1", DAY, issued_min=parse_clock("09:09")
        )
        self.assertEqual(len(issued), 3)
        by_event = {(item.stop_seq, item.event_kind): item for item in issued}
        self.assertEqual(by_event[(2, "arrival")].predicted_min, parse_clock("09:23"))
        self.assertEqual(by_event[(3, "arrival")].delay_min, 8)
        self.assertTrue(all(item.basis == "running" for item in issued))

    def test_propagation_without_evidence_restates_timetable(self) -> None:
        issued = predictions.predict_service(
            self.store, "sam", "IC1", DAY, issued_min=parse_clock("08:00")
        )
        self.assertEqual(len(issued), 4)
        self.assertTrue(all(item.basis == "timetable" for item in issued))
        self.assertTrue(all(item.delay_min == 0 for item in issued))

    def test_propagation_from_retime_alteration(self) -> None:
        disruption = disruptions.declare_disruption(
            self.store,
            "sam",
            cause="signal_failure",
            severity="major",
            title="Signals at Brookfield",
            declared_on=DAY,
            declared_min=parse_clock("08:30"),
            station="BRK",
        )
        disruption_alterations.add_alteration(
            self.store, "sam", disruption.reference, "IC1", DAY, kind="retime", delay_min=12
        )
        issued = predictions.predict_service(
            self.store, "sam", "IC1", DAY, issued_min=parse_clock("08:45")
        )
        self.assertTrue(all(item.basis == "alteration" for item in issued))
        self.assertTrue(all(item.delay_min == 12 for item in issued))

    def test_prediction_never_precedes_issue_minute(self) -> None:
        issued = predictions.predict_service(
            self.store, "sam", "IC1", DAY, issued_min=parse_clock("09:20")
        )
        self.assertTrue(all(item.predicted_min >= parse_clock("09:20") for item in issued))

    def test_manual_prediction_supersedes_and_refuses_ran_event(self) -> None:
        first = predictions.issue_prediction(
            self.store,
            "sam",
            "IC1",
            DAY,
            stop_seq=3,
            event_kind="arrival",
            predicted_min=parse_clock("09:40"),
            issued_min=parse_clock("09:05"),
        )
        second = predictions.issue_prediction(
            self.store,
            "sam",
            "IC1",
            DAY,
            stop_seq=3,
            event_kind="arrival",
            predicted_min=parse_clock("09:36"),
            issued_min=parse_clock("09:12"),
        )
        self.assertEqual(
            predictions.get_prediction(self.store, first.reference).status, "superseded"
        )
        live = predictions.live_prediction(self.store, second.service_id, 3, "arrival")
        assert live is not None
        self.assertEqual(live.reference, second.reference)
        running.record_actual(
            self.store,
            "sam",
            "IC1",
            DAY,
            stop_seq=3,
            event_kind="arrival",
            actual_min=parse_clock("09:35"),
            reason="signal",
        )
        with self.assert_error("prediction_already_ran"):
            predictions.issue_prediction(
                self.store,
                "sam",
                "IC1",
                DAY,
                stop_seq=3,
                event_kind="arrival",
                predicted_min=parse_clock("09:36"),
                issued_min=parse_clock("09:20"),
            )

    def test_expire_and_withdraw(self) -> None:
        issued = predictions.predict_service(
            self.store, "sam", "IC1", DAY, issued_min=parse_clock("08:00")
        )
        withdrawn = predictions.withdraw_prediction(self.store, "sam", issued[0].reference)
        self.assertEqual(withdrawn.status, "expired")
        result = predictions.expire_predictions(self.store, "sam", DAY, at_min=parse_clock("09:20"))
        self.assertEqual(result["expired"], 2)
        with self.assert_error("prediction_not_live"):
            predictions.withdraw_prediction(self.store, "sam", issued[0].reference)

    def test_accuracy_judges_forecasts_and_excludes_hindsight(self) -> None:
        predictions.issue_prediction(
            self.store,
            "sam",
            "IC1",
            DAY,
            stop_seq=2,
            event_kind="arrival",
            predicted_min=parse_clock("09:20"),
            issued_min=parse_clock("09:05"),
        )
        predictions.issue_prediction(
            self.store,
            "sam",
            "IC1",
            DAY,
            stop_seq=3,
            event_kind="arrival",
            predicted_min=parse_clock("09:34"),
            issued_min=parse_clock("09:05"),
        )
        running.record_actual(
            self.store,
            "sam",
            "IC1",
            DAY,
            stop_seq=2,
            event_kind="arrival",
            actual_min=parse_clock("09:21"),
            reason="signal",
        )
        running.record_actual(
            self.store,
            "sam",
            "IC1",
            DAY,
            stop_seq=3,
            event_kind="arrival",
            actual_min=parse_clock("09:30"),
        )
        # Hindsight: issued after the BRK arrival, superseding nothing
        # live at the time passengers could have used it.
        store_prediction = predictions.issue_prediction
        with self.assert_error("prediction_already_ran"):
            store_prediction(
                self.store,
                "sam",
                "IC1",
                DAY,
                stop_seq=2,
                event_kind="arrival",
                predicted_min=parse_clock("09:21"),
                issued_min=parse_clock("09:25"),
            )
        report = predictions.accuracy_report(self.store, DAY, DAY)
        self.assertEqual(report["predictions"], 2)
        self.assertEqual(report["mean_absolute_error_min"], 2.5)
        self.assertEqual(report["bias_min"], 1.5)
        self.assertEqual(report["within_2_min_percent"], 50.0)
        self.assertEqual(report["within_5_min_percent"], 100.0)

    def test_completed_service_still_records(self) -> None:
        scheduling.transition_service(self.store, "sam", "IC1", DAY, "completed")
        record = running.record_actual(
            self.store,
            "sam",
            "IC1",
            DAY,
            stop_seq=3,
            event_kind="arrival",
            actual_min=parse_clock("09:31"),
        )
        self.assertEqual(record.delay_min, 1)


if __name__ == "__main__":
    unittest.main()
