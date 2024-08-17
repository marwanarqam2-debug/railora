"""The coherence catalogue: every family, stated in plain words.

Findings name families; the catalogue says what each one judges
and whether it can make the answer partial, so an operator or a
probe author needs no source open. A family added without a
description must fail here rather than ship unexplained.
"""

from __future__ import annotations

from typing import ClassVar

from railora import data_quality
from railora.data_quality_amounts import AMOUNT_FAMILIES
from railora.data_quality_bounds import BOUNDS_FAMILIES
from railora.data_quality_conditions import CONDITION_FAMILIES
from railora.data_quality_correspondences import CORRESPONDENCE_FAMILIES
from railora.data_quality_counts import COUNT_FAMILIES
from railora.data_quality_extents import EXTENTS_FAMILIES
from railora.data_quality_gauges import GAUGE_FAMILIES
from railora.data_quality_implications import IMPLICATION_FAMILIES
from railora.data_quality_limits import LIMITS_FAMILIES
from railora.data_quality_magnitudes import MAGNITUDE_FAMILIES
from railora.data_quality_ranges import RANGES_FAMILIES
from railora.data_quality_readings import READING_FAMILIES
from railora.data_quality_residuals import RESIDUAL_FAMILIES
from railora.data_quality_spans import SPANS_FAMILIES
from railora_fixtures import RailoraTestCase, ServiceTestCase


class CatalogueTests(ServiceTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.catalogue = data_quality.catalogue()

    def test_every_family_is_described_once(self) -> None:
        catalogue = self.catalogue
        entries = catalogue["checks"]
        assert isinstance(entries, list)
        assert [entry["check"] for entry in entries] == list(data_quality.check_names())
        assert catalogue["count"] == len(entries) == len(data_quality.FAMILIES) + 1
        assert set(data_quality.FAMILY_DESCRIPTIONS) == set(data_quality.check_names())
        for entry in entries:
            assert len(str(entry["description"])) > 30, entry["check"]
            assert entry["makes_partial"] is (entry["severity"] == "error")

    def test_severity_counts_add_up(self) -> None:
        catalogue = self.catalogue
        assert catalogue["errors"] + catalogue["warnings"] == catalogue["count"]  # type: ignore[operator]
        assert catalogue["partial"] is False
        by_name = {entry["check"]: entry for entry in catalogue["checks"]}  # type: ignore[union-attr]
        assert by_name["inverted_date_range"]["severity"] == "error"
        assert by_name["negative_measure"]["severity"] == "warning"
        assert by_name["foreign_key"]["makes_partial"] is True

    def test_catalogue_through_the_cli_scans_nothing(self) -> None:
        self.corrupt()
        self.store.execute("UPDATE services SET status = '' WHERE code = 'IC1'")
        status, payload = self.run_cli("data-quality", "--catalogue")
        assert status == 0
        assert payload["count"] == len(data_quality.check_names())
        assert "findings" not in payload
        status, narrowed = self.run_cli("data-quality", "--check", "blank_status")
        assert status == 1
        findings = narrowed["findings"]
        assert isinstance(findings, list) and findings
        assert {finding["check"] for finding in findings} == {"blank_status"}


class CatalogueWiringTests(ServiceTestCase):
    """The family table, catalogue and report state one catalogue."""

    def test_family_names_are_unique_snake_case(self) -> None:
        names = [family for family, _severity, _runner in data_quality.FAMILIES]
        self.assertEqual(len(names), len(set(names)))
        for name in names:
            with self.subTest(family=name):
                self.assertRegex(name, r"^[a-z][a-z0-9_]*$")
                self.assertNotIn("__", name)

    def test_every_severity_is_a_declared_severity(self) -> None:
        declared = set(data_quality.SEVERITIES)
        self.assertEqual(declared, {"error", "warning"})
        for family, severity, runner in data_quality.FAMILIES:
            with self.subTest(family=family):
                self.assertIn(severity, declared)
                self.assertTrue(callable(runner))

    def test_by_check_states_the_catalogue_in_order(self) -> None:
        report = data_quality.report(self.store)
        by_check = report["by_check"]
        assert isinstance(by_check, list)
        self.assertEqual(
            [entry["check"] for entry in by_check], list(data_quality.check_names())
        )
        self.assertEqual(report["checks_run"], len(by_check))
        severities = {entry["check"]: entry["severity"] for entry in by_check}
        self.assertEqual(severities["blank_annotation"], "warning")
        self.assertEqual(severities["padded_classification"], "error")
        self.assertEqual(severities["inverted_span"], "error")
        self.assertEqual(severities["non_positive_id"], "error")
        self.assertEqual(severities["negative_scaled_measure"], "warning")


class CatalogueSeverityTableTests(ServiceTestCase):
    """Every family's severity, pinned family by family.

    Severity decides whether a finding makes the answer partial,
    so a family quietly flipping from warning to error -- or the
    reverse -- changes exit statuses across every probe wired to
    the catalogue. The table below states the intended severity
    for the whole catalogue; adding a family without stating its
    severity here fails, as does changing one without saying so.
    """

    EXPECTED: ClassVar[dict[str, str]] = {
        "blank_code": "error",
        "blank_status": "error",
        "blank_reference": "error",
        "orphan_station_code": "error",
        "orphan_service_code": "error",
        "orphan_route_station": "error",
        "orphan_register_code": "error",
        "invalid_date": "error",
        "inverted_date_range": "error",
        "invalid_timestamp": "error",
        "negative_money": "warning",
        "negative_minutes": "warning",
        "basis_points_out_of_range": "warning",
        "negative_measure": "warning",
        "percent_out_of_range": "warning",
        "blank_label": "warning",
        "implausible_year": "warning",
        "padded_identifier": "error",
        "blank_actor": "warning",
        "blank_classification": "warning",
        "duplicate_key": "error",
        "inverted_timestamp_range": "error",
        "non_positive_sequence": "warning",
        "tenths_out_of_range": "warning",
        "blank_reason": "warning",
        "blank_owner": "warning",
        "padded_status": "error",
        "negative_quantity": "warning",
        "dimension_out_of_range": "warning",
        "blank_annotation": "warning",
        "padded_classification": "error",
        "inverted_span": "error",
        "non_positive_id": "error",
        "negative_scaled_measure": "warning",
        "blank_enum_spelling": "warning",
        "padded_enum_spelling": "error",
        "negative_tally": "warning",
        "non_positive_position": "error",
        "blank_contact": "warning",
        "malformed_email": "warning",
        "invalid_boolean": "error",
        "score_out_of_range": "warning",
        "risk_rating_out_of_range": "warning",
        "malformed_weekdays": "error",
        "blank_notice_text": "warning",
        "padded_label": "warning",
        "blank_person": "warning",
        "padded_code_reference": "error",
        "blank_code_reference": "warning",
        "padded_linked_reference": "error",
        "blank_linked_reference": "warning",
        "level_out_of_range": "warning",
        "priority_out_of_range": "warning",
        "malformed_checksum": "warning",
        "blank_suffixed_status": "error",
        "padded_suffixed_status": "error",
        "blank_declared_spelling": "warning",
        "padded_declared_spelling": "error",
        "grade_out_of_range": "warning",
        "blank_serial": "warning",
        "clock_minute_out_of_range": "warning",
        "signal_aspects_out_of_range": "warning",
        "padded_actor": "warning",
        "blank_area": "warning",
        "padded_area": "error",
        "blank_verdict": "warning",
        "padded_verdict": "error",
        "speed_out_of_range": "warning",
        "voltage_out_of_range": "warning",
        "gauge_out_of_range": "warning",
        "headway_out_of_range": "warning",
        "order_quantity_out_of_range": "warning",
        "blank_step_free_route": "warning",
        "padded_step_free_route": "error",
        "sight_distance_out_of_range": "warning",
        "traffic_volume_out_of_range": "warning",
        "inspection_interval_out_of_range": "warning",
        "clearance_out_of_range": "warning",
        "contact_height_out_of_range": "warning",
        "planned_units_out_of_range": "warning",
        "blank_system": "warning",
        "padded_system": "error",
        "chainage_out_of_range": "warning",
        "seat_count_out_of_range": "warning",
        "axle_load_out_of_range": "warning",
        "buffer_out_of_range": "warning",
        "advance_days_out_of_range": "warning",
        "height_out_of_range": "warning",
        "blank_condition_grade": "warning",
        "padded_condition_grade": "error",
        "width_out_of_range": "warning",
        "extent_out_of_range": "warning",
        "distance_out_of_range": "warning",
        "wagon_capacity_out_of_range": "warning",
        "life_years_out_of_range": "warning",
        "duty_limit_out_of_range": "warning",
        "day_window_out_of_range": "warning",
        "blank_side": "warning",
        "padded_side": "error",
        "service_minute_out_of_range": "warning",
        "closing_minute_out_of_range": "warning",
        "power_out_of_range": "warning",
        "weight_out_of_range": "warning",
        "rate_out_of_range": "warning",
        "declared_bp_out_of_range": "warning",
        "declared_percent_out_of_range": "warning",
        "points_out_of_range": "warning",
        "blank_required_cert": "warning",
        "padded_required_cert": "error",
        "wind_out_of_range": "warning",
        "temperature_out_of_range": "warning",
        "precipitation_out_of_range": "warning",
        "ground_cover_out_of_range": "warning",
        "visibility_out_of_range": "warning",
        "adhesion_out_of_range": "warning",
        "water_level_out_of_range": "warning",
        "carbon_out_of_range": "warning",
        "blank_mitigation": "warning",
        "padded_mitigation": "error",
        "tally_out_of_range": "warning",
        "force_out_of_range": "warning",
        "current_out_of_range": "warning",
        "area_out_of_range": "warning",
        "delay_out_of_range": "warning",
        "measured_value_out_of_range": "warning",
        "min_hours_out_of_range": "warning",
        "rank_out_of_range": "warning",
        "blank_phenomenon": "warning",
        "padded_phenomenon": "error",
        "capacity_out_of_range": "warning",
        "crowd_out_of_range": "warning",
        "expected_tickets_out_of_range": "warning",
        "survey_count_out_of_range": "warning",
        "metre_out_of_range": "warning",
        "freeze_days_out_of_range": "warning",
        "consumption_out_of_range": "warning",
        "allowance_out_of_range": "warning",
        "blank_scenario": "warning",
        "padded_scenario": "error",
        "money_amount_out_of_range": "warning",
        "appraisal_tenths_out_of_range": "warning",
        "regime_tenths_out_of_range": "warning",
        "minute_ceiling_out_of_range": "warning",
        "treatment_interval_out_of_range": "warning",
        "volume_out_of_range": "warning",
        "scaled_amount_out_of_range": "warning",
        "minimum_out_of_range": "warning",
        "blank_target_measure": "warning",
        "padded_target_measure": "error",
        "adjustment_bp_out_of_range": "warning",
        "early_delay_out_of_range": "warning",
        "early_mean_delay_out_of_range": "warning",
        "compensation_percent_out_of_range": "warning",
        "positive_amount_out_of_range": "warning",
        "blank_vocabulary_spelling": "warning",
        "padded_vocabulary_spelling": "error",
        "part_exceeds_whole": "warning",
        "identical_pair_ends": "error",
        "inverted_deadline_date": "warning",
        "status_date_mismatch": "warning",
        "status_actor_mismatch": "warning",
        "scope_target_mismatch": "warning",
        "remedial_date_mismatch": "warning",
        "area_target_mismatch": "warning",
        "kind_measure_mismatch": "warning",
        "conditional_link_mismatch": "warning",
        "companion_pair_mismatch": "warning",
        "either_or_missing": "error",
        "approval_without_approver": "error",
        "status_reason_missing": "warning",
        "status_evidence_missing": "warning",
        "kind_requirement_missing": "warning",
        "trigger_link_missing": "warning",
        "explanation_missing": "warning",
        "exactly_one_link": "error",
        "at_least_one_link": "error",
        "inverted_window_minute": "warning",
        "inverted_event_date": "warning",
        "measure_order_inverted": "warning",
        "stated_word_mismatch": "warning",
        "companion_presence_mismatch": "warning",
        "publication_state_mismatch": "warning",
        "neutral_voltage_mismatch": "warning",
        "sighting_link_missing": "error",
        "vegetation_measure_mismatch": "warning",
        "turnaround_station_mismatch": "error",
        "delay_statement_mismatch": "warning",
        "shortfall_explanation_missing": "warning",
        "movement_sign_mismatch": "error",
        "foreign_key": "error",
    }

    def catalogue_entries(self) -> list[dict[str, object]]:
        entries = data_quality.catalogue()["checks"]
        assert isinstance(entries, list)
        return entries

    def test_catalogue_severities_match_the_stated_table(self) -> None:
        stated = {
            entry["check"]: entry["severity"] for entry in self.catalogue_entries()
        }
        self.assertEqual(stated, self.EXPECTED)

    def test_error_families_are_exactly_the_partial_makers(self) -> None:
        partial_makers = {
            entry["check"]
            for entry in self.catalogue_entries()
            if entry["makes_partial"]
        }
        expected_errors = {
            name for name, sev in self.EXPECTED.items() if sev == "error"
        }
        self.assertEqual(partial_makers, expected_errors)
        self.assertEqual(data_quality.catalogue()["errors"], len(expected_errors))
        self.assertEqual(
            data_quality.catalogue()["warnings"],
            len(self.EXPECTED) - len(expected_errors),
        )


def family_entries(families: object) -> list[dict[str, object]]:
    """The catalogue entries for one family tuple, in order."""
    entries = data_quality.catalogue()["checks"]
    assert isinstance(entries, list)
    names = [name for name, _severity, _runner in families]  # type: ignore[union-attr]
    return [entry for entry in entries if entry["check"] in names]


def partial_makers(families: object) -> set[str]:
    """Which of one family tuple makes the answer partial."""
    return {
        str(entry["check"])
        for entry in family_entries(families)
        if entry["makes_partial"]
    }


def descriptions(families: object) -> dict[str, str]:
    """One family tuple's catalogue descriptions, by family."""
    return {
        str(entry["check"]): str(entry["description"])
        for entry in family_entries(families)
    }


def assert_families_contiguous(
    case: RailoraTestCase, families: object, following: str
) -> None:
    """One family tuple sits contiguous, before the named family."""
    entries = data_quality.catalogue()["checks"]
    assert isinstance(entries, list)
    names = [str(entry["check"]) for entry in entries]
    stated = [name for name, _severity, _runner in families]  # type: ignore[union-attr]
    start = names.index(stated[0])
    case.assertEqual(names[start : start + len(stated)], stated)
    case.assertEqual(names[start + len(stated)], following)


class CatalogueDepthCase(RailoraTestCase):
    """One family tuple stated in the catalogue, in order.

    Each leaf's depth suite states the same three facts --
    the tuple sits contiguous before the next leaf, only
    its error families make the answer partial, and its
    descriptions name the bound judged -- so the case is
    stated once here and each leaf declares its facts.
    """

    __test__ = False
    families: ClassVar[object] = ()
    following: ClassVar[str] = ""
    partial: ClassVar[set[str]] = set()
    described: ClassVar[dict[str, str]] = {}

    def assert_families_sit_contiguous(self) -> None:
        assert_families_contiguous(self, self.families, self.following)

    def assert_only_errors_make_partial(self) -> None:
        self.assertEqual(partial_makers(self.families), self.partial)

    def assert_descriptions_name_bound(self) -> None:
        stated = descriptions(self.families)
        for family, bound in self.described.items():
            self.assertIn(bound, stated[family], family)


# Each leaf depth suite states the same three facts, so the
# leaves are stated as one table and judged once below.
LEAF_DEPTH = (
    (
        "Bounds",
        BOUNDS_FAMILIES,
        "speed_out_of_range",
        {"padded_area", "padded_verdict"},
        {
            "clock_minute_out_of_range": "1439",
            "signal_aspects_out_of_range": "1 to 6",
            "padded_actor": "whitespace",
        },
    ),
    (
        "Limits",
        LIMITS_FAMILIES,
        "sight_distance_out_of_range",
        {"padded_step_free_route"},
        {
            "speed_out_of_range": "400",
            "voltage_out_of_range": "50000",
            "gauge_out_of_range": "600 to 3000",
            "headway_out_of_range": "120",
        },
    ),
    (
        "Spans",
        SPANS_FAMILIES,
        "chainage_out_of_range",
        {"padded_system"},
        {
            "sight_distance_out_of_range": "5000",
            "inspection_interval_out_of_range": "3650",
            "clearance_out_of_range": "2000 to 10000",
            "padded_system": "whitespace",
        },
    ),
    (
        "Ranges",
        RANGES_FAMILIES,
        "width_out_of_range",
        {"padded_condition_grade"},
        {
            "chainage_out_of_range": "500000",
            "advance_days_out_of_range": "365",
            "padded_condition_grade": "whitespace",
        },
    ),
    (
        "Extents",
        EXTENTS_FAMILIES,
        "service_minute_out_of_range",
        {"padded_side"},
        {
            "width_out_of_range": "1000 to 30000",
            "distance_out_of_range": "2000000",
            "life_years_out_of_range": "1 to 150",
            "padded_side": "whitespace",
        },
    ),
    (
        "Magnitudes",
        MAGNITUDE_FAMILIES,
        "wind_out_of_range",
        {"padded_required_cert"},
        {
            "service_minute_out_of_range": "2879",
            "closing_minute_out_of_range": "1 to 1440",
            "weight_out_of_range": "ceiling",
            "padded_required_cert": "whitespace",
        },
    ),
    (
        "Readings",
        READING_FAMILIES,
        "tally_out_of_range",
        {"padded_mitigation"},
        {
            "temperature_out_of_range": "-600 to 600",
            "precipitation_out_of_range": "20000",
            "water_level_out_of_range": "50000",
            "padded_mitigation": "whitespace",
        },
    ),
    (
        "Gauges",
        GAUGE_FAMILIES,
        "capacity_out_of_range",
        {"padded_phenomenon"},
        {
            "tally_out_of_range": "1000000",
            "current_out_of_range": "20000",
            "area_out_of_range": "1 to 100000",
            "delay_out_of_range": "10000",
            "measured_value_out_of_range": "100000000",
            "min_hours_out_of_range": "8760",
            "rank_out_of_range": "20",
            "padded_phenomenon": "whitespace",
        },
    ),
    (
        "Counts",
        COUNT_FAMILIES,
        "money_amount_out_of_range",
        {"padded_scenario"},
        {
            "capacity_out_of_range": "1000000",
            "expected_tickets_out_of_range": "10000000",
            "survey_count_out_of_range": "1000000",
            "metre_out_of_range": "500000",
            "freeze_days_out_of_range": "1 to 90",
            "consumption_out_of_range": "1 to 1000000",
            "allowance_out_of_range": "120",
            "padded_scenario": "whitespace",
        },
    ),
    (
        "Amounts",
        AMOUNT_FAMILIES,
        "adjustment_bp_out_of_range",
        {"padded_target_measure"},
        {
            "money_amount_out_of_range": "100000000000",
            "appraisal_tenths_out_of_range": "100000",
            "minute_ceiling_out_of_range": "ceiling",
            "treatment_interval_out_of_range": "90",
            "volume_out_of_range": "10000000",
            "minimum_out_of_range": "minimum",
            "padded_target_measure": "whitespace",
        },
    ),
    (
        "Residuals",
        RESIDUAL_FAMILIES,
        "status_date_mismatch",
        {"padded_vocabulary_spelling", "identical_pair_ends"},
        {
            "adjustment_bp_out_of_range": "-9000..20000",
            "early_delay_out_of_range": "-720",
            "early_mean_delay_out_of_range": "-7200",
            "compensation_percent_out_of_range": "25, 50, 100",
            "padded_vocabulary_spelling": "whitespace",
            "inverted_deadline_date": "before",
        },
    ),
    (
        "Conditions",
        CONDITION_FAMILIES,
        "status_reason_missing",
        {"either_or_missing", "approval_without_approver"},
        {
            "status_date_mismatch": "apart",
            "scope_target_mismatch": "scope",
            "companion_pair_mismatch": "without the other",
            "either_or_missing": "neither",
            "approval_without_approver": "no approver",
        },
    ),
    (
        "Implications",
        IMPLICATION_FAMILIES,
        "stated_word_mismatch",
        {"exactly_one_link", "at_least_one_link"},
        {
            "status_reason_missing": "no reason",
            "exactly_one_link": "exactly one",
            "at_least_one_link": "none",
            "inverted_window_minute": "before they open",
            "measure_order_inverted": "backwards",
        },
    ),
    (
        "Correspondences",
        CORRESPONDENCE_FAMILIES,
        "foreign_key",
        {
            "sighting_link_missing",
            "turnaround_station_mismatch",
            "movement_sign_mismatch",
        },
        {
            "stated_word_mismatch": "apart",
            "companion_presence_mismatch": "without the other",
            "neutral_voltage_mismatch": "zero",
            "delay_statement_mismatch": "5 minutes",
            "shortfall_explanation_missing": "below 70",
            "movement_sign_mismatch": "not positive",
        },
    ),
)


class LeafCatalogueDepthTests(CatalogueDepthCase):
    """Every leaf tuple stated in the catalogue, in order."""

    __test__ = True

    def judge(self, check: str) -> None:
        for name, families, following, partial, described in LEAF_DEPTH:
            with self.subTest(leaf=name):
                self.families, self.following = families, following
                self.partial, self.described = partial, described
                getattr(self, check)()

    def test_leaf_families_sit_contiguous(self) -> None:
        self.judge("assert_families_sit_contiguous")

    def test_leaf_partial_makers_are_the_errors(self) -> None:
        self.judge("assert_only_errors_make_partial")

    def test_leaf_descriptions_name_the_bound(self) -> None:
        self.judge("assert_descriptions_name_bound")
