"""Signalling dispatch through the CLI: register to protection.

The signal group had domain coverage but no suite driving its
own dispatch table, so a renamed leaf or a swapped argument
would only surface for an operator. These tests walk the group
end to end on the service stage: two signals on ALP-BRK, a
route between them, protection fitted to the unit, a failure
reported and restored.
"""

from __future__ import annotations

import unittest

from railora_fixtures import DAY, ServiceTestCase


class SignallingCliTests(ServiceTestCase):
    def add_signal(self, code: str, position_m: int) -> dict[str, object]:
        return self.cli_ok(
            "signal",
            "add",
            code,
            "--kind",
            "colour_light",
            "--name",
            f"Signal {code}",
            "--section-from",
            "ALP",
            "--section-to",
            "BRK",
            "--position-m",
            str(position_m),
            "--sighting-m",
            "300",
            "--protection-level",
            "1",
            "--installed",
            "2020-01-01",
        )

    def seed_pair(self) -> None:
        self.add_signal("UPS1", 1000)
        self.add_signal("UPS2", 9000)

    def set_route(self) -> dict[str, object]:
        """The 20:00 UPS1-UPS2 route both route suites start from."""
        return self.cli_ok(
            "signal",
            "route-set",
            "UPS1",
            "UPS2",
            "--on",
            DAY,
            "--start",
            "20:00",
            "--end",
            "21:00",
        )

    def test_register_list_show_and_inspect(self) -> None:
        added = self.add_signal("UPS1", 1000)
        self.assert_fields(added, code="UPS1", kind="colour_light", protection_level=1)
        self.add_signal("UPS2", 9000)
        listed = self.cli_list("signal", "list")
        self.assertEqual({row["code"] for row in listed}, {"UPS1", "UPS2"})
        shown = self.cli_ok("signal", "show", "UPS1", "--on", DAY)
        self.assertEqual(shown["failures"], [])
        inspected = self.cli_ok(
            "signal", "inspect", "UPS1", "--on", DAY, "--inspector", "ivy"
        )
        signal = inspected["signal"]
        self.assertIsInstance(signal, dict)
        self.assertEqual(signal["last_inspected_on"], DAY)  # type: ignore[index]

    def test_route_set_list_and_release(self) -> None:
        self.seed_pair()
        route = self.set_route()
        self.assert_fields(route, from_signal="UPS1", to_signal="UPS2", minutes=60)
        reference = str(route["reference"])
        routes = self.cli_list("signal", "routes", "--on", DAY)
        self.assertIn(reference, {row["reference"] for row in routes})
        released = self.cli_ok("signal", "route-release", reference)
        self.assertEqual(released["status"], "released")

    def test_route_conflict_preview_refuses_overlap(self) -> None:
        self.seed_pair()
        self.set_route()
        status, payload = self.run_cli(
            "signal",
            "route-conflicts",
            "UPS2",
            "UPS1",
            "--on",
            DAY,
            "--start",
            "20:30",
            "--end",
            "21:30",
        )
        self.assertEqual(status, 1)
        self.assertTrue(payload["conflicts"])  # type: ignore[arg-type]

    def test_failure_report_list_and_restore(self) -> None:
        self.seed_pair()
        failure = self.cli_ok(
            "signal",
            "failure-report",
            "UPS1",
            "--mode",
            "dark",
            "--severity",
            "major",
            "--description",
            "lamp out",
            "--at",
            "08:00",
            "--on",
            DAY,
        )
        self.assert_fields(failure, signal_code="UPS1", mode="dark", status="open")
        reference = str(failure["reference"])
        open_failures = self.cli_list("signal", "failures", "--status", "open")
        self.assertIn(reference, {row["reference"] for row in open_failures})
        restored = self.cli_ok(
            "signal",
            "failure-restore",
            reference,
            "--at",
            "09:30",
            "--on",
            DAY,
        )
        self.assertEqual(restored["status"], "restored")
        self.assertEqual(restored["duration_min"], 90)

    def test_protection_fit_list_and_check(self) -> None:
        self.seed_pair()
        self.add_dmu()
        fitted = self.cli_ok(
            "signal",
            "protection-fit",
            "DMU1",
            "--system",
            "aws",
            "--fitted",
            "2026-01-01",
            "--expires",
            "2027-01-01",
        )
        self.assert_fields(fitted, unit_code="DMU1", system="aws", level=1)
        listed = self.cli_list("signal", "protection-list", "--system", "aws")
        self.assertEqual([row["unit_code"] for row in listed], ["DMU1"])
        check = self.cli_ok("signal", "protection-check", "IC1", DAY, "--unit", "DMU1")
        self.assertTrue(check["ok"])
        self.assertEqual(check["required_level"], 1)
        self.assertEqual(check["problems"], [])

    def test_unknown_signal_is_a_negative_answer(self) -> None:
        status, _payload = self.run_cli("signal", "show", "NOPE")
        self.assertEqual(status, 1)

    def test_inventory_counts_the_register(self) -> None:
        self.seed_pair()
        status, payload = self.run_cli("signal", "inventory", "--on", DAY)
        # Inspection-overdue signals make the answer partial; the
        # counts still state the register as it stands.
        self.assertEqual(status, 1)
        self.assertEqual(payload["active"], 2)
        self.assertEqual(payload["by_kind"], [{"count": 2, "kind": "colour_light"}])


if __name__ == "__main__":
    unittest.main()
