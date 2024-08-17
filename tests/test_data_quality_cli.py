"""The data-quality command through the CLI: exit status branches."""

from __future__ import annotations

import unittest

from railora_fixtures import ServiceTestCase


class DataQualityCliTests(ServiceTestCase):
    def test_clean_database_answers_zero(self) -> None:
        status, payload = self.run_cli("data-quality")
        self.assertEqual(status, 0)
        self.assertEqual(payload["errors"], 0)
        self.assertEqual(payload["findings"], [])
        self.assertGreater(int(payload["tables_scanned"]), 200)  # type: ignore[arg-type]

    def test_incoherent_database_answers_partial(self) -> None:
        self.corrupt()
        self.store.execute("UPDATE services SET status = '' WHERE code = 'IC1'")
        status, payload = self.run_cli("data-quality")
        self.assertEqual(status, 1)
        self.assertTrue(payload["partial"])
        findings = payload["findings"]
        assert isinstance(findings, list)
        self.assertTrue(any(f["check"] == "blank_status" for f in findings))

    def test_min_severity_flag_reaches_the_report(self) -> None:
        status, payload = self.run_cli("data-quality", "--min-severity", "error")
        self.assertEqual(status, 0)
        self.assertEqual(payload["min_severity"], "error")

    def test_unknown_severity_is_a_usage_error(self) -> None:
        with self.assertRaises(SystemExit) as caught:
            self.run_cli("data-quality", "--min-severity", "fatal")
        self.assertEqual(caught.exception.code, 2)


class DispatchCase(ServiceTestCase):
    """One scratch register judged through the parser.

    Each dispatch suite writes a corruption into a scratch
    register the live-schema scan picks up, then narrows the
    command to one family: partial follows that family's
    severity, the contract a probe author wires an alert to.
    """

    def dispatch(
        self, ddl: str, rows: str, check: str
    ) -> tuple[int, dict[str, object]]:
        self.store.execute(ddl)
        self.store.execute(rows)
        return self.run_cli("data-quality", "--check", check)

    def warns_clean(self, ddl: str, rows: str, check: str) -> None:
        status, payload = self.dispatch(ddl, rows, check)
        self.assertEqual(
            (status, payload["partial"], payload["check"]), (0, False, check)
        )
        self.assertGreaterEqual(int(payload["warnings"]), 1)  # type: ignore[arg-type]

    def answers_partial(self, ddl: str, rows: str, check: str, column: str) -> None:
        status, payload = self.dispatch(ddl, rows, check)
        found = payload["findings"]
        assert isinstance(found, list)
        self.assertEqual((status, payload["partial"]), (1, True))
        self.assertEqual([f["column"] for f in found], [column])

    def dispatch_scenarios(
        self, scenarios: tuple[tuple[str, str, str, str | None], ...]
    ) -> None:
        """Leaf dispatch scenarios stated as a table, judged one by one.

        Each row is a scratch register, its corrupt rows, the
        family narrowed to, and the finding column for an
        error family (none for a warning). A fresh register
        per row keeps the partial verdict the row's own.
        """
        for ddl, rows, check, column in scenarios:
            with self.subTest(check=check):
                self.tearDown()
                self.setUp()
                if column is None:
                    self.warns_clean(ddl, rows, check)
                else:
                    self.answers_partial(ddl, rows, check, column)

    def diagnostics_summary(self, ddl: str, rows: str) -> tuple[int, dict[str, object]]:
        self.store.execute(ddl)
        self.store.execute(rows)
        status, payload = self.run_cli("diagnostics")
        summary = payload["coherence_summary"]
        assert isinstance(summary, dict)
        return status, summary

    def assert_diagnostics(
        self, ddl: str, rows: str, status: int, fields: dict[str, object]
    ) -> None:
        """One scratch bundle's summary fields, stated as a table."""
        actual, summary = self.diagnostics_summary(ddl, rows)
        self.assertEqual(actual, status)
        for field, expected in fields.items():
            self.assertEqual(summary[field], expected, field)

    # Each leaf suite states its dispatch scenarios as a
    # table; the judging test is stated once here, so a
    # new leaf adds rows, not a restated method.
    SCENARIOS: tuple[tuple[str, str, str, str | None], ...] = ()

    def test_leaf_families_dispatch_by_severity(self) -> None:
        self.dispatch_scenarios(self.SCENARIOS)


class ShapeFamilyCliTests(DispatchCase):
    """New shape families through the parser: partial follows severity.

    Each corruption sits in a scratch register the live-schema
    scan picks up; the command must narrow to the named family,
    state its findings, and branch its exit status on whether
    that family is an error or a warning -- the contract a probe
    author wires an alert to.
    """

    SCENARIOS = (
        (
            "CREATE TABLE cli_notes (note TEXT, description TEXT)",
            "INSERT INTO cli_notes VALUES (' ', 'stated')",
            "blank_annotation",
            None,
        ),
        (
            "CREATE TABLE cli_triage (severity TEXT, kind TEXT)",
            "INSERT INTO cli_triage VALUES (' urgent', 'signal')",
            "padded_classification",
            "severity",
        ),
        (
            "CREATE TABLE cli_energy (cumulative_milli_kwh INTEGER)",
            "INSERT INTO cli_energy VALUES (-42)",
            "negative_scaled_measure",
            None,
        ),
    )

    def test_inverted_span_cli_names_the_pair(self) -> None:
        status, payload = self.dispatch(
            "CREATE TABLE cli_spans (from_seq INTEGER, to_seq INTEGER)",
            "INSERT INTO cli_spans VALUES (12, 3)",
            "inverted_span",
        )
        span_column = payload["findings"][0]["column"]  # type: ignore[index]
        self.assertEqual((status, span_column), (1, "from_seq..to_seq"))

    def test_non_positive_id_cli_answers_partial(self) -> None:
        status, payload = self.dispatch(
            "CREATE TABLE cli_links (id INTEGER, entity_id INTEGER)",
            "INSERT INTO cli_links VALUES (1, 0)",
            "non_positive_id",
        )
        id_columns = [f["column"] for f in payload["findings"]]  # type: ignore[union-attr]
        self.assertEqual((status, id_columns), (1, ["entity_id"]))

    def test_diagnostics_cli_states_the_severity_split(self) -> None:
        self.assert_diagnostics(
            "CREATE TABLE cli_bundle_notes (note TEXT, owner TEXT)",
            "INSERT INTO cli_bundle_notes VALUES (' ', ' ')",
            0,
            {
                "error_families_with_findings": 0,
                "warning_families_with_findings": 2,
                "worst_error_family": None,
            },
        )


class EnumAndContactDispatchTests(DispatchCase):
    SCENARIOS = (
        (
            "CREATE TABLE cli_roles (role TEXT, channel TEXT)",
            "INSERT INTO cli_roles VALUES (' driver', 'phone')",
            "padded_enum_spelling",
            "role",
        ),
        (
            "CREATE TABLE cli_members (email TEXT)",
            "INSERT INTO cli_members VALUES ('sam.example.test')",
            "malformed_email",
            None,
        ),
    )

    def test_diagnostics_cli_states_the_worst_warning(self) -> None:
        self.assert_diagnostics(
            "CREATE TABLE cli_warn_notes (note TEXT)",
            "INSERT INTO cli_warn_notes VALUES (' '), (' ')",
            0,
            {
                "worst_warning_family": "blank_annotation",
                "worst_warning_family_issues": 2,
            },
        )


class FormFamilyDispatchTests(DispatchCase):
    """Form families through the parser: partial follows severity."""

    SCENARIOS = (
        (
            "CREATE TABLE cli_flags (refundable INTEGER, step_free INTEGER)",
            "INSERT INTO cli_flags VALUES (3, 1)",
            "invalid_boolean",
            "refundable",
        ),
        (
            "CREATE TABLE cli_patterns (weekdays TEXT)",
            "INSERT INTO cli_patterns VALUES ('0,7')",
            "malformed_weekdays",
            "weekdays",
        ),
        (
            "CREATE TABLE cli_people (assigned_to TEXT)",
            "INSERT INTO cli_people VALUES (' ')",
            "blank_person",
            None,
        ),
    )

    def test_diagnostics_cli_states_the_clean_split(self) -> None:
        status, payload = self.run_cli("diagnostics")
        summary, catalogue = (
            payload["coherence_summary"],
            payload["coherence_catalogue"],
        )
        assert isinstance(summary, dict) and isinstance(catalogue, dict)
        self.assertEqual(status, 0)
        self.assertEqual(summary["clean_error_families"], catalogue["error_families"])
        self.assertEqual(
            summary["clean_warning_families"], catalogue["warning_families"]
        )


class LinkFamilyDispatchTests(DispatchCase):
    """Link families through the parser: partial follows severity."""

    SCENARIOS = (
        (
            "CREATE TABLE cli_links (station_code TEXT, asset_code TEXT)",
            "INSERT INTO cli_links VALUES (' ALP', 'AST-9')",
            "padded_code_reference",
            "station_code",
        ),
        (
            "CREATE TABLE cli_frozen (checksum TEXT)",
            "INSERT INTO cli_frozen VALUES ('not-a-digest')",
            "malformed_checksum",
            None,
        ),
        (
            "CREATE TABLE cli_blank_refs (invoice_reference TEXT)",
            "INSERT INTO cli_blank_refs VALUES (' ')",
            "blank_linked_reference",
            None,
        ),
    )

    def test_diagnostics_cli_states_the_error_issue_share(self) -> None:
        self.assert_diagnostics(
            "CREATE TABLE cli_share (ticket_reference TEXT, note TEXT)",
            "INSERT INTO cli_share VALUES (' TKT-1', ' '), ('TKT-2', ' ')",
            1,
            {"error_issue_share_percent": 33.3},
        )


class DeclaredFamilyDispatchTests(DispatchCase):
    """Declared families through the parser: partial follows severity."""

    SCENARIOS = (
        (
            "CREATE TABLE cli_sub (remedial_status TEXT)",
            "INSERT INTO cli_sub VALUES (' ')",
            "blank_suffixed_status",
            "remedial_status",
        ),
        (
            "CREATE TABLE cli_grades (grade INTEGER)",
            "INSERT INTO cli_grades VALUES (9)",
            "grade_out_of_range",
            None,
        ),
        (
            "CREATE TABLE cli_serials (serial TEXT)",
            "INSERT INTO cli_serials VALUES ('')",
            "blank_serial",
            None,
        ),
    )

    def test_diagnostics_cli_states_the_warning_issue_share(self) -> None:
        self.assert_diagnostics(
            "CREATE TABLE cli_warn_share (ticket_reference TEXT, note TEXT)",
            "INSERT INTO cli_warn_share VALUES (' TKT-1', ' '), ('TKT-2', ' ')",
            1,
            {"warning_issue_share_percent": 66.7},
        )


class BoundsFamilyDispatchTests(DispatchCase):
    """Bounds families through the parser: partial follows severity."""

    SCENARIOS = (
        (
            "CREATE TABLE cli_clock (occurred_min INTEGER)",
            "INSERT INTO cli_clock VALUES (1500)",
            "clock_minute_out_of_range",
            None,
        ),
        (
            "CREATE TABLE cli_signals (aspects INTEGER)",
            "INSERT INTO cli_signals VALUES (9)",
            "signal_aspects_out_of_range",
            None,
        ),
        (
            "CREATE TABLE cli_actors (approved_by TEXT)",
            "INSERT INTO cli_actors VALUES (' marwan')",
            "padded_actor",
            None,
        ),
        (
            "CREATE TABLE cli_areas (area TEXT)",
            "INSERT INTO cli_areas VALUES (' platform')",
            "padded_area",
            "area",
        ),
        (
            "CREATE TABLE cli_verdicts (verdict TEXT)",
            "INSERT INTO cli_verdicts VALUES ('')",
            "blank_verdict",
            None,
        ),
    )

    def test_diagnostics_cli_states_the_dirty_family_share(self) -> None:
        status, summary = self.diagnostics_summary(
            "CREATE TABLE cli_dirty_share (ticket_reference TEXT, note TEXT)",
            "INSERT INTO cli_dirty_share VALUES (' TKT-1', ' ')",
        )
        families = int(summary["families"])  # type: ignore[arg-type]
        self.assertEqual(summary["families_with_findings"], 2)
        self.assertEqual(
            (status, summary["dirty_family_share_percent"]),
            (1, round(200 / families, 1)),
        )


class LimitsFamilyDispatchTests(DispatchCase):
    """Limits families through the parser: partial follows severity."""

    SCENARIOS = (
        (
            "CREATE TABLE cli_speeds (limit_kmh INTEGER)",
            "INSERT INTO cli_speeds VALUES (450)",
            "speed_out_of_range",
            None,
        ),
        (
            "CREATE TABLE cli_feeders (voltage_v INTEGER)",
            "INSERT INTO cli_feeders VALUES (90000)",
            "voltage_out_of_range",
            None,
        ),
        (
            "CREATE TABLE cli_units (gauge_mm INTEGER)",
            "INSERT INTO cli_units VALUES (14350)",
            "gauge_out_of_range",
            None,
        ),
        (
            "CREATE TABLE cli_patterns (headway_min INTEGER)",
            "INSERT INTO cli_patterns VALUES (0)",
            "headway_out_of_range",
            None,
        ),
        (
            "CREATE TABLE cli_routes (step_free_route TEXT)",
            "INSERT INTO cli_routes VALUES (' full')",
            "padded_step_free_route",
            "step_free_route",
        ),
    )

    def test_diagnostics_cli_states_the_clean_family_share(self) -> None:
        status, summary = self.diagnostics_summary(
            "CREATE TABLE cli_clean_share (ticket_reference TEXT, note TEXT)",
            "INSERT INTO cli_clean_share VALUES (' TKT-1', ' ')",
        )
        families = int(summary["families"])  # type: ignore[arg-type]
        self.assertEqual(summary["families_with_findings"], 2)
        self.assertEqual(
            (status, summary["clean_family_share_percent"]),
            (1, round((families - 2) * 100 / families, 1)),
        )


class SpansFamilyDispatchTests(DispatchCase):
    """Span families through the parser: partial follows severity."""

    SCENARIOS = (
        (
            "CREATE TABLE cli_sightings (sight_distance_m INTEGER)",
            "INSERT INTO cli_sightings VALUES (50000)",
            "sight_distance_out_of_range",
            None,
        ),
        (
            "CREATE TABLE cli_flows (trains_per_day INTEGER)",
            "INSERT INTO cli_flows VALUES (2001)",
            "traffic_volume_out_of_range",
            None,
        ),
        (
            "CREATE TABLE cli_cycles (inspection_interval_days INTEGER)",
            "INSERT INTO cli_cycles VALUES (0)",
            "inspection_interval_out_of_range",
            None,
        ),
        (
            "CREATE TABLE cli_bridges (clearance_mm INTEGER)",
            "INSERT INTO cli_bridges VALUES (200)",
            "clearance_out_of_range",
            None,
        ),
        (
            "CREATE TABLE cli_fitments (system TEXT)",
            "INSERT INTO cli_fitments VALUES (' aws')",
            "padded_system",
            "system",
        ),
    )

    def test_diagnostics_cli_states_the_worst_family_share(self) -> None:
        self.assert_diagnostics(
            "CREATE TABLE cli_concentration (ticket_reference TEXT, note TEXT)",
            "INSERT INTO cli_concentration VALUES (' TKT-1', ' '), ('TKT-2', ' ')",
            1,
            {"worst_family_share_percent": 66.7},
        )


class RangesFamilyDispatchTests(DispatchCase):
    """Range families through the parser: partial follows severity."""

    SCENARIOS = (
        (
            "CREATE TABLE cli_chainages (chainage_m INTEGER)",
            "INSERT INTO cli_chainages VALUES (5000000)",
            "chainage_out_of_range",
            None,
        ),
        (
            "CREATE TABLE cli_consists (planned_seats INTEGER)",
            "INSERT INTO cli_consists VALUES (50000)",
            "seat_count_out_of_range",
            None,
        ),
        (
            "CREATE TABLE cli_routes (max_axle_tenths_t INTEGER)",
            "INSERT INTO cli_routes VALUES (5)",
            "axle_load_out_of_range",
            None,
        ),
        (
            "CREATE TABLE cli_buffers (buffer_min INTEGER)",
            "INSERT INTO cli_buffers VALUES (600)",
            "buffer_out_of_range",
            None,
        ),
        (
            "CREATE TABLE cli_heights (vehicle_height_mm INTEGER)",
            "INSERT INTO cli_heights VALUES (390)",
            "height_out_of_range",
            None,
        ),
        (
            "CREATE TABLE cli_conditions (condition_grade TEXT)",
            "INSERT INTO cli_conditions VALUES (' poor')",
            "padded_condition_grade",
            "condition_grade",
        ),
    )

    def test_diagnostics_cli_states_the_worst_severity_shares(self) -> None:
        self.assert_diagnostics(
            "CREATE TABLE cli_queues (ticket_reference TEXT, note TEXT)",
            "INSERT INTO cli_queues VALUES (' TKT-1', ' '), ('TKT-2', ' ')",
            1,
            {
                "worst_error_family_share_percent": 100.0,
                "worst_warning_family_share_percent": 100.0,
            },
        )


class ExtentsFamilyDispatchTests(DispatchCase):
    """Extent families through the parser: partial follows severity."""

    SCENARIOS = (
        (
            "CREATE TABLE cli_decks (width_mm INTEGER)",
            "INSERT INTO cli_decks VALUES (30)",
            "width_out_of_range",
            None,
        ),
        (
            "CREATE TABLE cli_legs (distance_m INTEGER)",
            "INSERT INTO cli_legs VALUES (20000000)",
            "distance_out_of_range",
            None,
        ),
        (
            "CREATE TABLE cli_rules (weekly_cap_min INTEGER)",
            "INSERT INTO cli_rules VALUES (50400)",
            "duty_limit_out_of_range",
            None,
        ),
        (
            "CREATE TABLE cli_agreements (notice_days INTEGER)",
            "INSERT INTO cli_agreements VALUES (731)",
            "day_window_out_of_range",
            None,
        ),
        (
            "CREATE TABLE cli_lineside (side TEXT)",
            "INSERT INTO cli_lineside VALUES (' up')",
            "padded_side",
            "side",
        ),
    )

    def test_diagnostics_cli_states_the_severity_family_shares(self) -> None:
        status, summary = self.diagnostics_summary(
            "CREATE TABLE cli_severity_shares (ticket_reference TEXT, note TEXT)",
            "INSERT INTO cli_severity_shares VALUES (' TKT-1', ' ')",
        )
        families = int(summary["families"])  # type: ignore[arg-type]
        self.assertEqual(status, 1)
        self.assertEqual(
            summary["dirty_error_family_share_percent"], round(100 / families, 1)
        )
        self.assertEqual(
            summary["dirty_warning_family_share_percent"], round(100 / families, 1)
        )


class MagnitudesFamilyDispatchTests(DispatchCase):
    """Magnitude families through the parser: partial follows severity."""

    SCENARIOS = (
        (
            "CREATE TABLE cli_stops (arrival_min INTEGER)",
            "INSERT INTO cli_stops VALUES (28800)",
            "service_minute_out_of_range",
            None,
        ),
        (
            "CREATE TABLE cli_feeders (capacity_kw INTEGER)",
            "INSERT INTO cli_feeders VALUES (0)",
            "power_out_of_range",
            None,
        ),
        (
            "CREATE TABLE cli_wagons (tare_kg INTEGER)",
            "INSERT INTO cli_wagons VALUES (200001)",
            "weight_out_of_range",
            None,
        ),
        (
            "CREATE TABLE cli_shares (share_bp INTEGER)",
            "INSERT INTO cli_shares VALUES (0)",
            "declared_bp_out_of_range",
            None,
        ),
        (
            "CREATE TABLE cli_duties (required_cert TEXT)",
            "INSERT INTO cli_duties VALUES (' traction')",
            "padded_required_cert",
            "required_cert",
        ),
    )

    def test_diagnostics_cli_states_the_catalogue_shares(self) -> None:
        status, summary = self.diagnostics_summary(
            "CREATE TABLE cli_catalogue_shares (ticket_reference TEXT, note TEXT)",
            "INSERT INTO cli_catalogue_shares VALUES (' TKT-1', ' ')",
        )
        self.assertEqual(status, 1)
        self.assertGreater(float(summary["dirty_error_catalogue_share_percent"]), 0.0)  # type: ignore[arg-type]
        self.assertGreater(float(summary["dirty_warning_catalogue_share_percent"]), 0.0)  # type: ignore[arg-type]
        self.assertLess(float(summary["clean_error_catalogue_share_percent"]), 100.0)  # type: ignore[arg-type]


class ReadingsFamilyDispatchTests(DispatchCase):
    """Reading families through the parser: partial follows severity."""

    SCENARIOS = (
        (
            "CREATE TABLE cli_weather (gust_kmh INTEGER)",
            "INSERT INTO cli_weather VALUES (3500)",
            "wind_out_of_range",
            None,
        ),
        (
            "CREATE TABLE cli_temps (temp_tenths_c INTEGER)",
            "INSERT INTO cli_temps VALUES (-601)",
            "temperature_out_of_range",
            None,
        ),
        (
            "CREATE TABLE cli_leaf (adhesion_risk INTEGER)",
            "INSERT INTO cli_leaf VALUES (900)",
            "adhesion_out_of_range",
            None,
        ),
        (
            "CREATE TABLE cli_strips (carbon_tenths_mm INTEGER)",
            "INSERT INTO cli_strips VALUES (1001)",
            "carbon_out_of_range",
            None,
        ),
        (
            "CREATE TABLE cli_shortfalls (mitigation TEXT)",
            "INSERT INTO cli_shortfalls VALUES (' step_up')",
            "padded_mitigation",
            "mitigation",
        ),
    )

    def test_diagnostics_cli_states_the_total_shares(self) -> None:
        self.assert_diagnostics(
            "CREATE TABLE cli_total_shares (ticket_reference TEXT, note TEXT)",
            "INSERT INTO cli_total_shares VALUES (' TKT-1', ' ')",
            1,
            {
                "worst_error_family_total_share_percent": 50.0,
                "worst_warning_family_total_share_percent": 50.0,
            },
        )


class GaugesFamilyDispatchTests(DispatchCase):
    """Gauge families through the parser: partial follows severity."""

    SCENARIOS = (
        (
            "CREATE TABLE cli_gates (entries INTEGER)",
            "INSERT INTO cli_gates VALUES (1000001)",
            "tally_out_of_range",
            None,
        ),
        (
            "CREATE TABLE cli_late (delay_min INTEGER)",
            "INSERT INTO cli_late VALUES (10001)",
            "delay_out_of_range",
            None,
        ),
        (
            "CREATE TABLE cli_buckets (rank INTEGER)",
            "INSERT INTO cli_buckets VALUES (21)",
            "rank_out_of_range",
            None,
        ),
        (
            "CREATE TABLE cli_tunnel_tests (measured_value INTEGER)",
            "INSERT INTO cli_tunnel_tests VALUES (100000001)",
            "measured_value_out_of_range",
            None,
        ),
        (
            "CREATE TABLE cli_weather_plans (trigger_phenomenon TEXT)",
            "INSERT INTO cli_weather_plans VALUES (' fog')",
            "padded_phenomenon",
            "trigger_phenomenon",
        ),
    )

    def test_diagnostics_cli_states_total_and_worst_severity(self) -> None:
        self.assert_diagnostics(
            "CREATE TABLE cli_totals (ticket_reference TEXT, note TEXT)",
            "INSERT INTO cli_totals VALUES (' TKT-1', ' ')",
            1,
            {"total_issues": 2, "worst_family_severity": "warning"},
        )


class CountsFamilyDispatchTests(DispatchCase):
    """Count families through the parser: partial follows severity."""

    SCENARIOS = (
        (
            "CREATE TABLE cli_caps (capacity INTEGER)",
            "INSERT INTO cli_caps VALUES (1000001)",
            "capacity_out_of_range",
            None,
        ),
        (
            "CREATE TABLE cli_surveys (checked_count INTEGER)",
            "INSERT INTO cli_surveys VALUES (0)",
            "survey_count_out_of_range",
            None,
        ),
        (
            "CREATE TABLE cli_freezes (days INTEGER)",
            "INSERT INTO cli_freezes VALUES (91)",
            "freeze_days_out_of_range",
            None,
        ),
        (
            "CREATE TABLE cli_rates (expected_milli_per_km INTEGER)",
            "INSERT INTO cli_rates VALUES (0)",
            "consumption_out_of_range",
            None,
        ),
        (
            "CREATE TABLE cli_drills (scenario TEXT)",
            "INSERT INTO cli_drills VALUES (' fog')",
            "padded_scenario",
            "scenario",
        ),
    )

    def test_diagnostics_cli_states_runner_up_and_margin(self) -> None:
        self.assert_diagnostics(
            "CREATE TABLE cli_margins (ticket_reference TEXT, note TEXT)",
            "INSERT INTO cli_margins VALUES (' TKT-1', ' '), ('TKT-2', ' ')",
            1,
            {
                "second_worst_family": "padded_linked_reference",
                "worst_family_margin_issues": 1,
            },
        )


class AmountsFamilyDispatchTests(DispatchCase):
    """Amount families through the parser: partial follows severity."""

    SCENARIOS = (
        (
            "CREATE TABLE cli_budgets (budget_cents INTEGER)",
            "INSERT INTO cli_budgets VALUES (100000000001)",
            "money_amount_out_of_range",
            None,
        ),
        (
            "CREATE TABLE cli_thresholds (ppm_threshold_min INTEGER)",
            "INSERT INTO cli_thresholds VALUES (0)",
            "minute_ceiling_out_of_range",
            None,
        ),
        (
            "CREATE TABLE cli_tanks (capacity_milli_litres INTEGER)",
            "INSERT INTO cli_tanks VALUES (0)",
            "scaled_amount_out_of_range",
            None,
        ),
        (
            "CREATE TABLE cli_requests (seats_requested INTEGER)",
            "INSERT INTO cli_requests VALUES (1)",
            "minimum_out_of_range",
            None,
        ),
        (
            "CREATE TABLE cli_plans (target_measure TEXT)",
            "INSERT INTO cli_plans VALUES (' ppm')",
            "padded_target_measure",
            "target_measure",
        ),
    )

    def test_diagnostics_cli_states_concentration_shares(self) -> None:
        self.assert_diagnostics(
            "CREATE TABLE cli_concentration (ticket_reference TEXT, note TEXT)",
            "INSERT INTO cli_concentration VALUES (' TKT-1', ' '), ('TKT-2', ' ')",
            1,
            {
                "second_worst_family_share_percent": 33.3,
                "worst_family_margin_share_percent": 33.3,
                "worst_two_families_share_percent": 100.0,
            },
        )


class ResidualsFamilyDispatchTests(DispatchCase):
    """Residual families through the parser: partial follows severity."""

    SCENARIOS = (
        (
            "CREATE TABLE cli_pricing (adjustment_bp INTEGER)",
            "INSERT INTO cli_pricing VALUES (0)",
            "adjustment_bp_out_of_range",
            None,
        ),
        (
            "CREATE TABLE cli_predictions (delay_min INTEGER)",
            "INSERT INTO cli_predictions VALUES (-721)",
            "early_delay_out_of_range",
            None,
        ),
        (
            "CREATE TABLE cli_claims (percent INTEGER)",
            "INSERT INTO cli_claims VALUES (40)",
            "compensation_percent_out_of_range",
            None,
        ),
        (
            "CREATE TABLE cli_packs (services INTEGER, cancelled INTEGER)",
            "INSERT INTO cli_packs VALUES (10, 11)",
            "part_exceeds_whole",
            None,
        ),
        (
            "CREATE TABLE cli_outages (cause TEXT)",
            "INSERT INTO cli_outages VALUES (' fault')",
            "padded_vocabulary_spelling",
            "cause",
        ),
        (
            "CREATE TABLE cli_journeys (origin_code TEXT, destination_code TEXT)",
            "INSERT INTO cli_journeys VALUES ('ALP', 'ALP')",
            "identical_pair_ends",
            "origin_code..destination_code",
        ),
    )

    def test_diagnostics_cli_states_queue_runner_up_shares(self) -> None:
        self.assert_diagnostics(
            "CREATE TABLE cli_queue_margins (ticket_reference TEXT, note TEXT, owner TEXT)",
            "INSERT INTO cli_queue_margins VALUES (' TKT-1', ' ', ' '), "
            "('TKT-2', ' ', 'x'), ('TKT-3', ' ', 'y')",
            1,
            {
                "second_worst_warning_family": "blank_owner",
                "worst_warning_margin_share_percent": 50.0,
                "worst_two_warning_families_share_percent": 100.0,
                "worst_error_margin_share_percent": 100.0,
            },
        )


class ConditionsFamilyDispatchTests(DispatchCase):
    """Conditional families through the parser: partial follows severity."""

    SCENARIOS = (
        (
            "CREATE TABLE cli_defects (status TEXT, closed_on TEXT)",
            "INSERT INTO cli_defects VALUES ('closed', NULL)",
            "status_date_mismatch",
            None,
        ),
        (
            "CREATE TABLE cli_regimes (scope_kind TEXT, scope_code TEXT)",
            "INSERT INTO cli_regimes VALUES ('network', 'ALP')",
            "scope_target_mismatch",
            None,
        ),
        (
            "CREATE TABLE cli_inspections (remedial_status TEXT, remedial_done_on TEXT)",
            "INSERT INTO cli_inspections VALUES ('done', NULL)",
            "remedial_date_mismatch",
            None,
        ),
        (
            "CREATE TABLE cli_facilities (opens_min INTEGER, closes_min INTEGER)",
            "INSERT INTO cli_facilities VALUES (480, NULL)",
            "companion_pair_mismatch",
            None,
        ),
        (
            "CREATE TABLE cli_stops (arrival_min INTEGER, departure_min INTEGER)",
            "INSERT INTO cli_stops VALUES (NULL, NULL)",
            "either_or_missing",
            "arrival_min..departure_min",
        ),
        (
            "CREATE TABLE cli_approvals (status TEXT, approved_by TEXT)",
            "INSERT INTO cli_approvals VALUES ('approved', NULL)",
            "approval_without_approver",
            "status..approved_by",
        ),
    )

    def test_diagnostics_cli_states_third_family_shares(self) -> None:
        self.assert_diagnostics(
            "CREATE TABLE cli_podium (ticket_reference TEXT, note TEXT, owner TEXT)",
            "INSERT INTO cli_podium VALUES (' TKT-1', ' ', ' '), "
            "('TKT-2', ' ', 'x'), ('TKT-3', ' ', 'y')",
            1,
            {
                "third_worst_family": "padded_linked_reference",
                "third_worst_family_share_percent": 20.0,
                "worst_three_families_share_percent": 100.0,
                "third_worst_warning_family": None,
                "worst_three_warning_families_share_percent": 100.0,
            },
        )


class ImplicationsFamilyDispatchTests(DispatchCase):
    """Implication families through the parser: partial follows severity."""

    SCENARIOS = (
        (
            "CREATE TABLE cli_cases (status TEXT, escalation_reason TEXT)",
            "INSERT INTO cli_cases VALUES ('escalated', NULL)",
            "status_reason_missing",
            None,
        ),
        (
            "CREATE TABLE cli_permits (status TEXT, surrendered_on TEXT)",
            "INSERT INTO cli_permits VALUES ('surrendered', NULL)",
            "status_evidence_missing",
            None,
        ),
        (
            "CREATE TABLE cli_structures (kind TEXT, span_m INTEGER)",
            "INSERT INTO cli_structures VALUES ('bridge', NULL)",
            "kind_requirement_missing",
            None,
        ),
        (
            "CREATE TABLE cli_support (trigger_kind TEXT, incident_id INTEGER)",
            "INSERT INTO cli_support VALUES ('incident', NULL)",
            "trigger_link_missing",
            None,
        ),
        (
            "CREATE TABLE cli_tests (result TEXT, findings TEXT)",
            "INSERT INTO cli_tests VALUES ('fail', '')",
            "explanation_missing",
            None,
        ),
        (
            "CREATE TABLE cli_lines (consignment_id INTEGER, flow_id INTEGER, lease_id INTEGER)",
            "INSERT INTO cli_lines VALUES (1, 2, NULL)",
            "exactly_one_link",
            "consignment_id+flow_id+lease_id",
        ),
        (
            "CREATE TABLE cli_actions (hazard_id INTEGER, incident_id INTEGER, review_id INTEGER)",
            "INSERT INTO cli_actions VALUES (NULL, NULL, NULL)",
            "at_least_one_link",
            "hazard_id+incident_id+review_id",
        ),
        (
            "CREATE TABLE cli_hours (opens_min INTEGER, closes_min INTEGER)",
            "INSERT INTO cli_hours VALUES (1080, 480)",
            "inverted_window_minute",
            None,
        ),
        (
            "CREATE TABLE cli_events (reported_on TEXT, closed_on TEXT)",
            "INSERT INTO cli_events VALUES ('2027-02-01', '2027-01-01')",
            "inverted_event_date",
            None,
        ),
        (
            "CREATE TABLE cli_readings (wind_kmh INTEGER, gust_kmh INTEGER)",
            "INSERT INTO cli_readings VALUES (80, 60)",
            "measure_order_inverted",
            None,
        ),
    )

    def test_diagnostics_cli_states_fourth_family_shares(self) -> None:
        self.assert_diagnostics(
            "CREATE TABLE cli_tail (ticket_reference TEXT, note TEXT, owner TEXT, cause TEXT)",
            "INSERT INTO cli_tail VALUES (' TKT-1', ' ', ' ', ' '), "
            "('TKT-2', ' ', 'x', 'fault'), ('TKT-3', ' ', 'y', 'fault')",
            1,
            {
                "fourth_worst_family": "blank_vocabulary_spelling",
                "fourth_worst_family_share_percent": 16.7,
                "worst_four_families_share_percent": 100.0,
                "fourth_worst_warning_family": None,
                "worst_four_warning_families_share_percent": 100.0,
            },
        )


class CorrespondencesFamilyDispatchTests(DispatchCase):
    """Correspondence families through the parser: partial follows severity."""

    SCENARIOS = (
        (
            "CREATE TABLE cli_failures (status TEXT, repaired_min INTEGER)",
            "INSERT INTO cli_failures VALUES ('repaired', NULL)",
            "stated_word_mismatch",
            None,
        ),
        (
            "CREATE TABLE cli_notices (published_by TEXT, published_min INTEGER)",
            "INSERT INTO cli_notices VALUES ('sam', NULL)",
            "companion_presence_mismatch",
            None,
        ),
        (
            "CREATE TABLE cli_feeds (valid INTEGER, status TEXT, problem_count INTEGER)",
            "INSERT INTO cli_feeds VALUES (1, 'draft', 0)",
            "publication_state_mismatch",
            None,
        ),
        (
            "CREATE TABLE cli_sections (kind TEXT, voltage_v INTEGER)",
            "INSERT INTO cli_sections VALUES ('neutral', 25000)",
            "neutral_voltage_mismatch",
            None,
        ),
        (
            "CREATE TABLE cli_sightings (sighting_obstructed INTEGER, crossing_code TEXT)",
            "INSERT INTO cli_sightings VALUES (1, NULL)",
            "sighting_link_missing",
            "sighting_obstructed..crossing_code",
        ),
        (
            "CREATE TABLE cli_vegetation (kind TEXT, vegetation_height_cm INTEGER)",
            "INSERT INTO cli_vegetation VALUES ('fence', 120)",
            "vegetation_measure_mismatch",
            None,
        ),
        (
            "CREATE TABLE cli_turns (leg_kind TEXT, from_station TEXT, to_station TEXT)",
            "INSERT INTO cli_turns VALUES ('turnaround', 'ALP', 'BRK')",
            "turnaround_station_mismatch",
            "leg_kind..from_station..to_station",
        ),
        (
            "CREATE TABLE cli_delays (delay_min INTEGER, reason TEXT)",
            "INSERT INTO cli_delays VALUES (12, 'none')",
            "delay_statement_mismatch",
            None,
        ),
        (
            "CREATE TABLE cli_scores (score INTEGER, defects TEXT)",
            "INSERT INTO cli_scores VALUES (55, '')",
            "shortfall_explanation_missing",
            None,
        ),
        (
            "CREATE TABLE cli_movements (kind TEXT, quantity_kg INTEGER)",
            "INSERT INTO cli_movements VALUES ('delivery', -500)",
            "movement_sign_mismatch",
            "kind..quantity_kg",
        ),
    )

    def test_diagnostics_cli_states_fifth_family_shares(self) -> None:
        self.assert_diagnostics(
            "CREATE TABLE cli_tail_fifth (ticket_reference TEXT, note TEXT, owner TEXT, "
            "cause TEXT, adjustment_bp INTEGER)",
            "INSERT INTO cli_tail_fifth VALUES (' TKT-1', ' ', ' ', ' ', 0), "
            "('TKT-2', ' ', 'x', 'fault', 100), ('TKT-3', ' ', 'y', 'fault', 100)",
            1,
            {
                "fifth_worst_family_issues": 1,
                "fifth_worst_family_share_percent": 14.3,
                "worst_five_families_share_percent": 100.0,
                "fifth_worst_warning_family": None,
                "worst_five_warning_families_share_percent": 100.0,
            },
        )


if __name__ == "__main__":
    unittest.main()
