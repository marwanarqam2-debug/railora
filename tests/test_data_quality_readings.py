"""Reading families judged on scratch registers.

Each suite stores the corrupt reading a damaged
restore would hold -- wind past its ceiling, a river
past its threshold -- then checks the family claiming
the column and the neighbours it must leave alone.
"""

from __future__ import annotations

import test_data_quality_refs as refs
from railora import data_quality_readings as readings
from railora_fixtures import RailoraTestCase
from test_data_quality_refs import ScratchCase, assert_families_wired


class ReadingFamilyWiringTests(RailoraTestCase):
    def test_reading_families_reach_the_catalogue_in_order(self) -> None:
        assert_families_wired(self, readings.READING_FAMILIES, "wind_out_of_range")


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


class GroundCoverReadingTests(ScratchCase):
    def test_ground_cover_past_the_ceilings_warns(self) -> None:
        self.expect(
            "CREATE TABLE scratch_cover (snow_cm INTEGER, vegetation_height_cm INTEGER)",
            "INSERT INTO scratch_cover VALUES (5000, 900), (120, 3001), (500, 3000)",
            "ground_cover_out_of_range",
            {"snow_cm": 1, "vegetation_height_cm": 1},
            "warning",
            partial=False,
        )

    def test_declared_ground_cover_is_honest(self) -> None:
        self.clean(
            "CREATE TABLE scratch_clear (snow_cm INTEGER, vegetation_height_cm INTEGER)",
            "INSERT INTO scratch_clear VALUES (0, 0), (500, 3000), (NULL, NULL)",
            "ground_cover_out_of_range",
        )

    def test_negative_snow_stays_with_scaled_measure(self) -> None:
        self.left_to(
            "CREATE TABLE scratch_reverse_snow (snow_cm INTEGER)",
            "INSERT INTO scratch_reverse_snow VALUES (-5)",
            "ground_cover_out_of_range",
            "negative_scaled_measure",
        )


class VisibilityReadingTests(ScratchCase):
    def test_visibility_past_the_ceilings_warns(self) -> None:
        self.expect(
            "CREATE TABLE scratch_fog (visibility_m INTEGER, sighting_m INTEGER)",
            "INSERT INTO scratch_fog VALUES (100001, 900), (8000, 5001), (100000, 5000)",
            "visibility_out_of_range",
            {"visibility_m": 1, "sighting_m": 1},
            "warning",
            partial=False,
        )

    def test_declared_visibility_is_honest(self) -> None:
        self.clean(
            "CREATE TABLE scratch_clear_air (visibility_m INTEGER, sighting_m INTEGER)",
            "INSERT INTO scratch_clear_air VALUES (0, 0), (100000, 5000), (NULL, NULL)",
            "visibility_out_of_range",
        )


class AdhesionReadingTests(ScratchCase):
    def test_adhesion_outside_the_span_warns(self) -> None:
        self.expect(
            "CREATE TABLE scratch_leaf (adhesion_risk INTEGER, adhesion_risk_at_least INTEGER)",
            "INSERT INTO scratch_leaf VALUES (900, 50), (-1, 50), (50, 101)",
            "adhesion_out_of_range",
            {"adhesion_risk": 2, "adhesion_risk_at_least": 1},
            "warning",
            partial=False,
        )

    def test_declared_adhesion_is_honest(self) -> None:
        self.clean(
            "CREATE TABLE scratch_grip (adhesion_risk INTEGER)",
            "INSERT INTO scratch_grip VALUES (0), (100), (NULL)",
            "adhesion_out_of_range",
        )


class WaterLevelReadingTests(ScratchCase):
    def test_water_levels_past_the_ceiling_warn(self) -> None:
        self.expect(
            "CREATE TABLE scratch_river (river_level_mm INTEGER, threshold_mm INTEGER)",
            "INSERT INTO scratch_river VALUES (50001, 40000), (9000, 99999), (50000, 50000)",
            "water_level_out_of_range",
            {"river_level_mm": 1, "threshold_mm": 1},
            "warning",
            partial=False,
        )

    def test_declared_water_levels_are_honest(self) -> None:
        self.clean(
            "CREATE TABLE scratch_bank (river_level_mm INTEGER, threshold_mm INTEGER)",
            "INSERT INTO scratch_bank VALUES (0, 1), (50000, 50000), (NULL, NULL)",
            "water_level_out_of_range",
        )

    def test_negative_level_stays_with_negative_measure(self) -> None:
        self.left_to(
            "CREATE TABLE scratch_reverse_river (river_level_mm INTEGER)",
            "INSERT INTO scratch_reverse_river VALUES (-5)",
            "water_level_out_of_range",
            "negative_measure",
        )


class CarbonReadingTests(ScratchCase):
    def test_carbon_past_the_ceilings_warns(self) -> None:
        self.expect(
            "CREATE TABLE scratch_strips (carbon_tenths_mm INTEGER, carbon_grams_per_unit INTEGER)",
            "INSERT INTO scratch_strips VALUES (1001, 900), (400, 100001), (1000, 100000)",
            "carbon_out_of_range",
            {"carbon_tenths_mm": 1, "carbon_grams_per_unit": 1},
            "warning",
            partial=False,
        )

    def test_declared_carbon_is_honest(self) -> None:
        self.clean(
            "CREATE TABLE scratch_sound (carbon_tenths_mm INTEGER, carbon_grams_per_unit INTEGER)",
            "INSERT INTO scratch_sound VALUES (0, 0), (1000, 100000), (NULL, NULL)",
            "carbon_out_of_range",
        )

    def test_negative_wear_stays_with_negative_measure(self) -> None:
        self.left_to(
            "CREATE TABLE scratch_reverse_strip (carbon_tenths_mm INTEGER)",
            "INSERT INTO scratch_reverse_strip VALUES (-5)",
            "carbon_out_of_range",
            "negative_measure",
        )


class MitigationReadingTests(ScratchCase):
    def test_blank_mitigation_warns(self) -> None:
        self.expect(
            "CREATE TABLE scratch_shortfalls (mitigation TEXT)",
            "INSERT INTO scratch_shortfalls VALUES (' '), ('step_up')",
            "blank_mitigation",
            {"mitigation": 1},
            "warning",
            partial=False,
        )

    def test_padded_mitigation_is_an_error(self) -> None:
        self.expect(
            "CREATE TABLE scratch_diagrams_short (mitigation TEXT)",
            "INSERT INTO scratch_diagrams_short VALUES (' step_up'), ('none')",
            "padded_mitigation",
            {"mitigation": 1},
            "error",
            partial=True,
        )

    def test_declared_mitigations_are_honest(self) -> None:
        self.clean(
            "CREATE TABLE scratch_answered (mitigation TEXT)",
            "INSERT INTO scratch_answered VALUES ('none'), ('strengthen'), (NULL)",
            "padded_mitigation",
        )


class ReadingContractTests(RailoraTestCase):
    """The declared readings state ordered, positive bounds."""

    def test_every_declared_ceiling_is_positive(self) -> None:
        refs.assert_ceilings_positive(
            self,
            (
                readings.WIND_CEILINGS,
                readings.PRECIPITATION_CEILINGS,
                readings.GROUND_COVER_CEILINGS,
                readings.VISIBILITY_CEILINGS,
                readings.WATER_LEVEL_CEILINGS,
                readings.CARBON_CEILINGS,
            ),
        )

    def test_signed_spans_are_ordered(self) -> None:
        for floor, ceiling in (readings.TEMPERATURE_SPAN, readings.ADHESION_SPAN):
            with self.subTest(span=(floor, ceiling)):
                self.assertLess(floor, ceiling)

    def test_reading_severities_are_stated_per_family(self) -> None:
        refs.assert_only_error_family(self, readings.READING_FAMILIES, "padded_mitigation")
