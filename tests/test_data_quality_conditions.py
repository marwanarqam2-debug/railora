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
