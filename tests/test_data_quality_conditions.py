"""Conditional families judged on scratch registers.

Each suite stores the corrupt shape a damaged restore
would hold -- a closed status with no closed date, a
network scope carrying a code, a remedy done with no
done date -- then checks the family claiming the shape
and the neighbours it must leave alone.
"""

from __future__ import annotations

from railora import data_quality_conditions as conditions
from railora_fixtures import RailoraTestCase
from test_data_quality_refs import ScratchCase, assert_families_wired, assert_only_error_family


class ConditionFamilyWiringTests(RailoraTestCase):
    def test_condition_families_reach_the_catalogue_in_order(self) -> None:
        assert_families_wired(self, conditions.CONDITION_FAMILIES, "status_date_mismatch")


class StatusDateTests(ScratchCase):
    def test_closed_without_date_and_date_without_closed_warn(self) -> None:
        self.expect(
            "CREATE TABLE scratch_defects_closed (status TEXT, closed_on TEXT)",
            "INSERT INTO scratch_defects_closed VALUES "
            "('closed', NULL), ('open', '2027-01-05'), "
            "('closed', '2027-01-06'), ('open', NULL)",
            "status_date_mismatch",
            {"status..closed_on": 2},
            "warning",
            partial=False,
        )

    def test_lifted_and_settled_mismatches_warn(self) -> None:
        self.expect(
            "CREATE TABLE scratch_restrictions_lifted (status TEXT, lifted_on TEXT, "
            "settled_on TEXT)",
            "INSERT INTO scratch_restrictions_lifted VALUES "
            "('lifted', NULL, NULL), ('active', '2027-02-01', NULL), "
            "('settled', NULL, NULL)",
            "status_date_mismatch",
            {"status..lifted_on": 2, "status..settled_on": 1},
            "warning",
            partial=False,
        )

    def test_stated_status_dates_are_honest(self) -> None:
        self.clean(
            "CREATE TABLE scratch_watches_stated (status TEXT, stood_down_on TEXT, "
            "repaired_on TEXT, cleared_on TEXT)",
            "INSERT INTO scratch_watches_stated VALUES "
            "('stood_down', '2027-03-01', NULL, NULL), "
            "('watching', NULL, NULL, NULL)",
            "status_date_mismatch",
        )

    def test_completed_date_stays_unjudged(self) -> None:
        # A completed maintenance record honestly states no
        # completed date in its register, so the pair is not
        # claimed by a neighbour's equivalence.
        self.clean(
            "CREATE TABLE scratch_maintenance_done (status TEXT, completed_on TEXT)",
            "INSERT INTO scratch_maintenance_done VALUES ('completed', NULL), "
            "('scheduled', '2027-03-02')",
            "status_date_mismatch",
        )


class StatusActorTests(ScratchCase):
    def test_withdrawn_without_actor_warns(self) -> None:
        self.expect(
            "CREATE TABLE scratch_notices_withdrawn (status TEXT, withdrawn_by TEXT)",
            "INSERT INTO scratch_notices_withdrawn VALUES "
            "('withdrawn', NULL), ('live', 'sam'), ('withdrawn', 'sam'), ('live', NULL)",
            "status_actor_mismatch",
            {"status..withdrawn_by": 2},
            "warning",
            partial=False,
        )

    def test_applied_without_actor_warns(self) -> None:
        self.expect(
            "CREATE TABLE scratch_swaps_applied (status TEXT, applied_by TEXT)",
            "INSERT INTO scratch_swaps_applied VALUES ('applied', NULL), ('pending', 'pat')",
            "status_actor_mismatch",
            {"status..applied_by": 2},
            "warning",
            partial=False,
        )

    def test_blank_actor_stays_with_blank_actor(self) -> None:
        self.left_to(
            "CREATE TABLE scratch_notices_blank (status TEXT, withdrawn_by TEXT)",
            "INSERT INTO scratch_notices_blank VALUES ('withdrawn', ' ')",
            "status_actor_mismatch",
            "blank_actor",
        )


class ScopeTargetTests(ScratchCase):
    def test_network_scope_with_code_warns(self) -> None:
        self.expect(
            "CREATE TABLE scratch_regimes_scoped (scope_kind TEXT, scope_code TEXT)",
            "INSERT INTO scratch_regimes_scoped VALUES "
            "('network', 'ALP'), ('station', NULL), ('network', NULL), ('station', 'ALP')",
            "scope_target_mismatch",
            {"scope_kind..scope_code": 2},
            "warning",
            partial=False,
        )

    def test_section_scope_without_section_warns(self) -> None:
        self.expect(
            "CREATE TABLE scratch_hazards_scoped (scope TEXT, section_id INTEGER, "
            "station_code TEXT)",
            "INSERT INTO scratch_hazards_scoped VALUES "
            "('section', NULL, NULL), ('station', 4, NULL), "
            "('section', 4, NULL)",
            "scope_target_mismatch",
            {"scope..section_id": 2, "scope..station_code": 1},
            "warning",
            partial=False,
        )

    def test_stated_scopes_are_honest(self) -> None:
        self.clean(
            "CREATE TABLE scratch_plans_scoped (scope_kind TEXT, scope_code TEXT)",
            "INSERT INTO scratch_plans_scoped VALUES ('network', NULL), ('route', 'R1')",
            "scope_target_mismatch",
        )


class RemedialDateTests(ScratchCase):
    def test_remedy_without_due_and_done_without_date_warn(self) -> None:
        self.expect(
            "CREATE TABLE scratch_inspections_remedial (remedial_status TEXT, "
            "remedial_due_on TEXT, remedial_done_on TEXT)",
            "INSERT INTO scratch_inspections_remedial VALUES "
            "('none', '2027-04-01', NULL), ('done', '2027-04-01', NULL), "
            "('none', NULL, NULL), ('done', '2027-04-01', '2027-03-30')",
            "remedial_date_mismatch",
            {"remedial_status..remedial_due_on": 1, "remedial_status..remedial_done_on": 1},
            "warning",
            partial=False,
        )

    def test_stated_remedies_are_honest(self) -> None:
        self.clean(
            "CREATE TABLE scratch_lineside_remedial (remedial_status TEXT, "
            "remedial_due_on TEXT, remedial_done_on TEXT)",
            "INSERT INTO scratch_lineside_remedial VALUES "
            "('owed', '2027-04-01', NULL), ('none', NULL, NULL)",
            "remedial_date_mismatch",
        )


class AreaTargetTests(ScratchCase):
    def test_platform_count_without_platform_warns(self) -> None:
        self.expect(
            "CREATE TABLE scratch_crowds_area (area TEXT, platform INTEGER)",
            "INSERT INTO scratch_crowds_area VALUES "
            "('platform', NULL), ('concourse', 2), ('platform', 2), ('concourse', NULL)",
            "area_target_mismatch",
            {"area..platform": 2},
            "warning",
            partial=False,
        )

    def test_facility_and_retail_mismatches_warn(self) -> None:
        self.expect(
            "CREATE TABLE scratch_cleaning_area (area TEXT, facility_code TEXT, "
            "retail_unit_code TEXT)",
            "INSERT INTO scratch_cleaning_area VALUES "
            "('facility', NULL, NULL), ('retail', 'F1', NULL), "
            "('facility', 'F1', NULL)",
            "area_target_mismatch",
            {"area..facility_code": 2, "area..retail_unit_code": 1},
            "warning",
            partial=False,
        )

    def test_blank_area_stays_with_blank_area(self) -> None:
        self.left_to(
            "CREATE TABLE scratch_crowds_blank (area TEXT, platform INTEGER)",
            "INSERT INTO scratch_crowds_blank VALUES (' ', NULL)",
            "area_target_mismatch",
            "blank_area",
        )


class KindMeasureTests(ScratchCase):
    def test_gauge_without_height_warns(self) -> None:
        self.expect(
            "CREATE TABLE scratch_restrictions_kind (kind TEXT, max_height_mm INTEGER)",
            "INSERT INTO scratch_restrictions_kind VALUES "
            "('gauge', NULL), ('speed', 4000), ('gauge', 4000), ('speed', NULL)",
            "kind_measure_mismatch",
            {"kind..max_height_mm": 2},
            "warning",
            partial=False,
        )

    def test_overhead_delivery_and_spacing_mismatches_warn(self) -> None:
        self.expect(
            "CREATE TABLE scratch_sections_kind (kind TEXT, contact_height_mm INTEGER, "
            "unit_price_cents_per_litre INTEGER, system TEXT, spacing_m INTEGER)",
            "INSERT INTO scratch_sections_kind VALUES "
            "('overhead', NULL, NULL, 'ventilation', NULL), "
            "('delivery', 5000, NULL, 'cross_passage', NULL), "
            "('overhead', 5000, 90, 'cross_passage', 40)",
            "kind_measure_mismatch",
            {
                "kind..contact_height_mm": 2,
                "kind..unit_price_cents_per_litre": 2,
                "system..spacing_m": 1,
            },
            "warning",
            partial=False,
        )

    def test_speed_limit_stays_unjudged(self) -> None:
        # A weather restriction states its limit beside kinds
        # that are not speed, so the pair is not claimed.
        self.clean(
            "CREATE TABLE scratch_weather_kind (kind TEXT, limit_kmh INTEGER)",
            "INSERT INTO scratch_weather_kind VALUES ('wind', 60), ('speed', NULL)",
            "kind_measure_mismatch",
        )


class ConditionalLinkTests(ScratchCase):
    def test_service_leg_without_service_warns(self) -> None:
        self.expect(
            "CREATE TABLE scratch_legs_kind (leg_kind TEXT, service_id INTEGER)",
            "INSERT INTO scratch_legs_kind VALUES "
            "('service', NULL), ('empty', 7), ('service', 7), ('empty', NULL)",
            "conditional_link_mismatch",
            {"leg_kind..service_id": 2},
            "warning",
            partial=False,
        )

    def test_penalty_and_valid_mismatches_warn(self) -> None:
        self.expect(
            "CREATE TABLE scratch_inspections_link (outcome TEXT, "
            "penalty_reference TEXT, result TEXT, reason TEXT)",
            "INSERT INTO scratch_inspections_link VALUES "
            "('penalty', NULL, 'valid', 'expired'), "
            "('warning', 'PEN-1', 'invalid', NULL), "
            "('penalty', 'PEN-1', 'valid', NULL)",
            "conditional_link_mismatch",
            {"outcome..penalty_reference": 2, "result..reason": 2},
            "warning",
            partial=False,
        )

    def test_stated_links_are_honest(self) -> None:
        self.clean(
            "CREATE TABLE scratch_legs_stated (leg_kind TEXT, service_id INTEGER)",
            "INSERT INTO scratch_legs_stated VALUES ('service', 7), ('turnaround', NULL)",
            "conditional_link_mismatch",
        )


class CompanionPairTests(ScratchCase):
    def test_one_ended_window_warns(self) -> None:
        self.expect(
            "CREATE TABLE scratch_facilities_window (opens_min INTEGER, closes_min INTEGER)",
            "INSERT INTO scratch_facilities_window VALUES "
            "(480, NULL), (NULL, 1080), (480, 1080), (NULL, NULL)",
            "companion_pair_mismatch",
            {"opens_min..closes_min": 2},
            "warning",
            partial=False,
        )

    def test_lone_date_and_actor_halves_warn(self) -> None:
        self.expect(
            "CREATE TABLE scratch_events_companion (cleared_on TEXT, cleared_min INTEGER, "
            "applied_by TEXT, applied_at TEXT, published_by TEXT, published_at TEXT)",
            "INSERT INTO scratch_events_companion VALUES "
            "('2027-05-01', NULL, NULL, '2027-05-01T08:00:00', 'sam', NULL), "
            "('2027-05-01', 480, 'sam', '2027-05-01T08:00:00', 'sam', "
            "'2027-05-01T09:00:00')",
            "companion_pair_mismatch",
            {
                "cleared_on..cleared_min": 1,
                "applied_by..applied_at": 1,
                "published_by..published_at": 1,
            },
            "warning",
            partial=False,
        )

    def test_stated_companions_are_honest(self) -> None:
        self.clean(
            "CREATE TABLE scratch_profiles_window (staffed_from_min INTEGER, "
            "staffed_to_min INTEGER, resolved_on TEXT, resolved_min INTEGER)",
            "INSERT INTO scratch_profiles_window VALUES "
            "(360, 1320, '2027-05-02', 700), (NULL, NULL, NULL, NULL)",
            "companion_pair_mismatch",
        )


class EitherOrTests(ScratchCase):
    def test_stop_with_neither_time_is_an_error(self) -> None:
        self.expect(
            "CREATE TABLE scratch_stops_neither (arrival_min INTEGER, departure_min INTEGER)",
            "INSERT INTO scratch_stops_neither VALUES "
            "(NULL, NULL), (600, NULL), (NULL, 605), (600, 605)",
            "either_or_missing",
            {"arrival_min..departure_min": 1},
            "error",
            partial=True,
        )

    def test_life_with_neither_bound_is_an_error(self) -> None:
        self.expect(
            "CREATE TABLE scratch_components_life (life_km INTEGER, life_days INTEGER)",
            "INSERT INTO scratch_components_life VALUES (NULL, NULL), (100000, NULL)",
            "either_or_missing",
            {"life_km..life_days": 1},
            "error",
            partial=True,
        )

    def test_zero_life_stays_with_positive_amount(self) -> None:
        self.left_to(
            "CREATE TABLE scratch_components_zero (life_km INTEGER, life_days INTEGER)",
            "INSERT INTO scratch_components_zero VALUES (0, 365)",
            "either_or_missing",
            "positive_amount_out_of_range",
        )


class ApprovalTests(ScratchCase):
    def test_approved_without_approver_is_an_error(self) -> None:
        self.expect(
            "CREATE TABLE scratch_plans_approved (status TEXT, approved_by TEXT)",
            "INSERT INTO scratch_plans_approved VALUES "
            "('approved', NULL), ('approved', ' '), "
            "('approved', 'sam'), ('draft', NULL)",
            "approval_without_approver",
            {"status..approved_by": 2},
            "error",
            partial=True,
        )

    def test_stated_approvals_are_honest(self) -> None:
        self.clean(
            "CREATE TABLE scratch_allocations_approved (status TEXT, approved_by TEXT)",
            "INSERT INTO scratch_allocations_approved VALUES "
            "('approved', 'sam'), ('settled', 'sam'), ('draft', NULL)",
            "approval_without_approver",
        )

    def test_blank_status_stays_with_blank_status(self) -> None:
        self.left_to(
            "CREATE TABLE scratch_plans_blank (status TEXT, approved_by TEXT)",
            "INSERT INTO scratch_plans_blank VALUES ('', 'sam')",
            "approval_without_approver",
            "blank_status",
        )


class ConditionContractTests(RailoraTestCase):
    """The declared pair tables state each pair once."""

    def test_pair_tables_are_disjoint_and_ordered(self) -> None:
        tables = (
            conditions.STATUS_DATES,
            conditions.STATUS_ACTORS,
            conditions.SCOPE_TARGETS,
            conditions.REMEDIAL_DATES,
            conditions.AREA_TARGETS,
            conditions.KIND_MEASURES,
            conditions.CONDITIONAL_LINKS,
        )
        pairs = [pair for table in tables for pair in table]
        self.assertEqual(len(pairs), len(set(pairs)))
        for table in tables:
            for (word, companion), (value, present) in table.items():
                with self.subTest(pair=(word, companion)):
                    self.assertTrue(word and companion and value)
                    self.assertIsInstance(present, bool)

    def test_companion_and_either_or_pairs_are_disjoint(self) -> None:
        pairs = (*conditions.COMPANION_PAIRS, *conditions.EITHER_OR_PAIRS)
        self.assertEqual(len(pairs), len(set(pairs)))
        for start, end in pairs:
            self.assertNotEqual(start, end)

    def test_only_either_or_and_approval_are_errors(self) -> None:
        severities = {name: severity for name, severity, _r in conditions.CONDITION_FAMILIES}
        self.assertEqual(severities["either_or_missing"], "error")
        assert_only_error_family(
            self,
            tuple(f for f in conditions.CONDITION_FAMILIES if f[0] != "either_or_missing"),
            "approval_without_approver",
        )
