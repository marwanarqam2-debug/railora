"""Lineside inspections, trespass hotspots, CLI leaves, v54 upgrade."""

from __future__ import annotations

import unittest
from datetime import date

from railora import crossing_reports as reports
from railora import crossings, lineside
from railora.values import parse_clock
from railora_fixtures import DAY, ServiceTestCase, table_names, upgraded_store
from test_crossings import CrossingTestCase


class LinesideInspectionTests(CrossingTestCase):
    def inspect_lineside(self, **overrides: object) -> lineside.LinesideInspection:
        options: dict[str, object] = {
            "inspection_kind": "fencing",
            "from_m": 2800,
            "to_m": 3400,
            "condition_grade": "poor",
            "inspected_on": DAY,
            "inspector": "jo",
            "defects": "two posts rotted, wire slack",
            **overrides,
        }
        return lineside.record_inspection(self.store, "sam", "ALP", "BRK", **options)  # type: ignore[arg-type]

    def test_remedial_clock_by_grade(self) -> None:
        poor = self.inspect_lineside()
        self.assertEqual(poor.remedial_due_on, "2027-01-23")
        self.assertEqual(poor.remedial_status, "open")
        self.assertEqual(poor.length_m, 600)
        critical = self.inspect_lineside(
            condition_grade="critical",
            defects="fence down across cess",
            from_m=5000,
            to_m=5400,
        )
        self.assertEqual(critical.remedial_due_on, "2026-12-31")
        good = self.inspect_lineside(condition_grade="good", defects="", from_m=6000, to_m=6600)
        self.assertEqual(good.remedial_status, "none")
        self.assertIsNone(good.remedial_due_on)

    def test_grade_and_defects_must_agree(self) -> None:
        with self.assert_error("lineside_defects"):
            self.inspect_lineside(condition_grade="good")
        with self.assert_error("lineside_defects"):
            self.inspect_lineside(defects="")
        with self.assert_error("lineside_remedial"):
            self.inspect_lineside(condition_grade="good", defects="", remedial_due_on="2027-01-01")

    def test_stretch_rules(self) -> None:
        with self.assert_error("lineside_stretch"):
            self.inspect_lineside(from_m=3400, to_m=3400)
        with self.assert_error("lineside_stretch"):
            self.inspect_lineside(to_m=18401)

    def test_vegetation_blinding_a_crossing(self) -> None:
        self.add_crossing()
        inspection = self.inspect_lineside(
            inspection_kind="vegetation",
            defects="hedge over the sighting triangle",
            vegetation_height_cm=240,
            crossing_code="LC1",
            sighting_obstructed=True,
        )
        self.assertTrue(inspection.sighting_obstructed)
        dated = inspection.dated_dict(date(2027, 2, 1))
        self.assertTrue(dated["remedial_overdue"])
        self.assertEqual(dated["remedial_overdue_days"], 9)
        with self.assert_error("lineside_sighting_crossing"):
            self.inspect_lineside(
                inspection_kind="vegetation", defects="hedge", sighting_obstructed=True
            )
        with self.assert_error("lineside_crossing_stretch"):
            self.inspect_lineside(
                inspection_kind="vegetation",
                defects="hedge",
                crossing_code="LC1",
                from_m=5000,
                to_m=5600,
                sighting_obstructed=True,
            )
        with self.assert_error("lineside_vegetation_height"):
            self.inspect_lineside(vegetation_height_cm=100)

    def test_remedial_completion(self) -> None:
        inspection = self.inspect_lineside()
        done = lineside.complete_remedial(
            self.store,
            "sam",
            inspection.reference,
            done_on="2027-01-10",
            note="posts replaced",
        )
        self.assertEqual(done.remedial_status, "done")
        with self.assert_error("lineside_remedial_status"):
            lineside.complete_remedial(
                self.store, "sam", inspection.reference, done_on="2027-01-11"
            )
        listed = lineside.list_inspections(self.store, remedial="done")
        self.assertEqual(len(listed), 1)

    def test_lineside_summary(self) -> None:
        self.add_crossing()
        self.inspect_lineside(
            inspection_kind="vegetation",
            defects="hedge",
            crossing_code="LC1",
            sighting_obstructed=True,
            vegetation_height_cm=200,
        )
        summary = reports.lineside_summary(self.store, "2027-02-01")
        self.assertEqual(summary["remedial_overdue"], 1)
        rows = summary["by_section"]
        self.assertTrue(isinstance(rows, list))
        self.assertEqual(rows[0]["sighting_obstructed"], 1)  # type: ignore[index]


class TrespassTests(CrossingTestCase):
    def report(self, **overrides: object) -> lineside.TrespassReport:
        options: dict[str, object] = {
            "position_m": 3100,
            "kind": "trespass",
            "reported_on": DAY,
            "reported_min": parse_clock("07:45"),
            "description": "shortcut across the cess",
            **overrides,
        }
        return lineside.report_trespass(self.store, "jo", "ALP", "BRK", **options)  # type: ignore[arg-type]

    def test_report_close_and_list(self) -> None:
        self.add_crossing()
        report = self.report(crossing_code="LC1")
        self.assertEqual(report.status, "open")
        self.assertEqual(report.to_dict()["reported_at"], "07:45")
        with self.assert_error("trespass_position"):
            self.report(position_m=99999)
        closed = lineside.close_trespass(
            self.store,
            "sam",
            report.reference,
            closed_on=DAY,
            note="gap fenced",
        )
        self.assertEqual(closed.status, "closed")
        with self.assert_error("trespass_closed"):
            lineside.close_trespass(self.store, "sam", report.reference, closed_on=DAY)
        self.assertEqual(lineside.list_trespass(self.store, report_status="open"), [])

    def test_hotspots_weight_near_misses(self) -> None:
        for offset in (0, 40, 90):
            self.report(position_m=3100 + offset, kind="near_miss")
        self.report(position_m=8200, kind="livestock")
        hotspots = lineside.trespass_hotspots(self.store, "2026-12-01", "2026-12-31")
        self.assertEqual(hotspots["total_reports"], 4)
        self.assertEqual(hotspots["hotspot_count"], 1)
        entries = hotspots["hotspots"]
        self.assertEqual(type(entries), list)
        self.assertEqual(entries[0]["bucket_from_m"], 3000)  # type: ignore[index]
        self.assertEqual(entries[0]["weighted_score"], 9)  # type: ignore[index]
        self.assertFalse(entries[1]["hotspot"])  # type: ignore[index]


class CrossingCliTests(ServiceTestCase):
    def test_cli_round_trip(self) -> None:
        added = self.cli_ok(
            "crossing",
            "add",
            "LC1",
            "--name",
            "Mill Lane",
            "--section-from",
            "ALP",
            "--section-to",
            "BRK",
            "--position-m",
            "3000",
            "--installed",
            "2020-01-01",
            "--kind",
            "active",
            "--lights",
            "--bells",
            "--road-speed-kmh",
            "50",
            "--sight-distance-m",
            "150",
            "--trains-per-day",
            "40",
            "--road-vehicles-per-day",
            "2000",
        )
        self.assertEqual(added["protection"], "lights_and_bells")
        event = self.cli_ok(
            "crossing",
            "event-record",
            "LC1",
            "--kind",
            "misuse",
            "--severity",
            "minor",
            "--on",
            DAY,
            "--at",
            "08:00",
            "--description",
            "zigzag around lights",
        )
        self.assertEqual(event["status"], "open")
        assessment = self.cli_ok(
            "crossing",
            "assess",
            "LC1",
            "--on",
            DAY,
            "--assessor",
            "jo",
            "--recommendation",
            "fit barriers",
        )
        self.assertEqual(assessment["risk_band"], "high")
        proposal = self.cli_ok(
            "crossing",
            "propose",
            "LC1",
            "--kind",
            "upgrade",
            "--title",
            "Fit barriers",
            "--cost",
            "500000.00",
            "--annual-benefit",
            "80000.00",
            "--on",
            DAY,
        )
        self.assertEqual(proposal["payback_years"], 6.25)
        code, _payload = self.run_cli(
            "crossing",
            "proposal-decide",
            str(proposal["reference"]),
            "--decision",
            "approved",
            "--on",
            DAY,
        )
        self.assertEqual(code, 1)
        proposal_ref = str(proposal["reference"])
        code, decided = self.run_cli(
            "crossing",
            "proposal-decide",
            proposal_ref,
            "--decision",
            "approved",
            "--on",
            DAY,
            actor="jo",
        )
        self.assertEqual((code, decided["status"]), (0, "approved"))

    def test_cli_lineside_trespass_and_reports(self) -> None:
        self.cli_ok(
            "crossing",
            "add",
            "LC1",
            "--name",
            "Mill Lane East",
            "--section-from",
            "ALP",
            "--section-to",
            "BRK",
            "--position-m",
            "3100",
            "--installed",
            "2019-06-01",
        )
        inspection = self.cli_ok(
            "crossing",
            "lineside-inspect",
            "--section-from",
            "ALP",
            "--section-to",
            "BRK",
            "--kind",
            "vegetation",
            "--from-m",
            "2800",
            "--to-m",
            "3400",
            "--condition",
            "poor",
            "--on",
            DAY,
            "--inspector",
            "jo",
            "--defects",
            "hedge",
            "--vegetation-height-cm",
            "240",
            "--crossing",
            "LC1",
            "--sighting-obstructed",
        )
        self.assertEqual(inspection["remedial_status"], "open")
        trespass = self.cli_ok(
            "crossing",
            "trespass-report",
            "--section-from",
            "ALP",
            "--section-to",
            "BRK",
            "--position-m",
            "3200",
            "--kind",
            "near_miss",
            "--on",
            DAY,
            "--at",
            "07:45",
            "--description",
            "shortcut",
            "--crossing",
            "LC1",
        )
        self.assertEqual(trespass["kind"], "near_miss")
        hotspots = self.cli_ok(
            "crossing",
            "trespass-hotspots",
            "--from",
            "2026-12-01",
            "--to",
            "2026-12-31",
        )
        self.assertEqual(hotspots["total_reports"], 1)
        register = self.cli_ok("crossing", "risk-register", "--on", DAY)
        self.assertEqual(register["unassessed"], ["LC1"])
        report = self.cli_ok("crossing", "report", "--from", "2026-12-01", "--to", "2026-12-31")
        self.assertEqual(report["sighting_still_obstructed"], 1)
        code, listing = self.run_cli("crossing", "list", "--on", DAY)
        self.assertEqual((code, len(listing)), (0, 1))  # type: ignore[arg-type]
        self.assertEqual(listing[0]["code"], "LC1")  # type: ignore[index]


class MigrationTests(ServiceTestCase):
    def test_v53_database_upgrades_to_current(self) -> None:
        upgraded = upgraded_store(self.tmp.name, upto=53)
        try:
            self.assertEqual(upgraded.schema_version, 55)
            names = table_names(upgraded)
            for table in (
                "cleaning_inspections",
                "crossing_assessments",
                "crossing_events",
                "crossing_proposals",
                "crowd_controls",
                "crowd_counts",
                "evacuation_drills",
                "gateline_counts",
                "gateline_failures",
                "information_checks",
                "level_crossings",
                "lineside_inspections",
                "platform_dispatches",
                "station_shifts",
                "trespass_reports",
                "vulnerable_cases",
            ):
                self.assertIn(table, names)
        finally:
            upgraded.close()

    def test_crossing_register_survives_reopen(self) -> None:
        crossings.register_crossing(
            self.store,
            "sam",
            "LC1",
            name="Mill Lane",
            section_from="ALP",
            section_to="BRK",
            position_m=3000,
            installed_on="2020-01-01",
        )
        self.assertEqual(self.store.schema_version, 55)
        self.assertEqual(crossings.get_crossing(self.store, "LC1").kind, "passive")


if __name__ == "__main__":
    unittest.main()
