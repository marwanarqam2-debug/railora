"""Station operations through the CLI: every ops-* leaf answers."""

from __future__ import annotations

import unittest

from railora import station_cleaning, station_crowd
from railora_fixtures import DAY
from test_station_operations import StationOpsTestCase


class StationOpsCliTests(StationOpsTestCase):
    def test_staffing_and_coverage_leaves(self) -> None:
        shift = self.cli_ok(
            "station",
            "ops-shift-plan",
            "ALP",
            "MGR1",
            "--duty",
            "duty_manager",
            "--date",
            DAY,
            "--from-time",
            "06:00",
            "--to-time",
            "14:00",
        )
        self.assertEqual(shift["duty"], "duty_manager")
        reference = str(shift["reference"])
        shown = self.cli_ok("station", "ops-shift-show", reference)
        self.assertEqual(shown["reference"], reference)
        active = self.cli_ok("station", "ops-shift-activate", reference)
        self.assertEqual(active["status"], "active")
        listing = self.cli_ok(
            "station", "ops-shift-list", "--station", "ALP", "--date", DAY
        )
        self.assertEqual(len(listing), 1)  # type: ignore[arg-type]
        coverage = self.cli_partial("station", "ops-coverage", "ALP", DAY)
        self.assertEqual(coverage["minimum_duties_missing"], ["platform", "gateline"])
        report = self.cli_report("ops-staffing-report")
        self.assertEqual(report["shifts"], 1)
        completed = self.cli_ok("station", "ops-shift-complete", reference)
        self.assertEqual(completed["status"], "completed")

    def test_dispatch_leaves(self) -> None:
        dispatch = self.cli_ok(
            "station",
            "ops-dispatch-plan",
            "ALP",
            "IC1",
            DAY,
            "--platform",
            "1",
            "--dispatcher",
            "DSP1",
        )
        reference = str(dispatch["reference"])
        checked = self.cli_ok(
            "station",
            "ops-dispatch-checklist",
            reference,
            "--doors-checked",
            "--platform-clear",
            "--signal-observed",
        )
        self.assertTrue(checked["checklist_complete"])
        ready = self.cli_ok("station", "ops-dispatch-ready", reference, "--at", "08:59")
        self.assertEqual(ready["status"], "ready")
        held = self.cli_ok(
            "station", "ops-dispatch-held", reference, "--reason", "late runner"
        )
        self.assertEqual(held["hold_reason"], "late runner")
        self.cli_ok("station", "ops-dispatch-ready", reference, "--at", "09:03")
        departed = self.cli_ok(
            "station", "ops-dispatch-departed", reference, "--at", "09:05"
        )
        self.assertEqual(departed["delay_min"], 5)
        listing = self.cli_ok("station", "ops-dispatch-list", "--station", "ALP")
        self.assertEqual(len(listing), 1)  # type: ignore[arg-type]
        report = self.cli_report("ops-dispatch-report")
        self.assertEqual(report["stations"][0]["dispatched"], 1)  # type: ignore[index]

    def test_crowd_and_drill_leaves(self) -> None:
        count = self.cli_ok(
            "station",
            "ops-crowd-count",
            "ALP",
            "--area",
            "concourse",
            "--date",
            DAY,
            "--at",
            "08:30",
            "--headcount",
            "260",
            "--capacity",
            "200",
        )
        self.assertEqual(count["level"], "critical")
        counts = self.cli_ok("station", "ops-crowd-counts", "--station", "ALP")
        self.assertEqual(len(counts), 1)  # type: ignore[arg-type]
        control = self.cli_ok(
            "station",
            "ops-crowd-control-plan",
            "ALP",
            "--kind",
            "queue",
            "--area",
            "concourse",
            "--date",
            DAY,
            "--from-time",
            "08:30",
            "--to-time",
            "11:00",
            "--reason",
            "critical concourse count",
        )
        reference = str(control["reference"])
        self.cli_ok("station", "ops-crowd-control-activate", reference)
        lifted = self.cli_ok(
            "station", "ops-crowd-control-lift", reference, "--at", "10:45"
        )
        self.assertEqual(lifted["status"], "lifted")
        controls = self.cli_ok("station", "ops-crowd-controls", "--station", "ALP")
        self.assertEqual(len(controls), 1)  # type: ignore[arg-type]
        report = self.cli_report("ops-crowd-report")
        self.assertEqual(report["areas"][0]["critical_counts"], 1)  # type: ignore[index]
        drill = self.cli_ok(
            "station",
            "ops-drill-schedule",
            "ALP",
            "--date",
            DAY,
            "--muster-point",
            "Forecourt",
            "--participants",
            "30",
        )
        done = self.cli_ok(
            "station",
            "ops-drill-complete",
            str(drill["reference"]),
            "--participants",
            "30",
            "--evacuated",
            "30",
            "--duration-min",
            "7",
            "--outcome",
            "pass",
        )
        self.assertEqual(done["outcome"], "pass")
        drills = self.cli_ok("station", "ops-drills", "--station", "ALP")
        self.assertEqual(len(drills), 1)  # type: ignore[arg-type]
        due = self.cli_partial("station", "ops-drills-due", "--on", DAY)
        due_stations = {entry["station"] for entry in due["due"]}  # type: ignore[union-attr]
        self.assertEqual(due_stations, {"BRK", "CRD"})

    def test_care_and_cleaning_leaves(self) -> None:
        case = self.cli_ok(
            "station",
            "ops-case-report",
            "ALP",
            "--kind",
            "lost_child",
            "--date",
            DAY,
            "--at",
            "10:00",
            "--description",
            "red coat",
            "--age-band",
            "5_11",
            "--last-seen",
            "platform 1",
        )
        reference = str(case["reference"])
        self.cli_ok("station", "ops-case-searching", reference)
        open_cases = self.cli_ok("station", "ops-cases-open", "--station", "ALP")
        self.assertEqual(len(open_cases), 1)  # type: ignore[arg-type]
        reunited = self.cli_ok(
            "station",
            "ops-case-reunited",
            reference,
            "--found-at",
            "10:18",
            "--reunited-with",
            "father, ID checked",
        )
        self.assertEqual(reunited["minutes_to_reunion"], 18)
        cases = self.cli_ok("station", "ops-cases", "--station", "ALP")
        self.assertEqual(len(cases), 1)  # type: ignore[arg-type]
        report = self.cli_report("ops-care-report")
        self.assertEqual(report["reunited"], 1)
        cleaning = self.cli_ok(
            "station",
            "ops-cleaning-record",
            "ALP",
            "--area",
            "toilets",
            "--score",
            "58",
            "--inspector",
            "Pat",
            "--date",
            DAY,
            "--defects",
            "litter and a blocked cubicle",
        )
        self.assertEqual(cleaning["grade"], "poor")
        remedial = self.cli_ok(
            "station",
            "ops-cleaning-remedial-done",
            str(cleaning["reference"]),
            "--on",
            "2026-12-27",
        )
        self.assertEqual(remedial["remedial_status"], "done")
        listing = self.cli_ok("station", "ops-cleaning-list", "--station", "ALP")
        self.assertEqual(len(listing), 1)  # type: ignore[arg-type]
        cleaning_report = self.cli_report("ops-cleaning-report")
        self.assertEqual(cleaning_report["stations"][0]["poor"], 1)  # type: ignore[index]

    def test_gateline_information_and_scorecard_leaves(self) -> None:
        count = self.cli_ok(
            "station",
            "ops-gateline-count",
            "ALP",
            "GATE1",
            "--date",
            DAY,
            "--from-time",
            "08:00",
            "--to-time",
            "09:00",
            "--entries",
            "400",
            "--exits",
            "200",
            "--rejected",
            "12",
        )
        self.assertEqual(count["passengers"], 600)
        counts = self.cli_ok("station", "ops-gateline-counts", "--station", "ALP")
        self.assertEqual(len(counts), 1)  # type: ignore[arg-type]
        failure = self.cli_ok(
            "station",
            "ops-gate-failure",
            "ALP",
            "GATE2",
            "--kind",
            "stuck_closed",
            "--date",
            DAY,
            "--at",
            "08:10",
            "--passengers-affected",
            "75",
        )
        self.assertTrue(failure["crowd_risk"])
        repaired = self.cli_ok(
            "station",
            "ops-gate-repair",
            str(failure["reference"]),
            "--at",
            "08:40",
            "--note",
            "belt replaced",
        )
        self.assertEqual(repaired["downtime_min"], 30)
        failures = self.cli_ok("station", "ops-gate-failures", "--station", "ALP")
        self.assertEqual(len(failures), 1)  # type: ignore[arg-type]
        gateline = self.cli_report("ops-gateline-report")
        self.assertEqual(gateline["stations"][0]["passengers"], 600)  # type: ignore[index]
        check = self.cli_ok(
            "station",
            "ops-info-check",
            "ALP",
            "--channel",
            "display",
            "--date",
            DAY,
            "--at",
            "08:50",
            "--subject",
            "departure board",
            "--inaccurate",
            "--discrepancy",
            "wrong platform shown",
            "--platform",
            "1",
        )
        corrected = self.cli_ok(
            "station", "ops-info-correct", str(check["reference"]), "--at", "09:02"
        )
        self.assertEqual(corrected["wrong_for_min"], 12)
        checks = self.cli_ok("station", "ops-info-checks", "--station", "ALP")
        self.assertEqual(len(checks), 1)  # type: ignore[arg-type]
        info = self.cli_report("ops-info-report")
        self.assertEqual(info["channels"][0]["accuracy_percent"], 0.0)  # type: ignore[index]
        card = self.cli_partial(
            "station",
            "ops-scorecard",
            "ALP",
            "--from",
            "2026-12-01",
            "--to",
            "2026-12-31",
        )
        self.assertEqual(card["station"], "ALP")
        self.assertIn("gateline", card["components"])  # type: ignore[arg-type]
        ranked = self.cli_report("ops-scorecards")
        self.assertEqual(len(ranked["stations"]), 3)  # type: ignore[arg-type]

    def test_ops_errors_are_typed(self) -> None:
        code, _out, err = self.run_cli_text(
            "station", "ops-shift-show", "SS00000000", json_output=True
        )
        self.assertEqual(code, 1)
        self.assertIn("not_found", err)
        code, _out, err = self.run_cli_text(
            "station",
            "ops-crowd-count",
            "ALP",
            "--area",
            "roof",
            "--date",
            DAY,
            "--at",
            "08:30",
            "--headcount",
            "10",
            "--capacity",
            "100",
            json_output=True,
        )
        self.assertEqual(code, 2)
        self.assertIn("validation_error", err)


class HandbookCliTests(StationOpsTestCase):
    def test_handbook_index_show_and_search(self) -> None:
        index = self.cli_ok("station", "ops-handbook")
        codes = [topic["code"] for topic in index["topics"]]  # type: ignore[union-attr]
        self.assertIn("dispatch-procedure", codes)
        self.assertIn("lost-child", codes)
        self.assertEqual(index["count"], len(codes))
        topic = self.cli_ok("station", "ops-handbook-show", "crowd-counting")
        self.assertEqual(topic["register"], "crowd_counts")
        self.assertIn("sixty percent", str(topic["summary"]))
        hits = self.cli_ok("station", "ops-handbook-search", "muster")
        hit_codes = [hit["code"] for hit in hits]  # type: ignore[union-attr]
        self.assertIn("evacuation-drill", hit_codes)
        by_register = self.cli_ok("station", "ops-handbook-register", "crowd_counts")
        register_codes = [topic["code"] for topic in by_register]  # type: ignore[union-attr]
        self.assertIn("crowd-counting", register_codes)
        self.assertIn("crowd-sensors", register_codes)
        code, _out, err = self.run_cli_text(
            "station", "ops-handbook-show", "no-such-topic", json_output=True
        )
        self.assertEqual(code, 1)
        self.assertIn("handbook_topic_not_found", err)


class DigestCliTests(StationOpsTestCase):
    def test_digest_joins_the_day_and_names_attention(self) -> None:
        crowd_kwargs = {"area": "concourse", "counted_on": DAY, "counted_min": 510}
        station_crowd.record_count(
            self.store, "sam", "ALP", headcount=260, capacity=200, **crowd_kwargs
        )
        digest = self.cli_partial("station", "ops-digest", "ALP", "--on", DAY)
        self.assertEqual(digest["station"], "ALP")
        self.assertEqual(digest["crowd"]["critical_counts"], 1)  # type: ignore[index]
        attention = " ".join(digest["attention"])  # type: ignore[arg-type]
        self.assertIn("concourse critical at 130% of capacity", attention)
        self.assertIn("minimum duties unstaffed", attention)
        self.assertIn("evacuation drill overdue", attention)
        self.assertTrue(digest["evacuation"]["drill_overdue"])  # type: ignore[index]

    def test_digest_quiet_station_still_reports(self) -> None:
        digest = self.cli_partial("station", "ops-digest", "BRK", "--on", DAY)
        self.assertEqual(digest["gateline"]["passengers"], 0)  # type: ignore[index]
        self.assertEqual(digest["dispatch"]["planned"], 0)  # type: ignore[index]
        self.assertIsNone(digest["crowd"]["peak_occupancy_percent"])  # type: ignore[index]


class SnapshotCliTests(StationOpsTestCase):
    def test_snapshot_counts_registers_and_open_work(self) -> None:
        cleaning_kwargs = {"area": "toilets", "score": 55, "inspector": "Pat"}
        station_cleaning.record_cleaning(
            self.store,
            "sam",
            "ALP",
            inspected_on=DAY,
            defects="blocked cubicle",
            **cleaning_kwargs,
        )
        snapshot = self.cli_partial("station", "ops-snapshot", "--station", "ALP")
        by_register = {entry["register"]: entry for entry in snapshot["registers"]}  # type: ignore[union-attr]
        self.assertEqual(by_register["cleaning_inspections"]["records"], 1)
        self.assertEqual(by_register["cleaning_inspections"]["open_work"], 1)
        self.assertIn(
            "cleaning-presentation", by_register["cleaning_inspections"]["handbook"]
        )
        self.assertGreaterEqual(snapshot["total_records"], 1)  # type: ignore[arg-type]
        quiet = self.cli_ok("station", "ops-snapshot", "--station", "CRD")
        self.assertEqual(quiet["total_records"], 0)


class ReadinessCliTests(StationOpsTestCase):
    def test_readiness_ranks_attention_first(self) -> None:
        readiness = self.cli_ok("station", "ops-readiness", "--on", DAY)
        stations = readiness["stations"]  # type: ignore[assignment]
        self.assertEqual(len(stations), 3)
        counts = [entry["attention_count"] for entry in stations]
        self.assertEqual(counts, sorted(counts, reverse=True))
        self.assertEqual(readiness["date"], DAY)
        self.assertIn(stations[0]["band"], ("watch", "strained", "critical"))


class ReadinessBandTests(StationOpsTestCase):
    def test_bands_follow_attention_count(self) -> None:
        from railora.station_readiness import _readiness_band

        self.assertEqual(_readiness_band(0), "ready")
        self.assertEqual(_readiness_band(1), "watch")
        self.assertEqual(_readiness_band(2), "watch")
        self.assertEqual(_readiness_band(3), "strained")
        self.assertEqual(_readiness_band(5), "strained")
        self.assertEqual(_readiness_band(6), "critical")
        self.assertEqual(_readiness_band(20), "critical")

    def test_snapshot_open_work_counts_only_live_registers(self) -> None:
        from railora import station_snapshot

        empty = station_snapshot.station_ops_snapshot(self.store, "CRD")
        self.assertEqual(empty["total_records"], 0)
        self.assertEqual(empty["total_open_work"], 0)
        self.assertFalse(empty["partial"])
        registers = {entry["register"] for entry in empty["registers"]}  # type: ignore[union-attr]
        self.assertIn("station_shifts", registers)
        self.assertIn("information_checks", registers)
        self.assertEqual(len(registers), 10)


if __name__ == "__main__":
    unittest.main()
