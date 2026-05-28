"""Gauge families judged on scratch registers.

Each suite stores the corrupt gauge a damaged restore
would hold -- a gateline tally past its million, a brake
force past its ceiling -- then checks the family
claiming the column and the neighbours it must leave
alone.
"""

from __future__ import annotations

import test_data_quality_refs as refs
from railora import data_quality_gauges as gauges
from railora_fixtures import RailoraTestCase
from test_data_quality_refs import ScratchCase, assert_families_wired


class GaugeFamilyWiringTests(RailoraTestCase):
    def test_gauge_families_reach_the_catalogue_in_order(self) -> None:
        assert_families_wired(self, gauges.GAUGE_FAMILIES, "tally_out_of_range")


class TallyGaugeTests(ScratchCase):
    def test_tallies_past_the_million_warn(self) -> None:
        self.expect(
            "CREATE TABLE scratch_gates (entries INTEGER, rejected INTEGER)",
            "INSERT INTO scratch_gates VALUES (1000001, 40), (900, 2000000), (1000000, 0)",
            "tally_out_of_range",
            {"entries": 1, "rejected": 1},
            "warning",
            partial=False,
        )

    def test_declared_tallies_are_honest(self) -> None:
        self.clean(
            "CREATE TABLE scratch_concourse (exits INTEGER, headcount INTEGER)",
            "INSERT INTO scratch_concourse VALUES (0, 1000000), (1000000, 12), (NULL, NULL)",
            "tally_out_of_range",
        )

    def test_negative_rejected_stays_with_negative_tally(self) -> None:
        self.left_to(
            "CREATE TABLE scratch_reverse_gate (rejected INTEGER)",
            "INSERT INTO scratch_reverse_gate VALUES (-5)",
            "tally_out_of_range",
            "negative_tally",
        )


class ForceGaugeTests(ScratchCase):
    def test_forces_past_the_ceilings_warn(self) -> None:
        self.expect(
            "CREATE TABLE scratch_brakes (brake_force_kn INTEGER, uplift_force_n INTEGER)",
            "INSERT INTO scratch_brakes VALUES (10001, 400), (900, 1001), (10000, 1000)",
            "force_out_of_range",
            {"brake_force_kn": 1, "uplift_force_n": 1},
            "warning",
            partial=False,
        )

    def test_declared_forces_are_honest(self) -> None:
        self.clean(
            "CREATE TABLE scratch_proved (brake_force_kn INTEGER, uplift_force_n INTEGER)",
            "INSERT INTO scratch_proved VALUES (0, 0), (10000, 1000), (NULL, NULL)",
            "force_out_of_range",
        )

    def test_negative_brake_force_stays_with_scaled_measure(self) -> None:
        self.left_to(
            "CREATE TABLE scratch_reverse_brake (brake_force_kn INTEGER)",
            "INSERT INTO scratch_reverse_brake VALUES (-5)",
            "force_out_of_range",
            "negative_scaled_measure",
        )


class CurrentGaugeTests(ScratchCase):
    def test_current_past_the_widest_ceiling_warns(self) -> None:
        self.expect(
            "CREATE TABLE scratch_feeders (max_current_a INTEGER)",
            "INSERT INTO scratch_feeders VALUES (20001), (20000), (10000)",
            "current_out_of_range",
            {"max_current_a": 1},
            "warning",
            partial=False,
        )

    def test_declared_currents_are_honest(self) -> None:
        self.clean(
            "CREATE TABLE scratch_sections_rated (max_current_a INTEGER)",
            "INSERT INTO scratch_sections_rated VALUES (0), (20000), (NULL)",
            "current_out_of_range",
        )

    def test_negative_current_stays_with_scaled_measure(self) -> None:
        self.left_to(
            "CREATE TABLE scratch_reverse_feeder (max_current_a INTEGER)",
            "INSERT INTO scratch_reverse_feeder VALUES (-5)",
            "current_out_of_range",
            "negative_scaled_measure",
        )


class AreaGaugeTests(ScratchCase):
    def test_area_zero_or_past_the_ceiling_warns(self) -> None:
        self.expect(
            "CREATE TABLE scratch_units_let (area_sqm INTEGER)",
            "INSERT INTO scratch_units_let VALUES (0), (100001), (100000), (1)",
            "area_out_of_range",
            {"area_sqm": 2},
            "warning",
            partial=False,
        )

    def test_declared_areas_are_honest(self) -> None:
        self.clean(
            "CREATE TABLE scratch_kiosks (area_sqm INTEGER)",
            "INSERT INTO scratch_kiosks VALUES (12), (100000), (NULL)",
            "area_out_of_range",
        )

    def test_negative_area_stays_with_scaled_measure(self) -> None:
        self.left_to(
            "CREATE TABLE scratch_reverse_unit (area_sqm INTEGER)",
            "INSERT INTO scratch_reverse_unit VALUES (-5)",
            "area_out_of_range",
            "negative_scaled_measure",
        )


class DelayGaugeTests(ScratchCase):
    def test_delay_past_the_widest_ceiling_warns(self) -> None:
        self.expect(
            "CREATE TABLE scratch_running_late (delay_min INTEGER)",
            "INSERT INTO scratch_running_late VALUES (10001), (10000), (720)",
            "delay_out_of_range",
            {"delay_min": 1},
            "warning",
            partial=False,
        )

    def test_signed_delay_is_honest(self) -> None:
        self.clean(
            "CREATE TABLE scratch_early (delay_min INTEGER)",
            "INSERT INTO scratch_early VALUES (-720), (0), (1440), (NULL)",
            "delay_out_of_range",
        )


class MeasuredGaugeTests(ScratchCase):
    def test_measured_values_outside_the_span_warn(self) -> None:
        self.expect(
            "CREATE TABLE scratch_tunnel_tests (measured_value INTEGER)",
            "INSERT INTO scratch_tunnel_tests VALUES (100000001), (-1), (100000000)",
            "measured_value_out_of_range",
            {"measured_value": 2},
            "warning",
            partial=False,
        )

    def test_declared_measurements_are_honest(self) -> None:
        self.clean(
            "CREATE TABLE scratch_fans_proved (measured_value INTEGER)",
            "INSERT INTO scratch_fans_proved VALUES (0), (100000000), (NULL)",
            "measured_value_out_of_range",
        )


class HoursGaugeTests(ScratchCase):
    def test_tier_hours_outside_the_span_warn(self) -> None:
        self.expect(
            "CREATE TABLE scratch_refund_tiers (min_hours INTEGER)",
            "INSERT INTO scratch_refund_tiers VALUES (8761), (-1), (8760)",
            "min_hours_out_of_range",
            {"min_hours": 2},
            "warning",
            partial=False,
        )

    def test_declared_tier_hours_are_honest(self) -> None:
        self.clean(
            "CREATE TABLE scratch_tiers_stated (min_hours INTEGER)",
            "INSERT INTO scratch_tiers_stated VALUES (0), (8760), (NULL)",
            "min_hours_out_of_range",
        )


class RankGaugeTests(ScratchCase):
    def test_rank_past_the_ceiling_warns(self) -> None:
        self.expect(
            "CREATE TABLE scratch_buckets (rank INTEGER)",
            "INSERT INTO scratch_buckets VALUES (21), (20), (1)",
            "rank_out_of_range",
            {"rank": 1},
            "warning",
            partial=False,
        )

    def test_declared_ranks_are_honest(self) -> None:
        self.clean(
            "CREATE TABLE scratch_ladder (rank INTEGER)",
            "INSERT INTO scratch_ladder VALUES (1), (20), (NULL)",
            "rank_out_of_range",
        )

    def test_non_positive_rank_stays_with_position(self) -> None:
        self.left_to(
            "CREATE TABLE scratch_unranked (rank INTEGER)",
            "INSERT INTO scratch_unranked VALUES (0)",
            "rank_out_of_range",
            "non_positive_position",
        )


class PhenomenonGaugeTests(ScratchCase):
    def test_blank_phenomenon_warns(self) -> None:
        self.expect(
            "CREATE TABLE scratch_readings_blank (phenomenon TEXT, trigger_phenomenon TEXT)",
            "INSERT INTO scratch_readings_blank VALUES (' ', 'fog'), ('rain', ' ')",
            "blank_phenomenon",
            {"phenomenon": 1, "trigger_phenomenon": 1},
            "warning",
            partial=False,
        )

    def test_padded_phenomenon_is_an_error(self) -> None:
        self.expect(
            "CREATE TABLE scratch_plans_padded (trigger_phenomenon TEXT)",
            "INSERT INTO scratch_plans_padded VALUES (' fog'), ('wind')",
            "padded_phenomenon",
            {"trigger_phenomenon": 1},
            "error",
            partial=True,
        )

    def test_declared_phenomena_are_honest(self) -> None:
        self.clean(
            "CREATE TABLE scratch_weather_stated (phenomenon TEXT)",
            "INSERT INTO scratch_weather_stated VALUES ('fog'), ('leaf_fall'), (NULL)",
            "padded_phenomenon",
        )


class GaugeContractTests(RailoraTestCase):
    """The declared gauges state ordered, positive bounds."""

    def test_every_declared_ceiling_is_positive(self) -> None:
        refs.assert_ceilings_positive(
            self,
            (gauges.TALLY_CEILINGS, gauges.FORCE_CEILINGS),
        )
        for ceiling in (
            gauges.CURRENT_CEILING,
            gauges.AREA_CEILING,
            gauges.DELAY_CEILING,
            gauges.RANK_CEILING,
        ):
            with self.subTest(ceiling=ceiling):
                self.assertGreater(ceiling, 0)

    def test_gauge_spans_are_ordered(self) -> None:
        for floor, ceiling in (gauges.MEASURED_SPAN, gauges.HOURS_SPAN):
            with self.subTest(span=(floor, ceiling)):
                self.assertLessEqual(0, floor)
                self.assertLess(floor, ceiling)

    def test_gauge_severities_are_stated_per_family(self) -> None:
        refs.assert_only_error_family(self, gauges.GAUGE_FAMILIES, "padded_phenomenon")
