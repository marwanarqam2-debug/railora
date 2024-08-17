"""Disruption lifecycle, alteration conflicts, notices and reporting."""

from __future__ import annotations

import io
import json
import unittest
from pathlib import Path

from railora import (
    disruption_alterations,
    disruption_notices,
    disruption_reports,
    disruptions,
    network,
    possessions,
    scheduling,
    timetable,
)
from railora.cli import main
from railora.values import parse_clock
from railora_fixtures import DAY, TicketingTestCase, build_service


class DisruptionTests(TicketingTestCase):
    seats = 10

    def declare(self, **overrides: object) -> disruptions.Disruption:
        options: dict[str, object] = {
            "cause": "signal_failure",
            "severity": "major",
            "title": "Signal failure at Alpine Central",
            "declared_on": DAY,
            "declared_min": parse_clock("08:30"),
            "station": "ALP",
            "expected_end_min": parse_clock("11:00"),
        }
        options.update(overrides)
        return disruptions.declare_disruption(self.store, "sam", **options)  # type: ignore[arg-type]

    def alter(
        self, reference: str, kind: str, **kwargs: object
    ) -> disruption_alterations.Alteration:
        return disruption_alterations.add_alteration(
            self.store,
            "sam",
            reference,
            "IC1",
            DAY,
            kind=kind,
            **kwargs,  # type: ignore[arg-type]
        )

    def test_declare_activate_resolve_lifecycle_and_duration(self) -> None:
        signal_event = self.declare()
        self.assertEqual(signal_event.status, "declared")
        self.assertTrue(signal_event.live)
        with self.assert_error("disruption_duplicate"):
            self.declare(title="Same failure declared twice")
        active = disruptions.transition_disruption(
            self.store, "pat", signal_event.reference, "active"
        )
        self.assertEqual(active.status, "active")
        with self.assert_error("illegal_transition"):
            disruptions.transition_disruption(
                self.store, "pat", signal_event.reference, "cancelled"
            )
        with self.assert_error("validation_error"):
            disruptions.transition_disruption(
                self.store,
                "pat",
                signal_event.reference,
                "resolved",
                on_date=DAY,
                at_min=parse_clock("08:00"),
            )
        resolved = disruptions.transition_disruption(
            self.store,
            "pat",
            signal_event.reference,
            "resolved",
            on_date=DAY,
            at_min=parse_clock("10:15"),
        )
        self.assertEqual(resolved.duration_min, 105)
        self.assertFalse(resolved.live)
        presented = resolved.to_dict()
        self.assertEqual(presented["declared_at"], "08:30")
        self.assertEqual(presented["expected_end"], "11:00")
        with self.assert_error("illegal_transition"):
            disruptions.transition_disruption(
                self.store, "pat", signal_event.reference, "active"
            )
        # The same cause at the same station may be declared again once resolved.
        again = self.declare(title="Signal failure returns")
        self.assertNotEqual(again.reference, signal_event.reference)
        listed = disruptions.list_disruptions(
            self.store, cause="signal_failure", on_date=DAY
        )
        self.assertEqual(len(listed), 2)
        live_only = disruptions.list_disruptions(self.store, status="declared")
        self.assertEqual([item.reference for item in live_only], [again.reference])

    def test_declare_validation_and_section_location(self) -> None:
        with self.assert_error("validation_error"):
            self.declare(expected_end_min=parse_clock("08:30"))
        with self.assert_error("validation_error"):
            self.declare(section_from="ALP")
        with self.assert_error("section_not_found"):
            self.declare(station=None, section_from="ALP", section_to="CRD")
        with self.assert_error("validation_error"):
            self.declare(cause="act_of_god")
        section_event = self.declare(
            station=None, section_from="BRK", section_to="CRD", cause="track_defect"
        )
        self.assertEqual(section_event.to_dict()["section"], "BRK-CRD")
        network_wide = self.declare(station=None, cause="weather", severity="severe")
        self.assertIsNone(network_wide.station_code)
        cancelled = disruptions.transition_disruption(
            self.store, "sam", network_wide.reference, "cancelled"
        )
        self.assertEqual(cancelled.status, "cancelled")
        with self.assert_error("disruption_not_found"):
            disruptions.get_disruption(self.store, "D00000000")

    def test_retime_apply_and_compensation_eligibility(self) -> None:
        held = self.sell()
        retime_event = self.declare()
        disruptions.transition_disruption(
            self.store, "sam", retime_event.reference, "active"
        )
        retime = self.alter(retime_event.reference, "retime", delay_min=45)
        self.assertEqual(retime.status, "planned")
        with self.assert_error("alteration_conflict"):
            self.alter(retime_event.reference, "cancel")
        retime_eligibility = disruption_reports.compensation_eligibility(
            self.store, retime_event.reference
        )
        self.assertEqual(retime_eligibility["tickets"], 1)
        # 45 minutes pays 25% of net paid on the published ladder.
        self.assertEqual(retime_eligibility["exposure_cents"], held.net_paid_cents // 4)
        applied = disruption_alterations.transition_alteration(
            self.store, "pat", retime.reference, "applied"
        )
        self.assertEqual(applied.status, "applied")
        retime_summary = disruption_reports.disruption_summary(
            self.store, retime_event.reference
        )
        self.assertEqual(retime_summary["alterations_by_kind"], {"retime": 1})
        self.assertEqual(retime_summary["services_affected"], 1)
        self.assertEqual(retime_summary["cancellations"], 0)
        self.assertTrue(retime_summary["partial"])

    def test_cancel_alteration_cancels_service_and_pays_in_full(self) -> None:
        held = self.sell()
        cancel_event = self.declare()
        cancellation = self.alter(
            cancel_event.reference, "cancel", note="no crew to run it"
        )
        disruption_alterations.transition_alteration(
            self.store, "pat", cancellation.reference, "applied"
        )
        cancelled_service = timetable.get_service(self.store, "IC1", DAY)
        self.assertEqual(cancelled_service.status, "cancelled")
        cancel_eligibility = disruption_reports.compensation_eligibility(
            self.store, cancel_event.reference
        )
        self.assertEqual(cancel_eligibility["exposure_cents"], held.net_paid_cents)
        cancel_summary = disruption_reports.disruption_summary(
            self.store, cancel_event.reference
        )
        self.assertEqual(cancel_summary["cancellations"], 1)
        with self.assert_error("illegal_transition"):
            disruption_alterations.transition_alteration(
                self.store, "pat", cancellation.reference, "withdrawn"
            )

    def test_alteration_shape_and_timetable_conflicts(self) -> None:
        carden_event = self.declare(station="CRD")
        build_service(self.store, "IC2", dep="11:00", publish=True)
        # A service that never touches CRD cannot be altered for this carden_event.
        timetable.create_service(self.store, "sam", "IC3", DAY)
        timetable.add_stop(
            self.store,
            "sam",
            "IC3",
            DAY,
            "ALP",
            departure_min=parse_clock("12:00"),
            platform=3,
        )
        timetable.add_stop(
            self.store,
            "sam",
            "IC3",
            DAY,
            "BRK",
            arrival_min=parse_clock("12:15"),
            platform=2,
        )
        scheduling.transition_service(self.store, "sam", "IC3", DAY, "published")
        with self.assert_error("alteration_service_unaffected"):
            disruption_alterations.add_alteration(
                self.store, "sam", carden_event.reference, "IC3", DAY, kind="cancel"
            )
        timetable.create_service(self.store, "sam", "IC4", DAY)
        with self.assert_error("alteration_service_not_published"):
            disruption_alterations.add_alteration(
                self.store, "sam", carden_event.reference, "IC4", DAY, kind="cancel"
            )
        with self.assert_error("alteration_short_turn_station"):
            self.alter(carden_event.reference, "short_turn", at_station="ALP")
        short_turn = self.alter(carden_event.reference, "short_turn", at_station="BRK")
        self.assertEqual(short_turn.at_station, "BRK")
        disruption_alterations.transition_alteration(
            self.store, "sam", short_turn.reference, "withdrawn"
        )
        with self.assert_error("alteration_divert_already_calls"):
            self.alter(carden_event.reference, "divert", via_station="BRK")
        network.add_station(self.store, "sam", "ISO", "Isolated", platforms=1)
        with self.assert_error("alteration_divert_no_route"):
            self.alter(carden_event.reference, "divert", via_station="ISO")
        network.add_station(self.store, "sam", "DLT", "Delta Junction", platforms=2)
        network.add_section(self.store, "sam", "ALP", "DLT", length_m=9000, tracks=2)
        network.add_section(self.store, "sam", "DLT", "CRD", length_m=11000, tracks=2)
        diversion = self.alter(carden_event.reference, "divert", via_station="DLT")
        self.assertEqual(diversion.via_station, "DLT")
        with self.assert_error("validation_error"):
            disruption_alterations.add_alteration(
                self.store,
                "sam",
                carden_event.reference,
                "IC2",
                DAY,
                kind="retime",
                delay_min=0,
            )
        with self.assert_error("validation_error"):
            disruption_alterations.add_alteration(
                self.store,
                "sam",
                carden_event.reference,
                "IC2",
                DAY,
                kind="cancel",
                delay_min=30,
            )

    def test_retime_into_approved_possession_refused(self) -> None:
        proposed = self.propose_possession("10:00", "11:00")
        possessions.transition_possession(self.store, "pat", proposed.id, "approved")
        possession_event = self.declare()
        # IC1 runs ALP-BRK 09:00-09:15; +75 minutes lands inside the closure.
        with self.assert_error("alteration_possession_conflict"):
            self.alter(possession_event.reference, "retime", delay_min=75)
        gentle = self.alter(possession_event.reference, "retime", delay_min=30)
        self.assertEqual(gentle.delay_min, 30)

    def test_notices_board_and_withdrawal(self) -> None:
        notice_event = self.declare()
        with self.assert_error("validation_error"):
            disruption_notices.issue_notice(
                self.store,
                "sam",
                notice_event.reference,
                channel="station",
                message="Delays expected",
                issued_on=DAY,
                issued_min=parse_clock("08:40"),
            )
        with self.assert_error("validation_error"):
            disruption_notices.issue_notice(
                self.store,
                "sam",
                notice_event.reference,
                channel="online",
                message="Too early",
                issued_on=DAY,
                issued_min=parse_clock("08:00"),
            )
        notice = disruption_notices.issue_notice(
            self.store,
            "sam",
            notice_event.reference,
            channel="station",
            station="ALP",
            message="Trains delayed by a signal failure",
            issued_on=DAY,
            issued_min=parse_clock("08:40"),
        )
        station_board = disruption_reports.station_notices(
            self.store, "ALP", on_date=DAY
        )
        self.assertEqual(station_board["count"], 1)
        self.assertEqual(
            station_board["notices"][0]["message"], "Trains delayed by a signal failure"
        )  # type: ignore[index]
        quiet_board = disruption_reports.station_notices(self.store, "CRD", on_date=DAY)
        self.assertEqual(quiet_board["count"], 0)
        disruption_notices.withdraw_notice(self.store, "pat", notice.reference)
        self.assertEqual(
            disruption_reports.station_notices(self.store, "ALP", on_date=DAY)["count"],
            0,
        )
        with self.assert_error("notice_not_issued"):
            disruption_notices.withdraw_notice(self.store, "pat", notice.reference)
        detail = disruption_reports.disruption_detail(
            self.store, notice_event.reference
        )
        self.assertEqual(len(detail["notices"]), 1)  # type: ignore[arg-type]

    def test_resolving_withdraws_planned_alterations_and_closes_event(self) -> None:
        closing_event = self.declare()
        planned = self.alter(closing_event.reference, "retime", delay_min=20)
        disruptions.transition_disruption(
            self.store,
            "pat",
            closing_event.reference,
            "resolved",
            on_date=DAY,
            at_min=parse_clock("09:45"),
        )
        withdrawn = disruption_alterations.get_alteration(self.store, planned.reference)
        self.assertEqual(withdrawn.status, "withdrawn")
        with self.assert_error("disruption_not_live"):
            self.alter(closing_event.reference, "cancel")
        with self.assert_error("disruption_not_live"):
            disruption_notices.issue_notice(
                self.store,
                "sam",
                closing_event.reference,
                channel="online",
                message="All clear",
                issued_on=DAY,
                issued_min=parse_clock("09:50"),
            )
        closed_eligibility = disruption_reports.compensation_eligibility(
            self.store, closing_event.reference
        )
        self.assertEqual(closed_eligibility["tickets"], 0)
        self.assertFalse(closed_eligibility["partial"])

    def test_affected_services_and_range_report(self) -> None:
        report_event = self.declare()
        build_service(self.store, "IC2", dep="11:00", publish=True)
        planned_retime = self.alter(report_event.reference, "retime", delay_min=40)
        affected = disruption_reports.affected_services(
            self.store, report_event.reference
        )
        self.assertEqual(affected["count"], 2)
        flagged = {
            row["service"]: row["already_altered"] for row in affected["services"]
        }  # type: ignore[union-attr]
        self.assertEqual(flagged, {"IC1": True, "IC2": False})
        disruption_alterations.transition_alteration(
            self.store, "pat", planned_retime.reference, "applied"
        )
        disruptions.transition_disruption(
            self.store,
            "pat",
            report_event.reference,
            "resolved",
            on_date=DAY,
            at_min=parse_clock("10:30"),
        )
        other = self.declare(
            cause="weather", station="BRK", title="Flooding at Brookfield"
        )
        disruption_alterations.add_alteration(
            self.store, "sam", other.reference, "IC2", DAY, kind="cancel"
        )
        report = disruption_reports.disruption_report(self.store, DAY, DAY)
        self.assertEqual(report["disruptions"], 2)
        self.assertEqual(report["resolved"], 1)
        self.assertEqual(report["total_duration_min"], 120)
        self.assertEqual(report["mean_duration_min"], 120.0)
        self.assertEqual(report["alterations_by_kind"], {"cancel": 1, "retime": 1})
        self.assertEqual(report["cancellations"], 1)
        self.assertTrue(report["partial"])


class DisruptionCliTests(TicketingTestCase):
    """The whole disruption flow through the real CLI entry point."""

    seats = 10

    def run_disruption_cli(self, *argv: str) -> tuple[int, dict[str, object]]:
        out, err = io.StringIO(), io.StringIO()
        db_path = str(Path(self.tmp.name) / "network.db")
        code = main(["--db", db_path, "--json", *argv], out=out, err=err)
        payload = json.loads(out.getvalue()) if out.getvalue().strip() else {}
        return code, payload

    def test_declare_alter_notice_resolve_through_cli(self) -> None:
        self.sell()
        declare_code, declared = self.run_disruption_cli(
            "--actor",
            "sam",
            "disruption",
            "declare",
            "--cause",
            "signal_failure",
            "--severity",
            "major",
            "--title",
            "Signal failure at Alpine Central",
            "--on",
            DAY,
            "--at",
            "08:30",
            "--station",
            "ALP",
            "--expected-end",
            "11:00",
        )
        self.assertEqual(declare_code, 0)
        reference = str(declared["reference"])
        self.assertTrue(reference.startswith("D"))
        alter_code, alteration = self.run_disruption_cli(
            "--actor",
            "sam",
            "disruption",
            "alter",
            reference,
            "IC1",
            DAY,
            "--kind",
            "retime",
            "--delay-min",
            "45",
        )
        self.assertEqual(alter_code, 0)
        self.assertEqual(alteration["kind"], "retime")
        notice_code, notice = self.run_disruption_cli(
            "--actor",
            "sam",
            "disruption",
            "notice",
            reference,
            "--channel",
            "station",
            "--station",
            "ALP",
            "--message",
            "Trains delayed by a signal failure",
            "--on",
            DAY,
            "--at",
            "08:40",
        )
        self.assertEqual(notice_code, 0)
        self.assertEqual(notice["channel"], "station")
        board_code, board = self.run_disruption_cli(
            "disruption", "board", "ALP", "--on", DAY
        )
        self.assertEqual(board_code, 1)  # live notices: a partial answer
        self.assertEqual(board["count"], 1)
        summary_code, summary = self.run_disruption_cli(
            "disruption", "summary", reference
        )
        self.assertEqual(summary_code, 1)  # still live, so partial
        self.assertEqual(summary["alterations_by_kind"], {"retime": 1})
        eligibility_code, eligibility = self.run_disruption_cli(
            "disruption", "eligibility", reference
        )
        self.assertEqual(eligibility_code, 1)
        self.assertEqual(eligibility["tickets"], 1)
        resolve_code, resolved = self.run_disruption_cli(
            "--actor",
            "pat",
            "disruption",
            "resolve",
            reference,
            "--on",
            DAY,
            "--at",
            "10:15",
        )
        self.assertEqual(resolve_code, 0)
        self.assertEqual(resolved["duration_min"], 105)
        report_code, report = self.run_disruption_cli(
            "disruption", "report", "--from", DAY, "--to", DAY
        )
        self.assertEqual(report_code, 0)
        self.assertEqual(report["disruptions"], 1)
        self.assertEqual(report["mean_duration_min"], 105.0)


if __name__ == "__main__":
    unittest.main()
