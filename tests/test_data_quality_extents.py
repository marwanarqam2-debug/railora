"""Extent families judged on scratch registers.

Each suite writes the corrupt shape a damaged restore
would hold -- a value outside the extent its column
declares -- then checks the family that claims the
column and the neighbours it must leave alone.
"""

from __future__ import annotations

from railora.data_quality_extents import EXTENTS_FAMILIES
from railora_fixtures import RailoraTestCase
from test_data_quality_refs import ScratchCase, assert_families_wired, findings_for


class ExtentsFamilyWiringTests(RailoraTestCase):
    def test_extents_families_reach_the_catalogue_in_order(self) -> None:
        assert_families_wired(self, EXTENTS_FAMILIES, "width_out_of_range")


class WidthExtentTests(ScratchCase):
    def test_widths_outside_the_span_warn(self) -> None:
        self.expect(
            "CREATE TABLE scratch_decks (width_mm INTEGER)",
            "INSERT INTO scratch_decks VALUES (30), (300000), (4500)",
            "width_out_of_range",
            {"width_mm": 2},
            "warning",
            partial=False,
        )

    def test_declared_widths_are_honest(self) -> None:
        self.clean(
            "CREATE TABLE scratch_culverts (width_mm INTEGER)",
            "INSERT INTO scratch_culverts VALUES (1000), (30000), (NULL)",
            "width_out_of_range",
        )

    def test_negative_width_stays_with_negative_measure(self) -> None:
        report, found = self.judge(
            "CREATE TABLE scratch_reverse_deck (width_mm INTEGER)",
            "INSERT INTO scratch_reverse_deck VALUES (-5)",
            "width_out_of_range",
        )
        self.assertEqual(found, [])
        self.assertEqual(len(findings_for(report, "negative_measure")), 1)


class MetreExtentTests(ScratchCase):
    def test_extents_outside_their_spans_warn(self) -> None:
        self.expect(
            "CREATE TABLE scratch_tunnels (spacing_m INTEGER, span_m INTEGER, overlap_m INTEGER)",
            "INSERT INTO scratch_tunnels VALUES (5, 400, 900), (400, 0, 900), (400, 400, 2001)",
            "extent_out_of_range",
            {"spacing_m": 1, "span_m": 1, "overlap_m": 1},
            "warning",
            partial=False,
        )

    def test_declared_extents_are_honest(self) -> None:
        self.clean(
            "CREATE TABLE scratch_passages (spacing_m INTEGER, max_length_m INTEGER)",
            "INSERT INTO scratch_passages VALUES (10, 10000), (5000, 0), (NULL, NULL)",
            "extent_out_of_range",
        )


class DistanceExtentTests(ScratchCase):
    def test_distances_past_the_ceiling_warn(self) -> None:
        self.expect(
            "CREATE TABLE scratch_legs (distance_m INTEGER)",
            "INSERT INTO scratch_legs VALUES (20000000), (45000)",
            "distance_out_of_range",
            {"distance_m": 1},
            "warning",
            partial=False,
        )

    def test_declared_distances_are_honest(self) -> None:
        self.clean(
            "CREATE TABLE scratch_journeys (distance_m INTEGER)",
            "INSERT INTO scratch_journeys VALUES (0), (2000000), (NULL)",
            "distance_out_of_range",
        )


class WagonCapacityExtentTests(ScratchCase):
    def test_capacities_outside_their_spans_warn(self) -> None:
        self.expect(
            "CREATE TABLE scratch_terminals (capacity_wagons INTEGER, spaces INTEGER)",
            "INSERT INTO scratch_terminals VALUES (0, 40), (5000, 40), (200, 101)",
            "wagon_capacity_out_of_range",
            {"capacity_wagons": 2, "spaces": 1},
            "warning",
            partial=False,
        )

    def test_declared_capacities_are_honest(self) -> None:
        self.clean(
            "CREATE TABLE scratch_sidings (capacity_wagons INTEGER, separation_wagons INTEGER)",
            "INSERT INTO scratch_sidings VALUES (1, 50), (500, 0), (NULL, NULL)",
            "wagon_capacity_out_of_range",
        )


class LifeYearsExtentTests(ScratchCase):
    def test_lives_outside_the_span_warn(self) -> None:
        self.expect(
            "CREATE TABLE scratch_assets (expected_life_years INTEGER)",
            "INSERT INTO scratch_assets VALUES (0), (1500), (60)",
            "life_years_out_of_range",
            {"expected_life_years": 2},
            "warning",
            partial=False,
        )

    def test_declared_lives_are_honest(self) -> None:
        self.clean(
            "CREATE TABLE scratch_renewals (expected_life_years INTEGER)",
            "INSERT INTO scratch_renewals VALUES (1), (150), (NULL)",
            "life_years_out_of_range",
        )


class DutyLimitExtentTests(ScratchCase):
    def test_duty_limits_outside_their_spans_warn(self) -> None:
        self.expect(
            "CREATE TABLE scratch_rules (weekly_cap_min INTEGER, max_duty_min INTEGER, "
            "max_night_duties INTEGER)",
            "INSERT INTO scratch_rules VALUES (50400, 600, 3), (3600, 5, 3), (3600, 600, 8)",
            "duty_limit_out_of_range",
            {"weekly_cap_min": 1, "max_duty_min": 1, "max_night_duties": 1},
            "warning",
            partial=False,
        )

    def test_declared_duty_limits_are_honest(self) -> None:
        self.clean(
            "CREATE TABLE scratch_rosters (max_consecutive_days INTEGER, "
            "min_turnaround_min INTEGER)",
            "INSERT INTO scratch_rosters VALUES (1, 240), (14, 1), (NULL, NULL)",
            "duty_limit_out_of_range",
        )

    def test_negative_duty_cap_stays_with_negative_minutes(self) -> None:
        report, found = self.judge(
            "CREATE TABLE scratch_reverse_rule (weekly_cap_min INTEGER)",
            "INSERT INTO scratch_reverse_rule VALUES (-60)",
            "duty_limit_out_of_range",
        )
        self.assertEqual(found, [])
        self.assertEqual(len(findings_for(report, "negative_minutes")), 1)


class DayWindowExtentTests(ScratchCase):
    def test_day_windows_past_their_ceilings_warn(self) -> None:
        self.expect(
            "CREATE TABLE scratch_agreements (notice_days INTEGER, free_days INTEGER, "
            "terms_days INTEGER)",
            "INSERT INTO scratch_agreements VALUES (731, 30, 60), (90, 900, 60), (90, 30, 181)",
            "day_window_out_of_range",
            {"notice_days": 1, "free_days": 1, "terms_days": 1},
            "warning",
            partial=False,
        )

    def test_declared_day_windows_are_honest(self) -> None:
        self.clean(
            "CREATE TABLE scratch_windows_days (chargeable_days INTEGER, "
            "phased_return_days INTEGER)",
            "INSERT INTO scratch_windows_days VALUES (3650, 365), (0, NULL)",
            "day_window_out_of_range",
        )


class SideExtentTests(ScratchCase):
    def test_blank_side_warns(self) -> None:
        self.expect(
            "CREATE TABLE scratch_lineside (side TEXT)",
            "INSERT INTO scratch_lineside VALUES (' '), ('up')",
            "blank_side",
            {"side": 1},
            "warning",
            partial=False,
        )

    def test_padded_side_is_an_error(self) -> None:
        self.expect(
            "CREATE TABLE scratch_assets_side (side TEXT)",
            "INSERT INTO scratch_assets_side VALUES (' up'), ('down')",
            "padded_side",
            {"side": 1},
            "error",
            partial=True,
        )

    def test_declared_sides_are_honest(self) -> None:
        self.clean(
            "CREATE TABLE scratch_placed (side TEXT)",
            "INSERT INTO scratch_placed VALUES ('up'), ('both'), (NULL)",
            "padded_side",
        )
