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
        assert_families_wired(
            self, amounts.AMOUNT_FAMILIES, "money_amount_out_of_range"
        )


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


class MinuteCeilingTests(ScratchCase):
    def test_minutes_zero_or_past_their_ceilings_warn(self) -> None:
        self.expect(
            "CREATE TABLE scratch_restrictions_wild (expires_min INTEGER, duration_min INTEGER)",
            "INSERT INTO scratch_restrictions_wild VALUES (2880, 40), (900, 0), (2879, 1440)",
            "minute_ceiling_out_of_range",
            {"expires_min": 1, "duration_min": 1},
            "warning",
            partial=False,
        )

    def test_attributed_and_threshold_minutes_warn(self) -> None:
        self.expect(
            "CREATE TABLE scratch_attributions_wild (minutes INTEGER, ppm_threshold_min INTEGER)",
            "INSERT INTO scratch_attributions_wild VALUES (1441, 5), (40, 61), (0, 0)",
            "minute_ceiling_out_of_range",
            {"minutes": 2, "ppm_threshold_min": 2},
            "warning",
            partial=False,
        )

    def test_declared_minutes_are_honest(self) -> None:
        self.clean(
            "CREATE TABLE scratch_restrictions_stated (expires_min INTEGER, minutes INTEGER)",
            "INSERT INTO scratch_restrictions_stated VALUES (0, 1), (2879, 1440), (NULL, NULL)",
            "minute_ceiling_out_of_range",
        )

    def test_negative_duration_stays_with_minutes(self) -> None:
        self.left_to(
            "CREATE TABLE scratch_reverse_drill (duration_min INTEGER)",
            "INSERT INTO scratch_reverse_drill VALUES (-5)",
            "minute_ceiling_out_of_range",
            "negative_minutes",
        )

    def test_negative_bare_minutes_stays_with_minutes(self) -> None:
        self.left_to(
            "CREATE TABLE scratch_reverse_attribution (minutes INTEGER)",
            "INSERT INTO scratch_reverse_attribution VALUES (-5)",
            "minute_ceiling_out_of_range",
            "negative_minutes",
        )


class TreatmentIntervalTests(ScratchCase):
    def test_intervals_zero_or_past_the_ceiling_warn(self) -> None:
        self.expect(
            "CREATE TABLE scratch_treatments_wild (treatment_interval_days INTEGER)",
            "INSERT INTO scratch_treatments_wild VALUES (91), (0), (90)",
            "treatment_interval_out_of_range",
            {"treatment_interval_days": 2},
            "warning",
            partial=False,
        )

    def test_declared_intervals_are_honest(self) -> None:
        self.clean(
            "CREATE TABLE scratch_treatments_stated (treatment_interval_days INTEGER)",
            "INSERT INTO scratch_treatments_stated VALUES (1), (90), (NULL)",
            "treatment_interval_out_of_range",
        )

    def test_negative_interval_stays_with_measure(self) -> None:
        self.left_to(
            "CREATE TABLE scratch_reverse_treatment (treatment_interval_days INTEGER)",
            "INSERT INTO scratch_reverse_treatment VALUES (-5)",
            "treatment_interval_out_of_range",
            "negative_measure",
        )


class VolumeTests(ScratchCase):
    def test_volume_past_the_ceiling_warns(self) -> None:
        self.expect(
            "CREATE TABLE scratch_wagons_big (volume_litres INTEGER)",
            "INSERT INTO scratch_wagons_big VALUES (10000001), (10000000), (0)",
            "volume_out_of_range",
            {"volume_litres": 1},
            "warning",
            partial=False,
        )

    def test_declared_volumes_are_honest(self) -> None:
        self.clean(
            "CREATE TABLE scratch_wagons_stated (volume_litres INTEGER)",
            "INSERT INTO scratch_wagons_stated VALUES (0), (10000000), (NULL)",
            "volume_out_of_range",
        )

    def test_negative_volume_stays_with_measure(self) -> None:
        self.left_to(
            "CREATE TABLE scratch_reverse_wagon (volume_litres INTEGER)",
            "INSERT INTO scratch_reverse_wagon VALUES (-5)",
            "volume_out_of_range",
            "negative_measure",
        )


class ScaledAmountTests(ScratchCase):
    def test_energy_totals_past_their_ceilings_warn(self) -> None:
        self.expect(
            "CREATE TABLE scratch_meters_wild "
            "(cumulative_milli_kwh INTEGER, quantity_milli INTEGER)",
            "INSERT INTO scratch_meters_wild VALUES (1000000000001, 40), "
            "(900, 1000000001), (1000000000000, 1000000000)",
            "scaled_amount_out_of_range",
            {"cumulative_milli_kwh": 1, "quantity_milli": 1},
            "warning",
            partial=False,
        )

    def test_fuel_amounts_zero_or_past_the_ceiling_warn(self) -> None:
        self.expect(
            "CREATE TABLE scratch_tanks_wild "
            "(capacity_milli_litres INTEGER, reorder_milli_litres INTEGER)",
            "INSERT INTO scratch_tanks_wild VALUES (0, 40), (900, 100000000001), (100000000000, 0)",
            "scaled_amount_out_of_range",
            {"capacity_milli_litres": 1, "reorder_milli_litres": 1},
            "warning",
            partial=False,
        )

    def test_declared_scaled_amounts_are_honest(self) -> None:
        self.clean(
            "CREATE TABLE scratch_meters_stated "
            "(cumulative_milli_kwh INTEGER, capacity_milli_litres INTEGER)",
            "INSERT INTO scratch_meters_stated VALUES (0, 1), "
            "(1000000000000, 100000000000), (NULL, NULL)",
            "scaled_amount_out_of_range",
        )

    def test_negative_energy_stays_with_scaled_measure(self) -> None:
        self.left_to(
            "CREATE TABLE scratch_reverse_meter (cumulative_milli_kwh INTEGER)",
            "INSERT INTO scratch_reverse_meter VALUES (-5)",
            "scaled_amount_out_of_range",
            "negative_scaled_measure",
        )

    def test_negative_quantity_stays_with_quantity(self) -> None:
        self.left_to(
            "CREATE TABLE scratch_reverse_quantity (quantity_milli INTEGER)",
            "INSERT INTO scratch_reverse_quantity VALUES (-5)",
            "scaled_amount_out_of_range",
            "negative_quantity",
        )


class MinimumTests(ScratchCase):
    def test_amounts_below_their_minima_warn(self) -> None:
        self.expect(
            "CREATE TABLE scratch_requests_small (seats_requested INTEGER, life_days INTEGER)",
            "INSERT INTO scratch_requests_small VALUES (1, 40), (2, 0), (4, 365)",
            "minimum_out_of_range",
            {"seats_requested": 1, "life_days": 1},
            "warning",
            partial=False,
        )

    def test_zero_movements_and_awards_warn(self) -> None:
        self.expect(
            "CREATE TABLE scratch_movements_small "
            "(quantity_kg INTEGER, expected_milli INTEGER, points INTEGER)",
            "INSERT INTO scratch_movements_small VALUES (0, 40, 5), (900, 0, 0)",
            "minimum_out_of_range",
            {"quantity_kg": 1, "expected_milli": 1, "points": 1},
            "warning",
            partial=False,
        )

    def test_declared_minima_are_honest(self) -> None:
        self.clean(
            "CREATE TABLE scratch_requests_stated (seats_requested INTEGER, points INTEGER)",
            "INSERT INTO scratch_requests_stated VALUES (2, 1), (40, 100), (NULL, NULL)",
            "minimum_out_of_range",
        )

    def test_negative_life_stays_with_measure(self) -> None:
        self.left_to(
            "CREATE TABLE scratch_reverse_component (life_days INTEGER)",
            "INSERT INTO scratch_reverse_component VALUES (-5)",
            "minimum_out_of_range",
            "negative_measure",
        )

    def test_negative_points_stays_with_measure(self) -> None:
        self.left_to(
            "CREATE TABLE scratch_reverse_award (points INTEGER)",
            "INSERT INTO scratch_reverse_award VALUES (-5)",
            "minimum_out_of_range",
            "negative_measure",
        )


class TargetMeasureTests(ScratchCase):
    def test_blank_target_measure_warns(self) -> None:
        self.expect(
            "CREATE TABLE scratch_plans_blank (target_measure TEXT)",
            "INSERT INTO scratch_plans_blank VALUES (' '), ('ppm')",
            "blank_target_measure",
            {"target_measure": 1},
            "warning",
            partial=False,
        )

    def test_padded_target_measure_is_an_error(self) -> None:
        self.expect(
            "CREATE TABLE scratch_plans_padded (target_measure TEXT)",
            "INSERT INTO scratch_plans_padded VALUES (' ppm'), ('mean_delay')",
            "padded_target_measure",
            {"target_measure": 1},
            "error",
            partial=True,
        )

    def test_declared_measures_are_honest(self) -> None:
        self.clean(
            "CREATE TABLE scratch_plans_named (target_measure TEXT)",
            "INSERT INTO scratch_plans_named VALUES ('right_time'), ('cancellations'), (NULL)",
            "padded_target_measure",
        )


class AmountContractTests(RailoraTestCase):
    """The declared amounts state ordered, positive bounds."""

    def test_every_declared_ceiling_is_positive(self) -> None:
        refs.assert_ceilings_positive(
            self,
            (
                amounts.MONEY_CEILINGS,
                amounts.APPRAISAL_CEILINGS,
                amounts.REGIME_CEILINGS,
                amounts.MINUTE_CEILINGS,
                amounts.SCALED_CEILINGS,
            ),
        )
        refs.assert_single_ceilings_positive(
            self,
            (amounts.TREATMENT_CEILING, amounts.VOLUME_CEILING),
        )

    def test_every_declared_floor_is_positive(self) -> None:
        refs.assert_ceilings_positive(self, (amounts.MINIMUM_FLOORS,))

    def test_amount_severities_are_stated_per_family(self) -> None:
        refs.assert_only_error_family(
            self, amounts.AMOUNT_FAMILIES, "padded_target_measure"
        )
