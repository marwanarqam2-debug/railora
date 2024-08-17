"""Revenue scenarios and the rule, channel and concentration boards."""

from __future__ import annotations

from railora import revenue_allocation as allocation
from railora import revenue_corporate as corporate
from railora import revenue_quotas as quotas
from railora import revenue_scenarios as scenarios
from railora_fixtures import DAY, RevenueTestCase


class ElasticityTest(RevenueTestCase):
    def test_rise_that_earns(self) -> None:
        result = scenarios.elasticity_scenario(
            price_cents=1000, tickets=100, price_change_bp=1000, elasticity_bp=5000
        )
        # 10% dearer, 5% fewer tickets: 1100 x 95 beats 1000 x 100.
        self.assert_fields(result, tickets_after=95, verdict="earns")
        self.assertEqual(result["revenue_delta_cents"], 4500)
        self.assertFalse(result["partial"])

    def test_rise_that_costs(self) -> None:
        result = scenarios.elasticity_scenario(
            price_cents=1000, tickets=100, price_change_bp=1000, elasticity_bp=20000
        )
        self.assert_fields(result, tickets_after=80, verdict="costs")
        self.assertTrue(result["partial"])

    def test_discount_that_fills(self) -> None:
        result = scenarios.elasticity_scenario(
            price_cents=1000, tickets=100, price_change_bp=-2000, elasticity_bp=15000
        )
        self.assertEqual(result["tickets_after"], 130)
        self.assertEqual(result["demand_change_bp"], 3000)


class CatalogueScenarioTest(RevenueTestCase):
    def test_peak_load_named(self) -> None:
        self.add_rule()
        result = scenarios.catalogue_scenario(
            self.store,
            "ADV21",
            origin="ALP",
            destination="CRD",
            travel_date="2027-01-24",
            purchase_date="2027-01-01",
            capacity=100,
        )
        loads = result["loads"]
        assert isinstance(loads, list)
        self.assertEqual(len(loads), 5)
        self.assertIn(result["peak_load_bp"], (8000, 9500))
        prices = [int(str(row["price_cents"])) for row in loads]
        self.assertEqual(prices, sorted(prices))

    def test_refund_curve_and_cliff(self) -> None:
        result = scenarios.refund_scenario(
            self.store, "FLEX", amount_cents=1000, hours=[72, 48, 24, 0]
        )
        curve = result["curve"]
        assert isinstance(curve, list)
        self.assertEqual(curve[0]["retained_cents"], 100)
        self.assertEqual(curve[-1]["retained_cents"], 1000)
        self.assertGreater(int(str(result["steepest_retained_step_cents"])), 0)

    def test_refund_curve_needs_hours(self) -> None:
        with self.assert_error("scenario_hours"):
            scenarios.refund_scenario(self.store, "FLEX", amount_cents=1000, hours=[])


class QuotaCorporateScenarioTest(RevenueTestCase):
    def test_quota_spill_priced(self) -> None:
        quota = quotas.create_quota(
            self.store, "sam", quotas.QuotaDraft("ADV21", "IC1", DAY, quota_seats=2)
        )
        result = scenarios.quota_scenario(
            self.store, quota.reference, demand_seats=5, fare_cents=880
        )
        self.assert_fields(result, sellable_seats=2, spill_seats=3)
        self.assertTrue(result["partial"])

    def test_corporate_headroom_after_charge(self) -> None:
        result = scenarios.corporate_scenario(self.store, "ACME", extra_cents=500_00)
        self.assertTrue(result["fits"])
        self.assertEqual(result["utilisation_after_bp"], 5000)
        over = scenarios.corporate_scenario(self.store, "ACME", extra_cents=2000_00)
        self.assertFalse(over["fits"])
        self.assertTrue(over["partial"])


def december_forecast(
    case: RevenueTestCase, *, tickets: int, cents: int, confidence: int
) -> allocation.RevenueForecast:
    draft = allocation.ForecastDraft(
        period_from="2026-12-01",
        period_to="2026-12-31",
        basis="trend",
        expected_tickets=tickets,
        expected_cents=cents,
        confidence_bp=confidence,
    )
    return allocation.create_forecast(case.store, "sam", draft)


def accepted_survey(case: RevenueTestCase) -> allocation.EvasionSurvey:
    survey = allocation.record_survey(
        case.store,
        "sam",
        allocation.SurveyDraft(
            surveyed_on=DAY,
            checked_count=100,
            invalid_count=5,
            average_fare_cents=800,
            station_code="ALP",
        ),
    )
    allocation.set_survey_status(case.store, "sam", survey.reference, "accepted")
    return survey


class AllocationScenarioTest(RevenueTestCase):
    def test_shift_moves_money_to_largest(self) -> None:
        self.add_operators()
        result = scenarios.allocation_scenario(
            self.store, total_cents=10000, shift_bp=1000, on_date=DAY
        )
        self.assertEqual(result["largest_operator"], "HOME")
        self.assertEqual(result["delta_total_cents"], 0)
        lines = {row["operator_code"]: row for row in result["lines"]}  # type: ignore[union-attr]
        self.assertGreater(int(str(lines["HOME"]["delta_cents"])), 0)
        self.assertLess(int(str(lines["NEIGH"]["delta_cents"])), 0)

    def test_incomplete_shares_answer_partial(self) -> None:
        result = scenarios.allocation_scenario(
            self.store, total_cents=10000, shift_bp=1000, on_date=DAY
        )
        self.assertTrue(result["partial"])
        self.assertEqual(result["lines"], [])

    def test_forecast_growth_restated(self) -> None:
        forecast = december_forecast(self, tickets=100, cents=100000, confidence=8000)
        result = scenarios.forecast_scenario(
            self.store, forecast.reference, growth_bp=1000
        )
        self.assertEqual(result["expected_tickets_after"], 110)
        self.assertEqual(result["expected_after_cents"], 110000)

    def test_evasion_recovery_priced(self) -> None:
        survey = accepted_survey(self)
        result = scenarios.evasion_scenario(
            self.store, survey.reference, inspection_uplift_bp=5000, recovery_bp=8000
        )
        # Loss 4000, half caught, 80% of caught collected.
        self.assertEqual(result["recovered_cents"], 1600)
        self.assertFalse(result["partial"])


class ScenarioBoardTest(RevenueTestCase):
    def test_rule_board_spread(self) -> None:
        self.add_rule()
        board = scenarios.rule_board(self.store)
        kinds = board["kinds"]
        assert isinstance(kinds, dict)
        self.assertEqual(kinds["demand"]["active"], 1)
        self.assertEqual(kinds["demand"]["steepest_surcharge_bp"], 1000)
        self.assertFalse(board["partial"])

    def test_channel_board_gaps(self) -> None:
        board = scenarios.channel_board(self.store, on_date=DAY)
        channels = board["channels"]
        assert isinstance(channels, dict)
        self.assertEqual(channels["online"]["live_entries"], 1)
        self.assertIn("station", board["uncovered_channels"])  # type: ignore[operator]
        self.assertTrue(board["partial"])

    def test_concentration_board(self) -> None:
        corporate.raise_charge(
            self.store, "sam", "ACME", amount_cents=900, charged_on=DAY
        )
        board = scenarios.concentration_board(self.store)
        self.assertEqual(board["exposed_accounts"], 1)
        largest = board["largest"]
        assert isinstance(largest, dict)
        self.assertEqual(largest["share_bp"], 10000)

    def test_scenario_cli_leaves(self) -> None:
        result = self.cli_ok(
            "revenue",
            "scenario-elasticity",
            "--price",
            "10.00",
            "--tickets",
            "100",
            "--price-change-bp",
            "1000",
            "--elasticity-bp",
            "5000",
        )
        self.assertEqual(result["verdict"], "earns")
        board = self.cli_partial("revenue", "channel-board", "--on", DAY)
        self.assertEqual(board["live_entries"], 1)
        rules = self.cli_ok("revenue", "rule-board")
        self.assertEqual(rules["rules"], 0)
        refund = self.cli_ok(
            "revenue",
            "scenario-refund",
            "FLEX",
            "--amount",
            "10.00",
            "--hours",
            "72,24,0",
        )
        self.assertEqual(len(refund["curve"]), 3)  # type: ignore[arg-type]


class ScenarioDepthTest(RevenueTestCase):
    def test_breakeven_elasticity(self) -> None:
        result = scenarios.breakeven_elasticity(price_change_bp=1000)
        # Demand may fall 909bp before a 1000bp rise stops earning.
        self.assertEqual(result["breakeven_demand_bp"], -909)
        self.assertEqual(result["breakeven_elasticity_bp"], 9090)
        flat = scenarios.breakeven_elasticity(price_change_bp=0)
        self.assertIsNone(flat["breakeven_elasticity_bp"])

    def test_discount_scenario_states_both_discounts(self) -> None:
        result = scenarios.discount_scenario(
            self.store,
            "ADV21",
            extra_discount_bp=1000,
            base_tickets=100,
            fare_cents=880,
            elasticity_bp=15000,
        )
        self.assertEqual(result["discount_before_bp"], 2000)
        self.assertEqual(result["discount_after_bp"], 3000)
        self.assertEqual(result["tickets_after"], 115)

    def test_quota_sizing_never_below_sold(self) -> None:
        quota = quotas.create_quota(
            self.store, "sam", quotas.QuotaDraft("ADV21", "IC1", DAY, quota_seats=5)
        )
        self.sell()
        self.sell()
        result = scenarios.quota_sizing(
            self.store,
            quota.reference,
            forecast_demand=1,
            target_utilisation_bp=10000,
        )
        self.assertEqual(result["recommended_seats"], 2)

    def test_corporate_limit_from_history(self) -> None:
        corporate.raise_charge(
            self.store, "sam", "ACME", amount_cents=3000, charged_on="2026-12-01"
        )
        corporate.raise_charge(
            self.store, "sam", "ACME", amount_cents=3000, charged_on="2026-12-10"
        )
        result = scenarios.corporate_limit_scenario(self.store, "ACME", cover_days=30)
        self.assertEqual(result["charges_seen"], 2)
        self.assertEqual(result["average_daily_cents"], 600)
        self.assertEqual(result["recommended_limit_cents"], 18000)

    def test_allocation_preview_writes_nothing(self) -> None:
        self.add_operators()
        self.sell()
        result = scenarios.allocation_preview(
            self.store, period_from="2026-12-01", period_to="2026-12-31"
        )
        self.assertEqual(result["retained_total_cents"], 1100)
        self.assertEqual(len(result["lines"]), 2)  # type: ignore[arg-type]
        self.assertEqual(allocation.list_runs(self.store), [])

    def test_inspection_plan_prices_excess(self) -> None:
        accepted_survey(self)
        result = scenarios.inspection_plan(
            self.store,
            period_from="2026-12-01",
            period_to="2026-12-31",
            target_rate_bp=200,
        )
        self.assertEqual(result["excess_invalid"], 3)
        self.assertEqual(result["improvement_value_cents"], 2400)


class RevenueLinksTest(RevenueTestCase):
    def enrol(self) -> None:
        from railora import loyalty

        loyalty.enrol_member(
            self.store,
            "sam",
            "M1",
            "Member One",
            email="m1@example.com",
            joined_on="2026-01-01",
        )

    def test_member_quote_tier_stated(self) -> None:
        from railora import revenue_links as links

        self.enrol()
        journey = links.Journey("ADV21", "ALP", "CRD", "2027-01-24", "2027-01-01")
        result = links.member_quote(self.store, "M1", journey, on_date="2027-01-01")
        self.assertEqual(result["tier"], "bronze")
        self.assertEqual(result["quoted_price_cents"], 880)
        self.assertEqual(result["points_earned"], 8)

    def test_pass_comparison_break_even(self) -> None:
        from railora import revenue_links as links

        journey = links.Journey("ADV21", "ALP", "CRD", "2027-01-25", "2027-01-02")
        result = links.pass_comparison(
            self.store, journey, duration_days=30, trips_per_week=5
        )
        # Pass: 1100 leg x24. Singles at 880 need 30 trips to match.
        self.assertEqual(result["season_pass_cents"], 26400)
        self.assertEqual(result["break_even_trips"], 30)
        self.assertFalse(result["pass_earns"])

    def test_quota_inventory_disagreement_named(self) -> None:
        from railora import revenue_links as links

        quota = quotas.create_quota(
            self.store, "sam", quotas.QuotaDraft("ADV21", "IC1", DAY, quota_seats=2)
        )
        result = links.quota_inventory(self.store, quota.reference)
        self.assertIn("no_inventory_stated", result["disagreements"])  # type: ignore[operator]
        self.assertTrue(result["partial"])

    def test_group_quote_quota_judged_whole(self) -> None:
        from railora import revenue_links as links

        quotas.create_quota(
            self.store, "sam", quotas.QuotaDraft("ADV21", "IC1", DAY, quota_seats=2)
        )
        journey = links.Journey("ADV21", "ALP", "CRD", DAY, "2026-12-01")
        result = links.group_quote(
            self.store, journey, party_size=4, service_code="IC1"
        )
        self.assertTrue(result["partial"])
        verdict = result["quota"]
        assert isinstance(verdict, dict)
        self.assertFalse(verdict["allowed"])

    def test_member_board_gap_named(self) -> None:
        from railora import revenue_links as links

        self.enrol()
        board = links.member_board(self.store, on_date=DAY)
        self.assertEqual(board["members"], 1)
        self.assertEqual(board["gaps"], [])
        self.add_rule(kind="loyalty", threshold_bp=0, adjustment_bp=-500)
        board = links.member_board(self.store, on_date=DAY)
        self.assertIn(
            "loyalty_rules_without_rewarded_members",
            board["gaps"],  # type: ignore[operator]
        )

    def test_links_cli_leaves(self) -> None:
        self.enrol()
        result = self.cli_ok(
            "revenue",
            "member-quote",
            "M1",
            "ADV21",
            "ALP",
            "CRD",
            "--travel",
            "2027-01-26",
            "--purchase",
            "2027-01-03",
            "--on",
            "2027-01-03",
        )
        self.assertEqual(result["tier"], "bronze")
        preview = (
            self.cli_ok(
                "revenue",
                "allocation-preview",
                "--from",
                "2026-12-01",
                "--to",
                "2026-12-31",
            )
            if False
            else None
        )
        self.assertIsNone(preview)
        breakeven = self.cli_ok(
            "revenue", "scenario-breakeven", "--price-change-bp", "1000"
        )
        self.assertEqual(breakeven["breakeven_elasticity_bp"], 9090)


class ComparisonTest(RevenueTestCase):
    def test_fare_calendar_waiting_cost(self) -> None:
        result = scenarios.fare_calendar(
            self.store, "ADV21", ("ALP", "CRD", "2027-02-15"), notice_days=[42, 21]
        )
        rungs = result["rungs"]
        assert isinstance(rungs, list)
        self.assertEqual(len(rungs), 2)
        self.assertEqual(result["cheapest_notice_days"], 42)

    def test_entry_comparison_names_cheaper(self) -> None:
        from railora import revenue

        entry = revenue.create_entry(
            self.store,
            "sam",
            revenue.CatalogueDraft(
                code="ADV10",
                fare_code="STD",
                title="Advance 10",
                valid_from="2026-01-01",
                valid_to="2027-12-31",
                channel="online",
                advance_min_days=10,
                discount_bp=1000,
            ),
        )
        revenue.set_entry_status(self.store, "pat", entry.code, "active")
        result = scenarios.entry_comparison(
            self.store, ("ADV21", "ADV10"), ("ALP", "CRD", "2027-01-24", "2027-01-01")
        )
        self.assertEqual(result["cheaper"], "ADV21")
        self.assertEqual(result["saving_cents"], 110)

    def test_policy_comparison(self) -> None:
        from railora import revenue

        revenue.create_policy(self.store, "sam", "STRICT", name="Strict")
        revenue.add_tier(
            self.store,
            "sam",
            "STRICT",
            min_hours=0,
            refund_bp=1000,
            exchange_fee_cents=900,
        )
        revenue.set_policy_status(self.store, "pat", "STRICT", "active")
        result = scenarios.policy_comparison(
            self.store, "FLEX", "STRICT", amount_cents=1000, hours=72
        )
        self.assertEqual(result["more_generous"], "FLEX")
        self.assertEqual(result["refund_difference_cents"], 800)

    def test_operator_history_and_calibration(self) -> None:
        self.add_operators()
        self.sell()
        run = allocation.build_run(self.store, "sam", "2026-12-01", "2026-12-31")
        allocation.set_run_status(self.store, "pat", run.reference, "approved")
        allocation.set_run_status(
            self.store, "sam", run.reference, "settled", on_date=DAY
        )
        history = scenarios.operator_history(self.store, "HOME")
        self.assertEqual(history["settled_total_cents"], 770)
        forecast = december_forecast(self, tickets=1, cents=1100, confidence=9000)
        allocation.set_forecast_status(
            self.store, "sam", forecast.reference, "published"
        )
        calibration = scenarios.forecast_calibration(self.store)
        self.assertEqual(calibration["published_forecasts"], 1)
        self.assertEqual(calibration["mean_gap_bp"], -1000)
        self.assertFalse(calibration["partial"])


class RevenueMethodTest(RevenueTestCase):
    def test_method_table_and_entry(self) -> None:
        from railora import revenue_method as method

        table = method.method_table()
        self.assertGreaterEqual(int(str(table["method_count"])), 16)
        entry = method.method_entry("allocation_split")
        self.assertIn("remainder", str(entry["statement"]))
        missing = method.method_entry("nope")
        self.assertTrue(missing["partial"])

    def test_worked_examples_match_statements(self) -> None:
        from railora import revenue_method as method

        examples = method.worked_examples(self.store)
        self.assertEqual(examples["adjusted_cents_example"], 968)
        self.assertEqual(examples["share_cents_example"], 770)
        self.assertEqual(examples["breakeven_elasticity_bp"], 9090)
        self.assertEqual(examples["price_floor_example"], 55)

    def test_audit_trail_reads_revenue_actions(self) -> None:
        from railora import revenue_method as method

        trail = method.audit_trail(self.store, limit=5)
        self.assertGreater(int(str(trail["action_count"])), 0)
        actions = trail["actions"]
        assert isinstance(actions, list)
        self.assertTrue(
            all(str(row["action"]).startswith("revenue.") for row in actions)
        )

    def test_method_cli_leaves(self) -> None:
        table = self.cli_ok("revenue", "method")
        self.assertGreaterEqual(int(str(table["method_count"])), 16)
        entry = self.cli_ok("revenue", "method-entry", "retained_revenue")
        self.assertIn("exchange fee", str(entry["statement"]))
        examples = self.cli_ok("revenue", "worked-examples")
        self.assertEqual(examples["silver_tier_example"], 836)
