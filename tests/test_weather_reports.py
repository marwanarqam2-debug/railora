"""Weather reports, CLI round trip, health hooks and schema upgrade."""

from __future__ import annotations

import io
import json
import unittest

from railora import assets, network, observability, weather
from railora import weather_reports as reports
from railora import weather_seasons as seasons
from railora.cli import main
from railora.values import parse_clock
from railora_fixtures import DAY, table_names, upgraded_store
from test_weather import WeatherTestCase

RANGE = ("2026-12-01", DAY)


class ReportTests(WeatherTestCase):
    def test_delay_attribution_and_range_report(self) -> None:
        self.report("weather", "major", 25, "leaf-fall slipping")
        self.report("signal", "minor", 15, "signal failure")
        self.reading()
        attribution = reports.delay_attribution(self.store, *RANGE)
        self.assertEqual(attribution["weather_delay_minutes"], 25)
        self.assertEqual(attribution["total_delay_minutes"], 40)
        self.assertEqual(attribution["weather_share_percent"], 62.5)
        self.assertTrue(attribution["partial"])
        self.assertEqual(attribution["worst_services"][0]["service"], "IC1")  # type: ignore[index]
        summary = reports.weather_report(self.store, *RANGE)
        self.assertEqual(summary["readings"], 1)
        self.assertEqual(summary["delay"]["weather_incidents"], 1)  # type: ignore[index]

    def test_forecast_accuracy_hits_alarms_and_misses(self) -> None:
        self.reading(kind="forecast")
        self.reading(severity="critical", adhesion_risk=88)
        self.reading(
            kind="forecast",
            phenomenon="fog",
            adhesion_risk=None,
            visibility_m=200,
            section_from="BRK",
            section_to="CRD",
        )
        self.reading(
            phenomenon="snow",
            adhesion_risk=None,
            snow_cm=12,
            section_from=None,
            section_to=None,
            station_code="CRD",
        )
        accuracy = reports.forecast_accuracy(self.store, *RANGE)
        self.assertEqual(accuracy["forecasts"], 2)
        self.assertEqual(accuracy["hits"], 1)
        self.assertEqual(accuracy["under_forecast"], 1)
        self.assertEqual(accuracy["false_alarms"], 1)
        self.assertEqual(accuracy["misses"], 1)
        self.assertTrue(accuracy["partial"])

    def test_adhesion_report_names_untreated_sections(self) -> None:
        self.reading()
        report = reports.adhesion_report(self.store, DAY, at_min=parse_clock("09:00"))
        self.assertEqual(report["untreated_high_risk"], ["ALP-BRK"])
        self.assertTrue(report["partial"])
        self.assertEqual(report["sections"][0]["residual_risk"], 80)  # type: ignore[index]

    def test_heat_watch_ranks_buckling_risk(self) -> None:
        self.reading(
            phenomenon="heat",
            severity="critical",
            adhesion_risk=None,
            temp_tenths_c=410,
        )
        assets.register_asset(
            self.store,
            "sam",
            "RAIL1",
            kind="rail",
            name="Up line rail",
            section_from="ALP",
            section_to="BRK",
            condition_grade="poor",
            installed_on="2010-01-01",
        )
        assets.register_asset(
            self.store,
            "sam",
            "SLP1",
            kind="sleeper",
            name="New sleepers",
            section_from="ALP",
            section_to="BRK",
            condition_grade="good",
            installed_on="2026-12-01",
        )
        watch = reports.heat_watch(self.store, DAY)
        self.assertEqual(watch["hottest_tenths_c"], 410)
        self.assertEqual(watch["inspect_first"], ["RAIL1"])
        self.assertTrue(watch["partial"])
        self.assertEqual(watch["assets_at_risk"][0]["buckling_risk_score"], 10)  # type: ignore[index]

    def test_seasonal_readiness_against_the_clock(self) -> None:
        plan = self.plan_leaf_season()
        item = seasons.add_checklist_item(
            self.store,
            "sam",
            plan.code,
            title="Stock sand at Alpine",
            owner="sam",
            due_on="2026-09-15",
        )
        readiness = reports.seasonal_readiness(self.store, DAY)
        self.assertTrue(readiness["partial"])
        entry = readiness["plans"][0]  # type: ignore[index]
        self.assertEqual(entry["checklist_overdue"], 1)
        self.assertFalse(entry["ready"])
        seasons.settle_checklist_item(self.store, "sam", item.reference, "done", on_date=DAY)
        settled = reports.seasonal_readiness(self.store, DAY)
        self.assertFalse(settled["partial"])
        self.assertEqual(settled["ready_plans"], 1)


class CliAndUpgradeTests(WeatherTestCase):
    def run_cli(self, *argv: str) -> tuple[int, dict[str, object]]:
        out, err = io.StringIO(), io.StringIO()
        code = main(
            ["--db", str(self.store.path), "--actor", "sam", "--json", *argv],
            out=out,
            err=err,
        )
        payload = json.loads(out.getvalue()) if out.getvalue() else {}
        return code, payload

    def test_cli_round_trip_and_partial_exits(self) -> None:
        code, reading = self.run_cli(
            "weather",
            "observe",
            "--phenomenon",
            "leaf_fall",
            "--severity",
            "major",
            "--on",
            DAY,
            "--start",
            "06:00",
            "--end",
            "18:00",
            "--section-from",
            "ALP",
            "--section-to",
            "BRK",
            "--adhesion-risk",
            "80",
        )
        self.assertEqual(code, 0)
        self.assertEqual(reading["recommended_limit_kmh"], 55)
        code, imposed = self.run_cli(
            "weather",
            "restrict",
            str(reading["reference"]),
            "--on",
            DAY,
            "--at",
            "07:00",
            "--expires-on",
            DAY,
            "--expires-at",
            "17:00",
            "--limit-kmh",
            "55",
            "--reason",
            "leaf-fall adhesion",
        )
        self.assertEqual(code, 0)
        self.assertEqual(imposed["kind"], "restriction")
        code, effective = self.run_cli(
            "weather", "effective", "ALP", "BRK", "--on", DAY, "--at", "09:00"
        )
        self.assertEqual((code, effective["effective_kmh"]), (0, 55))
        code, adhesion = self.run_cli("weather", "adhesion", "--on", DAY, "--at", "09:00")
        self.assertEqual(code, 1)
        self.assertEqual(adhesion["untreated_high_risk"], ["ALP-BRK"])
        code, summary = self.run_cli("weather", "report", "--from", "2026-12-01", "--to", DAY)
        self.assertEqual(code, 0)
        self.assertEqual(summary["restrictions_imposed"], 1)

    def test_health_and_metrics_carry_weather(self) -> None:
        self.restrict(self.reading())
        health = observability.health(self.store, on_date=DAY)
        self.assertEqual(health["warnings"]["active_weather_restrictions"], 1)  # type: ignore[index]
        self.assertEqual(health["warnings"]["active_weather_closures"], 0)  # type: ignore[index]
        metrics = observability.metrics_text(self.store)
        self.assertIn('railora_weather_restrictions_by_status{status="active"} 1', metrics)
        self.assertIn('railora_weather_readings_by_status{status="active"} 1', metrics)

    def test_upgrade_from_v47(self) -> None:
        upgraded = upgraded_store(self.tmp.name, upto=47)
        try:
            self.assertGreaterEqual(upgraded.schema_version, 48)
            expected = {
                "weather_readings",
                "weather_restrictions",
                "treatment_runs",
                "seasonal_plans",
                "seasonal_checklist_items",
                "seasonal_activations",
            }
            self.assertTrue(expected <= table_names(upgraded))
            network.add_station(upgraded, "sam", "ALP", "Alpine", platforms=2, zone=1)
            reading = weather.record_reading(
                upgraded,
                "sam",
                kind="observed",
                phenomenon="fog",
                severity="minor",
                valid_on=DAY,
                start_min=parse_clock("06:00"),
                end_min=parse_clock("09:00"),
                station_code="ALP",
                visibility_m=400,
            )
            self.assertEqual(reading.assessment.limit_kmh, 65)
        finally:
            upgraded.close()


if __name__ == "__main__":
    unittest.main()
