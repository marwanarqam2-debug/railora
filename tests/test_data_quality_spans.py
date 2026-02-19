"""Span families judged on scratch registers.

Each suite writes the corrupt shape a damaged restore
would hold -- a value outside the span its column
declares -- then checks the family that claims the
column and the neighbours it must leave alone.
"""

from __future__ import annotations

from railora.data_quality_spans import SPANS_FAMILIES
from railora_fixtures import RailoraTestCase
from test_data_quality_refs import ScratchCase, assert_families_wired, findings_for


class SpansFamilyWiringTests(RailoraTestCase):
    def test_spans_families_reach_the_catalogue_in_order(self) -> None:
        assert_families_wired(self, SPANS_FAMILIES, "sight_distance_out_of_range")


class SightDistanceSpanTests(ScratchCase):
    def test_sight_distances_past_the_ceiling_warn(self) -> None:
        self.expect(
            "CREATE TABLE scratch_crossings (sight_distance_m INTEGER)",
            "INSERT INTO scratch_crossings VALUES (50000), (5001), (800)",
            "sight_distance_out_of_range",
            {"sight_distance_m": 2},
            "warning",
            partial=False,
        )

    def test_declared_sight_distances_are_honest(self) -> None:
        self.clean(
            "CREATE TABLE scratch_sightings (sight_distance_m INTEGER)",
            "INSERT INTO scratch_sightings VALUES (0), (5000), (NULL)",
            "sight_distance_out_of_range",
        )

    def test_negative_sight_distance_stays_with_negative_measure(self) -> None:
        report, found = self.judge(
            "CREATE TABLE scratch_reverse_sight (sight_distance_m INTEGER)",
            "INSERT INTO scratch_reverse_sight VALUES (-5)",
            "sight_distance_out_of_range",
        )
        self.assertEqual(found, [])
        self.assertEqual(len(findings_for(report, "negative_measure")), 1)


class TrafficVolumeSpanTests(ScratchCase):
    def test_volumes_past_their_ceilings_warn(self) -> None:
        self.expect(
            "CREATE TABLE scratch_flows (trains_per_day INTEGER, road_vehicles_per_day INTEGER)",
            "INSERT INTO scratch_flows VALUES (2001, 9000), (40, 200001)",
            "traffic_volume_out_of_range",
            {"trains_per_day": 1, "road_vehicles_per_day": 1},
            "warning",
            partial=False,
        )

    def test_declared_volumes_are_honest(self) -> None:
        self.clean(
            "CREATE TABLE scratch_counts (trains_per_day INTEGER, road_vehicles_per_day INTEGER)",
            "INSERT INTO scratch_counts VALUES (0, 200000), (2000, NULL)",
            "traffic_volume_out_of_range",
        )

    def test_negative_volume_stays_with_negative_quantity(self) -> None:
        report, found = self.judge(
            "CREATE TABLE scratch_reverse_flow (trains_per_day INTEGER)",
            "INSERT INTO scratch_reverse_flow VALUES (-3)",
            "traffic_volume_out_of_range",
        )
        self.assertEqual(found, [])
        self.assertEqual(len(findings_for(report, "negative_quantity")), 1)


class InspectionIntervalSpanTests(ScratchCase):
    def test_zero_and_overlong_intervals_warn(self) -> None:
        self.expect(
            "CREATE TABLE scratch_cycles (inspection_interval_days INTEGER, test_interval_days INTEGER)",
            "INSERT INTO scratch_cycles VALUES (0, 365), (365, 36500)",
            "inspection_interval_out_of_range",
            {"inspection_interval_days": 1, "test_interval_days": 1},
            "warning",
            partial=False,
        )

    def test_declared_intervals_are_honest(self) -> None:
        self.clean(
            "CREATE TABLE scratch_due (inspection_interval_days INTEGER)",
            "INSERT INTO scratch_due VALUES (1), (3650), (NULL)",
            "inspection_interval_out_of_range",
        )
