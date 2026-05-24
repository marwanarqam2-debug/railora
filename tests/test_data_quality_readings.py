"""Reading families judged on scratch registers.

Each suite writes the corrupt shape a damaged restore
would hold -- a reading past the span its column
declares -- then checks the family that claims the
column and the neighbours it must leave alone.
"""

from __future__ import annotations

from railora.data_quality_readings import READING_FAMILIES
from railora_fixtures import RailoraTestCase
from test_data_quality_refs import ScratchCase, assert_families_wired


class ReadingFamilyWiringTests(RailoraTestCase):
    def test_reading_families_reach_the_catalogue_in_order(self) -> None:
        assert_families_wired(self, READING_FAMILIES, "wind_out_of_range")


class WindReadingTests(ScratchCase):
    def test_wind_past_the_declared_ceilings_warns(self) -> None:
        self.expect(
            "CREATE TABLE scratch_weather (wind_kmh INTEGER, gust_kmh INTEGER)",
            "INSERT INTO scratch_weather VALUES (301, 200), (120, 3500), (300, 350)",
            "wind_out_of_range",
            {"wind_kmh": 1, "gust_kmh": 1},
            "warning",
            partial=False,
        )

    def test_declared_wind_readings_are_honest(self) -> None:
        self.clean(
            "CREATE TABLE scratch_forecast (wind_kmh INTEGER, gust_at_least_kmh INTEGER)",
            "INSERT INTO scratch_forecast VALUES (0, 350), (300, 1), (NULL, NULL)",
            "wind_out_of_range",
        )

    def test_negative_wind_stays_with_negative_measure(self) -> None:
        self.left_to(
            "CREATE TABLE scratch_reverse_wind (gust_kmh INTEGER)",
            "INSERT INTO scratch_reverse_wind VALUES (-5)",
            "wind_out_of_range",
            "negative_measure",
        )


class TemperatureReadingTests(ScratchCase):
    def test_temperatures_outside_the_span_warn(self) -> None:
        self.expect(
            "CREATE TABLE scratch_temps (temp_tenths_c INTEGER, temp_at_most_tenths INTEGER)",
            "INSERT INTO scratch_temps VALUES (3500, 300), (-601, 300), (120, 601)",
            "temperature_out_of_range",
            {"temp_tenths_c": 2, "temp_at_most_tenths": 1},
            "warning",
            partial=False,
        )

    def test_declared_temperatures_are_honest(self) -> None:
        self.clean(
            "CREATE TABLE scratch_frost (temp_tenths_c INTEGER, temp_at_least_tenths INTEGER)",
            "INSERT INTO scratch_frost VALUES (-600, 600), (0, -50), (NULL, NULL)",
            "temperature_out_of_range",
        )


class PrecipitationReadingTests(ScratchCase):
    def test_precipitation_past_the_ceiling_warns(self) -> None:
        self.expect(
            "CREATE TABLE scratch_rain (precip_tenths_mm INTEGER, "
            "precip_at_least_tenths_mm INTEGER)",
            "INSERT INTO scratch_rain VALUES (20001, 500), (500, 99999), (20000, 0)",
            "precipitation_out_of_range",
            {"precip_tenths_mm": 1, "precip_at_least_tenths_mm": 1},
            "warning",
            partial=False,
        )

    def test_declared_precipitation_is_honest(self) -> None:
        self.clean(
            "CREATE TABLE scratch_dry (precip_tenths_mm INTEGER)",
            "INSERT INTO scratch_dry VALUES (0), (20000), (NULL)",
            "precipitation_out_of_range",
        )

    def test_negative_precipitation_stays_with_measure(self) -> None:
        self.left_to(
            "CREATE TABLE scratch_reverse_rain (precip_tenths_mm INTEGER)",
            "INSERT INTO scratch_reverse_rain VALUES (-5)",
            "precipitation_out_of_range",
            "negative_measure",
        )
