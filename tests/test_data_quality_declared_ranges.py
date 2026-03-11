"""Declared-range families judged on scratch registers.

Each suite writes the corrupt shape a damaged restore
would hold -- a value outside the range its column
declares -- then checks the family that claims the
column and the neighbours it must leave alone.
"""

from __future__ import annotations

from railora.data_quality_ranges import RANGES_FAMILIES
from railora_fixtures import RailoraTestCase
from test_data_quality_refs import ScratchCase, assert_families_wired, findings_for


class RangesFamilyWiringTests(RailoraTestCase):
    def test_ranges_families_reach_the_catalogue_in_order(self) -> None:
        assert_families_wired(self, RANGES_FAMILIES, "chainage_out_of_range")


class ChainageRangeTests(ScratchCase):
    def test_chainages_past_the_ceiling_warn(self) -> None:
        self.expect(
            "CREATE TABLE scratch_sections (chainage_m INTEGER, end_chainage_m INTEGER)",
            "INSERT INTO scratch_sections VALUES (5000000, 900), (1200, 500001)",
            "chainage_out_of_range",
            {"chainage_m": 1, "end_chainage_m": 1},
            "warning",
            partial=False,
        )

    def test_declared_chainages_are_honest(self) -> None:
        self.clean(
            "CREATE TABLE scratch_located (start_chainage_m INTEGER)",
            "INSERT INTO scratch_located VALUES (0), (500000), (NULL)",
            "chainage_out_of_range",
        )

    def test_negative_chainage_stays_with_negative_measure(self) -> None:
        report, found = self.judge(
            "CREATE TABLE scratch_reverse_chain (chainage_m INTEGER)",
            "INSERT INTO scratch_reverse_chain VALUES (-5)",
            "chainage_out_of_range",
        )
        self.assertEqual(found, [])
        self.assertEqual(len(findings_for(report, "negative_measure")), 1)


class SeatCountRangeTests(ScratchCase):
    def test_seat_counts_past_their_ceilings_warn(self) -> None:
        self.expect(
            "CREATE TABLE scratch_consists (seats INTEGER, planned_seats INTEGER, "
            "quota_seats INTEGER)",
            "INSERT INTO scratch_consists VALUES (1001, 400, 900), "
            "(200, 50000, 900), (200, 400, 10001)",
            "seat_count_out_of_range",
            {"seats": 1, "planned_seats": 1, "quota_seats": 1},
            "warning",
            partial=False,
        )

    def test_declared_seat_counts_are_honest(self) -> None:
        self.clean(
            "CREATE TABLE scratch_capacity (seats INTEGER, actual_seats INTEGER)",
            "INSERT INTO scratch_capacity VALUES (1000, 5000), (0, NULL)",
            "seat_count_out_of_range",
        )


class AxleLoadRangeTests(ScratchCase):
    def test_axle_loads_outside_their_spans_warn(self) -> None:
        self.expect(
            "CREATE TABLE scratch_routes (axle_load_tenths_t INTEGER, max_axle_tenths_t INTEGER)",
            "INSERT INTO scratch_routes VALUES (4000, 225), (200, 5), (200, 401)",
            "axle_load_out_of_range",
            {"axle_load_tenths_t": 1, "max_axle_tenths_t": 2},
            "warning",
            partial=False,
        )

    def test_declared_axle_loads_are_honest(self) -> None:
        self.clean(
            "CREATE TABLE scratch_loading (axle_load_tenths_t INTEGER, max_axle_tenths_t INTEGER)",
            "INSERT INTO scratch_loading VALUES (0, 50), (400, 400), (NULL, NULL)",
            "axle_load_out_of_range",
        )


class BufferRangeTests(ScratchCase):
    def test_buffers_past_their_ceilings_warn(self) -> None:
        self.expect(
            "CREATE TABLE scratch_patterns (buffer_min INTEGER, total_buffer_min INTEGER)",
            "INSERT INTO scratch_patterns VALUES (600, 900), (10, 10001)",
            "buffer_out_of_range",
            {"buffer_min": 1, "total_buffer_min": 1},
            "warning",
            partial=False,
        )

    def test_declared_buffers_are_honest(self) -> None:
        self.clean(
            "CREATE TABLE scratch_recovery (buffer_min INTEGER, min_buffer_min INTEGER)",
            "INSERT INTO scratch_recovery VALUES (60, 10000), (0, NULL)",
            "buffer_out_of_range",
        )

    def test_negative_buffer_stays_with_negative_minutes(self) -> None:
        report, found = self.judge(
            "CREATE TABLE scratch_reverse_buffer (buffer_min INTEGER)",
            "INSERT INTO scratch_reverse_buffer VALUES (-5)",
            "buffer_out_of_range",
        )
        self.assertEqual(found, [])
        self.assertEqual(len(findings_for(report, "negative_minutes")), 1)
