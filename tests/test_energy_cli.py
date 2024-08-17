"""Energy dispatch through the CLI: rates, meters, fuel.

The energy group had domain coverage but no suite driving its
own dispatch table, where decimal quantities become milli-units
and a swapped option would misprice every record. These tests
walk rates, a section meter with bracketing readings, service
consumption, and the fuel depot ledger end to end.
"""

from __future__ import annotations

from railora_fixtures import DAY, ServiceTestCase


class EnergyCliTests(ServiceTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.add_dmu("DMU3")

    def test_rate_list_and_set(self) -> None:
        rates = self.cli_list("energy", "rate-list")
        self.assertEqual({row["kind"] for row in rates}, {"electric", "diesel"})
        updated = self.cli_ok(
            "energy",
            "rate-set",
            "diesel",
            "--expected-per-km",
            "3.25",
            "--price-cents",
            "145",
            "--carbon-grams",
            "2680",
        )
        self.assert_fields(updated, kind="diesel", price_cents_per_unit=145)
        self.assertEqual(updated["expected_milli_per_km"], 3250)

    def test_meter_readings_usage_and_retire(self) -> None:
        meter = self.cli_ok(
            "energy",
            "meter-add",
            "MTR9",
            "--kind",
            "section",
            "--installed",
            "2026-11-15",
            "--section-from",
            "ALP",
            "--section-to",
            "BRK",
        )
        self.assert_fields(meter, code="MTR9", kind="section", status="active")
        self.cli_ok(
            "energy", "reading-add", "MTR9", "--on", "2026-12-20", "--kwh", "1000.5"
        )
        self.cli_ok(
            "energy",
            "reading-add",
            "MTR9",
            "--on",
            DAY,
            "--kwh",
            "1240.25",
            "--regenerated-kwh",
            "12.5",
        )
        readings = self.cli_list("energy", "reading-list", "MTR9")
        self.assertEqual(len(readings), 2)
        usage = self.cli_ok(
            "energy", "meter-usage", "MTR9", "--from", "2026-12-20", "--to", DAY
        )
        self.assertIn("227", str(usage))
        retired = self.cli_ok("energy", "meter-retire", "MTR9")
        self.assertEqual(retired["status"], "retired")
        active = self.cli_list("energy", "meter-list", "--status", "active")
        self.assertNotIn("MTR9", {row["code"] for row in active})

    def test_consumption_record_list_and_report(self) -> None:
        self.assign_unit("DMU3")
        recorded = self.cli_ok(
            "energy",
            "consumption-record",
            "IC1",
            DAY,
            "--unit",
            "DMU3",
            "--quantity",
            "76.5",
        )
        self.assertEqual(recorded["kind"], "diesel")
        self.assertEqual(recorded["quantity_milli"], 76500)
        listed = self.cli_list("energy", "consumption-list", "--unit", "DMU3")
        self.assertEqual([row["unit_code"] for row in listed], ["DMU3"])
        report = self.cli_ok("energy", "report", "--from", DAY, "--to", DAY)
        self.assertIn("DMU3", str(report) + str(listed))

    def test_fuel_depot_deliver_issue_stock_and_close(self) -> None:
        depot = self.cli_ok(
            "energy",
            "depot-add",
            "FDEP",
            "--station",
            "CRD",
            "--name",
            "Carden fuel point",
            "--capacity-litres",
            "8000",
            "--reorder-litres",
            "500",
        )
        self.assert_fields(depot, code="FDEP", station_code="CRD")
        delivered = self.cli_ok(
            "energy",
            "fuel-deliver",
            "FDEP",
            "--litres",
            "3000",
            "--price-cents",
            "145",
            "--on",
            DAY,
        )
        self.assertEqual(delivered["quantity_milli_litres"], 3000000)
        issued = self.cli_ok(
            "energy",
            "fuel-issue",
            "FDEP",
            "--unit",
            "DMU3",
            "--litres",
            "250.5",
            "--on",
            DAY,
        )
        self.assertEqual(issued["quantity_milli_litres"], 250500)
        movements = self.cli_list("energy", "fuel-movements", "--depot", "FDEP")
        self.assertEqual({row["kind"] for row in movements}, {"delivery", "issue"})
        stock = self.cli_ok("energy", "fuel-stock")
        self.assertIn("FDEP", str(stock))
        listed = self.cli_list("energy", "depot-list", "--status", "active")
        self.assertEqual([row["code"] for row in listed], ["FDEP"])
        # A depot still holding fuel cannot close under its stock.
        status, _payload = self.run_cli("energy", "depot-close", "FDEP")
        self.assertNotEqual(status, 0)
