"""Span families judged on scratch registers.

Each suite writes the corrupt shape a damaged restore
would hold -- a value outside the span its column
declares -- then checks the family that claims the
column and the neighbours it must leave alone.
"""

from __future__ import annotations

from railora_fixtures import RailoraTestCase
from test_data_quality_refs import ScratchCase, assert_families_wired, findings_for

from railora.data_quality_spans import SPANS_FAMILIES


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
            "CREATE TABLE scratch_cycles "
            "(inspection_interval_days INTEGER, test_interval_days INTEGER)",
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


class ClearanceSpanTests(ScratchCase):
    def test_clearances_outside_the_declared_span_warn(self) -> None:
        self.expect(
            "CREATE TABLE scratch_bridges (clearance_mm INTEGER)",
            "INSERT INTO scratch_bridges VALUES (200), (60000), (4500)",
            "clearance_out_of_range",
            {"clearance_mm": 2},
            "warning",
            partial=False,
        )

    def test_declared_clearances_are_honest(self) -> None:
        self.clean(
            "CREATE TABLE scratch_spans (clearance_mm INTEGER)",
            "INSERT INTO scratch_spans VALUES (2000), (10000), (NULL)",
            "clearance_out_of_range",
        )

    def test_negative_clearance_stays_with_negative_measure(self) -> None:
        report, found = self.judge(
            "CREATE TABLE scratch_buried (clearance_mm INTEGER)",
            "INSERT INTO scratch_buried VALUES (-4500)",
            "clearance_out_of_range",
        )
        self.assertEqual(found, [])
        self.assertEqual(len(findings_for(report, "negative_measure")), 1)


class ContactHeightSpanTests(ScratchCase):
    def test_wire_heights_outside_the_declared_span_warn(self) -> None:
        self.expect(
            "CREATE TABLE scratch_wires (contact_height_mm INTEGER)",
            "INSERT INTO scratch_wires VALUES (550), (55000), (5500)",
            "contact_height_out_of_range",
            {"contact_height_mm": 2},
            "warning",
            partial=False,
        )

    def test_declared_wire_heights_are_honest(self) -> None:
        self.clean(
            "CREATE TABLE scratch_sections (contact_height_mm INTEGER)",
            "INSERT INTO scratch_sections VALUES (3000), (8000), (NULL)",
            "contact_height_out_of_range",
        )


class PlannedUnitsSpanTests(ScratchCase):
    def test_zero_and_overlong_consists_warn(self) -> None:
        self.expect(
            "CREATE TABLE scratch_legs (planned_units INTEGER)",
            "INSERT INTO scratch_legs VALUES (0), (50), (4)",
            "planned_units_out_of_range",
            {"planned_units": 2},
            "warning",
            partial=False,
        )

    def test_declared_consists_are_honest(self) -> None:
        self.clean(
            "CREATE TABLE scratch_diagrams (planned_units INTEGER)",
            "INSERT INTO scratch_diagrams VALUES (1), (20), (NULL)",
            "planned_units_out_of_range",
        )


class SystemSpanTests(ScratchCase):
    def test_blank_system_warns(self) -> None:
        self.expect(
            "CREATE TABLE scratch_tunnels (system TEXT)",
            "INSERT INTO scratch_tunnels VALUES (' '), ('ventilation')",
            "blank_system",
            {"system": 1},
            "warning",
            partial=False,
        )

    def test_padded_system_is_an_error(self) -> None:
        self.expect(
            "CREATE TABLE scratch_fitments (system TEXT)",
            "INSERT INTO scratch_fitments VALUES (' aws'), ('etcs')",
            "padded_system",
            {"system": 1},
            "error",
            partial=True,
        )

    def test_declared_systems_are_honest(self) -> None:
        self.clean(
            "CREATE TABLE scratch_protection (system TEXT)",
            "INSERT INTO scratch_protection VALUES ('aws'), ('fire_detection'), (NULL)",
            "padded_system",
        )
