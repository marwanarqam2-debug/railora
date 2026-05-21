"""Magnitude families judged on scratch registers.

Each suite writes the corrupt shape a damaged restore
would hold -- a value past the magnitude its column
declares -- then checks the family that claims the
column and the neighbours it must leave alone.
"""

from __future__ import annotations

from railora.data_quality_magnitudes import (
    CLOSING_MINUTE_SPANS,
    DECLARED_BP_SPANS,
    DECLARED_PERCENT_SPANS,
    MAGNITUDE_FAMILIES,
    POINT_CEILINGS,
    POWER_SPANS,
    RATE_CEILINGS,
    SERVICE_MINUTE_SPANS,
    WEIGHT_CEILINGS,
)
from railora_fixtures import RailoraTestCase
from test_data_quality_refs import ScratchCase, assert_families_wired


class MagnitudeFamilyWiringTests(RailoraTestCase):
    def test_magnitude_families_reach_the_catalogue_in_order(self) -> None:
        assert_families_wired(self, MAGNITUDE_FAMILIES, "service_minute_out_of_range")


class ServiceMinuteMagnitudeTests(ScratchCase):
    def test_minutes_past_the_two_day_clock_warn(self) -> None:
        self.expect(
            "CREATE TABLE scratch_stops (arrival_min INTEGER, valid_to_min INTEGER)",
            "INSERT INTO scratch_stops VALUES (28800, 900), (600, 0), (600, 2880)",
            "service_minute_out_of_range",
            {"arrival_min": 1, "valid_to_min": 2},
            "warning",
            partial=False,
        )

    def test_declared_service_minutes_are_honest(self) -> None:
        self.clean(
            "CREATE TABLE scratch_diagrams (departure_min INTEGER, valid_to_min INTEGER)",
            "INSERT INTO scratch_diagrams VALUES (0, 2879), (2879, 1), (NULL, NULL)",
            "service_minute_out_of_range",
        )

    def test_negative_arrival_stays_with_negative_minutes(self) -> None:
        self.left_to(
            "CREATE TABLE scratch_reverse_stop (arrival_min INTEGER)",
            "INSERT INTO scratch_reverse_stop VALUES (-5)",
            "service_minute_out_of_range",
            "negative_minutes",
        )


class ClosingMinuteMagnitudeTests(ScratchCase):
    def test_closing_minutes_outside_the_span_warn(self) -> None:
        self.expect(
            "CREATE TABLE scratch_facilities (closes_min INTEGER, staffed_to_min INTEGER)",
            "INSERT INTO scratch_facilities VALUES (0, 1200), (1500, 1200), (1200, 1441)",
            "closing_minute_out_of_range",
            {"closes_min": 2, "staffed_to_min": 1},
            "warning",
            partial=False,
        )

    def test_declared_closing_minutes_are_honest(self) -> None:
        self.clean(
            "CREATE TABLE scratch_opening (closes_min INTEGER, staffed_to_min INTEGER)",
            "INSERT INTO scratch_opening VALUES (1440, 1), (1, 1440), (NULL, NULL)",
            "closing_minute_out_of_range",
        )


class PowerMagnitudeTests(ScratchCase):
    def test_power_outside_the_spans_warns(self) -> None:
        self.expect(
            "CREATE TABLE scratch_feeders (capacity_kw INTEGER, rated_power_kw INTEGER)",
            "INSERT INTO scratch_feeders VALUES (0, 3000), (5000000, 3000), (40000, 20001)",
            "power_out_of_range",
            {"capacity_kw": 2, "rated_power_kw": 1},
            "warning",
            partial=False,
        )

    def test_declared_power_is_honest(self) -> None:
        self.clean(
            "CREATE TABLE scratch_supplies (capacity_kw INTEGER, firm_capacity_kw INTEGER)",
            "INSERT INTO scratch_supplies VALUES (1, 500000), (500000, 0), (NULL, NULL)",
            "power_out_of_range",
        )

    def test_negative_capacity_stays_with_negative_quantity(self) -> None:
        self.left_to(
            "CREATE TABLE scratch_reverse_feeder (capacity_kw INTEGER)",
            "INSERT INTO scratch_reverse_feeder VALUES (-5)",
            "power_out_of_range",
            "negative_quantity",
        )


class WeightMagnitudeTests(ScratchCase):
    def test_weights_past_their_ceilings_warn(self) -> None:
        self.expect(
            "CREATE TABLE scratch_wagons (tare_kg INTEGER, weight_kg INTEGER, sand_kg INTEGER)",
            "INSERT INTO scratch_wagons VALUES (200001, 90000, 4000), "
            "(40000, 2000001, 4000), (40000, 90000, 100001)",
            "weight_out_of_range",
            {"tare_kg": 1, "weight_kg": 1, "sand_kg": 1},
            "warning",
            partial=False,
        )

    def test_declared_weights_are_honest(self) -> None:
        self.clean(
            "CREATE TABLE scratch_loads (capacity_kg INTEGER, handling_capacity_kg INTEGER)",
            "INSERT INTO scratch_loads VALUES (10000000, 100000000), (0, 1), (NULL, NULL)",
            "weight_out_of_range",
        )

    def test_negative_tare_stays_with_negative_measure(self) -> None:
        self.left_to(
            "CREATE TABLE scratch_reverse_wagon (tare_kg INTEGER)",
            "INSERT INTO scratch_reverse_wagon VALUES (-5)",
            "weight_out_of_range",
            "negative_measure",
        )


class RateMagnitudeTests(ScratchCase):
    def test_rates_past_their_ceilings_warn(self) -> None:
        self.expect(
            "CREATE TABLE scratch_tariffs (handling_fee_cents_per_tonne INTEGER, "
            "price_cents_per_unit INTEGER, rate_cents_per_day INTEGER)",
            "INSERT INTO scratch_tariffs VALUES (1000001, 500, 900), "
            "(500, 100001, 900), (500, 500, 10000001)",
            "rate_out_of_range",
            {
                "handling_fee_cents_per_tonne": 1,
                "price_cents_per_unit": 1,
                "rate_cents_per_day": 1,
            },
            "warning",
            partial=False,
        )

    def test_declared_rates_are_honest(self) -> None:
        self.clean(
            "CREATE TABLE scratch_rates (average_fare_cents INTEGER, "
            "unit_price_cents_per_litre INTEGER)",
            "INSERT INTO scratch_rates VALUES (1000000, 100000), (0, 0), (NULL, NULL)",
            "rate_out_of_range",
        )


class DeclaredBpMagnitudeTests(ScratchCase):
    def test_basis_points_outside_the_narrower_spans_warn(self) -> None:
        self.expect(
            "CREATE TABLE scratch_shares (contingency_bp INTEGER, share_bp INTEGER, "
            "max_utilisation_bp INTEGER)",
            "INSERT INTO scratch_shares VALUES (9000, 5000, 8500), "
            "(1000, 0, 8500), (1000, 5000, 999)",
            "declared_bp_out_of_range",
            {"contingency_bp": 1, "share_bp": 1, "max_utilisation_bp": 1},
            "warning",
            partial=False,
        )

    def test_declared_basis_points_are_honest(self) -> None:
        self.clean(
            "CREATE TABLE scratch_splits (discount_rate_bp INTEGER, share_bp INTEGER)",
            "INSERT INTO scratch_splits VALUES (2000, 10000), (0, 1), (NULL, NULL)",
            "declared_bp_out_of_range",
        )


class DeclaredPercentMagnitudeTests(ScratchCase):
    def test_percents_outside_the_declared_spans_warn(self) -> None:
        self.expect(
            "CREATE TABLE scratch_fares (first_class_percent INTEGER, escalation_percent INTEGER)",
            "INSERT INTO scratch_fares VALUES (40, 10), (4000, 10), (150, 51)",
            "declared_percent_out_of_range",
            {"first_class_percent": 2, "escalation_percent": 1},
            "warning",
            partial=False,
        )

    def test_declared_percents_are_honest(self) -> None:
        self.clean(
            "CREATE TABLE scratch_multipliers (overtime_percent INTEGER, "
            "escalation_percent INTEGER)",
            "INSERT INTO scratch_multipliers VALUES (100, 50), (400, 0), (NULL, NULL)",
            "declared_percent_out_of_range",
        )

    def test_negative_percent_stays_with_percent_family(self) -> None:
        self.left_to(
            "CREATE TABLE scratch_reverse_fare (first_class_percent INTEGER)",
            "INSERT INTO scratch_reverse_fare VALUES (-150)",
            "declared_percent_out_of_range",
            "percent_out_of_range",
        )


class PointsMagnitudeTests(ScratchCase):
    def test_points_past_their_ceilings_warn(self) -> None:
        self.expect(
            "CREATE TABLE scratch_candidates (earth_points INTEGER, total_points INTEGER)",
            "INSERT INTO scratch_candidates VALUES (101, 500), (40, 1001), (40, 500)",
            "points_out_of_range",
            {"earth_points": 1, "total_points": 1},
            "warning",
            partial=False,
        )

    def test_declared_points_are_honest(self) -> None:
        self.clean(
            "CREATE TABLE scratch_scores_points (earth_points INTEGER, total_points INTEGER)",
            "INSERT INTO scratch_scores_points VALUES (100, 1000), (0, 0), (NULL, NULL)",
            "points_out_of_range",
        )


class RequiredCertMagnitudeTests(ScratchCase):
    def test_blank_required_cert_warns(self) -> None:
        self.expect(
            "CREATE TABLE scratch_duties (required_cert TEXT)",
            "INSERT INTO scratch_duties VALUES (' '), ('traction')",
            "blank_required_cert",
            {"required_cert": 1},
            "warning",
            partial=False,
        )

    def test_padded_required_cert_is_an_error(self) -> None:
        self.expect(
            "CREATE TABLE scratch_roster_duties (required_cert TEXT)",
            "INSERT INTO scratch_roster_duties VALUES (' traction'), ('medical')",
            "padded_required_cert",
            {"required_cert": 1},
            "error",
            partial=True,
        )

    def test_declared_required_certs_are_honest(self) -> None:
        self.clean(
            "CREATE TABLE scratch_assessed (required_cert TEXT)",
            "INSERT INTO scratch_assessed VALUES ('traction'), ('first_aid'), (NULL)",
            "padded_required_cert",
        )


class MagnitudeContractTests(RailoraTestCase):
    """The declared magnitudes state ordered, positive bounds."""

    def test_every_declared_span_is_ordered(self) -> None:
        spans = (
            SERVICE_MINUTE_SPANS,
            CLOSING_MINUTE_SPANS,
            POWER_SPANS,
            DECLARED_BP_SPANS,
            DECLARED_PERCENT_SPANS,
        )
        for table in spans:
            for column, (floor, ceiling) in table.items():
                with self.subTest(column=column):
                    self.assertLessEqual(0, floor)
                    self.assertLess(floor, ceiling)

    def test_every_declared_ceiling_is_positive(self) -> None:
        for table in (WEIGHT_CEILINGS, RATE_CEILINGS, POINT_CEILINGS):
            for column, ceiling in table.items():
                with self.subTest(column=column):
                    self.assertGreater(ceiling, 0)

    def test_magnitude_severities_are_stated_per_family(self) -> None:
        severities = {name: severity for name, severity, _runner in MAGNITUDE_FAMILIES}
        self.assertEqual(severities["padded_required_cert"], "error")
        self.assertEqual(
            {severity for name, severity in severities.items() if name != "padded_required_cert"},
            {"warning"},
        )
