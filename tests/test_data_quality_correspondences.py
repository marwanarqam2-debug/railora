"""Correspondence families judged on scratch registers.

Each scenario stores the corrupt shape a damaged restore
would hold -- a valid result beside a penalty outcome, a
neutral section stating a supply voltage, a delivery
moving stock out -- then checks the family claiming the
shape and the neighbours it must leave alone. Scenarios
are stated as tables, judged by the shared scratch case.
"""

from __future__ import annotations

from railora_fixtures import RailoraTestCase
from test_data_quality_refs import ScratchCase, assert_families_wired

from railora import data_quality_core as core
from railora import data_quality_correspondences as correspondences

# (severity, family, ((ddl, rows, counts), ...)) per shape,
# stated once for warnings and errors alike.
GROUPS = (
    (
        "warning",
        "stated_word_mismatch",
        (
            (
                (
                    "CREATE TABLE scratch_failures_word (status TEXT, repaired_min INTEGER, "
                    "result TEXT, outcome TEXT)"
                ),
                (
                    "INSERT INTO scratch_failures_word VALUES ('repaired', NULL, 'valid', "
                    "'penalty'), ('open', 600, 'invalid', 'none'), ('repaired', 700, "
                    "'valid', 'none'), ('open', NULL, 'invalid', 'penalty')"
                ),
                {"result..outcome": 2, "status..repaired_min": 2},
            ),
            (
                (
                    "CREATE TABLE scratch_checks_word (result TEXT, defect TEXT, "
                    "condition_grade TEXT, defects TEXT)"
                ),
                (
                    "INSERT INTO scratch_checks_word VALUES ('pass', 'crack', 'good', "
                    "'rust'), ('fail', '', 'poor', ''), ('pass', '', 'good', '')"
                ),
                {"condition_grade..defects": 2, "result..defect": 2},
            ),
        ),
    ),
    (
        "warning",
        "companion_presence_mismatch",
        (
            (
                (
                    "CREATE TABLE scratch_notices_pair (published_by TEXT, "
                    "published_min INTEGER, lease_id INTEGER, rent_period TEXT)"
                ),
                (
                    "INSERT INTO scratch_notices_pair VALUES ('sam', NULL, 4, NULL), "
                    "(NULL, 600, NULL, 'monthly'), ('sam', 700, 4, 'monthly'), "
                    "(NULL, NULL, NULL, NULL)"
                ),
                {"lease_id..rent_period": 2, "published_by..published_min": 2},
            ),
            (
                (
                    "CREATE TABLE scratch_tests_pair (measured_value INTEGER, "
                    "measured_unit TEXT, accurate INTEGER, corrected_min INTEGER)"
                ),
                (
                    "INSERT INTO scratch_tests_pair VALUES (NULL, 'mm', 1, 600), "
                    "(40, '', 0, 700), (40, 'mm', 1, NULL), (NULL, '', 0, NULL)"
                ),
                {"accurate..corrected_min": 1, "measured_value..measured_unit": 2},
            ),
        ),
    ),
    (
        "warning",
        "publication_state_mismatch",
        (
            (
                (
                    "CREATE TABLE scratch_feeds_state (valid INTEGER, status TEXT, "
                    "problem_count INTEGER)"
                ),
                (
                    "INSERT INTO scratch_feeds_state VALUES (1, 'draft', 3), "
                    "(0, 'published', 0), (1, 'published', 0), (0, 'draft', 2)"
                ),
                {"valid..problem_count": 2, "valid..status": 2},
            ),
        ),
    ),
    (
        "warning",
        "neutral_voltage_mismatch",
        (
            (
                "CREATE TABLE scratch_sections_voltage (kind TEXT, voltage_v INTEGER)",
                (
                    "INSERT INTO scratch_sections_voltage VALUES ('neutral', 25000), "
                    "('overhead', 0), ('neutral', 0), ('overhead', 25000)"
                ),
                {"kind..voltage_v": 2},
            ),
        ),
    ),
    (
        "warning",
        "vegetation_measure_mismatch",
        (
            (
                (
                    "CREATE TABLE scratch_lineside_vegetation (kind TEXT, "
                    "vegetation_height_cm INTEGER)"
                ),
                (
                    "INSERT INTO scratch_lineside_vegetation VALUES ('fence', 120), "
                    "('vegetation', 90), ('fence', NULL)"
                ),
                {"kind..vegetation_height_cm": 1},
            ),
        ),
    ),
    (
        "warning",
        "delay_statement_mismatch",
        (
            (
                "CREATE TABLE scratch_running_delay (delay_min INTEGER, reason TEXT, basis TEXT)",
                (
                    "INSERT INTO scratch_running_delay VALUES (12, 'none', 'timetable'), "
                    "(4, 'none', 'actual'), (20, 'crew', 'timetable'), "
                    "(0, 'none', 'timetable')"
                ),
                {"basis..delay_min": 2, "delay_min..reason": 1},
            ),
        ),
    ),
    (
        "warning",
        "shortfall_explanation_missing",
        (
            (
                (
                    "CREATE TABLE scratch_cleaning_score (score INTEGER, defects TEXT, "
                    "accurate INTEGER, discrepancy TEXT)"
                ),
                (
                    "INSERT INTO scratch_cleaning_score VALUES (55, '', 0, ''), "
                    "(70, '', 1, ''), (90, 'noted', 0, 'two seats'), (69, 'grime', 1, '')"
                ),
                {"accurate..discrepancy": 1, "score..defects": 1},
            ),
        ),
    ),
    (
        "error",
        "turnaround_station_mismatch",
        (
            (
                (
                    "CREATE TABLE scratch_legs_turn (leg_kind TEXT, from_station TEXT, "
                    "to_station TEXT)"
                ),
                (
                    "INSERT INTO scratch_legs_turn VALUES ('turnaround', 'ALP', 'BRK'), "
                    "('turnaround', 'ALP', 'ALP'), ('service', 'ALP', 'BRK')"
                ),
                {"leg_kind..from_station..to_station": 1},
            ),
        ),
    ),
    (
        "error",
        "sighting_link_missing",
        (
            (
                (
                    "CREATE TABLE scratch_lineside_sighting (sighting_obstructed INTEGER, "
                    "crossing_code TEXT)"
                ),
                (
                    "INSERT INTO scratch_lineside_sighting VALUES (1, NULL), (1, ' '), "
                    "(1, 'LC1'), (0, NULL)"
                ),
                {"sighting_obstructed..crossing_code": 2},
            ),
        ),
    ),
    (
        "error",
        "movement_sign_mismatch",
        (
            (
                "CREATE TABLE scratch_sand_movement (kind TEXT, quantity_kg INTEGER)",
                (
                    "INSERT INTO scratch_sand_movement VALUES ('delivery', -500), "
                    "('delivery', 0), ('issue', 300), ('issue', 0), "
                    "('delivery', 800), ('issue', -200)"
                ),
                {"kind..quantity_kg": 4},
            ),
        ),
    ),
)

# Shapes left alone, (ddl, rows, family, neighbour):
# honest pairs another register declares differently --
# a restored date kept beside a closed power event, an
# ended lease beside its end date -- stated with no
# neighbour, and shapes a neighbour family claims.
LEFT_ALONE = (
    (
        "CREATE TABLE scratch_power_history (status TEXT, restored_on TEXT)",
        (
            "INSERT INTO scratch_power_history VALUES ('closed', '2027-01-05'), "
            "('restored', '2027-01-06')"
        ),
        "stated_word_mismatch",
        None,
    ),
    (
        "CREATE TABLE scratch_leases_ended (status TEXT, ended_on TEXT)",
        "INSERT INTO scratch_leases_ended VALUES ('active', '2027-02-01'), ('ended', '2027-01-01')",
        "stated_word_mismatch",
        None,
    ),
    (
        "CREATE TABLE scratch_items_done (status TEXT, completed_on TEXT)",
        "INSERT INTO scratch_items_done VALUES ('done', '2027-01-05'), ('open', NULL)",
        "stated_word_mismatch",
        None,
    ),
    (
        "CREATE TABLE scratch_sections_stated (kind TEXT, voltage_v INTEGER, feeder_code TEXT)",
        (
            "INSERT INTO scratch_sections_stated VALUES ('neutral', 0, NULL), "
            "('overhead', 25000, 'F1')"
        ),
        "neutral_voltage_mismatch",
        None,
    ),
    (
        "CREATE TABLE scratch_failures_blank (status TEXT, repaired_min INTEGER)",
        "INSERT INTO scratch_failures_blank VALUES ('', NULL)",
        "stated_word_mismatch",
        "blank_status",
    ),
    (
        "CREATE TABLE scratch_feeds_padded (valid INTEGER, status TEXT, problem_count INTEGER)",
        "INSERT INTO scratch_feeds_padded VALUES (0, ' draft', 2)",
        "publication_state_mismatch",
        "padded_status",
    ),
)


class CorrespondenceFamilyWiringTests(RailoraTestCase):
    def test_correspondence_families_reach_the_catalogue_in_order(self) -> None:
        assert_families_wired(self, correspondences.CORRESPONDENCE_FAMILIES, "stated_word_mismatch")


class CorrespondenceScenarioTests(ScratchCase):
    def test_correspondence_scenarios_follow_their_severity(self) -> None:
        self.expect_scenarios(
            tuple(
                (ddl, rows, family, counts, severity, severity == "error")
                for severity, family, scenarios in GROUPS
                for ddl, rows, counts in scenarios
            )
        )

    def test_honest_and_neighbour_shapes_are_left_alone(self) -> None:
        for ddl, rows, family, neighbour in LEFT_ALONE:
            with self.subTest(family=family, neighbour=neighbour):
                self.tearDown()
                self.setUp()
                if neighbour is None:
                    self.clean(ddl, rows, family)
                else:
                    self.left_to(ddl, rows, family, neighbour)


class CorrespondenceContractTests(RailoraTestCase):
    """The declared correspondence tables state each pair once."""

    def test_pair_tables_are_disjoint_and_declared(self) -> None:
        tables = correspondences.correspondence_tables()
        pairs = [pair for table in tables for pair in table]
        self.assertEqual(len(pairs), len(set(pairs)))
        self.assertEqual(len(tables), len(correspondences.CORRESPONDENCE_FAMILIES))
        for table in tables:
            for (word, companion), predicate in table.items():
                with self.subTest(pair=(word, companion)):
                    self.assertTrue(word and companion and predicate)

    def test_only_sighting_turnaround_and_movement_are_errors(self) -> None:
        severities = {
            name: severity for name, severity, _runner in correspondences.CORRESPONDENCE_FAMILIES
        }
        self.assertEqual(
            {name for name, severity in severities.items() if severity == "error"},
            {
                "sighting_link_missing",
                "turnaround_station_mismatch",
                "movement_sign_mismatch",
            },
        )

    def test_every_claimed_pair_occurs_in_the_live_schema(self) -> None:
        # A pair no register holds both columns of would
        # judge nothing while the catalogue claims it, so
        # each declared pair must occur, turnaround's
        # third column beside its pair.
        schema = core._schema(self.store)
        for table in correspondences.correspondence_tables():
            for word, companion in table:
                with self.subTest(pair=(word, companion)):
                    self.assertTrue(
                        any(word in columns and companion in columns for columns in schema.values())
                    )
        self.assertTrue(
            any(
                {"leg_kind", "from_station", "to_station"} <= set(columns)
                for columns in schema.values()
            )
        )

    def test_leaf_report_is_clean_on_a_stated_register(self) -> None:
        findings = correspondences.report_tables(self.store, core._schema(self.store))
        self.assertEqual(findings, [])
