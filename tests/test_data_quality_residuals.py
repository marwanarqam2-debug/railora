"""Residual families judged on scratch registers.

Each suite stores the corrupt shape a damaged restore
would hold -- an adjustment past its signed span, a tier
no ladder states, a deadline before its start -- then
checks the family claiming the shape and the neighbours
it must leave alone.
"""

from __future__ import annotations

from railora import data_quality_residuals as residuals
from railora_fixtures import RailoraTestCase
from test_data_quality_refs import ScratchCase, assert_families_wired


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
