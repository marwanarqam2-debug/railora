"""Performance regimes: targets, overlap, verdicts and money."""

from __future__ import annotations

import unittest

from railora import performance_regimes as regimes
from railora import punctuality, scheduling
from railora_fixtures import DAY, ServiceTestCase, build_service


class RegimeTests(ServiceTestCase):
    def _draft(self, **overrides: object) -> regimes.RegimeDraft:
        fields: dict[str, object] = {
            "name": "December suburban",
            "scope": punctuality.Scope("route", "ALP-CRD"),
            "period_from": "2026-12-01",
            "period_to": "2026-12-31",
            "target_right_time_tenths": 500,
            "target_ppm_tenths": 900,
            "max_cancellation_tenths": 50,
            "max_mean_delay_tenths": 30,
            "bonus_cents_per_point": 10000,
            "penalty_cents_per_point": 15000,
        }
        fields.update(overrides)
        return regimes.RegimeDraft(**fields)  # type: ignore[arg-type]

    def _create(self, **overrides: object) -> regimes.PerformanceRegime:
        return regimes.create_regime(self.store, "sam", self._draft(**overrides))

    def setUp(self) -> None:
        super().setUp()
        # The default December suburban regime most tests judge.
        self.regime = self._create()

    def test_create_presents_targets_as_decimals(self) -> None:
        self.assertEqual(self.regime.status, "draft")
        presented = self.regime.to_dict()
        self.assertEqual(presented["scope"], "route:ALP-CRD")
        self.assertEqual(presented["target_ppm_percent"], 90.0)
        self.assertEqual(presented["max_mean_delay_min"], 3.0)
        self.assertEqual(presented["bonus_per_point"], "100.00")
        self.assertNotIn("bonus_cents_per_point", presented)

    def test_ppm_target_below_right_time_is_refused(self) -> None:
        with self.assert_error("regime_ppm_below_right_time"):
            self._create(target_right_time_tenths=950, target_ppm_tenths=900)

    def test_targets_out_of_range_are_refused(self) -> None:
        with self.assert_error("validation_error"):
            self._create(target_ppm_tenths=1001)
        with self.assert_error("validation_error"):
            self._create(ppm_threshold_min=0)
        with self.assert_error("validation_error"):
            self._create(period_from="2026-12-31", period_to="2026-12-01")

    def test_activation_refuses_overlapping_active_scope(self) -> None:
        first = self._create()
        regimes.transition_regime(self.store, "sam", first.reference, "active")
        second = self._create(name="Rival yardstick")
        with self.assert_error("regime_overlap"):
            regimes.transition_regime(self.store, "sam", second.reference, "active")
        other_scope = self._create(
            name="Network", scope=punctuality.Scope("network", None)
        )
        activated = regimes.transition_regime(
            self.store, "sam", other_scope.reference, "active"
        )
        self.assertEqual(activated.status, "active")
        later = self._create(
            name="January", period_from="2027-01-01", period_to="2027-01-31"
        )
        self.assertEqual(
            regimes.transition_regime(
                self.store, "sam", later.reference, "active"
            ).status,
            "active",
        )

    def test_closed_regime_cannot_reopen(self) -> None:
        regimes.transition_regime(self.store, "sam", self.regime.reference, "active")
        closed = regimes.transition_regime(
            self.store, "sam", self.regime.reference, "closed"
        )
        self.assertEqual(closed.closed_by, "sam")
        with self.assert_error("illegal_transition"):
            regimes.transition_regime(
                self.store, "sam", self.regime.reference, "active"
            )

    def test_evaluation_met_with_bonus(self) -> None:
        self.record_actual(3, "arrival", "09:28")
        regimes.transition_regime(self.store, "sam", self.regime.reference, "active")
        evaluation = regimes.evaluate_regime(self.store, self.regime.reference)
        self.assertEqual(evaluation["overall"], "met")
        self.assertEqual(evaluation["breached"], [])
        self.assertEqual(evaluation["ppm_points_vs_target"], 10)
        self.assertEqual(evaluation["money_cents"], 100000)
        self.assertEqual(evaluation["money"], "1000.00")
        verdicts = evaluation["verdicts"]
        assert isinstance(verdicts, list)
        ppm = next(row for row in verdicts if row["measure"] == "ppm")
        self.assertEqual(ppm["actual"], 100.0)
        self.assertEqual(ppm["margin"], 10.0)

    def test_evaluation_breached_with_penalty(self) -> None:
        self.record_actual(3, "arrival", "09:50", reason="signal")
        build_service(self.store, "IC2", dep="12:00", publish=True)
        scheduling.transition_service(self.store, "sam", "IC2", DAY, "cancelled")
        evaluation = regimes.evaluate_regime(self.store, self.regime.reference)
        self.assertEqual(evaluation["overall"], "breached")
        breached = evaluation["breached"]
        assert isinstance(breached, list)
        self.assertIn("ppm", breached)
        self.assertIn("cancellations", breached)
        self.assertIn("mean_delay", breached)
        self.assertEqual(evaluation["ppm_points_vs_target"], -90)
        self.assertEqual(evaluation["money_cents"], -1350000)

    def test_unmeasured_period_earns_and_owes_nothing(self) -> None:
        regime = self._create(period_from="2027-02-01", period_to="2027-02-28")
        evaluation = regimes.evaluate_regime(self.store, regime.reference)
        self.assertEqual(evaluation["overall"], "unmeasured")
        self.assertIsNone(evaluation["money_cents"])
        self.assertIsNone(evaluation["ppm_points_vs_target"])
        unmeasured = evaluation["unmeasured"]
        assert isinstance(unmeasured, list)
        self.assertIn("ppm", unmeasured)

    def test_partial_points_do_not_pay(self) -> None:
        # One of two trains within PPM: 50.0% against a 90.0%
        # target is forty whole points below, no fraction paid.
        self.record_actual(3, "arrival", "09:30")
        build_service(self.store, "IC2", dep="10:00", publish=True)
        from railora import running
        from railora.values import parse_clock

        running.record_actual(
            self.store,
            "sam",
            running.StopEvent("IC2", DAY, 3, "arrival"),
            running.ActualReport(parse_clock("10:50"), reason="stock"),
        )
        evaluation = regimes.evaluate_regime(self.store, self.regime.reference)
        self.assertEqual(evaluation["ppm_points_vs_target"], -40)
        self.assertEqual(evaluation["money_cents"], -600000)

    def test_board_names_drafts_and_breaches(self) -> None:
        self.record_actual(3, "arrival", "09:50", reason="signal")
        active = self._create()
        regimes.transition_regime(self.store, "sam", active.reference, "active")
        self._create(name="Draft network", scope=punctuality.Scope("network", None))
        board = regimes.regime_board(self.store, DAY)
        self.assertEqual(board["active"], 1)
        self.assertEqual(board["breached"], 1)
        entries = board["regimes"]
        assert isinstance(entries, list)
        statuses = {entry["name"]: entry["status"] for entry in entries}
        self.assertEqual(statuses["Draft network"], "draft")

    def test_listing_filters(self) -> None:
        self._create()
        self.assertEqual(len(regimes.list_regimes(self.store, status="draft")), 2)
        self.assertEqual(regimes.list_regimes(self.store, scope_kind="station"), [])
        with self.assert_error("validation_error"):
            regimes.list_regimes(self.store, status="pending")


if __name__ == "__main__":
    unittest.main()
