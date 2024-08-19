"""Implication families judged on scratch registers.

Each scenario stores the corrupt shape a damaged restore
would hold -- an escalated case with no reason, a bridge
with no span, a failed result with no findings -- then
checks the family claiming the shape and the neighbours
it must leave alone. Scenarios are stated as tables,
judged by the shared scratch case.
"""

from __future__ import annotations

from railora_fixtures import RailoraTestCase
from test_data_quality_refs import (
    ScratchCase,
    assert_families_wired,
    assert_only_error_family,
)

from railora import data_quality_implications as implications

# (family, ((ddl, rows, counts), ...)) per shape; severity follows the table.
WARNING_GROUPS = (
    (
        "status_reason_missing",
        (
            (
                (
                    "CREATE TABLE scratch_cases_escalated (status TEXT, escalation_reason TEXT, "
                    "reunited_with TEXT)"
                ),
                (
                    "INSERT INTO scratch_cases_escalated VALUES ('escalated', NULL, NULL), "
                    "('escalated', ' ', NULL), ('escalated', 'risk', NULL), ('open', NULL, NULL), "
                    "('reunited', NULL, '')"
                ),
                {"status..escalation_reason": 2, "status..reunited_with": 1},
            ),
            (
                "CREATE TABLE scratch_dispatches_held (status TEXT, hold_reason TEXT)",
                (
                    "INSERT INTO scratch_dispatches_held VALUES ('held', NULL), ('held', 'crew'), "
                    "('dispatched', NULL)"
                ),
                {"status..hold_reason": 1},
            ),
        ),
    ),
    (
        "status_evidence_missing",
        (
            (
                (
                    "CREATE TABLE scratch_permits_surrendered (status TEXT, surrendered_on TEXT, "
                    "dispatched_min INTEGER)"
                ),
                (
                    "INSERT INTO scratch_permits_surrendered VALUES ('surrendered', NULL, NULL), "
                    "('surrendered', '2027-01-05', NULL), ('active', '2027-01-06', NULL), "
                    "('dispatched', NULL, NULL)"
                ),
                {"status..dispatched_min": 1, "status..surrendered_on": 1},
            ),
            (
                (
                    "CREATE TABLE scratch_charges_invoiced (status TEXT, invoice_reference TEXT, "
                    "confirmed_by TEXT, duration_min INTEGER, found_min INTEGER)"
                ),
                (
                    "INSERT INTO scratch_charges_invoiced VALUES ('invoiced', NULL, NULL, NULL, "
                    "NULL), ('paid', 'INV-1', NULL, NULL, NULL), ('confirmed', NULL, NULL, NULL, "
                    "NULL), ('completed', NULL, NULL, NULL, NULL), ('reunited', NULL, NULL, NULL, "
                    "NULL)"
                ),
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
                (
                    "CREATE TABLE scratch_structures_kind (kind TEXT, height_m INTEGER, span_m "
                    "INTEGER, clearance_mm INTEGER)"
                ),
                (
                    "INSERT INTO scratch_structures_kind VALUES ('retaining_wall', NULL, NULL, "
                    "NULL), ('bridge', NULL, NULL, NULL), ('viaduct', NULL, 40, 6000), "
                    "('tunnel', NULL, NULL, NULL), ('culvert', NULL, NULL, NULL)"
                ),
                {"kind..clearance_mm": 2, "kind..height_m": 1, "kind..span_m": 1},
            ),
            (
                (
                    "CREATE TABLE scratch_watches_kind (kind TEXT, river_level_mm INTEGER, "
                    "threshold_mm INTEGER, feeder_code TEXT)"
                ),
                (
                    "INSERT INTO scratch_watches_kind VALUES ('scour', NULL, 900, NULL), "
                    "('flood', 1200, NULL, NULL), ('neutral', NULL, NULL, ' '), "
                    "('neutral', NULL, NULL, NULL)"
                ),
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
                (
                    "CREATE TABLE scratch_support_trigger (trigger_kind TEXT, incident_id INTEGER, "
                    "spad_id INTEGER)"
                ),
                (
                    "INSERT INTO scratch_support_trigger VALUES ('incident', NULL, NULL), "
                    "('spad', NULL, NULL), ('incident', 4, NULL), ('welfare', NULL, NULL)"
                ),
                {"trigger_kind..incident_id": 1, "trigger_kind..spad_id": 1},
            ),
            (
                "CREATE TABLE scratch_legs_trigger (leg_kind TEXT, depot_code TEXT)",
                (
                    "INSERT INTO scratch_legs_trigger VALUES ('stabling', NULL), "
                    "('maintenance', ' '), ('service', NULL)"
                ),
                {"leg_kind..depot_code": 1},
            ),
        ),
    ),
    (
        "explanation_missing",
        (
            (
                "CREATE TABLE scratch_tests_result (result TEXT, findings TEXT)",
                (
                    "INSERT INTO scratch_tests_result VALUES ('fail', ''), ('fail', 'crack'), "
                    "('pass', ''), ('pass', 'noted')"
                ),
                {"result..findings": 1},
            ),
            (
                "CREATE TABLE scratch_strikes_damage (damage TEXT, description TEXT)",
                (
                    "INSERT INTO scratch_strikes_damage VALUES ('major', NULL), "
                    "('minor', 'scuffed'), ('none', NULL)"
                ),
                {"damage..description": 1},
            ),
        ),
    ),
)

# Honest shapes: history, a stated limit, an unowed
# explanation -- none of these is a breach.
HONEST_SCENARIOS = (
    (
        # A surrender date beside a reinstated permit is
        # history; the implication judges one direction.
        "CREATE TABLE scratch_permits_history (status TEXT, surrendered_on TEXT)",
        (
            "INSERT INTO scratch_permits_history VALUES ('active', '2027-01-05'), "
            "('surrendered', '2027-01-06')"
        ),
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
        self.expect_groups(WARNING_GROUPS, "warning", partial=False)

    def test_stated_implications_are_honest(self) -> None:
        self.expect_clean(HONEST_SCENARIOS)

    def test_neighbour_shapes_stay_with_neighbours(self) -> None:
        self.expect_neighbours(NEIGHBOUR_SCENARIOS)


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


# Group and order shapes: the invoice line naming two
# contracts, the plan stating no threshold, the window
# closing before it opens, the gust calmer than its wind.
ERROR_GROUPS = (
    (
        "exactly_one_link",
        (
            (
                (
                    "CREATE TABLE scratch_lines_billed (consignment_id INTEGER, flow_id INTEGER, "
                    "lease_id INTEGER)"
                ),
                (
                    "INSERT INTO scratch_lines_billed VALUES (NULL, NULL, NULL), (1, 2, NULL), "
                    "(1, NULL, NULL), (NULL, NULL, 3)"
                ),
                {"consignment_id+flow_id+lease_id": 2},
            ),
        ),
    ),
    (
        "at_least_one_link",
        (
            (
                (
                    "CREATE TABLE scratch_actions_answered (hazard_id INTEGER, incident_id "
                    "INTEGER, review_id INTEGER)"
                ),
                (
                    "INSERT INTO scratch_actions_answered VALUES (NULL, NULL, NULL), "
                    "(1, NULL, NULL), (NULL, NULL, 2)"
                ),
                {"hazard_id+incident_id+review_id": 1},
            ),
            (
                (
                    "CREATE TABLE scratch_plans_threshold (adhesion_risk_at_least INTEGER, "
                    "temp_at_least_tenths INTEGER, temp_at_most_tenths INTEGER, "
                    "gust_at_least_kmh INTEGER, precip_at_least_tenths_mm INTEGER, "
                    "speed_cap_kmh INTEGER, extra_minutes_per_leg INTEGER, "
                    "treatment_interval_days INTEGER)"
                ),
                (
                    "INSERT INTO scratch_plans_threshold VALUES (NULL, NULL, NULL, NULL, NULL, "
                    "NULL, NULL, NULL), (80, NULL, NULL, NULL, NULL, 60, NULL, NULL)"
                ),
                {
                    "adhesion_risk_at_least+temp_at_least_tenths+temp_at_most_tenths+"
                    "gust_at_least_kmh+precip_at_least_tenths_mm": 1,
                    "speed_cap_kmh+extra_minutes_per_leg+treatment_interval_days": 1,
                },
            ),
        ),
    ),
)

ORDER_GROUPS = (
    (
        "inverted_window_minute",
        (
            (
                (
                    "CREATE TABLE scratch_facilities_hours (opens_min INTEGER, closes_min INTEGER, "
                    "staffed_from_min INTEGER, staffed_to_min INTEGER)"
                ),
                (
                    "INSERT INTO scratch_facilities_hours VALUES (1080, 480, 360, 360), "
                    "(480, 1080, 360, 1320), (NULL, 1080, NULL, NULL)"
                ),
                {"opens_min..closes_min": 1, "staffed_from_min..staffed_to_min": 1},
            ),
            (
                (
                    "CREATE TABLE scratch_dispatches_window (earliest_min INTEGER, latest_min "
                    "INTEGER, checked_min INTEGER, corrected_min INTEGER, reported_min INTEGER, "
                    "found_min INTEGER, failed_min INTEGER, repaired_min INTEGER, ready_min "
                    "INTEGER, dispatched_min INTEGER)"
                ),
                (
                    "INSERT INTO scratch_dispatches_window VALUES (700, 600, 500, 500, 400, 300, "
                    "200, 100, 900, 800), (600, 700, 500, 510, 300, 400, 100, 200, 800, 900)"
                ),
                {
                    "checked_min..corrected_min": 0,
                    "earliest_min..latest_min": 1,
                    "failed_min..repaired_min": 1,
                    "ready_min..dispatched_min": 1,
                    "reported_min..found_min": 1,
                },
            ),
        ),
    ),
    (
        "inverted_event_date",
        (
            (
                (
                    "CREATE TABLE scratch_defects_closed (reported_on TEXT, closed_on TEXT, "
                    "planned_on TEXT, completed_on TEXT, proposed_on TEXT, decided_on TEXT)"
                ),
                (
                    "INSERT INTO scratch_defects_closed VALUES ('2027-02-01', '2027-01-01', "
                    "'2027-03-01', '2027-03-01', '2027-04-02', '2027-04-01'), "
                    "('2027-01-01', '2027-02-01', '2027-03-01', '2027-03-02', '2027-04-01', "
                    "'2027-04-02')"
                ),
                {"proposed_on..decided_on": 1, "reported_on..closed_on": 1},
            ),
            (
                (
                    "CREATE TABLE scratch_components_event (installed_on TEXT, "
                    "last_inspected_on TEXT, last_renewed_on TEXT, removed_on TEXT, occurred_on "
                    "TEXT, restored_on TEXT, started_on TEXT, detained_on TEXT, arrived_on TEXT, "
                    "released_on TEXT)"
                ),
                (
                    "INSERT INTO scratch_components_event VALUES ('2027-01-10', '2027-01-01', "
                    "'2027-01-02', '2027-01-03', '2027-02-05', '2027-02-01', '2027-02-06', "
                    "'2027-03-05', '2027-03-06', '2027-03-01')"
                ),
                {
                    "arrived_on..released_on": 1,
                    "detained_on..released_on": 1,
                    "installed_on..last_inspected_on": 1,
                    "installed_on..last_renewed_on": 1,
                    "installed_on..removed_on": 1,
                    "occurred_on..restored_on": 1,
                    "started_on..restored_on": 1,
                },
            ),
        ),
    ),
    (
        "measure_order_inverted",
        (
            (
                (
                    "CREATE TABLE scratch_readings_order (wind_kmh INTEGER, gust_kmh INTEGER, "
                    "advance_min_days INTEGER, advance_max_days INTEGER, "
                    "target_right_time_tenths INTEGER, target_ppm_tenths INTEGER)"
                ),
                (
                    "INSERT INTO scratch_readings_order VALUES (80, 60, 30, 7, 950, 900), "
                    "(60, 80, 7, 30, 900, 950), (NULL, 80, NULL, NULL, NULL, NULL)"
                ),
                {
                    "advance_min_days..advance_max_days": 1,
                    "target_right_time_tenths..target_ppm_tenths": 1,
                    "wind_kmh..gust_kmh": 1,
                },
            ),
        ),
    ),
)

ORDER_CLEAN = (
    (
        # A clock window may run past midnight in general;
        # only the declared pairs are judged.
        "CREATE TABLE scratch_windows_undeclared (start_min INTEGER, end_min INTEGER)",
        "INSERT INTO scratch_windows_undeclared VALUES (1380, 120)",
        "inverted_window_minute",
    ),
    (
        "CREATE TABLE scratch_events_same_day (reported_on TEXT, closed_on TEXT)",
        (
            "INSERT INTO scratch_events_same_day VALUES ('2027-01-05', '2027-01-05'), "
            "('2027-01-05', NULL)"
        ),
        "inverted_event_date",
    ),
    (
        (
            "CREATE TABLE scratch_lines_stated (consignment_id INTEGER, flow_id INTEGER, "
            "lease_id INTEGER)"
        ),
        "INSERT INTO scratch_lines_stated VALUES (1, NULL, NULL), (NULL, 2, NULL)",
        "exactly_one_link",
    ),
)


class ImplicationGroupScenarioTests(ScratchCase):
    def test_error_group_scenarios_answer_partial(self) -> None:
        self.expect_groups(ERROR_GROUPS, "error", partial=True)

    def test_order_scenarios_warn(self) -> None:
        # A zero count states a pair judged and clean --
        # the same-minute correction -- beside its breaches.
        for family, scenarios in ORDER_GROUPS:
            for ddl, rows, counts in scenarios:
                with self.subTest(family=family, ddl=ddl):
                    self.tearDown()
                    self.setUp()
                    stated = {column: count for column, count in counts.items() if count}
                    self.expect(ddl, rows, family, stated, "warning", partial=False)

    def test_stated_groups_and_orders_are_honest(self) -> None:
        for ddl, rows, family in ORDER_CLEAN:
            with self.subTest(family=family, ddl=ddl):
                self.tearDown()
                self.setUp()
                self.clean(ddl, rows, family)

    def test_group_and_order_tables_are_disjoint(self) -> None:
        groups = (*implications.EXACTLY_ONE_GROUPS, *implications.AT_LEAST_ONE_GROUPS)
        self.assertEqual(len(groups), len(set(groups)))
        pairs = (
            *implications.STRICT_WINDOWS,
            *implications.ORDERED_WINDOWS,
            *implications.EVENT_DATE_PAIRS,
            *implications.MEASURE_ORDER_PAIRS,
        )
        self.assertEqual(len(pairs), len(set(pairs)))
        for start, end in pairs:
            self.assertNotEqual(start, end)
