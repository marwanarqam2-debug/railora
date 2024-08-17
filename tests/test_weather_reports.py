"""Weather reports, CLI round trip, health hooks and schema upgrade."""

from __future__ import annotations

import unittest

from railora import network, weather
from railora import weather_activations as activations
from railora import weather_analytics as analytics
from railora import weather_coverage as coverage
from railora import weather_outlook as outlook
from railora import weather_reports as reports
from railora import weather_scenarios as scenarios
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
        self.assert_fields(
            attribution,
            weather_delay_minutes=25,
            total_delay_minutes=40,
            weather_share_percent=62.5,
        )
        self.assertTrue(attribution["partial"])
        self.assertEqual(attribution["worst_services"][0]["service"], "IC1")  # type: ignore[index]
        reports_summary = reports.weather_report(self.store, *RANGE)
        self.assertEqual(reports_summary["readings"], 1)
        self.assertEqual(reports_summary["delay"]["weather_incidents"], 1)  # type: ignore[index]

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
        self.assert_fields(
            accuracy, forecasts=2, hits=1, under_forecast=1, false_alarms=1, misses=1
        )
        self.assertTrue(accuracy["partial"])

    def test_adhesion_report_names_untreated_sections(self) -> None:
        self.reading()
        reports_report = reports.adhesion_report(
            self.store, DAY, at_min=parse_clock("09:00")
        )
        self.assertEqual(reports_report["untreated_high_risk"], ["ALP-BRK"])
        self.assertTrue(reports_report["partial"])
        self.assertEqual(reports_report["sections"][0]["residual_risk"], 80)  # type: ignore[index]

    def test_heat_watch_ranks_buckling_risk(self) -> None:
        self.reading(
            phenomenon="heat",
            severity="critical",
            adhesion_risk=None,
            temp_tenths_c=410,
        )
        self.rail_asset("RAIL1", "rail", "poor", "2010-01-01")
        self.rail_asset("SLP1", "sleeper", "good", "2026-12-01")
        watch = reports.heat_watch(self.store, DAY)
        self.assertEqual(watch["hottest_tenths_c"], 410)
        self.assertEqual(watch["inspect_first"], ["RAIL1"])
        self.assertTrue(watch["partial"])
        self.assertEqual(watch["assets_at_risk"][0]["buckling_risk_score"], 10)  # type: ignore[index]

    def test_seasonal_readiness_against_the_clock(self) -> None:
        reports_plan = self.plan_leaf_season("HEAT26")
        reports_item = self.sand_item(reports_plan, title="Stock sand at Alpine")
        readiness = reports.seasonal_readiness(self.store, DAY)
        self.assertTrue(readiness["partial"])
        reports_entry = readiness["plans"][0]  # type: ignore[index]
        self.assertEqual(reports_entry["checklist_overdue"], 1)
        self.assertFalse(reports_entry["ready"])
        self.settle_done(reports_item)
        settled = reports.seasonal_readiness(self.store, DAY)
        self.assertFalse(settled["partial"])
        self.assertEqual(settled["ready_plans"], 1)


class CliAndUpgradeTests(WeatherTestCase):
    def test_cli_round_trip_and_partial_exits(self) -> None:
        reports_reading = self.cli_ok(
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
        self.assertEqual(reports_reading["recommended_limit_kmh"], 55)
        imposed = self.cli_ok(
            "weather",
            "restrict",
            str(reports_reading["reference"]),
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
        self.assertEqual(imposed["kind"], "restriction")
        effective = self.cli_ok(
            "weather", "effective", "ALP", "BRK", "--on", DAY, "--at", "09:00"
        )
        self.assertEqual(effective["effective_kmh"], 55)
        adhesion = self.cli_partial("weather", "adhesion", "--on", DAY, "--at", "09:00")
        self.assertEqual(adhesion["untreated_high_risk"], ["ALP-BRK"])
        reports_summary = self.cli_ok(
            "weather", "report", "--from", "2026-12-01", "--to", DAY
        )
        self.assertEqual(reports_summary["restrictions_imposed"], 1)

    def test_cli_analytics_and_scenario_leaves(self) -> None:
        leaf = self.reading()
        self.restrict(leaf)
        code, pareto = self.run_cli(
            "weather", "pareto", "--from", "2026-12-01", "--to", DAY
        )
        self.assertEqual((code, pareto["dominant_phenomenon"]), (0, "leaf_fall"))
        code, reports_trend = self.run_cli(
            "weather", "monthly-trend", "--from", "2026-12-01", "--to", DAY
        )
        self.assertEqual(reports_trend["months"][0]["restrictions"], 1)  # type: ignore[index]
        code, reports_places = self.run_cli(
            "weather", "place-summary", "--from", "2026-12-01", "--to", DAY
        )
        self.assertEqual(reports_places["places"][0]["place"], "ALP-BRK")  # type: ignore[index]
        code, reports_summary = self.run_cli(
            "weather", "restriction-summary", "--from", "2026-12-01", "--to", DAY
        )
        self.assertEqual(reports_summary["imposed"], 1)
        code, reports_treated = self.run_cli(
            "weather", "treatment-summary", "--from", "2026-12-01", "--to", DAY
        )
        self.assertEqual(reports_treated["runs"], 0)
        code, seasons = self.run_cli(
            "weather", "activation-summary", "--from", "2026-12-01", "--to", DAY
        )
        self.assertEqual(seasons["activations"], 0)
        code, hard = self.run_cli(
            "weather", "exceedances", "--from", "2026-12-01", "--to", DAY
        )
        self.assertEqual(hard["exceedances"], 1)
        code, reports_forecast = self.run_cli(
            "weather", "forecast-coverage", "--from", "2026-12-01", "--to", DAY
        )
        self.assertEqual(reports_forecast["observations"], 1)
        code, covered = self.run_cli("weather", "coverage", "--on", DAY)
        self.assertEqual((code, covered["uncovered_sections"]), (1, ["BRK-CRD"]))
        code, reports_seasonal = self.run_cli(
            "weather", "seasonal-coverage", "--on", DAY
        )
        self.assertEqual(reports_seasonal["kinds_covered"], [])
        code, reports_headline = self.run_cli("weather", "coverage-report", "--on", DAY)
        self.assertEqual(reports_headline["reading_coverage_percent"], 50.0)
        code, stress = self.run_cli(
            "weather",
            "stress-test",
            "--on",
            DAY,
            "--phenomenon",
            "flood",
            "--severity",
            "critical",
            "--precip-tenths-mm",
            "1600",
        )
        self.assertEqual((code, stress["conflicting_legs"]), (1, 2))
        code, reports_briefing = self.run_cli("weather", "briefing", "--on", DAY)
        self.assertEqual(reports_briefing["active_readings"], 1)
        code, reports_recovery = self.run_cli(
            "weather", "recovery", "--on", DAY, "--at", "09:00"
        )
        self.assertEqual(reports_recovery["holding"], 1)
        code, reports_gap = self.run_cli("weather", "treatment-gap", "--on", DAY)
        self.assertEqual(reports_gap["gap_sections"], ["ALP-BRK"])
        code, assessed = self.run_cli("weather", "assess", leaf.reference)
        self.assertEqual(assessed["recommended_limit_kmh"], 55)
        self.assertEqual(assessed["phenomenon"], "leaf_fall")

    def test_health_and_metrics_carry_weather(self) -> None:
        self.restrict(self.reading())
        reports_plan = self.plan_leaf_season("HEALTH26")
        self.sand_item(reports_plan, title="Health checklist sand")
        health, metrics = self.health_and_metrics()
        self.assertEqual(health["warnings"]["active_weather_restrictions"], 1)  # type: ignore[index]
        self.assertEqual(health["warnings"]["active_weather_closures"], 0)  # type: ignore[index]
        self.assertIn(
            'railora_weather_restrictions_by_status{status="active"} 1', metrics
        )
        self.assertIn('railora_weather_readings_by_status{status="active"} 1', metrics)
        self.assertEqual(health["warnings"]["overdue_seasonal_checklist"], 1)  # type: ignore[index]
        self.assertIn('railora_seasonal_checklist_by_status{status="open"} 1', metrics)
        self.assertIn('railora_seasonal_plans_by_status{status="active"} 1', metrics)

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
            reports_reading = weather.record_reading(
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
            self.assertEqual(reports_reading.assessment.limit_kmh, 65)
        finally:
            upgraded.close()


if __name__ == "__main__":
    unittest.main()


class AnalyticsTests(WeatherTestCase):
    def seed_weather_day(self) -> None:
        leaf = self.reading()
        self.restrict(leaf)
        flood = self.reading(
            phenomenon="flood",
            severity="critical",
            adhesion_risk=None,
            precip_tenths_mm=1600,
            section_from="BRK",
            section_to="CRD",
        )
        self.restrict(
            flood, limit_kmh=None, closure=True, reason="washout at the culvert"
        )
        self.report("weather", "major", 25, "leaf-fall slipping")

    def test_pareto_monthly_and_place_summaries(self) -> None:
        self.seed_weather_day()
        pareto = analytics.phenomenon_pareto(self.store, *RANGE)
        self.assertEqual(pareto["readings"], 2)
        self.assertEqual(pareto["dominant_phenomenon"], "flood")
        self.assertEqual(pareto["phenomena"][0]["weighted_score"], 9)  # type: ignore[index]
        self.assertEqual(pareto["phenomena"][0]["cumulative_share_percent"], 50.0)  # type: ignore[index]
        self.assertTrue(pareto["partial"])
        reports_trend = analytics.monthly_trend(self.store, *RANGE)
        december = reports_trend["months"][0]  # type: ignore[index]
        self.assert_fields(
            december, month="2026-12", readings=2, closures=1, weather_delay_minutes=25
        )
        self.assertEqual(reports_trend["worst_delay_month"], "2026-12")
        reports_places = analytics.place_summary(self.store, *RANGE)
        self.assertEqual(reports_places["places_affected"], 2)
        washed_out = reports_places["places"][0]  # type: ignore[index]
        self.assertEqual(washed_out["place"], "BRK-CRD")
        self.assertEqual(washed_out["closure_minutes"], 600)
        self.assertEqual(reports_places["places"][1]["restrictions"], 1)  # type: ignore[index]

    def test_restriction_treatment_and_activation_summaries(self) -> None:
        self.seed_weather_day()
        reports_summary = analytics.restriction_summary(self.store, *RANGE)
        self.assert_fields(
            reports_summary,
            imposed=2,
            closures=1,
            still_active=2,
            mean_duration_minutes=600.0,
            closure_minutes=600,
        )
        self.assertTrue(reports_summary["partial"])
        self.completed_sanding(
            start="04:30", end="05:45", completed_end="05:40", sand_kg=300, actor="ops"
        )
        reports_treated = analytics.treatment_summary(self.store, *RANGE)
        self.assertEqual(reports_treated["completed"], 1)
        self.assertEqual(reports_treated["sand_kg"], 300)
        sanding = reports_treated["treatment_kinds"][0]  # type: ignore[index]
        self.assertEqual(sanding["completion_rate_percent"], 100.0)
        self.assertEqual(sanding["mean_minutes"], 70.0)
        reports_plan = self.plan_leaf_season("FLOOD26")
        activation = self.activate(reports_plan, at="06:30", reason="leaf-fall peak")
        activations.end_activation(
            self.store,
            "pat",
            activation.reference,
            ended_on=DAY,
            ended_min=parse_clock("20:00"),
        )
        seasons_summary = analytics.activation_summary(self.store, *RANGE)
        self.assert_fields(seasons_summary, activations=1, manual=1, triggered=0)
        self.assertFalse(seasons_summary["partial"])


class CoverageTests(WeatherTestCase):
    def test_reading_exceedance_and_forecast_coverage(self) -> None:
        self.reading(kind="forecast")
        self.reading(severity="critical", adhesion_risk=88)
        self.flood()
        covered = coverage.reading_coverage(self.store, DAY)
        self.assert_fields(
            covered,
            active_readings=3,
            sections_covered=1,
            uncovered_sections=["BRK-CRD"],
            coverage_percent=50.0,
        )
        self.assertTrue(covered["partial"])
        hard = coverage.threshold_exceedances(self.store, *RANGE)
        self.assertEqual(hard["exceedances"], 3)
        self.assertEqual(hard["closures_warranted"], 1)
        self.assertTrue(hard["partial"])
        reports_forecast = coverage.forecast_coverage(self.store, *RANGE)
        self.assertEqual(reports_forecast["forecasts"], 1)
        self.assertEqual(reports_forecast["observations"], 2)
        self.assertTrue(reports_forecast["partial"])

    def test_seasonal_treatment_and_headline_coverage(self) -> None:
        self.reading()
        reports_plan = self.plan_leaf_season("SNOW26")
        reports_item = self.sand_item(reports_plan, title="Order de-icing salt")
        reports_seasonal = coverage.seasonal_coverage(self.store, DAY)
        self.assertEqual(reports_seasonal["kinds_covered"], ["leaf_fall"])
        self.assertIn("winter", reports_seasonal["kinds_missing"])  # type: ignore[arg-type]
        self.assertTrue(reports_seasonal["partial"])
        reports_treated = coverage.treatment_coverage(self.store, DAY)
        self.assertEqual(reports_treated["untreated_high_risk"], ["ALP-BRK"])
        self.assertTrue(reports_treated["partial"])
        reports_headline = coverage.coverage_report(self.store, DAY)
        self.assertEqual(reports_headline["reading_coverage_percent"], 50.0)
        self.assertEqual(reports_headline["live_activations"], [])
        self.assertTrue(reports_headline["partial"])
        self.settle_done(reports_item)
        settled = coverage.seasonal_coverage(self.store, DAY)
        self.assertFalse(settled["partial"])


class ScenarioTests(WeatherTestCase):
    def test_stress_test_prices_a_hypothetical_flood(self) -> None:
        calm = scenarios.stress_test(
            self.store,
            DAY,
            phenomenon="rain",
            severity="minor",
            measures={"precip_tenths_mm": 50},
        )
        self.assertIsNone(calm["recommended_limit_kmh"])
        self.assertEqual(calm["conflicting_legs"], 0)
        self.assertFalse(calm["partial"])
        flood = scenarios.stress_test(
            self.store,
            DAY,
            phenomenon="flood",
            severity="critical",
            measures={"precip_tenths_mm": 1600},
        )
        self.assertTrue(flood["closure_recommended"])
        self.assert_fields(
            flood, affected_services=["IC1"], conflicting_legs=2, sections_total=2
        )
        self.assertTrue(flood["partial"])
        leaf = scenarios.stress_test(
            self.store,
            DAY,
            phenomenon="leaf_fall",
            severity="major",
            measures={"adhesion_risk": 80},
        )
        self.assertEqual(leaf["recommended_limit_kmh"], 55)
        self.assertEqual(leaf["worst_section"], "ALP-BRK")
        self.assertGreater(leaf["extra_minutes_total"], 0)  # type: ignore[arg-type]

    def test_briefing_recovery_and_treatment_gap(self) -> None:
        leaf = self.reading()
        restriction = self.restrict(leaf)
        reports_briefing = self.briefing_today()
        self.assert_fields(
            reports_briefing,
            active_readings=1,
            restrictions_in_force=[restriction.reference],
            closures_in_force=[],
            untreated_high_risk=["ALP-BRK"],
        )
        self.assertTrue(reports_briefing["partial"])
        holding = scenarios.recovery_judging(
            self.store, DAY, at_min=parse_clock("09:00")
        )
        self.assertEqual(holding["in_force"], 1)
        self.assertEqual(holding["holding"], 1)
        self.assertEqual(holding["restrictions"][0]["verdict"], "holding")  # type: ignore[index]
        late = scenarios.recovery_judging(self.store, DAY, at_min=parse_clock("16:30"))
        self.assertEqual(late["expires_soon"], 1)
        after = scenarios.recovery_judging(self.store, DAY, at_min=parse_clock("18:30"))
        self.assertEqual(after["in_force"], 0)
        reports_plan = self.plan_leaf_season("GAP26")
        self.activate(reports_plan, at="07:15", reason="adhesion reports from drivers")
        reports_gap = scenarios.treatment_gap(self.store, DAY)
        self.assertEqual(reports_gap["interval_days"], 2)
        self.assertIn("ALP-BRK", reports_gap["gap_sections"])  # type: ignore[arg-type]
        self.assertTrue(reports_gap["partial"])


class VariantProposalAlertTests(WeatherTestCase):
    def activate_leaf_season(self, code: str) -> None:
        reports_plan = self.plan_leaf_season(code)
        self.activate(reports_plan, at="05:45", reason="variant test activation")

    def test_seasonal_variant_retimes_published_services(self) -> None:
        quiet = scenarios.seasonal_variant(self.store, DAY)
        self.assertEqual(quiet["services_total"], 1)
        self.assertEqual(quiet["worst_final_delay_minutes"], 0)
        self.assertFalse(quiet["partial"])
        self.activate_leaf_season("VARIANT26")
        variant = scenarios.seasonal_variant(self.store, DAY)
        self.assertEqual(variant["speed_cap_kmh"], 65)
        self.assertEqual(variant["extra_minutes_per_leg"], 3)
        reports_service = variant["services"][0]  # type: ignore[index]
        self.assertEqual(reports_service["service"], "IC1")
        self.assertGreater(reports_service["final_delay_minutes"], 6)
        stops = reports_service["stops"]
        self.assertEqual(stops[0]["station"], "ALP")
        self.assertEqual(stops[0]["delay_minutes"], 0)
        self.assertEqual(stops[-1]["station"], "CRD")
        self.assertEqual(
            stops[-1]["delay_minutes"], reports_service["final_delay_minutes"]
        )
        self.assertNotEqual(
            stops[-1]["adjusted_arrival"], stops[-1]["scheduled_arrival"]
        )

    def test_treatment_proposal_crews_gap_sections(self) -> None:
        self.reading()
        uncrewed = scenarios.treatment_proposal(self.store, DAY)
        self.assert_fields(
            uncrewed, proposals_total=1, proposable=0, unproposable=["ALP-BRK"]
        )
        self.assertTrue(uncrewed["partial"])
        self.add_dmu()
        self.add_driver()
        proposal = scenarios.treatment_proposal(self.store, DAY)
        self.assertEqual(proposal["proposable"], 1)
        reports_entry = proposal["proposals"][0]  # type: ignore[index]
        self.assert_fields(
            reports_entry,
            section="ALP-BRK",
            unit="DMU1",
            driver="DRV1",
            kind="railhead_treatment",
            run_on="2026-12-25",
        )
        self.assertFalse(proposal["partial"])

    def test_alert_digest_worst_first(self) -> None:
        quiet = outlook.alert_digest(self.store, DAY)
        self.assertEqual(quiet["alerts_total"], 0)
        self.assertFalse(quiet["partial"])
        leaf = self.reading(adhesion_risk=84)
        self.restrict(leaf)
        flood = self.reading(
            phenomenon="flood",
            severity="critical",
            adhesion_risk=None,
            precip_tenths_mm=1750,
            section_from="BRK",
            section_to="CRD",
        )
        self.restrict(
            flood, limit_kmh=None, closure=True, reason="culvert washout, ballast gone"
        )
        reports_digest = outlook.alert_digest(self.store, DAY)
        self.assertGreaterEqual(reports_digest["alerts_total"], 3)
        self.assertEqual(reports_digest["alerts"][0]["level"], "closure")  # type: ignore[index]
        self.assertEqual(reports_digest["closures"], 2)
        self.assertTrue(reports_digest["partial"])
        messages = [
            reports_entry["message"] for reports_entry in reports_digest["alerts"]
        ]  # type: ignore[union-attr]
        self.assertTrue(any("BRK-CRD closed" in message for message in messages))
        self.assertTrue(any("limited to 55 km/h" in message for message in messages))
