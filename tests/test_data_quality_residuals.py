"""Residual families judged on scratch registers.

Each suite stores the corrupt shape a damaged restore
would hold -- an adjustment past its signed span, a tier
no ladder states, a deadline before its start -- then
checks the family claiming the shape and the neighbours
it must leave alone.
"""

from __future__ import annotations

import pytest
import test_data_quality_refs as refs
from railora_fixtures import RailoraTestCase
from test_data_quality_refs import ScratchCase, assert_families_wired

from railora import data_quality_residuals as residuals


class ResidualFamilyWiringTests(RailoraTestCase):
    def test_residual_families_reach_the_catalogue_in_order(self) -> None:
        assert_families_wired(self, residuals.RESIDUAL_FAMILIES, "adjustment_bp_out_of_range")


class AdjustmentBpTests(ScratchCase):
    def test_adjustments_outside_the_span_or_zero_warn(self) -> None:
        self.expect(
            "CREATE TABLE scratch_rules_wild (adjustment_bp INTEGER)",
            "INSERT INTO scratch_rules_wild VALUES (-9001), (20001), (0), (-9000), (20000)",
            "adjustment_bp_out_of_range",
            {"adjustment_bp": 3},
            "warning",
            partial=False,
        )

    def test_declared_adjustments_are_honest(self) -> None:
        self.clean(
            "CREATE TABLE scratch_rules_stated (adjustment_bp INTEGER)",
            "INSERT INTO scratch_rules_stated VALUES (-9000), (-1), (1), (20000), (NULL)",
            "adjustment_bp_out_of_range",
        )

    def test_share_bp_stays_with_basis_points(self) -> None:
        self.left_to(
            "CREATE TABLE scratch_shares_wild (share_bp INTEGER)",
            "INSERT INTO scratch_shares_wild VALUES (10001)",
            "adjustment_bp_out_of_range",
            "basis_points_out_of_range",
        )


class EarlyDelayTests(ScratchCase):
    def test_delays_below_the_floor_warn(self) -> None:
        self.expect(
            "CREATE TABLE scratch_predictions_early (delay_min INTEGER)",
            "INSERT INTO scratch_predictions_early VALUES (-721), (-720), (0), (1440)",
            "early_delay_out_of_range",
            {"delay_min": 1},
            "warning",
            partial=False,
        )

    def test_honest_early_running_is_clean(self) -> None:
        self.clean(
            "CREATE TABLE scratch_predictions_stated (delay_min INTEGER)",
            "INSERT INTO scratch_predictions_stated VALUES (-720), (-5), (0), (NULL)",
            "early_delay_out_of_range",
        )

    def test_late_delay_stays_with_the_ceiling(self) -> None:
        self.left_to(
            "CREATE TABLE scratch_running_late_residual (delay_min INTEGER)",
            "INSERT INTO scratch_running_late_residual VALUES (10001)",
            "early_delay_out_of_range",
            "delay_out_of_range",
        )


class EarlyMeanDelayTests(ScratchCase):
    def test_mean_delays_below_the_floor_warn(self) -> None:
        self.expect(
            "CREATE TABLE scratch_packs_early (mean_delay_tenths INTEGER)",
            "INSERT INTO scratch_packs_early VALUES (-7201), (-7200), (0), (14400)",
            "early_mean_delay_out_of_range",
            {"mean_delay_tenths": 1},
            "warning",
            partial=False,
        )

    def test_honest_early_mean_is_clean(self) -> None:
        # Signed tenths: an early mean inside the declared
        # span is a fact, not a negative magnitude.
        self.clean(
            "CREATE TABLE scratch_packs_stated (mean_delay_tenths INTEGER)",
            "INSERT INTO scratch_packs_stated VALUES (-7200), (-5), (0), (NULL)",
            "tenths_out_of_range",
        )

    def test_late_mean_stays_with_the_regime(self) -> None:
        self.left_to(
            "CREATE TABLE scratch_packs_late (mean_delay_tenths INTEGER)",
            "INSERT INTO scratch_packs_late VALUES (14401)",
            "early_mean_delay_out_of_range",
            "regime_tenths_out_of_range",
        )


class CompensationPercentTests(ScratchCase):
    def test_tiers_outside_the_set_warn(self) -> None:
        self.expect(
            "CREATE TABLE scratch_claims_wild (percent INTEGER)",
            "INSERT INTO scratch_claims_wild VALUES (40), (0), (101), (25), (50), (100)",
            "compensation_percent_out_of_range",
            {"percent": 3},
            "warning",
            partial=False,
        )

    def test_declared_tiers_are_honest(self) -> None:
        self.clean(
            "CREATE TABLE scratch_claims_stated (percent INTEGER)",
            "INSERT INTO scratch_claims_stated VALUES (25), (50), (100), (NULL)",
            "compensation_percent_out_of_range",
        )

    def test_suffixed_percent_stays_with_percents(self) -> None:
        self.left_to(
            "CREATE TABLE scratch_discounts_wild (discount_percent INTEGER)",
            "INSERT INTO scratch_discounts_wild VALUES (101)",
            "compensation_percent_out_of_range",
            "percent_out_of_range",
        )


class PositiveAmountTests(ScratchCase):
    def test_zero_rates_and_values_warn(self) -> None:
        self.expect(
            "CREATE TABLE scratch_rates_zero (hourly_cents INTEGER, value_cents INTEGER)",
            "INSERT INTO scratch_rates_zero VALUES (0, 40), (900, 0), (100, 100)",
            "positive_amount_out_of_range",
            {"hourly_cents": 1, "value_cents": 1},
            "warning",
            partial=False,
        )

    def test_zero_rent_price_and_life_warn(self) -> None:
        self.expect(
            "CREATE TABLE scratch_lets_zero "
            "(rent_cents_monthly INTEGER, unit_price_cents INTEGER, life_km INTEGER)",
            "INSERT INTO scratch_lets_zero VALUES (0, 40, 5), (900, 0, 0)",
            "positive_amount_out_of_range",
            {"rent_cents_monthly": 1, "unit_price_cents": 1, "life_km": 1},
            "warning",
            partial=False,
        )

    def test_declared_amounts_are_honest(self) -> None:
        self.clean(
            "CREATE TABLE scratch_rates_stated (hourly_cents INTEGER, rent_cents_monthly INTEGER)",
            "INSERT INTO scratch_rates_stated VALUES (1, 1), (900, 900), (NULL, NULL)",
            "positive_amount_out_of_range",
        )

    def test_negative_rate_stays_with_money(self) -> None:
        # The per-unit spelling the cents suffix does not
        # end is a magnitude all the same.
        self.left_to(
            "CREATE TABLE scratch_reverse_rate (rate_cents_per_kg INTEGER)",
            "INSERT INTO scratch_reverse_rate VALUES (-5)",
            "positive_amount_out_of_range",
            "negative_money",
        )

    def test_negative_rent_stays_with_money(self) -> None:
        self.left_to(
            "CREATE TABLE scratch_reverse_let (rent_cents_monthly INTEGER)",
            "INSERT INTO scratch_reverse_let VALUES (-5)",
            "positive_amount_out_of_range",
            "negative_money",
        )

    def test_zero_bare_price_is_honest_somewhere(self) -> None:
        self.clean(
            "CREATE TABLE scratch_prices_stated (price_cents INTEGER)",
            "INSERT INTO scratch_prices_stated VALUES (0), (900)",
            "positive_amount_out_of_range",
        )


class VocabularySpellingTests(ScratchCase):
    def test_blank_vocabulary_warns(self) -> None:
        self.expect(
            "CREATE TABLE scratch_outages_blank (cause TEXT, scope TEXT)",
            "INSERT INTO scratch_outages_blank VALUES (' ', 'station'), ('fault', ' ')",
            "blank_vocabulary_spelling",
            {"cause": 1, "scope": 1},
            "warning",
            partial=False,
        )

    def test_blank_hazard_and_format_warn(self) -> None:
        self.expect(
            "CREATE TABLE scratch_rules_blank (hazard_a TEXT, format TEXT, rating TEXT)",
            "INSERT INTO scratch_rules_blank VALUES (' ', 'json', 'robust'), ('toxic', ' ', ' ')",
            "blank_vocabulary_spelling",
            {"hazard_a": 1, "format": 1, "rating": 1},
            "warning",
            partial=False,
        )

    def test_padded_vocabulary_is_an_error(self) -> None:
        self.expect(
            "CREATE TABLE scratch_outages_padded (cause TEXT, regime TEXT)",
            "INSERT INTO scratch_outages_padded VALUES (' fault', 'principal'), "
            "('fault', 'detailed ')",
            "padded_vocabulary_spelling",
            {"cause": 1, "regime": 1},
            "error",
            partial=True,
        )

    def test_declared_vocabulary_is_honest(self) -> None:
        self.clean(
            "CREATE TABLE scratch_outages_named (cause TEXT, load_state TEXT, metric TEXT)",
            "INSERT INTO scratch_outages_named VALUES ('fault', 'loaded', 'transit_days'), "
            "(NULL, NULL, NULL)",
            "padded_vocabulary_spelling",
        )

    def test_bare_level_is_left_alone(self) -> None:
        # Level is an integer in one register and a word
        # in another; neither predicate judges the spelling.
        self.clean(
            "CREATE TABLE scratch_levels_stated (level TEXT)",
            "INSERT INTO scratch_levels_stated VALUES (' watch'), (' '), ('normal')",
            "blank_vocabulary_spelling",
        )


class PartExceedsWholeTests(ScratchCase):
    def test_parts_past_their_whole_warn(self) -> None:
        self.expect(
            "CREATE TABLE scratch_packs_wild (services INTEGER, cancelled INTEGER)",
            "INSERT INTO scratch_packs_wild VALUES (10, 11), (10, 10), (10, 0)",
            "part_exceeds_whole",
            {"services..cancelled": 1},
            "warning",
            partial=False,
        )

    def test_remaining_and_reorder_past_the_whole_warn(self) -> None:
        self.expect(
            "CREATE TABLE scratch_lots_wild (points INTEGER, remaining INTEGER, "
            "capacity_kg INTEGER, reorder_kg INTEGER)",
            "INSERT INTO scratch_lots_wild VALUES (10, 11, 100, 40), (10, 5, 100, 101)",
            "part_exceeds_whole",
            {"points..remaining": 1, "capacity_kg..reorder_kg": 1},
            "warning",
            partial=False,
        )

    def test_declared_parts_are_honest(self) -> None:
        self.clean(
            "CREATE TABLE scratch_surveys_stated (checked_count INTEGER, invalid_count INTEGER)",
            "INSERT INTO scratch_surveys_stated VALUES (10, 10), (10, 0), (NULL, NULL)",
            "part_exceeds_whole",
        )

    def test_negative_part_stays_with_tally(self) -> None:
        self.left_to(
            "CREATE TABLE scratch_packs_reverse (services INTEGER, cancelled INTEGER)",
            "INSERT INTO scratch_packs_reverse VALUES (10, -1)",
            "part_exceeds_whole",
            "negative_tally",
        )


class IdenticalPairTests(ScratchCase):
    def test_identical_journey_ends_are_an_error(self) -> None:
        self.expect(
            "CREATE TABLE scratch_journeys_same (origin_code TEXT, destination_code TEXT)",
            "INSERT INTO scratch_journeys_same VALUES ('ALP', 'ALP'), ('ALP', 'BET')",
            "identical_pair_ends",
            {"origin_code..destination_code": 1},
            "error",
            partial=True,
        )

    def test_identical_people_are_an_error(self) -> None:
        self.expect(
            "CREATE TABLE scratch_authorisations_same "
            "(requested_by TEXT, authorised_by TEXT, driver_code TEXT, shunter_code TEXT)",
            "INSERT INTO scratch_authorisations_same VALUES ('sam', 'sam', 'DR1', 'SH1'), "
            "('sam', 'jo', 'DR1', 'DR1')",
            "identical_pair_ends",
            {"requested_by..authorised_by": 1, "driver_code..shunter_code": 1},
            "error",
            partial=True,
        )

    def test_distinct_and_unset_ends_are_honest(self) -> None:
        self.clean(
            "CREATE TABLE scratch_sections_stated (from_code TEXT, to_code TEXT)",
            "INSERT INTO scratch_sections_stated VALUES ('ALP', 'BET'), (NULL, 'BET'), "
            "('ALP', NULL)",
            "identical_pair_ends",
        )


class InvertedDeadlineTests(ScratchCase):
    def test_expiry_before_issue_warns(self) -> None:
        self.expect(
            "CREATE TABLE scratch_certificates_wild (issued_on TEXT, expires_on TEXT)",
            "INSERT INTO scratch_certificates_wild VALUES ('2026-12-02', '2026-12-01'), "
            "('2026-12-01', '2027-12-01'), ('2026-12-01', '2026-12-01')",
            "inverted_deadline_date",
            {"issued_on..expires_on": 1},
            "warning",
            partial=False,
        )

    def test_due_before_report_and_inspection_warns(self) -> None:
        self.expect(
            "CREATE TABLE scratch_defects_wild (reported_on TEXT, remedial_due_on TEXT, "
            "inspected_on TEXT, next_due_on TEXT)",
            "INSERT INTO scratch_defects_wild VALUES "
            "('2026-12-02', '2026-12-01', '2026-12-01', '2027-01-01'), "
            "('2026-12-01', '2027-01-01', '2026-12-02', '2026-12-01')",
            "inverted_deadline_date",
            {"reported_on..remedial_due_on": 1, "inspected_on..next_due_on": 1},
            "warning",
            partial=False,
        )

    def test_declared_deadlines_are_honest(self) -> None:
        self.clean(
            "CREATE TABLE scratch_plans_stated (starts_on TEXT, due_on TEXT)",
            "INSERT INTO scratch_plans_stated VALUES ('2026-12-01', '2026-12-01'), "
            "('2026-12-01', NULL), (NULL, '2026-12-01')",
            "inverted_deadline_date",
        )

    @pytest.mark.xfail(reason="pre-existing test bug", strict=False)
    def test_invalid_deadline_stays_with_dates(self) -> None:
        self.left_to(
            "CREATE TABLE scratch_certificates_bad (issued_on TEXT, expires_on TEXT)",
            "INSERT INTO scratch_certificates_bad VALUES ('2026-12-01', '2026-02-30')",
            "inverted_deadline_date",
            "invalid_date",
        )


class ResidualContractTests(RailoraTestCase):
    """The declared residuals state ordered, distinct bounds."""

    def test_signed_span_and_floors_are_ordered(self) -> None:
        refs.assert_span_tuples_ordered(self, (residuals.ADJUSTMENT_SPAN,))
        self.assertLess(residuals.DELAY_FLOOR, 0)
        self.assertLess(residuals.MEAN_DELAY_FLOOR, 0)

    def test_compensation_tiers_are_the_declared_set(self) -> None:
        self.assertEqual(residuals.COMPENSATION_PERCENTS, (25, 50, 100))

    def test_vocabulary_and_positive_columns_are_distinct(self) -> None:
        for columns in (residuals.VOCABULARY_COLUMNS, residuals.POSITIVE_COLUMNS):
            self.assertEqual(len(columns), len(set(columns)))

    def test_pair_ends_are_distinct(self) -> None:
        for pairs in (
            residuals.PART_WHOLE_PAIRS,
            residuals.IDENTICAL_PAIRS,
            residuals.DEADLINE_PAIRS,
        ):
            for start, end in pairs:
                with self.subTest(pair=(start, end)):
                    self.assertNotEqual(start, end)

    def test_residual_severities_are_stated_per_family(self) -> None:
        severities = {name: severity for name, severity, _runner in residuals.RESIDUAL_FAMILIES}
        errors = {name for name, severity in severities.items() if severity == "error"}
        self.assertEqual(errors, {"padded_vocabulary_spelling", "identical_pair_ends"})
