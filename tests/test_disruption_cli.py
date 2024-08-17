"""Disruption dispatch through the CLI: declare to resolve.

Control reaches for this group when the timetable breaks, yet it
had domain coverage only. These tests declare a track defect
through the CLI, activate it, alter IC1 around it, publish and
withdraw a passenger notice, then resolve it and read the report.
"""

from __future__ import annotations

from railora_fixtures import DAY, ServiceTestCase


class DisruptionCliTests(ServiceTestCase):
    def declare(self) -> dict[str, object]:
        return self.cli_ok(
            "disruption",
            "declare",
            "--cause",
            "track_defect",
            "--severity",
            "major",
            "--title",
            "Broken rail near Brookfield",
            "--on",
            DAY,
            "--at",
            "08:40",
            "--section-from",
            "ALP",
            "--section-to",
            "BRK",
            "--expected-end",
            "12:30",
        )

    def declare_active(self) -> str:
        reference = str(self.declare()["reference"])
        self.cli_ok("disruption", "activate", reference)
        return reference

    def test_declare_activate_show_summary_and_resolve(self) -> None:
        declared = self.declare()
        assert declared["status"] == "declared" and declared["cause"] == "track_defect"
        reference = str(declared["reference"])
        activated = self.cli_ok("disruption", "activate", reference)
        assert activated["status"] == "active"
        status, shown = self.run_cli("disruption", "show", reference)
        assert (
            status == 1 and shown["partial"] is True
        )  # live disruption, partial answer
        assert reference in str(shown) and "Broken rail" in str(shown)
        _status, summary = self.run_cli("disruption", "summary", reference)
        assert summary["reference"] == reference and summary["status"] == "active"
        listed = self.cli_list(
            "disruption", "list", "--cause", "track_defect", "--date", DAY
        )
        assert [row["reference"] for row in listed] == [reference]
        _status, affected = self.run_cli(
            "disruption", "affected", reference, "--date", DAY
        )
        assert affected["count"] == 1 and "IC1" in str(affected)
        _status, eligibility = self.run_cli("disruption", "eligibility", reference)
        assert isinstance(eligibility, dict) and eligibility
        resolved = self.cli_ok(
            "disruption", "resolve", reference, "--on", DAY, "--at", "12:05"
        )
        assert resolved["status"] == "resolved"
        report = self.cli_ok("disruption", "report", "--from", DAY, "--to", DAY)
        assert "track_defect" in str(report)

    def test_alteration_plan_apply_show_and_withdraw(self) -> None:
        reference = self.declare_active()
        planned = self.cli_ok(
            "disruption",
            "alter",
            reference,
            "IC1",
            DAY,
            "--note",
            "single-line working past the defect",
            "--delay-min",
            "25",
            "--kind",
            "retime",
        )
        assert planned["kind"] == "retime" and planned["delay_min"] == 25
        alteration = str(planned["reference"])
        shown = self.cli_ok("disruption", "alteration-show", alteration)
        assert shown["reference"] == alteration
        listed = self.cli_list("disruption", "alterations", "--disruption", reference)
        assert [row["reference"] for row in listed] == [alteration]
        withdrawn = self.cli_ok("disruption", "alteration-withdraw", alteration)
        assert withdrawn["status"] == "withdrawn"
        second = self.cli_ok(
            "disruption",
            "alter",
            reference,
            "IC1",
            DAY,
            "--at-station",
            "BRK",
            "--note",
            "turn back if the rail is not cleared",
            "--kind",
            "short_turn",
        )
        applied = self.cli_ok(
            "disruption", "alteration-apply", str(second["reference"])
        )
        assert applied["status"] == "applied" and applied["kind"] == "short_turn"

    def test_notice_publish_board_and_withdraw(self) -> None:
        reference = self.declare_active()
        notice = self.cli_ok(
            "disruption",
            "notice",
            reference,
            "--channel",
            "station",
            "--message",
            "Trains toward Carden are delayed by a track defect",
            "--on",
            DAY,
            "--at",
            "08:50",
            "--station",
            "BRK",
        )
        assert notice["channel"] == "station" and notice["status"] == "issued"
        notices = self.cli_list(
            "disruption", "notices", reference, "--status", "issued"
        )
        assert [row["reference"] for row in notices] == [notice["reference"]]
        _status, board = self.run_cli("disruption", "board", "BRK", "--on", DAY)
        assert board["count"] == 1 and "track defect" in str(board)
        withdrawn = self.cli_ok(
            "disruption", "notice-withdraw", str(notice["reference"])
        )
        assert withdrawn["status"] == "withdrawn"
        assert (
            self.cli_list("disruption", "notices", reference, "--status", "issued")
            == []
        )

    def test_cancel_a_declared_disruption(self) -> None:
        declared = self.cli_ok(
            "disruption",
            "declare",
            "--cause",
            "weather",
            "--severity",
            "minor",
            "--title",
            "Leaf fall reported at Carden",
            "--on",
            DAY,
            "--at",
            "07:15",
            "--station",
            "CRD",
        )
        cancelled = self.cli_ok("disruption", "cancel", str(declared["reference"]))
        assert cancelled["status"] == "cancelled"
        live = self.cli_list("disruption", "list", "--severity", "minor", "--date", DAY)
        assert live and live[0]["status"] == "cancelled"
