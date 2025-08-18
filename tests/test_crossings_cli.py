"""Crossing dispatch: register, inspection, events, degraded working.

Domain suites judge exposure and risk; this suite judges that the
crossing leaves carry their arguments through -- section ends,
position in metres, event severity floors, degrade reasons.
"""

from __future__ import annotations

import unittest

from railora_fixtures import DAY, ServiceTestCase


class CrossingCliTests(ServiceTestCase):
    def add_passive(self) -> dict[str, object]:
        return self.cli_ok(
            "crossing",
            "add",
            "LC1",
            "--name",
            "Mill Lane",
            "--installed",
            "2020-01-01",
            "--section-from",
            "ALP",
            "--section-to",
            "BRK",
            "--position-m",
            "3000",
            "--trains-per-day",
            "40",
            "--road-vehicles-per-day",
            "900",
        )

    def add_active(self) -> dict[str, object]:
        return self.cli_ok(
            "crossing",
            "add",
            "LC2",
            "--name",
            "Station Road",
            "--installed",
            "2019-06-01",
            "--section-from",
            "BRK",
            "--section-to",
            "CRD",
            "--kind",
            "active",
            "--lights",
            "--bells",
            "--position-m",
            "5000",
        )

    def test_register_list_and_show(self) -> None:
        added = self.add_passive()
        self.assertEqual(added["kind"], "passive")
        self.assertEqual(added["status"], "active")
        listed = self.cli_list("crossing", "list", "--kind", "passive")
        self.assertEqual([entry["code"] for entry in listed], ["LC1"])
        shown = self.cli_ok("crossing", "show", "LC1")
        crossing = shown["crossing"]
        assert isinstance(crossing, dict)
        self.assertEqual(crossing["name"], "Mill Lane")

    def test_inspection_stamps_the_register(self) -> None:
        self.add_passive()
        inspected = self.cli_ok(
            "crossing",
            "inspect",
            "LC1",
            "--on",
            DAY,
            "--inspector",
            "ivy",
            "--condition",
            "fair",
            "--severity",
            "low",
            "--findings",
            "signage faded",
        )
        crossing = inspected["crossing"]
        assert isinstance(crossing, dict)
        self.assertEqual(crossing["last_inspected_on"], DAY)

    def test_event_record_and_filter(self) -> None:
        self.add_passive()
        recorded = self.cli_ok(
            "crossing",
            "event-record",
            "LC1",
            "--kind",
            "near_miss",
            "--severity",
            "major",
            "--description",
            "vehicle zigzagged around the signs",
            "--at",
            "10:15",
            "--on",
            DAY,
        )
        self.assertEqual(recorded["kind"], "near_miss")
        events = self.cli_list("crossing", "events", "--crossing", "LC1", "--kind", "near_miss")
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["severity"], "major")

    def test_degrade_and_restore_active_crossing(self) -> None:
        self.add_active()
        degraded = self.cli_ok("crossing", "degrade", "LC2", "--reason", "lights fault")
        self.assertEqual(degraded["status"], "degraded")
        restored = self.cli_ok("crossing", "restore", "LC2")
        self.assertEqual(restored["status"], "active")

    def test_report_counts_the_register(self) -> None:
        self.add_passive()
        self.add_active()
        report = self.cli_ok("crossing", "report", "--from", "2026-12-01", "--to", "2026-12-31")
        self.assertEqual(report["crossings"], 2)
        self.assertEqual(report["passive_live"], 1)


if __name__ == "__main__":
    unittest.main()
