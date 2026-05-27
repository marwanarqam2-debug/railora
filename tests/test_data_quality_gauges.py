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
