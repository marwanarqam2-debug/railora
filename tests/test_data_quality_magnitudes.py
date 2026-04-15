"""Magnitude families judged on scratch registers.

Each suite writes the corrupt shape a damaged restore
would hold -- a value past the magnitude its column
declares -- then checks the family that claims the
column and the neighbours it must leave alone.
"""

from __future__ import annotations

from railora.data_quality_magnitudes import MAGNITUDE_FAMILIES
from railora_fixtures import RailoraTestCase
from test_data_quality_refs import ScratchCase, assert_families_wired


class MagnitudeFamilyWiringTests(RailoraTestCase):
    def test_magnitude_families_reach_the_catalogue_in_order(self) -> None:
        assert_families_wired(self, MAGNITUDE_FAMILIES, "service_minute_out_of_range")


class ServiceMinuteMagnitudeTests(ScratchCase):
    def test_minutes_past_the_two_day_clock_warn(self) -> None:
        self.expect(
            "CREATE TABLE scratch_stops (arrival_min INTEGER, valid_to_min INTEGER)",
            "INSERT INTO scratch_stops VALUES (28800, 900), (600, 0), (600, 2880)",
            "service_minute_out_of_range",
            {"arrival_min": 1, "valid_to_min": 2},
            "warning",
            partial=False,
        )

    def test_declared_service_minutes_are_honest(self) -> None:
        self.clean(
            "CREATE TABLE scratch_diagrams (departure_min INTEGER, valid_to_min INTEGER)",
            "INSERT INTO scratch_diagrams VALUES (0, 2879), (2879, 1), (NULL, NULL)",
            "service_minute_out_of_range",
        )

    def test_negative_arrival_stays_with_negative_minutes(self) -> None:
        self.left_to(
            "CREATE TABLE scratch_reverse_stop (arrival_min INTEGER)",
            "INSERT INTO scratch_reverse_stop VALUES (-5)",
            "service_minute_out_of_range",
            "negative_minutes",
        )


class ClosingMinuteMagnitudeTests(ScratchCase):
    def test_closing_minutes_outside_the_span_warn(self) -> None:
        self.expect(
            "CREATE TABLE scratch_facilities (closes_min INTEGER, staffed_to_min INTEGER)",
            "INSERT INTO scratch_facilities VALUES (0, 1200), (1500, 1200), (1200, 1441)",
            "closing_minute_out_of_range",
            {"closes_min": 2, "staffed_to_min": 1},
            "warning",
            partial=False,
        )

    def test_declared_closing_minutes_are_honest(self) -> None:
        self.clean(
            "CREATE TABLE scratch_opening (closes_min INTEGER, staffed_to_min INTEGER)",
            "INSERT INTO scratch_opening VALUES (1440, 1), (1, 1440), (NULL, NULL)",
            "closing_minute_out_of_range",
        )


class PowerMagnitudeTests(ScratchCase):
    def test_power_outside_the_spans_warns(self) -> None:
        self.expect(
            "CREATE TABLE scratch_feeders (capacity_kw INTEGER, rated_power_kw INTEGER)",
            "INSERT INTO scratch_feeders VALUES (0, 3000), (5000000, 3000), (40000, 20001)",
            "power_out_of_range",
            {"capacity_kw": 2, "rated_power_kw": 1},
            "warning",
            partial=False,
        )

    def test_declared_power_is_honest(self) -> None:
        self.clean(
            "CREATE TABLE scratch_supplies (capacity_kw INTEGER, firm_capacity_kw INTEGER)",
            "INSERT INTO scratch_supplies VALUES (1, 500000), (500000, 0), (NULL, NULL)",
            "power_out_of_range",
        )

    def test_negative_capacity_stays_with_negative_quantity(self) -> None:
        self.left_to(
            "CREATE TABLE scratch_reverse_feeder (capacity_kw INTEGER)",
            "INSERT INTO scratch_reverse_feeder VALUES (-5)",
            "power_out_of_range",
            "negative_quantity",
        )
