"""Implication families judged on scratch registers.

Each scenario stores the corrupt shape a damaged restore
would hold -- an escalated case with no reason, a bridge
with no span, a failed result with no findings -- then
checks the family claiming the shape and the neighbours
it must leave alone. Scenarios are stated as tables,
judged by the shared scratch case.
"""

from __future__ import annotations

from railora import data_quality_implications as implications
from railora_fixtures import RailoraTestCase
from test_data_quality_refs import ScratchCase, assert_families_wired, assert_only_error_family

# (family, ((ddl, rows, counts), ...)) per shape; severity follows the table.
WARNING_GROUPS = (
    (
        "status_reason_missing",
        (
            (
                "CREATE TABLE scratch_cases_escalated (status TEXT, escalation_reason TEXT, "
                "reunited_with TEXT)",
                "INSERT INTO scratch_cases_escalated VALUES ('escalated', NULL, NULL), "
                "('escalated', ' ', NULL), ('escalated', 'risk', NULL), ('open', NULL, NULL), "
                "('reunited', NULL, '')",
                {"status..escalation_reason": 2, "status..reunited_with": 1},
            ),
            (
                "CREATE TABLE scratch_dispatches_held (status TEXT, hold_reason TEXT)",
                "INSERT INTO scratch_dispatches_held VALUES ('held', NULL), ('held', 'crew'), "
                "('dispatched', NULL)",
                {"status..hold_reason": 1},
            ),
        ),
    ),
    (
        "status_evidence_missing",
        (
            (
                "CREATE TABLE scratch_permits_surrendered (status TEXT, surrendered_on TEXT, "
                "dispatched_min INTEGER)",
                "INSERT INTO scratch_permits_surrendered VALUES ('surrendered', NULL, NULL), "
                "('surrendered', '2027-01-05', NULL), ('active', '2027-01-06', NULL), "
                "('dispatched', NULL, NULL)",
                {"status..dispatched_min": 1, "status..surrendered_on": 1},
            ),
            (
                "CREATE TABLE scratch_charges_invoiced (status TEXT, invoice_reference TEXT, "
                "confirmed_by TEXT, duration_min INTEGER, found_min INTEGER)",
                "INSERT INTO scratch_charges_invoiced VALUES ('invoiced', NULL, NULL, NULL, "
                "NULL), ('paid', 'INV-1', NULL, NULL, NULL), ('confirmed', NULL, NULL, NULL, "
                "NULL), ('completed', NULL, NULL, NULL, NULL), ('reunited', NULL, NULL, NULL, "
                "NULL)",
                {
                    "status..confirmed_by": 1,
                    "status..duration_min": 1,
                    "status..found_min": 1,
                    "status..invoice_reference": 1,
                },
            ),
        ),
    ),
    (
        "kind_requirement_missing",
        (
            (
                "CREATE TABLE scratch_structures_kind (kind TEXT, height_m INTEGER, span_m "
                "INTEGER, clearance_mm INTEGER)",
                "INSERT INTO scratch_structures_kind VALUES ('retaining_wall', NULL, NULL, "
                "NULL), ('bridge', NULL, NULL, NULL), ('viaduct', NULL, 40, 6000), "
                "('tunnel', NULL, NULL, NULL), ('culvert', NULL, NULL, NULL)",
                {"kind..clearance_mm": 2, "kind..height_m": 1, "kind..span_m": 1},
            ),
            (
                "CREATE TABLE scratch_watches_kind (kind TEXT, river_level_mm INTEGER, "
                "threshold_mm INTEGER, feeder_code TEXT)",
                "INSERT INTO scratch_watches_kind VALUES ('scour', NULL, 900, NULL), "
                "('flood', 1200, NULL, NULL), ('neutral', NULL, NULL, ' '), "
                "('neutral', NULL, NULL, NULL)",
                {
                    "kind..feeder_code": 1,
                    "kind..river_level_mm": 1,
                    "kind..threshold_mm": 1,
                },
            ),
        ),
    ),
    (
        "trigger_link_missing",
        (
            (
                "CREATE TABLE scratch_support_trigger (trigger_kind TEXT, incident_id INTEGER, "
                "spad_id INTEGER)",
                "INSERT INTO scratch_support_trigger VALUES ('incident', NULL, NULL), "
                "('spad', NULL, NULL), ('incident', 4, NULL), ('welfare', NULL, NULL)",
                {"trigger_kind..incident_id": 1, "trigger_kind..spad_id": 1},
            ),
            (
                "CREATE TABLE scratch_legs_trigger (leg_kind TEXT, depot_code TEXT)",
                "INSERT INTO scratch_legs_trigger VALUES ('stabling', NULL), "
                "('maintenance', ' '), ('service', NULL)",
                {"leg_kind..depot_code": 1},
            ),
        ),
    ),
    (
        "explanation_missing",
        (
            (
                "CREATE TABLE scratch_tests_result (result TEXT, findings TEXT)",
                "INSERT INTO scratch_tests_result VALUES ('fail', ''), ('fail', 'crack'), "
                "('pass', ''), ('pass', 'noted')",
                {"result..findings": 1},
            ),
            (
                "CREATE TABLE scratch_strikes_damage (damage TEXT, description TEXT)",
                "INSERT INTO scratch_strikes_damage VALUES ('major', NULL), "
                "('minor', 'scuffed'), ('none', NULL)",
                {"damage..description": 1},
            ),
        ),
    ),
)

# (ddl, rows, family) the family must leave entirely alone.
CLEAN_SCENARIOS = (
    (
        # A surrender date beside a reinstated permit is
        # history; the implication judges one direction.
        "CREATE TABLE scratch_permits_history (status TEXT, surrendered_on TEXT)",
        "INSERT INTO scratch_permits_history VALUES ('active', '2027-01-05'), "
        "('surrendered', '2027-01-06')",
        "status_evidence_missing",
    ),
    (
        # A structure closure states its limit honestly
        # where a weather closure forbids one, so the
        # pair is not claimed.
        "CREATE TABLE scratch_closures_kind (kind TEXT, limit_kmh INTEGER)",
        "INSERT INTO scratch_closures_kind VALUES ('closure', 40), ('speed', 60)",
        "kind_requirement_missing",
    ),
    (
        # An asset inspection's severity owes no findings
        # by its own register's declaration.
        "CREATE TABLE scratch_inspections_severity (severity TEXT, findings TEXT)",
        "INSERT INTO scratch_inspections_severity VALUES ('major', ''), ('none', '')",
        "explanation_missing",
    ),
    (
        "CREATE TABLE scratch_cases_stated (status TEXT, escalation_reason TEXT)",
        "INSERT INTO scratch_cases_stated VALUES ('escalated', 'risk'), ('open', NULL)",
        "status_reason_missing",
    ),
)

# (ddl, rows, family, neighbour) shapes left to a neighbour.
NEIGHBOUR_SCENARIOS = (
    (
        "CREATE TABLE scratch_cases_blank (status TEXT, escalation_reason TEXT)",
        "INSERT INTO scratch_cases_blank VALUES ('', 'risk')",
        "status_reason_missing",
        "blank_status",
    ),
    (
        "CREATE TABLE scratch_cases_padded (status TEXT, escalation_reason TEXT)",
        "INSERT INTO scratch_cases_padded VALUES (' escalated', NULL)",
        "status_reason_missing",
        "padded_status",
    ),
)


class ImplicationFamilyWiringTests(RailoraTestCase):
    def test_implication_families_reach_the_catalogue_in_order(self) -> None:
        assert_families_wired(self, implications.IMPLICATION_FAMILIES, "status_reason_missing")


class ImplicationScenarioTests(ScratchCase):
    def test_warning_implication_scenarios_warn(self) -> None:
        self.expect_scenarios(
            tuple(
                (ddl, rows, family, counts, "warning", False)
                for family, scenarios in WARNING_GROUPS
                for ddl, rows, counts in scenarios
            )
        )

    def test_stated_implications_are_honest(self) -> None:
        for ddl, rows, family in CLEAN_SCENARIOS:
            with self.subTest(family=family, ddl=ddl):
                self.tearDown()
                self.setUp()
                self.clean(ddl, rows, family)

    def test_neighbour_shapes_stay_with_neighbours(self) -> None:
        for ddl, rows, family, neighbour in NEIGHBOUR_SCENARIOS:
            with self.subTest(family=family, neighbour=neighbour):
                self.tearDown()
                self.setUp()
                self.left_to(ddl, rows, family, neighbour)


class ImplicationContractTests(RailoraTestCase):
    """The declared implication tables state each pair once."""

    def test_pair_tables_are_disjoint_and_declared(self) -> None:
        tables = (
            implications.STATUS_REASONS,
            implications.STATUS_EVIDENCE,
            implications.KIND_REQUIREMENTS,
            implications.TRIGGER_LINKS,
            implications.EXPLANATIONS,
        )
        pairs = [pair for table in tables for pair in table]
        self.assertEqual(len(pairs), len(set(pairs)))
        for table in tables:
            for (word, companion), (values, requirement, negate) in table.items():
                with self.subTest(pair=(word, companion)):
                    self.assertTrue(word and companion and values)
                    self.assertIn(requirement, {"present", "absent", "nonblank"})
                    self.assertIsInstance(negate, bool)

    def test_only_group_families_are_errors(self) -> None:
        assert_only_error_family(
            self,
            tuple(
                family
                for family in implications.IMPLICATION_FAMILIES
                if family[0] != "exactly_one_link"
            ),
            "at_least_one_link",
        )
