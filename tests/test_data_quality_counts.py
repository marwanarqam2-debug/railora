"""Count families judged on scratch registers.

Each suite stores the corrupt count a damaged restore
would hold -- a capacity past its million, a drill crowd
past its muster -- then checks the family claiming the
column and the neighbours it must leave alone.
"""

from __future__ import annotations

from railora import data_quality_counts as counts
from railora_fixtures import RailoraTestCase
from test_data_quality_refs import ScratchCase, assert_families_wired


class CountFamilyWiringTests(RailoraTestCase):
    def test_count_families_reach_the_catalogue_in_order(self) -> None:
        assert_families_wired(self, counts.COUNT_FAMILIES, "capacity_out_of_range")


class CapacityCountTests(ScratchCase):
    def test_capacity_past_the_million_warns(self) -> None:
        self.expect(
            "CREATE TABLE scratch_concourse_caps (capacity INTEGER)",
            "INSERT INTO scratch_concourse_caps VALUES (1000001), (1000000), (0)",
            "capacity_out_of_range",
            {"capacity": 1},
            "warning",
            partial=False,
        )

    def test_declared_capacities_are_honest(self) -> None:
        self.clean(
            "CREATE TABLE scratch_lift_caps (capacity INTEGER)",
            "INSERT INTO scratch_lift_caps VALUES (0), (16), (1000000), (NULL)",
            "capacity_out_of_range",
        )

    def test_negative_capacity_stays_with_measure(self) -> None:
        self.left_to(
            "CREATE TABLE scratch_reverse_cap (capacity INTEGER)",
            "INSERT INTO scratch_reverse_cap VALUES (-5)",
            "capacity_out_of_range",
            "negative_measure",
        )


class CrowdCountTests(ScratchCase):
    def test_crowds_past_the_ceilings_warn(self) -> None:
        self.expect(
            "CREATE TABLE scratch_drills_big (participants INTEGER, evacuated INTEGER)",
            "INSERT INTO scratch_drills_big VALUES (100001, 40), (900, 200000), (100000, 0)",
            "crowd_out_of_range",
            {"participants": 1, "evacuated": 1},
            "warning",
            partial=False,
        )

    def test_passengers_affected_past_the_million_warns(self) -> None:
        self.expect(
            "CREATE TABLE scratch_disruption_crowds (passengers_affected INTEGER)",
            "INSERT INTO scratch_disruption_crowds VALUES (1000001), (1000000)",
            "crowd_out_of_range",
            {"passengers_affected": 1},
            "warning",
            partial=False,
        )

    def test_declared_crowds_are_honest(self) -> None:
        self.clean(
            "CREATE TABLE scratch_musters (participants INTEGER, evacuated INTEGER)",
            "INSERT INTO scratch_musters VALUES (0, 0), (100000, 100000), (NULL, NULL)",
            "crowd_out_of_range",
        )

    def test_negative_evacuated_stays_with_tally(self) -> None:
        self.left_to(
            "CREATE TABLE scratch_reverse_muster (evacuated INTEGER)",
            "INSERT INTO scratch_reverse_muster VALUES (-5)",
            "crowd_out_of_range",
            "negative_tally",
        )


class ExpectedTicketsCountTests(ScratchCase):
    def test_expected_tickets_past_ten_million_warn(self) -> None:
        self.expect(
            "CREATE TABLE scratch_forecasts_big (expected_tickets INTEGER)",
            "INSERT INTO scratch_forecasts_big VALUES (10000001), (10000000), (0)",
            "expected_tickets_out_of_range",
            {"expected_tickets": 1},
            "warning",
            partial=False,
        )

    def test_declared_expectations_are_honest(self) -> None:
        self.clean(
            "CREATE TABLE scratch_forecasts_stated (expected_tickets INTEGER)",
            "INSERT INTO scratch_forecasts_stated VALUES (0), (10000000), (NULL)",
            "expected_tickets_out_of_range",
        )

    def test_negative_expected_tickets_stays_with_tally(self) -> None:
        self.left_to(
            "CREATE TABLE scratch_reverse_forecast (expected_tickets INTEGER)",
            "INSERT INTO scratch_reverse_forecast VALUES (-5)",
            "expected_tickets_out_of_range",
            "negative_tally",
        )


class SurveyCountTests(ScratchCase):
    def test_survey_counts_zero_or_past_the_ceiling_warn(self) -> None:
        self.expect(
            "CREATE TABLE scratch_surveys_big (checked_count INTEGER, invalid_count INTEGER)",
            "INSERT INTO scratch_surveys_big VALUES (0, 40), (900, 1000001), (1000000, 0)",
            "survey_count_out_of_range",
            {"checked_count": 1, "invalid_count": 1},
            "warning",
            partial=False,
        )

    def test_declared_survey_counts_are_honest(self) -> None:
        self.clean(
            "CREATE TABLE scratch_surveys_stated (checked_count INTEGER, invalid_count INTEGER)",
            "INSERT INTO scratch_surveys_stated VALUES (1, 0), (1000000, 1000000), (NULL, NULL)",
            "survey_count_out_of_range",
        )

    def test_negative_checked_count_stays_with_measure(self) -> None:
        self.left_to(
            "CREATE TABLE scratch_reverse_survey (checked_count INTEGER)",
            "INSERT INTO scratch_reverse_survey VALUES (-5)",
            "survey_count_out_of_range",
            "negative_measure",
        )


class MetreCountTests(ScratchCase):
    def test_lengths_and_positions_past_the_ceiling_warn(self) -> None:
        self.expect(
            "CREATE TABLE scratch_sections_long (length_m INTEGER, position_m INTEGER)",
            "INSERT INTO scratch_sections_long VALUES (500001, 40), (900, 900000), (500000, 0)",
            "metre_out_of_range",
            {"length_m": 1, "position_m": 1},
            "warning",
            partial=False,
        )

    def test_declared_metres_are_honest(self) -> None:
        self.clean(
            "CREATE TABLE scratch_lines_surveyed (length_m INTEGER, position_m INTEGER)",
            "INSERT INTO scratch_lines_surveyed VALUES (100, 0), (500000, 500000), (NULL, NULL)",
            "metre_out_of_range",
        )

    def test_negative_length_stays_with_measure(self) -> None:
        self.left_to(
            "CREATE TABLE scratch_reverse_section (length_m INTEGER)",
            "INSERT INTO scratch_reverse_section VALUES (-5)",
            "metre_out_of_range",
            "negative_measure",
        )
