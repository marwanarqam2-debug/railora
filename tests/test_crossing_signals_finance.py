"""Crossings with signalling, and proposal finance discounted.

The signalling cases set a real route over a crossing section and
check the watch names it, then fail the crossing kit and check
the same route is flagged unprotected. The finance cases pin the
discounting arithmetic at zero and positive rates, because a
portfolio ranking nobody can recompute is an opinion with a
spreadsheet attached.
"""

from __future__ import annotations

import unittest

from railora import crossing_finance as finance_module
from railora import crossing_proposals as proposals
from railora import crossing_signalling as signal_context
from railora import signalling
from railora import signalling_degraded as degraded
from railora import signalling_failures as failures
from railora import signalling_routes as routes
from railora.values import parse_clock
from railora_fixtures import DAY
from test_crossings import CrossingTestCase


class SignalContextTests(CrossingTestCase):
    def add_signals(self) -> None:
        signalling.register_signal(
            self.store,
            "sam",
            "SIG1",
            kind="colour_light",
            name="Up home",
            section_from="ALP",
            section_to="BRK",
            position_m=1000,
            sighting_m=300,
            installed_on="2020-01-01",
            direction="up",
        )
        signalling.register_signal(
            self.store,
            "sam",
            "SIG2",
            kind="colour_light",
            name="Up starter",
            section_from="ALP",
            section_to="BRK",
            position_m=6000,
            sighting_m=300,
            installed_on="2020-01-01",
            direction="up",
        )

    def test_route_watch_names_crossing_under_route(self) -> None:
        self.add_crossing()
        self.add_signals()
        routes.set_route(
            self.store,
            "pat",
            "SIG1",
            "SIG2",
            route_date=DAY,
            start_min=parse_clock("07:30"),
            end_min=parse_clock("08:45"),
        )
        watch = signal_context.route_crossing_watch(self.store, DAY)
        self.assertEqual(watch["routes_over_crossings"], 1)
        self.assertEqual(watch["unprotected_crossings"], [])
        entries = watch["entries"]
        self.assertIsInstance(entries, list)
        self.assertEqual(entries[0]["crossing"], "LC1")  # type: ignore[index]

    def test_route_over_failed_kit_is_unprotected(self) -> None:
        self.add_crossing()
        self.add_signals()
        self.record(
            kind="light_failure", severity="major", degraded_working="attendant posted"
        )
        routes.set_route(
            self.store,
            "sam",
            "SIG1",
            "SIG2",
            route_date="2026-12-24",
            start_min=parse_clock("10:30"),
            end_min=parse_clock("11:15"),
        )
        watch = signal_context.route_crossing_watch(self.store, DAY)
        self.assertEqual(watch["unprotected_crossings"], ["LC1"])

    def test_protecting_signals_nearest_before_crossing(self) -> None:
        self.add_crossing()
        self.add_signals()
        answer = signal_context.protecting_signals(self.store, "LC1")
        self.assertTrue(answer["protected_by_signal"])
        nearest = answer["nearest_before"]
        self.assertIsInstance(nearest, dict)
        self.assertEqual(nearest["up"]["code"], "SIG1")  # type: ignore[index]
        self.assertEqual(nearest["up"]["distance_to_crossing_m"], 2000)  # type: ignore[index]

    def test_degraded_cover_lists_crossings(self) -> None:
        self.add_crossing()
        self.add_signals()
        failure = failures.report_failure(
            self.store,
            "sam",
            "SIG1",
            mode="dark",
            severity="major",
            reported_on=DAY,
            reported_min=parse_clock("09:00"),
            description="signal dark on approach",
        )
        degraded.authorise_degraded(
            self.store,
            "pat",
            "ALP",
            "BRK",
            kind="single_line",
            auth_date=DAY,
            start_min=parse_clock("10:00"),
            end_min=parse_clock("14:00"),
            pilotman="jo",
            requested_by="sam",
            reason="signal failure",
            failure_reference=failure.reference,
        )
        cover = signal_context.degraded_crossing_cover(self.store, DAY)
        self.assertEqual(cover["authorisations"], 1)
        entries = cover["entries"]
        self.assertTrue(isinstance(entries, list))
        self.assertEqual(entries[0]["crossing"], "LC1")  # type: ignore[index]


class FinanceTests(CrossingTestCase):
    def test_npv_at_zero_discount_is_simple_arithmetic(self) -> None:
        npv = finance_module.net_present_value_cents(
            50_000_000, 8_000_000, rate_percent=0, horizon_years=10
        )
        self.assertEqual(npv, 30_000_000)

    def test_discounting_reduces_value_and_stretches_payback(self) -> None:
        simple = finance_module.discounted_payback_years(
            50_000_000, 8_000_000, rate_percent=0
        )
        discounted = finance_module.discounted_payback_years(
            50_000_000, 8_000_000, rate_percent=4
        )
        self.assertEqual(simple, 6.25)
        self.assertIsNotNone(discounted)
        self.assertGreater(discounted or 0, simple or 0)

    def test_portfolio_ranks_by_value_per_cent(self) -> None:
        self.add_crossing()
        self.add_passive()
        proposals.propose_crossing_change(
            self.store,
            "sam",
            "LC1",
            kind="upgrade",
            title="Barrier machines",
            cost_cents=52_000_000,
            annual_benefit_cents=8_100_000,
            proposed_on=DAY,
        )
        proposals.propose_crossing_change(
            self.store,
            "jo",
            "LC2",
            kind="closure",
            title="Close farm crossing",
            cost_cents=2_000_000,
            annual_benefit_cents=500_000,
            proposed_on=DAY,
        )
        ranking = finance_module.portfolio_ranking(self.store)
        self.assertEqual(ranking["live_proposals"], 2)
        portfolio = ranking["portfolio"]
        self.assertIsInstance(portfolio, list)
        self.assertEqual(portfolio[0]["crossing"], "LC2")  # type: ignore[index]

    def test_closure_cost_prices_road_time(self) -> None:
        self.add_crossing()
        estimate = finance_module.closure_compensation_estimate(
            self.store,
            "LC1",
            diversion_minutes=6,
            value_of_time_cents_per_hour=1500,
            years=10,
        )
        self.assertEqual(estimate["daily_vehicle_minutes"], 12000)
        # 12000 vehicle-minutes a day is 200 vehicle-hours at $15.
        self.assertEqual(estimate["annual_cost_cents"], 200 * 1500 * 365)
        self.assertEqual(
            estimate["horizon_cost_cents"], int(str(estimate["annual_cost_cents"])) * 10
        )

    def test_cli_finance_and_signal_leaves(self) -> None:
        self.add_crossing()
        code, ranking = self.run_cli("crossing-finance", "portfolio")
        self.assertEqual((code, ranking["live_proposals"]), (0, 0))  # type: ignore[index]
        code, watch = self.run_cli("crossing-signals", "route-watch", "--on", DAY)
        self.assertEqual((code, watch["entries"]), (0, []))  # type: ignore[index]
        code, estimate = self.run_cli(
            "crossing-finance", "closure-cost", "LC1", "--diversion-minutes", "6"
        )
        self.assertEqual(code, 0)
        self.assertEqual(estimate["crossing"], "LC1")  # type: ignore[index]


if __name__ == "__main__":
    unittest.main()
