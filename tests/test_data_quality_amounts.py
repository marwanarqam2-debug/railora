"""Amount families judged on scratch registers.

Each suite stores the corrupt amount a damaged restore
would hold -- a budget past its ceiling, a ratio in
tenths past its span -- then checks the family claiming
the column and the neighbours it must leave alone.
"""

from __future__ import annotations

import test_data_quality_refs as refs
from railora import data_quality_amounts as amounts
from railora_fixtures import RailoraTestCase
from test_data_quality_refs import ScratchCase, assert_families_wired


class AmountFamilyWiringTests(RailoraTestCase):
    def test_amount_families_reach_the_catalogue_in_order(self) -> None:
        assert_families_wired(self, amounts.AMOUNT_FAMILIES, "money_amount_out_of_range")


class MoneyAmountTests(ScratchCase):
    def test_amounts_past_the_ceiling_warn(self) -> None:
        self.expect(
            "CREATE TABLE scratch_programmes_big (budget_cents INTEGER, amount_cents INTEGER)",
            "INSERT INTO scratch_programmes_big VALUES (100000000001, 40), "
            "(900, 100000000001), (100000000000, 0)",
            "money_amount_out_of_range",
            {"budget_cents": 1, "amount_cents": 1},
            "warning",
            partial=False,
        )

    def test_estimated_and_actual_past_the_ceiling_warn(self) -> None:
        self.expect(
            "CREATE TABLE scratch_works_big (estimated_cost_cents INTEGER, actual_cents INTEGER)",
            "INSERT INTO scratch_works_big VALUES (100000000001, 40), (900, 100000000001)",
            "money_amount_out_of_range",
            {"estimated_cost_cents": 1, "actual_cents": 1},
            "warning",
            partial=False,
        )

    def test_declared_amounts_are_honest(self) -> None:
        self.clean(
            "CREATE TABLE scratch_programmes_stated (budget_cents INTEGER, actual_cents INTEGER)",
            "INSERT INTO scratch_programmes_stated VALUES (0, 0), "
            "(100000000000, 100000000000), (NULL, NULL)",
            "money_amount_out_of_range",
        )

    def test_negative_budget_stays_with_money(self) -> None:
        self.left_to(
            "CREATE TABLE scratch_reverse_programme (budget_cents INTEGER)",
            "INSERT INTO scratch_reverse_programme VALUES (-5)",
            "money_amount_out_of_range",
            "negative_money",
        )

    def test_signed_amount_keeps_its_sign(self) -> None:
        self.clean(
            "CREATE TABLE scratch_adjustments_signed (amount_cents INTEGER)",
            "INSERT INTO scratch_adjustments_signed VALUES (-5), (0)",
            "money_amount_out_of_range",
        )


class AppraisalTenthsTests(ScratchCase):
    def test_ratios_past_the_ceiling_warn(self) -> None:
        self.expect(
            "CREATE TABLE scratch_plans_wild (baseline_tenths INTEGER, target_tenths INTEGER)",
            "INSERT INTO scratch_plans_wild VALUES (100001, 40), (900, 100001), (100000, 0)",
            "appraisal_tenths_out_of_range",
            {"baseline_tenths": 1, "target_tenths": 1},
            "warning",
            partial=False,
        )

    def test_benefit_and_measured_past_the_ceiling_warn(self) -> None:
        self.expect(
            "CREATE TABLE scratch_candidates_wild "
            "(benefit_cost_tenths INTEGER, measured_tenths INTEGER)",
            "INSERT INTO scratch_candidates_wild VALUES (100001, 40), (900, 100001)",
            "appraisal_tenths_out_of_range",
            {"benefit_cost_tenths": 1, "measured_tenths": 1},
            "warning",
            partial=False,
        )

    def test_declared_ratios_are_honest(self) -> None:
        self.clean(
            "CREATE TABLE scratch_plans_stated (baseline_tenths INTEGER, target_tenths INTEGER)",
            "INSERT INTO scratch_plans_stated VALUES (0, 0), (100000, 100000), (NULL, NULL)",
            "appraisal_tenths_out_of_range",
        )

    def test_negative_baseline_stays_with_tenths(self) -> None:
        self.left_to(
            "CREATE TABLE scratch_reverse_plan (baseline_tenths INTEGER)",
            "INSERT INTO scratch_reverse_plan VALUES (-5)",
            "appraisal_tenths_out_of_range",
            "tenths_out_of_range",
        )


class RegimeTenthsTests(ScratchCase):
    def test_caps_past_their_ceilings_warn(self) -> None:
        self.expect(
            "CREATE TABLE scratch_regimes_wild "
            "(max_cancellation_tenths INTEGER, max_mean_delay_tenths INTEGER)",
            "INSERT INTO scratch_regimes_wild VALUES (1001, 40), (900, 6001), (1000, 6000)",
            "regime_tenths_out_of_range",
            {"max_cancellation_tenths": 1, "max_mean_delay_tenths": 1},
            "warning",
            partial=False,
        )

    def test_measured_mean_delay_past_the_ceiling_warns(self) -> None:
        self.expect(
            "CREATE TABLE scratch_periods_wild (mean_delay_tenths INTEGER)",
            "INSERT INTO scratch_periods_wild VALUES (14401), (14400), (0)",
            "regime_tenths_out_of_range",
            {"mean_delay_tenths": 1},
            "warning",
            partial=False,
        )

    def test_declared_caps_are_honest(self) -> None:
        self.clean(
            "CREATE TABLE scratch_regimes_stated "
            "(max_cancellation_tenths INTEGER, mean_delay_tenths INTEGER)",
            "INSERT INTO scratch_regimes_stated VALUES (0, 0), (1000, 14400), (NULL, NULL)",
            "regime_tenths_out_of_range",
        )

    def test_negative_cap_stays_with_tenths(self) -> None:
        self.left_to(
            "CREATE TABLE scratch_reverse_regime (max_mean_delay_tenths INTEGER)",
            "INSERT INTO scratch_reverse_regime VALUES (-5)",
            "regime_tenths_out_of_range",
            "tenths_out_of_range",
        )
