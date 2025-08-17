"""Crew dispatch: register, roster, certificates, availability.

The domain suites judge rostering rules; this suite judges that
the crew leaves reach them with the parser's arguments intact --
roles as choices, dates as dates, certificate kinds by name.
"""

from __future__ import annotations

import unittest

from railora_fixtures import DAY, ServiceTestCase


class CrewCliTests(ServiceTestCase):
    def add_pair(self) -> None:
        driver = self.cli_ok(
            "crew", "add", "DRV1", "Dana Driver", "--role", "driver", "--home", "ALP"
        )
        self.assertEqual(driver["role"], "driver")
        self.assertEqual(driver["home_station"], "ALP")
        self.cli_ok("crew", "add", "CON1", "Cory Conductor", "--role", "conductor", "--home", "BRK")

    def qualify_driver(self) -> None:
        for station in ("ALP", "BRK", "CRD"):
            member = self.cli_ok("crew", "qualify", "DRV1", station)
        self.assertEqual(member["qualifications"], ["ALP", "BRK", "CRD"])

    def test_register_and_role_filter(self) -> None:
        self.add_pair()
        everyone = self.cli_list("crew", "list")
        self.assertEqual({member["code"] for member in everyone}, {"DRV1", "CON1"})
        drivers = self.cli_list("crew", "list", "--role", "driver")
        self.assertEqual([member["code"] for member in drivers], ["DRV1"])

    def test_assign_duties_and_readiness(self) -> None:
        self.add_pair()
        self.qualify_driver()
        roster = self.cli_list("crew", "assign", "IC1", DAY, "DRV1")
        self.assertEqual([member["code"] for member in roster], ["DRV1"])
        duties = self.cli_ok("crew", "duties", "DRV1", "--from", DAY, "--to", DAY)
        self.assertEqual(duties["duty_count"], 1)
        readiness = self.cli_ok("crew", "readiness", "IC1", DAY)
        self.assertEqual(readiness["crew"], ["DRV1"])
        self.assertIn("conductor", readiness["missing"])

    def test_certificate_grant_and_list(self) -> None:
        self.add_pair()
        granted = self.cli_ok(
            "crew",
            "cert-grant",
            "DRV1",
            "route",
            "--issued-on",
            "2026-01-01",
            "--valid-days",
            "365",
            "--issuer",
            "Rail Safety Board",
        )
        self.assertEqual(granted["kind"], "route")
        listed = self.cli_list("crew", "cert-list", "--crew", "DRV1", "--kind", "route")
        self.assertEqual(len(listed), 1)
        self.assertEqual(listed[0]["crew_code"], "DRV1")

    def test_unavailability_round_trip(self) -> None:
        self.add_pair()
        added = self.cli_ok(
            "crew",
            "unavailable-add",
            "CON1",
            "--kind",
            "leave",
            "--from",
            "2026-12-25",
            "--to",
            "2026-12-27",
            "--reason",
            "annual leave",
        )
        self.assertEqual(added["kind"], "leave")
        listed = self.cli_list("crew", "unavailable-list", "--crew", "CON1")
        self.assertEqual(len(listed), 1)
        self.assertEqual(listed[0]["reason"], "annual leave")

    def test_coverage_gap_names_the_missing_role(self) -> None:
        self.add_pair()
        self.qualify_driver()
        self.cli_list("crew", "assign", "IC1", DAY, "DRV1")
        gaps = self.cli_partial("crew", "coverage-gaps", "--from", DAY, "--to", DAY)
        self.assertEqual(gaps["gaps_by_role"], {"conductor": 1})


if __name__ == "__main__":
    unittest.main()
