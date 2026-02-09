"""Limits families judged on scratch registers.

Each suite writes the corrupt shape a damaged restore
would hold -- a value past the limit its column declares --
then checks the family that claims the column and the
neighbours it must leave alone.
"""

from __future__ import annotations

from railora import data_quality
from railora.data_quality_limits import LIMITS_FAMILIES
from railora_fixtures import RailoraTestCase
from test_data_quality_refs import ScratchCase, findings_for


class LimitsFamilyWiringTests(RailoraTestCase):
    def test_limits_families_reach_the_catalogue_in_order(self) -> None:
        names = [name for name, _severity, _runner in LIMITS_FAMILIES]
        self.assertEqual(names[0], "speed_out_of_range")
        self.assertEqual(len(names), len(set(names)))
        catalogue_names = data_quality.check_names()
        for name in names:
            self.assertIn(name, catalogue_names)


class SpeedLimitTests(ScratchCase):
    def test_speeds_outside_every_declared_span_warn(self) -> None:
        self.expect(
            "CREATE TABLE scratch_speeds (limit_kmh INTEGER, train_speed_kmh INTEGER)",
            "INSERT INTO scratch_speeds VALUES (450, 120), (100, 2)",
            "speed_out_of_range",
            {"limit_kmh": 1, "train_speed_kmh": 1},
            "warning",
            partial=False,
        )

    def test_declared_speed_spans_are_honest(self) -> None:
        self.clean(
            "CREATE TABLE scratch_limits (limit_kmh INTEGER, speed_cap_kmh INTEGER)",
            "INSERT INTO scratch_limits VALUES (5, 350), (400, NULL)",
            "speed_out_of_range",
        )

    def test_weather_speeds_stay_out(self) -> None:
        # Wind and gust state what the sky did, not what a
        # vehicle may do; their spans are not this family's.
        self.clean(
            "CREATE TABLE scratch_weather (wind_kmh INTEGER, gust_at_least_kmh INTEGER)",
            "INSERT INTO scratch_weather VALUES (450, 2)",
            "speed_out_of_range",
        )

    def test_negative_speed_stays_with_negative_measure(self) -> None:
        report, found = self.judge(
            "CREATE TABLE scratch_reverse (limit_kmh INTEGER)",
            "INSERT INTO scratch_reverse VALUES (-5)",
            "speed_out_of_range",
        )
        self.assertEqual(found, [])
        self.assertEqual(len(findings_for(report, "negative_measure")), 1)


class VoltageLimitTests(ScratchCase):
    def test_voltage_past_the_ceiling_warns(self) -> None:
        self.expect(
            "CREATE TABLE scratch_feeders (voltage_v INTEGER, supply_voltage_v INTEGER)",
            "INSERT INTO scratch_feeders VALUES (90000, 25000), (1500, 50001)",
            "voltage_out_of_range",
            {"voltage_v": 1, "supply_voltage_v": 1},
            "warning",
            partial=False,
        )

    def test_declared_voltages_are_honest(self) -> None:
        self.clean(
            "CREATE TABLE scratch_supplies (voltage_v INTEGER, supply_voltage_v INTEGER)",
            "INSERT INTO scratch_supplies VALUES (0, 50000), (NULL, 1500)",
            "voltage_out_of_range",
        )


class GaugeLimitTests(ScratchCase):
    def test_gauges_outside_the_declared_span_warn(self) -> None:
        self.expect(
            "CREATE TABLE scratch_units (gauge_mm INTEGER)",
            "INSERT INTO scratch_units VALUES (14350), (0), (1435)",
            "gauge_out_of_range",
            {"gauge_mm": 2},
            "warning",
            partial=False,
        )

    def test_declared_gauges_are_honest(self) -> None:
        self.clean(
            "CREATE TABLE scratch_fleet (gauge_mm INTEGER)",
            "INSERT INTO scratch_fleet VALUES (600), (3000), (NULL)",
            "gauge_out_of_range",
        )


class HeadwayLimitTests(ScratchCase):
    def test_zero_and_overlong_headways_warn(self) -> None:
        self.expect(
            "CREATE TABLE scratch_patterns (headway_min INTEGER)",
            "INSERT INTO scratch_patterns VALUES (0), (600), (15)",
            "headway_out_of_range",
            {"headway_min": 2},
            "warning",
            partial=False,
        )

    def test_declared_headways_are_honest(self) -> None:
        self.clean(
            "CREATE TABLE scratch_intervals (headway_min INTEGER)",
            "INSERT INTO scratch_intervals VALUES (1), (120), (NULL)",
            "headway_out_of_range",
        )

    def test_negative_headway_stays_with_negative_minutes(self) -> None:
        report, found = self.judge(
            "CREATE TABLE scratch_early_pattern (headway_min INTEGER)",
            "INSERT INTO scratch_early_pattern VALUES (-5)",
            "headway_out_of_range",
        )
        self.assertEqual(found, [])
        self.assertEqual(len(findings_for(report, "negative_minutes")), 1)


class OrderQuantityLimitTests(ScratchCase):
    def test_quantities_outside_one_to_ten_warn(self) -> None:
        self.expect(
            "CREATE TABLE scratch_lines (qty INTEGER)",
            "INSERT INTO scratch_lines VALUES (0), (100), (2)",
            "order_quantity_out_of_range",
            {"qty": 2},
            "warning",
            partial=False,
        )

    def test_declared_quantities_are_honest(self) -> None:
        self.clean(
            "CREATE TABLE scratch_covers (qty INTEGER)",
            "INSERT INTO scratch_covers VALUES (1), (10), (NULL)",
            "order_quantity_out_of_range",
        )


class StepFreeRouteTests(ScratchCase):
    def test_blank_step_free_route_warns(self) -> None:
        self.expect(
            "CREATE TABLE scratch_profiles (step_free_route TEXT)",
            "INSERT INTO scratch_profiles VALUES (' '), ('full')",
            "blank_step_free_route",
            {"step_free_route": 1},
            "warning",
            partial=False,
        )

    def test_padded_step_free_route_is_an_error(self) -> None:
        self.expect(
            "CREATE TABLE scratch_routes (step_free_route TEXT)",
            "INSERT INTO scratch_routes VALUES (' full'), ('none')",
            "padded_step_free_route",
            {"step_free_route": 1},
            "error",
            partial=True,
        )

    def test_declared_routes_are_honest(self) -> None:
        self.clean(
            "CREATE TABLE scratch_access (step_free_route TEXT)",
            "INSERT INTO scratch_access VALUES ('full'), ('partial'), (NULL)",
            "padded_step_free_route",
        )
