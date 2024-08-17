"""Depot dispatch through the CLI: roads, stabling, shunting.

The depot group had domain coverage but no suite driving its own
dispatch table, so a renamed leaf or a swapped road argument
would only surface for an operator. These tests walk the group
end to end on the service stage: a depot and its roads created
through the CLI, a unit stabled and departed, and a shunt move
planned, authorised by a second actor, and completed.
"""

from __future__ import annotations

from railora_fixtures import ServiceTestCase

NEXT = "2026-12-25"


class DepotCliTests(ServiceTestCase):
    def seed_depot(self) -> None:
        self.cli_ok(
            "depot", "add", "ALPD", "--station", "ALP", "--name", "Alpine Depot"
        )
        self.cli_ok(
            "depot",
            "road-add",
            "ALPD",
            "RD1",
            "--kind",
            "stabling",
            "--length-m",
            "100",
        )
        self.cli_ok(
            "depot",
            "road-add",
            "ALPD",
            "RD2",
            "--kind",
            "maintenance",
            "--length-m",
            "60",
            "--electrified",
        )

    def test_add_list_show_and_road_lifecycle(self) -> None:
        self.seed_depot()
        listed = self.cli_list("depot", "list", "--station", "ALP")
        self.assertEqual([row["code"] for row in listed], ["ALPD"])
        shown = self.cli_ok("depot", "show", "ALPD")
        roads = shown["roads"]
        assert isinstance(roads, list)
        self.assertEqual({road["code"] for road in roads}, {"RD1", "RD2"})
        closed = self.cli_ok("depot", "road-close", "ALPD", "RD2")
        self.assert_fields(closed, code="RD2", status="closed")
        reopened = self.cli_ok("depot", "road-open", "ALPD", "RD2")
        self.assertEqual(reopened["status"], "open")
        open_roads = self.cli_list("depot", "road-list", "ALPD", "--status", "open")
        self.assertEqual(len(open_roads), 2)

    def test_stable_list_depart_and_report(self) -> None:
        self.seed_depot()
        self.add_dmu()
        stabled = self.cli_ok(
            "depot", "stable", "ALPD", "RD1", "DMU1", "--on", NEXT, "--at", "22:00"
        )
        self.assert_fields(stabled, unit_code="DMU1", road_code="RD1", status="stabled")
        live = self.cli_list(
            "depot", "stabling-list", "--depot", "ALPD", "--status", "stabled"
        )
        self.assertEqual([row["unit_code"] for row in live], ["DMU1"])
        report = self.cli_ok("depot", "report", "--depot", "ALPD", "--on", NEXT)
        self.assertIn("ALPD", str(report))
        departed = self.cli_ok(
            "depot", "depart", str(stabled["reference"]), "--on", NEXT, "--at", "23:30"
        )
        self.assertEqual(departed["status"], "departed")

    def test_shunt_plan_authorise_and_complete(self) -> None:
        self.seed_depot()
        self.add_dmu("DMU7")
        self.add_driver("DRV9")
        self.add_crew("SHU9", "shunter")
        self.cli_ok(
            "depot", "stable", "ALPD", "RD2", "DMU7", "--on", NEXT, "--at", "21:45"
        )
        planned = self.cli_ok(
            "depot",
            "shunt-plan",
            "ALPD",
            "DMU7",
            "--from-road",
            "RD2",
            "--to-road",
            "RD1",
            "--on",
            NEXT,
            "--start",
            "23:05",
            "--end",
            "23:25",
            "--driver",
            "DRV9",
            "--shunter",
            "SHU9",
            "--reason",
            "clear the maintenance road",
        )
        self.assert_fields(planned, from_road="RD2", to_road="RD1", minutes=20)
        reference = str(planned["reference"])
        moves = self.cli_list("depot", "shunt-list", "--depot", "ALPD", "--on", NEXT)
        self.assertIn(reference, {row["reference"] for row in moves})
        status, authorised = self.run_cli(
            "depot", "shunt-authorise", reference, actor="jo"
        )
        self.assertEqual(status, 0, authorised)
        self.assertEqual(authorised["status"], "authorised")
        completed = self.cli_ok("depot", "shunt-complete", reference)
        self.assert_fields(completed, status="completed", to_road="RD1")
        live = self.cli_list("depot", "stabling-list", "--status", "stabled")
        self.assertEqual(
            [(row["unit_code"], row["road_code"]) for row in live], [("DMU7", "RD1")]
        )

    def test_close_depot_and_unknown_depot_refused(self) -> None:
        self.seed_depot()
        status, payload = self.run_cli("depot", "show", "ZZZZ")
        self.assertNotEqual(status, 0)
        self.assertEqual(payload, {})
        closed = self.cli_ok("depot", "close", "ALPD")
        self.assert_fields(closed, code="ALPD", status="closed")
        self.assertEqual(self.cli_list("depot", "list", "--status", "active"), [])
