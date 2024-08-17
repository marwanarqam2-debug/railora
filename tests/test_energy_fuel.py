"""Energy and fuel: rates, meters, consumption, depot stock, allocation."""

from __future__ import annotations

import unittest
from io import StringIO
from json import loads as json_loads
from pathlib import Path

from railora import (
    energy,
    energy_meters,
    energy_reports,
    fuel,
    scheduling,
    stock,
    timetable,
)
from railora.cli import main
from railora.values import format_milli, parse_clock, parse_milli
from railora_fixtures import DAY, ServiceTestCase


class EnergyTestCase(ServiceTestCase):
    def add_emu(self, code: str = "EMU1", regenerative: bool = True) -> stock.StockUnit:
        return stock.add_unit(
            self.store,
            "sam",
            code,
            kind="emu",
            power="electric",
            home_station="ALP",
            seats=200,
            regenerative=regenerative,
        )

    def electric_service(self) -> None:
        """IC2 runs only the electrified ALP-BRK leg, worked by EMU1."""
        timetable.create_service(self.store, "sam", "IC2", DAY)
        timetable.add_stop(
            self.store,
            "sam",
            "IC2",
            DAY,
            "ALP",
            departure_min=parse_clock("10:00"),
            platform=1,
        )
        timetable.add_stop(
            self.store,
            "sam",
            "IC2",
            DAY,
            "BRK",
            arrival_min=parse_clock("10:15"),
            platform=1,
        )
        scheduling.transition_service(self.store, "sam", "IC2", DAY, "published")
        self.add_emu()
        stock.assign_unit(self.store, "sam", "IC2", DAY, "EMU1")

    def depot(self, capacity: int = 10000000, reorder: int = 1000000) -> fuel.FuelDepot:
        return fuel.add_depot(
            self.store,
            "sam",
            "DEP1",
            station_code="ALP",
            name="Alpine fuel point",
            capacity_milli_litres=capacity,
            reorder_milli_litres=reorder,
        )

    def consume(
        self, service: str, unit: str, quantity: int, regenerated: int = 0
    ) -> energy.Consumption:
        return energy.record_consumption(
            self.store,
            "sam",
            service,
            DAY,
            unit,
            quantity_milli=quantity,
            regenerated_milli=regenerated,
        )

    def deliver(
        self, quantity: int, price: int = 100, on: str = DAY
    ) -> fuel.FuelMovement:
        return fuel.deliver_fuel(
            self.store,
            "sam",
            "DEP1",
            quantity_milli_litres=quantity,
            unit_price_cents_per_litre=price,
            moved_on=on,
        )

    def issue(self, unit: str, quantity: int) -> fuel.FuelMovement:
        return fuel.issue_fuel(
            self.store,
            "sam",
            "DEP1",
            unit,
            quantity_milli_litres=quantity,
            moved_on=DAY,
        )

    def reading(
        self, day: str, cumulative: int, regenerated: int = 0
    ) -> dict[str, object]:
        return energy_meters.record_reading(
            self.store,
            "sam",
            "MTR1",
            read_on=day,
            cumulative_milli_kwh=cumulative,
            regenerated_milli_kwh=regenerated,
        )


class RateTests(EnergyTestCase):
    def test_seeded_rates_state_their_factors(self) -> None:
        rates = {rate.kind: rate for rate in energy.list_rates(self.store)}
        self.assertEqual(rates["electric"].expected_milli_per_km, 12000)
        self.assertEqual(rates["electric"].carbon_grams_per_unit, 420)
        self.assertEqual(rates["diesel"].price_cents_per_unit, 110)
        self.assertEqual(rates["diesel"].to_dict()["unit"], "litre")

    def test_set_rate_reprices_future_records_only(self) -> None:
        self.add_dmu()
        self.assign_unit()
        before = self.consume("IC1", "DMU1", 76000)
        energy.set_rate(
            self.store,
            "sam",
            "diesel",
            expected_milli_per_km=3000,
            price_cents_per_unit=130,
            carbon_grams_per_unit=2700,
        )
        frozen = energy.get_consumption(self.store, before.id)
        self.assertEqual(frozen.cost_cents, before.cost_cents)
        self.assertEqual(
            energy.get_rate(self.store, "diesel").price_cents_per_unit, 130
        )

    def test_unknown_rate_kind_is_refused(self) -> None:
        with self.assert_error("validation_error"):
            energy.get_rate(self.store, "steam")


class MeterTests(EnergyTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.meter = self.section_meter()

    def section_meter(self) -> energy_meters.EnergyMeter:
        return energy_meters.add_meter(
            self.store,
            "sam",
            "MTR1",
            kind="section",
            installed_on="2026-12-01",
            section_from="ALP",
            section_to="BRK",
        )

    def test_section_meter_readings_and_usage(self) -> None:
        self.assertEqual(self.meter.section, "ALP-BRK")
        self.reading("2026-12-01", 1000000)
        self.reading("2026-12-24", 1450000, regenerated=50000)
        usage = energy_meters.meter_usage(self.store, "MTR1", "2026-12-01", DAY)
        self.assertEqual(usage["gross_kwh"], "450.000")
        self.assertEqual(usage["net_milli_kwh"], 400000)
        self.assertEqual(usage["cost_cents"], 7200)
        self.assertEqual(len(energy_meters.list_readings(self.store, "MTR1")), 2)

    def test_readings_only_move_forward(self) -> None:
        self.reading("2026-12-10", 500000)
        with self.assert_error("reading_not_monotonic"):
            self.reading("2026-12-11", 499999)
        with self.assert_error("reading_not_monotonic"):
            self.reading("2026-12-09", 500001)
        with self.assert_error("reading_exists"):
            self.reading("2026-12-10", 500000)
        with self.assert_error("reading_before_install"):
            self.reading("2026-11-30", 1)

    def test_meter_targets_are_checked(self) -> None:
        with self.assert_error("section_not_electrified"):
            energy_meters.add_meter(
                self.store,
                "sam",
                "MTR9",
                kind="section",
                installed_on=DAY,
                section_from="BRK",
                section_to="CRD",
            )
        self.add_dmu()
        with self.assert_error("meter_unit_not_electric"):
            energy_meters.add_meter(
                self.store,
                "sam",
                "MTR8",
                kind="unit",
                installed_on=DAY,
                unit_code="DMU1",
            )
        with self.assert_error("meter_target"):
            energy_meters.add_meter(
                self.store, "sam", "MTR7", kind="unit", installed_on=DAY
            )
        with self.assert_error("meter_duplicate"):
            energy_meters.add_meter(
                self.store,
                "sam",
                "MTR2",
                kind="section",
                installed_on=DAY,
                section_from="BRK",
                section_to="ALP",
            )
        with self.assert_error("meter_exists"):
            self.section_meter()

    def test_retired_meter_frees_its_section(self) -> None:
        retired = energy_meters.retire_meter(self.store, "sam", "MTR1")
        self.assertEqual(retired.status, "retired")
        with self.assert_error("meter_retired"):
            self.reading(DAY, 1)
        replacement = energy_meters.add_meter(
            self.store,
            "sam",
            "MTR2",
            kind="section",
            installed_on=DAY,
            section_from="ALP",
            section_to="BRK",
        )
        self.assertEqual(replacement.status, "active")
        self.assertEqual(
            [m.code for m in energy_meters.list_meters(self.store, status="active")],
            ["MTR2"],
        )

    def test_usage_needs_bracketing_readings(self) -> None:
        with self.assert_error("reading_missing"):
            energy_meters.meter_usage(self.store, "MTR1", "2026-12-01", DAY)


class ConsumptionTests(EnergyTestCase):
    def test_diesel_consumption_priced_against_expectation(self) -> None:
        self.add_dmu()
        self.assign_unit()
        record = self.consume("IC1", "DMU1", 83600)
        self.assertEqual(record.distance_m, 30400)
        self.assertEqual(record.expected_milli, 76000)
        self.assertEqual(record.variance_percent, 10.0)
        self.assertEqual(record.cost_cents, 9196)
        self.assertEqual(record.carbon_grams, 224048)
        self.assertEqual(record.to_dict()["quantity"], "83.600")
        with self.assert_error("consumption_exists"):
            self.consume("IC1", "DMU1", 1)

    def test_regenerative_credit_nets_before_pricing(self) -> None:
        self.electric_service()
        record = self.consume("IC2", "EMU1", 240000, regenerated=19200)
        self.assertEqual(record.expected_milli, 220800)
        self.assertEqual(record.net_milli, 220800)
        self.assertEqual(record.variance_percent, 0.0)
        self.assertEqual(record.cost_cents, 3974)

    def test_consumption_cross_entity_rules(self) -> None:
        self.add_dmu()
        with self.assert_error("unit_not_formed"):
            self.consume("IC1", "DMU1", 1000)
        self.assign_unit()
        with self.assert_error("regen_not_fitted"):
            self.consume("IC1", "DMU1", 1000, regenerated=10)
        with self.assert_error("regen_exceeds_gross"):
            self.consume("IC1", "DMU1", 1000, regenerated=1001)
        stock.add_unit(
            self.store,
            "sam",
            "COA1",
            kind="coach",
            power="none",
            home_station="ALP",
            seats=60,
        )
        stock.assign_unit(self.store, "sam", "IC1", DAY, "COA1")
        with self.assert_error("unit_unpowered"):
            self.consume("IC1", "COA1", 1000)

    def test_regenerative_flag_needs_electric_power(self) -> None:
        with self.assert_error("regen_not_electric"):
            stock.add_unit(
                self.store,
                "sam",
                "DMU9",
                kind="dmu",
                power="diesel",
                home_station="ALP",
                regenerative=True,
            )


class FuelTests(EnergyTestCase):
    def test_delivery_issue_and_weighted_average_cost(self) -> None:
        self.depot()
        self.add_dmu()
        self.deliver(4000000, price=100, on="2026-12-20")
        self.deliver(4000000, price=120, on="2026-12-21")
        issue = self.issue("DMU1", 1000000)
        self.assertEqual(issue.cost_cents, 110000)
        self.assertEqual(fuel.stock_milli_litres(self.store, "DEP1"), 7000000)
        report = fuel.stock_report(self.store)
        self.assertEqual(report["reorder_alerts"], [])
        depots = report["depots"]
        self.assertIsInstance(depots, list)
        self.assertEqual(depots[0]["value_cents"], 770000)  # type: ignore[index]

    def test_issue_cannot_exceed_stock_or_feed_electric(self) -> None:
        self.depot()
        self.add_dmu()
        self.add_emu()
        self.deliver(500000, price=100, on=DAY)
        with self.assert_error("fuel_stock_insufficient"):
            self.issue("DMU1", 500001)
        with self.assert_error("unit_not_diesel"):
            self.issue("EMU1", 1000)
        with self.assert_error("unit_not_found"):
            self.issue("NOPE1", 1000)

    def test_delivery_cannot_overflow_and_reorder_alerts(self) -> None:
        self.depot(capacity=2000000, reorder=1500000)
        with self.assert_error("depot_overflow"):
            self.deliver(2000001, price=100, on=DAY)
        self.deliver(1000000, price=100, on=DAY)
        self.assertEqual(fuel.stock_report(self.store)["reorder_alerts"], ["DEP1"])
        with self.assert_error("depot_not_empty"):
            fuel.close_depot(self.store, "sam", "DEP1")
        movements = fuel.list_movements(self.store, depot_code="DEP1", kind="delivery")
        self.assertEqual([m.kind for m in movements], ["delivery"])

    def test_closed_depot_refuses_movements(self) -> None:
        self.depot()
        closed = fuel.close_depot(self.store, "sam", "DEP1")
        self.assertEqual(closed.status, "closed")
        with self.assert_error("depot_closed"):
            self.deliver(1000, price=100, on=DAY)
        self.assertEqual(
            [d.code for d in fuel.list_depots(self.store, status="closed")], ["DEP1"]
        )


class ReportTests(EnergyTestCase):
    def test_allocation_by_service_corridor_and_kind(self) -> None:
        self.add_dmu()
        self.assign_unit()
        self.electric_service()
        self.consume("IC1", "DMU1", 76000)
        self.consume("IC2", "EMU1", 240000, regenerated=19200)
        report = energy_reports.energy_report(self.store, DAY, DAY)
        self.assertEqual(report["records"], 2)
        self.assertEqual(report["cost_cents"], 8360 + 3974)
        corridors = {row["corridor"]: row for row in report["by_corridor"]}  # type: ignore[attr-defined]
        self.assertEqual(corridors["ALP-CRD"]["net_milli"], 76000)
        self.assertEqual(corridors["ALP-BRK"]["net_milli"], 220800)
        kinds = {row["kind"]: row for row in report["by_kind"]}  # type: ignore[attr-defined]
        self.assertEqual(kinds["diesel"]["variance_percent"], 0.0)
        services = report["by_service"]
        self.assertIsInstance(services, list)
        self.assertEqual(services[0]["service"], "IC1")  # type: ignore[index]

    def test_empty_range_reports_zeroes(self) -> None:
        report = energy_reports.energy_report(self.store, "2026-01-01", "2026-01-31")
        self.assertEqual(report["records"], 0)
        self.assertEqual(report["cost"], "0.00")
        self.assertEqual(report["by_corridor"], [])


class CliTests(EnergyTestCase):
    def cli_ok(self, *argv: str) -> object:
        code, payload = self.run_cli(*argv)
        self.assertEqual(code, 0, argv)
        return payload

    def test_energy_group_end_to_end(self) -> None:
        self.add_dmu()
        self.assign_unit()
        depot = self.cli_ok(
            "--actor",
            "sam",
            "energy",
            "depot-add",
            "DEP1",
            "--station",
            "ALP",
            "--name",
            "Alpine fuel point",
            "--capacity-litres",
            "10000",
            "--reorder-litres",
            "1000",
        )
        self.assertEqual(depot["capacity_litres"], "10000.000")  # type: ignore[index]
        self.cli_ok(
            "--actor",
            "sam",
            "energy",
            "fuel-deliver",
            "DEP1",
            "--litres",
            "5000.500",
            "--price-cents",
            "110",
            "--on",
            DAY,
        )
        issue = self.cli_ok(
            "--actor",
            "sam",
            "energy",
            "fuel-issue",
            "DEP1",
            "--unit",
            "DMU1",
            "--litres",
            "76",
            "--on",
            DAY,
        )
        self.assertEqual(issue["cost_cents"], 8360)  # type: ignore[index]
        record = self.cli_ok(
            "--actor",
            "sam",
            "energy",
            "consumption-record",
            "IC1",
            DAY,
            "--unit",
            "DMU1",
            "--quantity",
            "76.000",
        )
        self.assertEqual(record["variance_percent"], 0.0)  # type: ignore[index]
        report = self.cli_ok("energy", "report", "--from", DAY, "--to", DAY)
        self.assertEqual(report["records"], 1)  # type: ignore[index]
        rates = self.cli_ok("energy", "rate-list")
        self.assertEqual(len(rates), 2)  # type: ignore[arg-type]

    def test_milli_parsing_is_exact(self) -> None:
        self.assertEqual(parse_milli("12.500"), 12500)
        self.assertEqual(format_milli(12500), "12.500")
        with self.assert_error("validation_error"):
            parse_milli("1.0001")


class EdgeCaseTests(EnergyTestCase):
    def test_unit_meter_on_electric_unit(self) -> None:
        self.add_emu()
        meter = energy_meters.add_meter(
            self.store, "sam", "MTRU", kind="unit", installed_on=DAY, unit_code="EMU1"
        )
        self.assertEqual(meter.unit_code, "EMU1")
        self.assertIsNone(meter.section)
        shown = energy_meters.get_meter(self.store, "MTRU").to_dict()
        self.assertNotIn("unit_id", shown)

    def test_consumption_listing_filters(self) -> None:
        self.add_dmu()
        self.assign_unit()
        self.consume("IC1", "DMU1", 76000)
        by_service = energy.list_consumption(self.store, service_code="IC1")
        by_unit = energy.list_consumption(self.store, unit_code="DMU1")
        self.assertEqual([r.unit_code for r in by_service], ["DMU1"])
        self.assertEqual([r.service_code for r in by_unit], ["IC1"])
        self.assertEqual(energy.list_consumption(self.store, service_code="IC9"), [])

    def test_rate_bounds_are_enforced(self) -> None:
        with self.assert_error("validation_error"):
            energy.set_rate(
                self.store,
                "sam",
                "electric",
                expected_milli_per_km=0,
                price_cents_per_unit=18,
                carbon_grams_per_unit=420,
            )
        rate = energy.set_rate(
            self.store,
            "pat",
            "electric",
            expected_milli_per_km=11000,
            price_cents_per_unit=20,
            carbon_grams_per_unit=400,
        )
        self.assertEqual(rate.updated_by, "pat")
        self.assertEqual(rate.to_dict()["expected_per_km"], "11.000")

    def test_depot_validation(self) -> None:
        self.depot()
        with self.assert_error("depot_exists"):
            self.depot()
        with self.assert_error("validation_error"):
            fuel.add_depot(
                self.store,
                "sam",
                "DEP2",
                station_code="ALP",
                name="Too eager reorder",
                capacity_milli_litres=1000,
                reorder_milli_litres=1001,
            )
        with self.assert_error("depot_not_found"):
            fuel.get_depot(self.store, "DEP9")

    def test_draining_a_depot_then_closing_it(self) -> None:
        self.depot()
        self.add_dmu()
        self.deliver(250000, price=90)
        drained = self.issue("DMU1", 250000)
        self.assertEqual(drained.cost_cents, 22500)
        self.assertEqual(fuel.stock_milli_litres(self.store, "DEP1"), 0)
        self.assertEqual(fuel.close_depot(self.store, "sam", "DEP1").status, "closed")
        kinds = [m.kind for m in fuel.list_movements(self.store)]
        self.assertEqual(kinds, ["delivery", "issue"])

    def test_report_cost_per_service_km(self) -> None:
        self.add_dmu()
        self.assign_unit()
        self.consume("IC1", "DMU1", 76000)
        report = energy_reports.energy_report(self.store, DAY, DAY)
        row = report["by_service"][0]  # type: ignore[index]
        self.assertEqual(row["cost_cents_per_service_km"], 275.0)
        self.assertEqual(row["carbon_kg"], 203.68)
        self.assertEqual(report["distance_m"], 30400)

    def test_cli_meter_and_stock_surface(self) -> None:
        db = str(Path(self.tmp.name) / "network.db")

        def cli(*argv: str) -> object:
            sink, errors = StringIO(), StringIO()
            status = main(["--db", db, "--json", *argv], out=sink, err=errors)
            self.assertEqual(status, 0, errors.getvalue())
            return json_loads(sink.getvalue())

        meter = cli(
            "--actor",
            "sam",
            "energy",
            "meter-add",
            "MTR1",
            "--kind",
            "section",
            "--installed",
            "2026-12-01",
            "--section-from",
            "ALP",
            "--section-to",
            "BRK",
        )
        self.assertEqual(meter["section"], "ALP-BRK")  # type: ignore[index]
        cli(
            "--actor",
            "sam",
            "energy",
            "reading-add",
            "MTR1",
            "--on",
            "2026-12-01",
            "--kwh",
            "1000",
        )
        cli(
            "--actor",
            "sam",
            "energy",
            "reading-add",
            "MTR1",
            "--on",
            DAY,
            "--kwh",
            "1450",
            "--regenerated-kwh",
            "50",
        )
        usage = cli(
            "energy", "meter-usage", "MTR1", "--from", "2026-12-01", "--to", DAY
        )
        self.assertEqual(usage["net_kwh"], "400.000")  # type: ignore[index]
        meters = cli("energy", "meter-list", "--status", "active")
        self.assertEqual(len(meters), 1)  # type: ignore[arg-type]
        readings = cli("energy", "reading-list", "MTR1")
        self.assertEqual(len(readings), 2)  # type: ignore[arg-type]
        stock = cli("energy", "fuel-stock")
        self.assertEqual(stock["depots"], [])  # type: ignore[index]
        rate = cli(
            "--actor",
            "sam",
            "energy",
            "rate-set",
            "diesel",
            "--expected-per-km",
            "2.600",
            "--price-cents",
            "115",
            "--carbon-grams",
            "2680",
        )
        self.assertEqual(rate["expected_per_km"], "2.600")  # type: ignore[index]


if __name__ == "__main__":
    unittest.main()
