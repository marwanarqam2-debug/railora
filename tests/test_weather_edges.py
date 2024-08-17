"""Weather edge cases: bands, empty answers, refusals, CLI leaves."""

from __future__ import annotations

import unittest

from railora import interchange, weather
from railora import weather_analytics as analytics
from railora import weather_coverage as coverage
from railora import weather_outlook as outlook
from railora import weather_planning as planning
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
        self.assertEqual(
            weather.assess("wind", "minor", {"gust_kmh": 59}).limit_kmh, None
        )
        self.assertEqual(
            weather.assess("wind", "minor", {"gust_kmh": 60}).limit_kmh, 100
        )
        self.assertEqual(
            weather.assess("wind", "minor", {"gust_kmh": 75}).limit_kmh, 80
        )
        self.assertEqual(
            weather.assess("wind", "minor", {"gust_kmh": 90}).limit_kmh, 60
        )
        self.assertEqual(
            weather.assess("wind", "minor", {"gust_kmh": 110}).limit_kmh, 40
        )
        extreme = weather.assess("wind", "critical", {"gust_kmh": 140})
        self.assertTrue(extreme.closure)
        self.assertIsNone(extreme.limit_kmh)
        self.assertFalse(weather.assess("wind", "major", {"gust_kmh": 140}).closure)

    def test_fog_bands_by_visibility(self) -> None:
        self.assertEqual(
            weather.assess("fog", "minor", {"visibility_m": 1000}).limit_kmh, 80
        )
        self.assertEqual(
            weather.assess("fog", "minor", {"visibility_m": 500}).limit_kmh, 65
        )
        self.assertEqual(
            weather.assess("fog", "minor", {"visibility_m": 200}).limit_kmh, 50
        )
        self.assertEqual(
            weather.assess("fog", "minor", {"visibility_m": 50}).limit_kmh, 30
        )
        self.assertEqual(
            weather.assess("fog", "minor", {"visibility_m": 49}).limit_kmh, 30
        )

    def test_snow_bands_and_deep_snow_closure(self) -> None:
        self.assertEqual(weather.assess("snow", "minor", {"snow_cm": 1}).limit_kmh, 80)
        self.assertEqual(weather.assess("snow", "minor", {"snow_cm": 5}).limit_kmh, 65)
        self.assertEqual(weather.assess("snow", "minor", {"snow_cm": 15}).limit_kmh, 50)
        self.assertEqual(weather.assess("snow", "minor", {"snow_cm": 30}).limit_kmh, 40)
        self.assertTrue(weather.assess("snow", "critical", {"snow_cm": 40}).closure)
        self.assertFalse(weather.assess("snow", "critical", {"snow_cm": 39}).closure)

    def test_ice_and_heat_temperature_bands(self) -> None:
        self.assertEqual(
            weather.assess("ice", "minor", {"temp_tenths_c": 20}).limit_kmh, 80
        )
        self.assertEqual(
            weather.assess("ice", "minor", {"temp_tenths_c": 0}).limit_kmh, 65
        )
        self.assertEqual(
            weather.assess("ice", "minor", {"temp_tenths_c": -50}).limit_kmh, 50
        )
        self.assertEqual(
            weather.assess("heat", "minor", {"temp_tenths_c": 320}).limit_kmh, 85
        )
        self.assertEqual(
            weather.assess("heat", "minor", {"temp_tenths_c": 350}).limit_kmh, 70
        )
        self.assertEqual(
            weather.assess("heat", "minor", {"temp_tenths_c": 400}).limit_kmh, 55
        )
        self.assertEqual(
            weather.assess("heat", "minor", {"temp_tenths_c": 450}).limit_kmh, 40
        )

    def test_leaf_fall_and_rain_bands(self) -> None:
        self.assertEqual(
            weather.assess("leaf_fall", "minor", {"adhesion_risk": 24}).limit_kmh, None
        )
        self.assertEqual(
            weather.assess("leaf_fall", "minor", {"adhesion_risk": 25}).limit_kmh, 95
        )
        self.assertEqual(
            weather.assess("leaf_fall", "minor", {"adhesion_risk": 40}).limit_kmh, 80
        )
        self.assertEqual(
            weather.assess("leaf_fall", "minor", {"adhesion_risk": 55}).limit_kmh, 65
        )
        self.assertEqual(
            weather.assess("leaf_fall", "minor", {"adhesion_risk": 85}).limit_kmh, 45
        )
        self.assertEqual(
            weather.assess("rain", "minor", {"precip_tenths_mm": 99}).limit_kmh, None
        )
        self.assertEqual(
            weather.assess("rain", "minor", {"precip_tenths_mm": 100}).limit_kmh, 85
        )
        self.assertEqual(
            weather.assess("rain", "minor", {"precip_tenths_mm": 250}).limit_kmh, 70
        )
        self.assertEqual(
            weather.assess("rain", "minor", {"precip_tenths_mm": 500}).limit_kmh, 55
        )
        self.assertEqual(
            weather.assess("rain", "minor", {"precip_tenths_mm": 1000}).limit_kmh, 40
        )

    def test_flood_and_severity_floors(self) -> None:
        self.assertEqual(
            weather.assess("flood", "minor", {"precip_tenths_mm": 100}).limit_kmh, 50
        )
        self.assertEqual(
            weather.assess("flood", "major", {"precip_tenths_mm": 100}).limit_kmh, 30
        )
        self.assertTrue(
            weather.assess("flood", "minor", {"precip_tenths_mm": 1500}).closure
        )
        self.assertEqual(
            weather.assess("rain", "major", {"precip_tenths_mm": 10}).limit_kmh, 90
        )
        self.assertEqual(
            weather.assess("rain", "critical", {"precip_tenths_mm": 10}).limit_kmh, 60
        )
        noted = weather.assess("rain", "minor", {"precip_tenths_mm": 10})
        self.assertIn("no restriction warranted", noted.rationale)


class EmptyAnswerTests(WeatherTestCase):
    def test_analytics_on_an_empty_range(self) -> None:
        pareto = analytics.phenomenon_pareto(self.store, *RANGE)
        self.assertEqual(pareto["readings"], 0)
        self.assertIsNone(pareto["dominant_phenomenon"])
        self.assertEqual(pareto["phenomena"], [])
        self.assertFalse(pareto["partial"])
        edges_trend = analytics.monthly_trend(self.store, *RANGE)
        self.assertEqual(edges_trend["months"][0]["readings"], 0)  # type: ignore[index]
        self.assertIsNone(edges_trend["worst_delay_month"])
        edges_places = analytics.place_summary(self.store, *RANGE)
        self.assertEqual(edges_places["places_affected"], 0)
        self.assertEqual(edges_places["places"], [])
        edges_summary = analytics.restriction_summary(self.store, *RANGE)
        self.assertEqual(edges_summary["imposed"], 0)
        self.assertIsNone(edges_summary["mean_duration_minutes"])
        self.assertIsNone(edges_summary["longest_reference"])
        edges_treated = analytics.treatment_summary(self.store, *RANGE)
        self.assertEqual(edges_treated["runs"], 0)
        self.assertEqual(edges_treated["sand_kg"], 0)
        seasons = analytics.activation_summary(self.store, *RANGE)
        self.assertEqual(seasons["activations"], 0)
        self.assertEqual(seasons["manual"], 0)

    def test_coverage_on_a_quiet_day(self) -> None:
        covered = coverage.reading_coverage(self.store, DAY)
        self.assert_fields(
            covered,
            active_readings=0,
            sections_covered=0,
            uncovered_sections=["ALP-BRK", "BRK-CRD"],
        )
        self.assertFalse(covered["partial"])
        hard = coverage.threshold_exceedances(self.store, *RANGE)
        self.assertEqual(hard["exceedances"], 0)
        self.assertEqual(hard["closures_warranted"], 0)
        edges_seasonal = coverage.seasonal_coverage(self.store, DAY)
        self.assertEqual(edges_seasonal["kinds_covered"], [])
        self.assertEqual(
            edges_seasonal["kinds_missing"], ["leaf_fall", "winter", "heat", "flood"]
        )
        edges_treated = coverage.treatment_coverage(self.store, DAY)
        self.assertEqual(edges_treated["completed_last_7_days"], 0)
        self.assertEqual(edges_treated["planned_next_7_days"], 0)
        edges_forecast = coverage.forecast_coverage(self.store, *RANGE)
        self.assertEqual(edges_forecast["forecasts"], 0)
        self.assertEqual(edges_forecast["observations"], 0)
        edges_headline = coverage.coverage_report(self.store, DAY)
        self.assertEqual(edges_headline["live_activations"], [])
        self.assertFalse(edges_headline["partial"])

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
        edges_briefing = self.briefing_today()
        self.assertEqual(edges_briefing["active_readings"], 0)
        self.assertEqual(edges_briefing["critical_readings"], [])
        self.assertFalse(edges_briefing["partial"])
        edges_recovery = scenarios.recovery_judging(
            self.store, DAY, at_min=parse_clock("09:00")
        )
        self.assertEqual(edges_recovery["in_force"], 0)
        self.assertEqual(edges_recovery["ready_to_lift"], 0)
        edges_gap = scenarios.treatment_gap(self.store, DAY)
        self.assertIsNone(edges_gap["interval_days"])
        self.assertEqual(edges_gap["gap_sections"], [])
        proposal = scenarios.treatment_proposal(self.store, DAY)
        self.assertEqual(proposal["proposals_total"], 0)
        self.assertFalse(proposal["partial"])


class RefusalEdgeTests(WeatherTestCase):
    def test_reading_measure_refusals_name_the_measure(self) -> None:
        with self.assert_error("weather_measure"):
            self.reading(
                phenomenon="wind", adhesion_risk=None, wind_kmh=50, gust_kmh=40
            )
        with self.assert_error("weather_measure"):
            self.reading(
                phenomenon="snow", adhesion_risk=None, snow_cm=5, temp_tenths_c=80
            )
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
        variant = self.cli_ok("weather", "seasonal-variant", "--on", DAY)
        self.assertEqual(variant["services_total"], 1)
        proposal = self.cli_partial("weather", "treatment-proposal", "--on", DAY)
        self.assertEqual(proposal["unproposable"], ["ALP-BRK"])
        edges_alerts = self.cli_ok("weather", "alerts", "--on", DAY)
        self.assertGreaterEqual(edges_alerts["alerts_total"], 1)
        edges_briefing = self.cli_partial("weather", "briefing", "--on", DAY)
        self.assertEqual(edges_briefing["restrictions_in_force"] != [], True)
        code, edges_recovery = self.run_cli(
            "weather", "recovery", "--on", DAY, "--at", "16:30"
        )
        self.assertEqual(edges_recovery["expires_soon"], 1)
        code, edges_gap = self.run_cli("weather", "treatment-gap", "--on", DAY)
        self.assertEqual((code, edges_gap["gap_sections"]), (1, ["ALP-BRK"]))

    def test_assess_leaf_for_a_closure_reading_is_partial(self) -> None:
        flood = self.flood()
        assessed = self.cli_partial("weather", "assess", flood.reference)
        self.assertTrue(assessed["closure_recommended"])
        self.assertIsNone(assessed["recommended_limit_kmh"])
        self.assertEqual(assessed["place"], "ALP-BRK")


class ChecklistTemplateTests(WeatherTestCase):
    def test_template_seeds_and_skips_duplicates(self) -> None:
        edges_plan = self.draft_plan("TEMPLATE26")
        applied = planning.apply_checklist_template(
            self.store, "sam", edges_plan.code, owner="sam"
        )
        self.assertEqual(applied["created_total"], 6)
        self.assertEqual(applied["skipped"], [])
        self.assertFalse(applied["partial"])
        edges_items = seasons.list_checklist(self.store, plan_code=edges_plan.code)
        self.assertEqual(len(edges_items), 6)
        self.assertEqual(edges_items[0].title, "Stock sand at every depot")
        self.assertEqual(edges_items[0].due_on, "2026-08-17")
        again = planning.apply_checklist_template(
            self.store, "sam", edges_plan.code, owner="sam"
        )
        self.assertEqual(again["created_total"], 0)
        self.assertEqual(len(again["skipped"]), 6)  # type: ignore[arg-type]
        self.assertTrue(again["partial"])
        cli_applied = self.cli_partial(
            "weather", "checklist-template", edges_plan.code, "--owner", "pat"
        )
        self.assertEqual(cli_applied["created_total"], 0)

    def test_template_for_every_kind(self) -> None:
        for kind in ("leaf_fall", "winter", "heat", "flood"):
            template = planning.checklist_template(kind)
            self.assertEqual(len(template), 6)
            self.assertTrue(
                all(edges_entry["due_days_before_season"] for edges_entry in template)
            )
        winter_titles = [
            edges_entry["title"]
            for edges_entry in planning.checklist_template("winter")
        ]
        self.assertIn("Test point heaters on every route", winter_titles)
        flood_titles = [
            edges_entry["title"] for edges_entry in planning.checklist_template("flood")
        ]
        self.assertIn("Clear culverts under flood-prone sections", flood_titles)
        with self.assertRaises(RailoraError):
            planning.checklist_template("monsoon")


class CsvAndStationDigestTests(WeatherTestCase):
    def test_weather_csv_registers(self) -> None:
        self.restricted_leaf(83)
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
        exported = self.cli_ok("weather", "export-csv", "readings")
        self.assertEqual(exported["kind"], "readings")
        self.assertIn("leaf_fall", exported["csv"])  # type: ignore[arg-type]

    def test_station_digest_worst_first(self) -> None:
        quiet = outlook.station_digest(self.store, DAY)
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
        edges_digest = outlook.station_digest(self.store, DAY)
        self.assertTrue(edges_digest["partial"])
        edges_stations = {
            edges_entry["station"]: edges_entry
            for edges_entry in edges_digest["stations"]
        }  # type: ignore[union-attr]
        self.assertEqual(edges_stations["BRK"]["active_readings"], 1)
        self.assertEqual(edges_stations["BRK"]["phenomena"], ["heat"])
        self.assertEqual(len(edges_stations["BRK"]["critical_readings"]), 1)
        self.assertEqual(len(edges_stations["ALP"]["restrictions_touching"]), 1)
        self.assertEqual(edges_stations["CRD"]["active_readings"], 0)
        cli_digest = self.cli_partial("weather", "station-digest", "--on", DAY)
        self.assertEqual(cli_digest["stations_total"], 3)
