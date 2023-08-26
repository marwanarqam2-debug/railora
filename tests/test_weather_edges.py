"""Weather edge cases: bands, empty answers, refusals, CLI leaves."""

from __future__ import annotations

import unittest

from railora import interchange, weather
from railora import weather_analytics as analytics
from railora import weather_coverage as coverage
from railora import weather_reports as reports
from railora import weather_scenarios as scenarios
from railora import weather_seasons as seasons
from railora.errors import RailoraError
from railora.values import parse_clock
from railora_fixtures import DAY
from test_weather import WeatherTestCase

RANGE = ("2026-12-01", DAY)


class AssessmentBandTests(unittest.TestCase):
    def test_wind_bands_and_closure_threshold(self) -> None:
        self.assertEqual(weather.assess("wind", "minor", {"gust_kmh": 59}).limit_kmh, None)
        self.assertEqual(weather.assess("wind", "minor", {"gust_kmh": 60}).limit_kmh, 100)
        self.assertEqual(weather.assess("wind", "minor", {"gust_kmh": 75}).limit_kmh, 80)
        self.assertEqual(weather.assess("wind", "minor", {"gust_kmh": 90}).limit_kmh, 60)
        self.assertEqual(weather.assess("wind", "minor", {"gust_kmh": 110}).limit_kmh, 40)
        extreme = weather.assess("wind", "critical", {"gust_kmh": 140})
        self.assertTrue(extreme.closure)
        self.assertIsNone(extreme.limit_kmh)
        self.assertFalse(weather.assess("wind", "major", {"gust_kmh": 140}).closure)

    def test_fog_bands_by_visibility(self) -> None:
        self.assertEqual(weather.assess("fog", "minor", {"visibility_m": 1000}).limit_kmh, 80)
        self.assertEqual(weather.assess("fog", "minor", {"visibility_m": 500}).limit_kmh, 65)
        self.assertEqual(weather.assess("fog", "minor", {"visibility_m": 200}).limit_kmh, 50)
        self.assertEqual(weather.assess("fog", "minor", {"visibility_m": 50}).limit_kmh, 30)
        self.assertEqual(weather.assess("fog", "minor", {"visibility_m": 49}).limit_kmh, 30)

    def test_snow_bands_and_deep_snow_closure(self) -> None:
        self.assertEqual(weather.assess("snow", "minor", {"snow_cm": 1}).limit_kmh, 80)
        self.assertEqual(weather.assess("snow", "minor", {"snow_cm": 5}).limit_kmh, 65)
        self.assertEqual(weather.assess("snow", "minor", {"snow_cm": 15}).limit_kmh, 50)
        self.assertEqual(weather.assess("snow", "minor", {"snow_cm": 30}).limit_kmh, 40)
        self.assertTrue(weather.assess("snow", "critical", {"snow_cm": 40}).closure)
        self.assertFalse(weather.assess("snow", "critical", {"snow_cm": 39}).closure)

    def test_ice_and_heat_temperature_bands(self) -> None:
        self.assertEqual(weather.assess("ice", "minor", {"temp_tenths_c": 20}).limit_kmh, 80)
        self.assertEqual(weather.assess("ice", "minor", {"temp_tenths_c": 0}).limit_kmh, 65)
        self.assertEqual(weather.assess("ice", "minor", {"temp_tenths_c": -50}).limit_kmh, 50)
        self.assertEqual(weather.assess("heat", "minor", {"temp_tenths_c": 320}).limit_kmh, 85)
        self.assertEqual(weather.assess("heat", "minor", {"temp_tenths_c": 350}).limit_kmh, 70)
        self.assertEqual(weather.assess("heat", "minor", {"temp_tenths_c": 400}).limit_kmh, 55)
        self.assertEqual(weather.assess("heat", "minor", {"temp_tenths_c": 450}).limit_kmh, 40)

    def test_leaf_fall_and_rain_bands(self) -> None:
        self.assertEqual(
            weather.assess("leaf_fall", "minor", {"adhesion_risk": 24}).limit_kmh, None
        )
        self.assertEqual(weather.assess("leaf_fall", "minor", {"adhesion_risk": 25}).limit_kmh, 95)
        self.assertEqual(weather.assess("leaf_fall", "minor", {"adhesion_risk": 40}).limit_kmh, 80)
        self.assertEqual(weather.assess("leaf_fall", "minor", {"adhesion_risk": 55}).limit_kmh, 65)
        self.assertEqual(weather.assess("leaf_fall", "minor", {"adhesion_risk": 85}).limit_kmh, 45)
        self.assertEqual(weather.assess("rain", "minor", {"precip_tenths_mm": 99}).limit_kmh, None)
        self.assertEqual(weather.assess("rain", "minor", {"precip_tenths_mm": 100}).limit_kmh, 85)
        self.assertEqual(weather.assess("rain", "minor", {"precip_tenths_mm": 250}).limit_kmh, 70)
        self.assertEqual(weather.assess("rain", "minor", {"precip_tenths_mm": 500}).limit_kmh, 55)
        self.assertEqual(weather.assess("rain", "minor", {"precip_tenths_mm": 1000}).limit_kmh, 40)

    def test_flood_and_severity_floors(self) -> None:
        self.assertEqual(weather.assess("flood", "minor", {"precip_tenths_mm": 100}).limit_kmh, 50)
        self.assertEqual(weather.assess("flood", "major", {"precip_tenths_mm": 100}).limit_kmh, 30)
        self.assertTrue(weather.assess("flood", "minor", {"precip_tenths_mm": 1500}).closure)
        self.assertEqual(weather.assess("rain", "major", {"precip_tenths_mm": 10}).limit_kmh, 90)
        self.assertEqual(weather.assess("rain", "critical", {"precip_tenths_mm": 10}).limit_kmh, 60)
        noted = weather.assess("rain", "minor", {"precip_tenths_mm": 10})
        self.assertIn("no restriction warranted", noted.rationale)


class EmptyAnswerTests(WeatherTestCase):
    def test_analytics_on_an_empty_range(self) -> None:
        pareto = analytics.phenomenon_pareto(self.store, *RANGE)
        self.assertEqual(pareto["readings"], 0)
        self.assertIsNone(pareto["dominant_phenomenon"])
        self.assertEqual(pareto["phenomena"], [])
        self.assertFalse(pareto["partial"])
        trend = analytics.monthly_trend(self.store, *RANGE)
        self.assertEqual(trend["months"][0]["readings"], 0)  # type: ignore[index]
        self.assertIsNone(trend["worst_delay_month"])
        places = analytics.place_summary(self.store, *RANGE)
        self.assertEqual(places["places_affected"], 0)
        self.assertEqual(places["places"], [])
        summary = analytics.restriction_summary(self.store, *RANGE)
        self.assertEqual(summary["imposed"], 0)
        self.assertIsNone(summary["mean_duration_minutes"])
        self.assertIsNone(summary["longest_reference"])
        treated = analytics.treatment_summary(self.store, *RANGE)
        self.assertEqual(treated["runs"], 0)
        self.assertEqual(treated["sand_kg"], 0)
        seasons = analytics.activation_summary(self.store, *RANGE)
        self.assertEqual(seasons["activations"], 0)
        self.assertEqual(seasons["manual"], 0)

    def test_coverage_on_a_quiet_day(self) -> None:
        covered = coverage.reading_coverage(self.store, DAY)
        self.assertEqual(covered["active_readings"], 0)
        self.assertEqual(covered["sections_covered"], 0)
        self.assertEqual(covered["uncovered_sections"], ["ALP-BRK", "BRK-CRD"])
        self.assertFalse(covered["partial"])
        hard = coverage.threshold_exceedances(self.store, *RANGE)
        self.assertEqual(hard["exceedances"], 0)
        self.assertEqual(hard["closures_warranted"], 0)
        seasonal = coverage.seasonal_coverage(self.store, DAY)
        self.assertEqual(seasonal["kinds_covered"], [])
        self.assertEqual(seasonal["kinds_missing"], ["leaf_fall", "winter", "heat", "flood"])
        treated = coverage.treatment_coverage(self.store, DAY)
        self.assertEqual(treated["completed_last_7_days"], 0)
        self.assertEqual(treated["planned_next_7_days"], 0)
        forecast = coverage.forecast_coverage(self.store, *RANGE)
        self.assertEqual(forecast["forecasts"], 0)
        self.assertEqual(forecast["observations"], 0)
        headline = coverage.coverage_report(self.store, DAY)
        self.assertEqual(headline["live_activations"], [])
        self.assertFalse(headline["partial"])

    def test_reports_and_scenarios_on_a_quiet_day(self) -> None:
        attribution = reports.delay_attribution(self.store, *RANGE)
        self.assertEqual(attribution["weather_delay_minutes"], 0)
        self.assertEqual(attribution["total_delay_minutes"], 0)
        self.assertFalse(attribution["partial"])
        accuracy = reports.forecast_accuracy(self.store, *RANGE)
        self.assertEqual(accuracy["forecasts"], 0)
        self.assertEqual(accuracy["hits"], 0)
        adhesion = reports.adhesion_report(self.store, DAY, at_min=parse_clock("09:00"))
        self.assertEqual(adhesion["untreated_high_risk"], [])
        heat = reports.heat_watch(self.store, DAY)
        self.assertEqual(heat["inspect_first"], [])
        readiness = reports.seasonal_readiness(self.store, DAY)
        self.assertEqual(readiness["ready_plans"], 0)
        briefing = scenarios.morning_briefing(self.store, DAY)
        self.assertEqual(briefing["active_readings"], 0)
        self.assertEqual(briefing["critical_readings"], [])
        self.assertFalse(briefing["partial"])
        recovery = scenarios.recovery_judging(self.store, DAY, at_min=parse_clock("09:00"))
        self.assertEqual(recovery["in_force"], 0)
        self.assertEqual(recovery["ready_to_lift"], 0)
        gap = scenarios.treatment_gap(self.store, DAY)
        self.assertIsNone(gap["interval_days"])
        self.assertEqual(gap["gap_sections"], [])
        proposal = scenarios.treatment_proposal(self.store, DAY)
        self.assertEqual(proposal["proposals_total"], 0)
        self.assertFalse(proposal["partial"])


class RefusalEdgeTests(WeatherTestCase):
    def test_reading_measure_refusals_name_the_measure(self) -> None:
        with self.assert_error("weather_measure"):
            self.reading(phenomenon="wind", adhesion_risk=None, wind_kmh=50, gust_kmh=40)
        with self.assert_error("weather_measure"):
            self.reading(phenomenon="snow", adhesion_risk=None, snow_cm=5, temp_tenths_c=80)
        with self.assert_error("weather_measure"):
            self.reading(phenomenon="heat", adhesion_risk=None, temp_tenths_c=250)
        with self.assert_error("weather_measure"):
            self.reading(phenomenon="fog", adhesion_risk=None, visibility_m=2000)
        with self.assert_error("weather_measure"):
            self.reading(phenomenon="ice", adhesion_risk=None, temp_tenths_c=50)
        with self.assert_error("weather_measure"):
            self.reading(phenomenon="rain", adhesion_risk=None, precip_tenths_mm=0)

    def test_reading_window_and_place_refusals(self) -> None:
        with self.assert_error("weather_window"):
            self.reading(start_min=parse_clock("18:00"), end_min=parse_clock("06:00"))
        with self.assert_error("weather_duplicate"):
            self.reading()
            self.reading()
        with self.assertRaises(RailoraError):
            self.reading(section_from=None, section_to=None, station_code=None)
        with self.assertRaises(RailoraError):
            self.reading(station_code="ALP")

    def test_range_refusals(self) -> None:
        with self.assertRaises(RailoraError):
            analytics.phenomenon_pareto(self.store, DAY, "2026-12-01")
        with self.assertRaises(RailoraError):
            coverage.threshold_exceedances(self.store, "2025-01-01", DAY)
        with self.assertRaises(RailoraError):
            reports.weather_report(self.store, "not-a-date", DAY)


class ScenarioCliEdgeTests(WeatherTestCase):
    def test_variant_proposal_alerts_leaves(self) -> None:
        leaf = self.reading(adhesion_risk=86)
        self.restrict(leaf, limit_kmh=45)
        code, variant = self.run_cli("weather", "seasonal-variant", "--on", DAY)
        self.assertEqual(code, 0)
        self.assertEqual(variant["services_total"], 1)
        code, proposal = self.run_cli("weather", "treatment-proposal", "--on", DAY)
        self.assertEqual(code, 1)
        self.assertEqual(proposal["unproposable"], ["ALP-BRK"])
        code, alerts = self.run_cli("weather", "alerts", "--on", DAY)
        self.assertEqual(code, 0)
        self.assertGreaterEqual(alerts["alerts_total"], 1)
        code, briefing = self.run_cli("weather", "briefing", "--on", DAY)
        self.assertEqual(briefing["restrictions_in_force"] != [], True)
        code, recovery = self.run_cli("weather", "recovery", "--on", DAY, "--at", "16:30")
        self.assertEqual(recovery["expires_soon"], 1)
        code, gap = self.run_cli("weather", "treatment-gap", "--on", DAY)
        self.assertEqual((code, gap["gap_sections"]), (1, ["ALP-BRK"]))

    def test_assess_leaf_for_a_closure_reading_is_partial(self) -> None:
        flood = self.flood()
        code, assessed = self.run_cli("weather", "assess", flood.reference)
        self.assertEqual(code, 1)
        self.assertTrue(assessed["closure_recommended"])
        self.assertIsNone(assessed["recommended_limit_kmh"])
        self.assertEqual(assessed["place"], "ALP-BRK")


class ChecklistTemplateTests(WeatherTestCase):
    def test_template_seeds_and_skips_duplicates(self) -> None:
        plan = self.draft_plan("TEMPLATE26")
        applied = seasons.apply_checklist_template(self.store, "sam", plan.code, owner="sam")
        self.assertEqual(applied["created_total"], 6)
        self.assertEqual(applied["skipped"], [])
        self.assertFalse(applied["partial"])
        items = seasons.list_checklist(self.store, plan_code=plan.code)
        self.assertEqual(len(items), 6)
        self.assertEqual(items[0].title, "Stock sand at every depot")
        self.assertEqual(items[0].due_on, "2026-08-17")
        again = seasons.apply_checklist_template(self.store, "sam", plan.code, owner="sam")
        self.assertEqual(again["created_total"], 0)
        self.assertEqual(len(again["skipped"]), 6)  # type: ignore[arg-type]
        self.assertTrue(again["partial"])
        code, cli_applied = self.run_cli(
            "weather", "checklist-template", plan.code, "--owner", "pat"
        )
        self.assertEqual(code, 1)
        self.assertEqual(cli_applied["created_total"], 0)

    def test_template_for_every_kind(self) -> None:
        for kind in ("leaf_fall", "winter", "heat", "flood"):
            template = seasons.checklist_template(kind)
            self.assertEqual(len(template), 6)
            self.assertTrue(all(entry["due_days_before_season"] for entry in template))
        winter_titles = [entry["title"] for entry in seasons.checklist_template("winter")]
        self.assertIn("Test point heaters on every route", winter_titles)
        flood_titles = [entry["title"] for entry in seasons.checklist_template("flood")]
        self.assertIn("Clear culverts under flood-prone sections", flood_titles)
        with self.assertRaises(RailoraError):
            seasons.checklist_template("monsoon")


class CsvAndStationDigestTests(WeatherTestCase):
    def test_weather_csv_registers(self) -> None:
        leaf = self.reading(adhesion_risk=83)
        self.restrict(leaf, limit_kmh=55)
        readings_csv = interchange.export_weather_csv(self.store, "readings")
        self.assertIn("reference,kind,phenomenon,severity,place", readings_csv)
        self.assertIn("leaf_fall,major,ALP-BRK", readings_csv)
        self.assertIn(",83,active,lineside sensor", readings_csv)
        restrictions_csv = interchange.export_weather_csv(self.store, "restrictions")
        self.assertIn("reference,kind,phenomenon,section,limit_kmh", restrictions_csv)
        self.assertIn("restriction,leaf_fall,ALP-BRK,55", restrictions_csv)
        treatment_csv = interchange.export_weather_csv(self.store, "treatment")
        self.assertIn("reference,kind,section,run_on", treatment_csv)
        with self.assertRaises(RailoraError):
            interchange.export_weather_csv(self.store, "seasons")
        code, exported = self.run_cli("weather", "export-csv", "readings")
        self.assertEqual(code, 0)
        self.assertEqual(exported["kind"], "readings")
        self.assertIn("leaf_fall", exported["csv"])  # type: ignore[arg-type]

    def test_station_digest_worst_first(self) -> None:
        quiet = scenarios.station_digest(self.store, DAY)
        self.assertEqual(quiet["stations_total"], 3)
        self.assertEqual(quiet["stations_partial"], 0)
        self.assertFalse(quiet["partial"])
        self.reading(
            phenomenon="heat",
            severity="critical",
            adhesion_risk=None,
            temp_tenths_c=410,
            section_from=None,
            section_to=None,
            station_code="BRK",
        )
        leaf = self.reading(adhesion_risk=87)
        self.restrict(leaf, limit_kmh=45)
        digest = scenarios.station_digest(self.store, DAY)
        self.assertTrue(digest["partial"])
        stations = {entry["station"]: entry for entry in digest["stations"]}  # type: ignore[union-attr]
        self.assertEqual(stations["BRK"]["active_readings"], 1)
        self.assertEqual(stations["BRK"]["phenomena"], ["heat"])
        self.assertEqual(len(stations["BRK"]["critical_readings"]), 1)
        self.assertEqual(len(stations["ALP"]["restrictions_touching"]), 1)
        self.assertEqual(stations["CRD"]["active_readings"], 0)
        code, cli_digest = self.run_cli("weather", "station-digest", "--on", DAY)
        self.assertEqual(code, 1)
        self.assertEqual(cli_digest["stations_total"], 3)
