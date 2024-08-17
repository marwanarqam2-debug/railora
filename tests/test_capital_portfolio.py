"""Portfolio judgement: bundles, concentration, scenarios, access."""

from __future__ import annotations

from railora import capital_delivery as delivery
from railora import capital_portfolio as portfolio
from railora_fixtures import DAY, CapitalTestCase


class BundleBoardTest(CapitalTestCase):
    def test_shared_section_and_year_bundle_with_saving(self) -> None:
        self.second_section_asset()
        first = self.candidate("RAIL1")
        second = self.candidate("RAIL2", estimated_cost_cents=50_000_00)
        board = portfolio.bundle_board(self.store, on_date=DAY)
        self.assertEqual(board["live_candidates"], 2)
        self.assertEqual(board["bundled_candidates"], 2)
        self.assertEqual(board["unbundled_candidates"], 0)
        bundle = board["bundles"][0]  # type: ignore[index]
        self.assertEqual(bundle["section"], "ALP-BRK")
        self.assertEqual(bundle["target_year"], 2027)
        self.assertEqual(
            sorted(bundle["candidates"]), sorted([first.reference, second.reference])
        )
        self.assertEqual(bundle["combined_estimate_cents"], 150_000_00)
        # Eight percent of the smaller estimate is the shared access saving.
        self.assertEqual(bundle["shared_access_saving_cents"], 4_000_00)
        self.assertEqual(bundle["bundled_cost_cents"], 146_000_00)
        self.assertEqual(board["total_saving_cents"], 4_000_00)
        self.assertFalse(board["partial"])

    def test_station_asset_and_lone_candidate_stay_unbundled(self) -> None:
        self.candidate("PTS1")
        self.candidate("RAIL1")
        board = portfolio.bundle_board(self.store, on_date=DAY)
        self.assertEqual(board["bundles"], [])
        self.assertEqual(board["unbundled_candidates"], 2)
        self.assertEqual(board["total_saving_cents"], 0)
        self.assertTrue(board["partial"])

    def test_different_target_years_do_not_bundle(self) -> None:
        self.second_section_asset()
        self.candidate("RAIL1", target_year=2027)
        self.candidate("RAIL2", target_year=2028)
        board = portfolio.bundle_board(self.store, on_date=DAY)
        self.assertEqual(board["bundles"], [])
        self.assertEqual(board["unbundled_candidates"], 2)


class ConcentrationBoardTest(CapitalTestCase):
    def test_single_candidate_is_the_whole_portfolio(self) -> None:
        candidate = self.candidate("RAIL1")
        board = portfolio.concentration_board(self.store, on_date=DAY)
        self.assertEqual(board["live_candidates"], 1)
        self.assertEqual(board["live_estimate_cents"], 100_000_00)
        self.assertEqual(board["largest_candidate"], candidate.reference)
        self.assertEqual(board["largest_asset"], "RAIL1")
        self.assertEqual(board["largest_share_bp"], 10000)
        self.assertEqual(board["herfindahl"], 10000)
        self.assertTrue(board["partial"])

    def test_shares_split_by_reason_and_year(self) -> None:
        self.candidate("RAIL1", estimated_cost_cents=75_000_00)
        self.candidate(
            "PTS1",
            reason="condition",
            estimated_cost_cents=25_000_00,
            target_year=2028,
        )
        board = portfolio.concentration_board(self.store, on_date=DAY)
        self.assertEqual(board["largest_share_bp"], 7500)
        reasons = {row["reason"]: row["share_bp"] for row in board["by_reason"]}  # type: ignore[attr-defined]
        self.assertEqual(reasons, {"life_expired": 7500, "condition": 2500})
        years = {row["target_year"]: row["share_bp"] for row in board["by_target_year"]}  # type: ignore[attr-defined]
        self.assertEqual(years, {"2027": 7500, "2028": 2500})
        self.assertEqual(board["herfindahl"], 6250)

    def test_empty_portfolio_reports_zeroes(self) -> None:
        board = portfolio.concentration_board(self.store, on_date=DAY)
        self.assertEqual(board["live_candidates"], 0)
        self.assertIsNone(board["largest_candidate"])
        self.assertEqual(board["herfindahl"], 0)
        self.assertFalse(board["partial"])


class ScenarioPlanTest(CapitalTestCase):
    def test_full_scale_funds_the_approved_candidate(self) -> None:
        candidate = self.approved_candidate()
        plan = portfolio.scenario_plan(self.store, "CP27", on_date=DAY)
        self.assertEqual(plan["scale_bp"], 10000)
        self.assertEqual(plan["funded_in_scenario"], 1)
        self.assertEqual(plan["deferred_by_scenario"], 0)
        row = plan["candidates"][0]  # type: ignore[index]
        self.assertEqual(row["candidate"], candidate.reference)
        self.assertTrue(row["funded_in_scenario"])
        self.assertEqual(row["shortfall_cents"], 0)
        self.assertFalse(plan["partial"])

    def test_zero_scale_defers_everything_with_shortfall(self) -> None:
        self.approved_candidate()
        plan = portfolio.scenario_plan(self.store, "CP27", on_date=DAY, scale_bp=0)
        self.assertEqual(plan["funded_in_scenario"], 0)
        self.assertEqual(plan["deferred_by_scenario"], 1)
        self.assertEqual(plan["total_shortfall_cents"], 100_000_00)
        self.assertTrue(plan["partial"])

    def test_scale_out_of_range_refused(self) -> None:
        with self.assert_error("validation_error"):
            portfolio.scenario_plan(self.store, "CP27", on_date=DAY, scale_bp=20001)
        with self.assert_error("validation_error"):
            portfolio.scenario_plan(self.store, "CP27", on_date=DAY, scale_bp=-1)

    def test_scenario_writes_nothing(self) -> None:
        self.approved_candidate()
        before = self.store.audit_entries(limit=10000)
        portfolio.scenario_plan(self.store, "CP27", on_date=DAY, scale_bp=5000)
        self.assertEqual(self.store.audit_entries(limit=10000), before)


class AccessBoardTest(CapitalTestCase):
    def test_approved_without_access_waits(self) -> None:
        self.approved_candidate()
        board = portfolio.access_board(self.store, on_date=DAY)
        self.assertEqual(board["approved_waiting_for_access_cents"], 100_000_00)
        row = board["years"][0]  # type: ignore[index]
        self.assertEqual(row["target_year"], 2027)
        self.assertEqual(row["access_missing"], 1)
        self.assertEqual(row["access_percent"], 0)
        self.assertTrue(board["partial"])

    def test_confirmed_link_clears_the_wait(self) -> None:
        candidate = self.approved_candidate()
        possession = self.propose_possession(day="2027-03-01")
        link = self.link(candidate, possession.id)
        delivery.set_link_status(self.store, "sam", link.reference, "confirmed")
        board = portfolio.access_board(self.store, on_date=DAY)
        self.assertEqual(board["approved_waiting_for_access_cents"], 0)
        row = board["years"][0]  # type: ignore[index]
        self.assertEqual(row["access_confirmed"], 1)
        self.assertEqual(row["access_percent"], 100)
        self.assertFalse(board["partial"])

    def test_planned_link_is_named_separately(self) -> None:
        candidate = self.approved_candidate()
        possession = self.propose_possession(day="2027-03-01")
        self.link(candidate, possession.id)
        board = portfolio.access_board(self.store, on_date=DAY)
        row = board["years"][0]  # type: ignore[index]
        self.assertEqual(row["access_planned_only"], 1)
        self.assertEqual(row["access_missing"], 0)
        self.assertTrue(board["partial"])


class PortfolioCliTest(CapitalTestCase):
    def test_portfolio_leaves_answer(self) -> None:
        self.approved_candidate()
        bundles = self.cli_partial("capital", "bundles", "--on", DAY)
        self.assertEqual(bundles["unbundled_candidates"], 1)
        concentration = self.cli_partial("capital", "concentration", "--on", DAY)
        self.assertEqual(concentration["largest_share_bp"], 10000)
        access = self.cli_partial("capital", "access", "--on", DAY)
        self.assertEqual(access["approved_waiting_for_access_cents"], 100_000_00)
        scenario = self.cli_ok(
            "capital", "scenario", "CP27", "--on", DAY, "--scale-bp", "5000"
        )
        self.assertEqual(scenario["scale_bp"], 5000)
        self.assertEqual(scenario["funded_in_scenario"], 1)


class PortfolioEdgeTest(CapitalTestCase):
    def test_bundle_counts_approved_members(self) -> None:
        self.second_section_asset()
        self.approved_candidate("RAIL1")
        self.candidate("RAIL2", estimated_cost_cents=50_000_00)
        board = portfolio.bundle_board(self.store, on_date=DAY)
        bundle = board["bundles"][0]  # type: ignore[index]
        self.assertEqual(bundle["approved"], 1)
        self.assertEqual(bundle["asset_codes"], ["RAIL1", "RAIL2"])

    def test_concentration_by_status(self) -> None:
        self.approved_candidate("RAIL1", estimated_cost_cents=60_000_00)
        self.candidate("PTS1", estimated_cost_cents=40_000_00)
        board = portfolio.concentration_board(self.store, on_date=DAY)
        statuses = {row["status"]: row["share_bp"] for row in board["by_status"]}  # type: ignore[attr-defined]
        self.assertEqual(statuses, {"approved": 6000, "proposed": 4000})
        self.assertEqual(board["live_estimate_cents"], 100_000_00)

    def test_scenario_at_double_scale_still_funds(self) -> None:
        self.approved_candidate()
        plan = portfolio.scenario_plan(self.store, "CP27", on_date=DAY, scale_bp=20000)
        self.assertEqual(plan["funded_in_scenario"], 1)
        self.assertEqual(plan["total_shortfall_cents"], 0)

    def test_access_board_separates_target_years(self) -> None:
        self.approved_candidate("RAIL1", target_year=2027)
        self.candidate("PTS1", target_year=2028)
        board = portfolio.access_board(self.store, on_date=DAY)
        years = [row["target_year"] for row in board["years"]]  # type: ignore[union-attr]
        self.assertEqual(years, [2027, 2028])
        self.assertEqual(board["approved_waiting_for_access_cents"], 100_000_00)

    def test_empty_boards_answer_cleanly(self) -> None:
        bundles = portfolio.bundle_board(self.store, on_date=DAY)
        self.assertEqual(bundles["live_candidates"], 0)
        self.assertFalse(bundles["partial"])
        access = portfolio.access_board(self.store, on_date=DAY)
        self.assertEqual(access["years"], [])
        self.assertFalse(access["partial"])
        scenario = portfolio.scenario_plan(self.store, "CP27", on_date=DAY, scale_bp=0)
        self.assertEqual(scenario["approved_candidates"], 0)
        self.assertFalse(scenario["partial"])
