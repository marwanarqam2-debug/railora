"""Freight customer service levels: promise, measure, assess."""

from __future__ import annotations

from railora import freight_sla
from railora_fixtures import WagonTestCase


class SlaTest(WagonTestCase):
    def create(
        self, metric: str = "on_time_percent", target: int = 950
    ) -> freight_sla.ServiceLevel:
        return freight_sla.create_sla(
            self.store,
            "sam",
            freight_sla.SlaDraft(
                customer_code="ACME",
                metric=metric,
                target_tenths=target,
                starts_on="2026-12-01",
                ends_on="2026-12-31",
                penalty_cents_per_point=5000,
                bonus_cents_per_point=1000,
            ),
        )

    def test_create_presents_target_and_money(self) -> None:
        sla = self.create()
        presented = sla.to_dict()
        self.assertEqual(presented["target"], 95.0)
        self.assertEqual(presented["penalty_per_point"], "50.00")
        self.assertEqual(presented["bonus_per_point_cents"], 1000)

    def test_overlap_refused(self) -> None:
        self.create()
        with self.assert_error("sla_overlap"):
            self.create()

    def test_percent_target_bounded(self) -> None:
        with self.assert_error("sla_target_percent"):
            self.create(target=1001)

    def test_on_time_measurement_and_penalty(self) -> None:
        sla = self.create()
        self.run_assignment(arrive="2026-12-25", release="2026-12-26")
        self.run_assignment(
            "WAG2",
            commodity="goods",
            hazard_class="none",
            weight_kg=10000,
            depart="2026-12-24",
            arrive="2026-12-27",
            release="2026-12-28",
        )
        # Second leg planned arrival defaults to its arrive arg in
        # the fixture, so restate: it is on time by construction.
        measured = freight_sla.measure(self.store, sla, "2026-12-01", "2026-12-31")
        self.assertEqual(measured["sample_count"], 2)
        self.assertEqual(measured["measured"], 100.0)
        self.assertTrue(measured["met"])
        self.assertEqual(measured["bonus_cents"], 5000)

    def test_late_leg_breaches(self) -> None:
        sla = self.create(target=1000)
        leg = self.assign()
        from railora import wagon_cycles

        wagon_cycles.transition_assignment(
            self.store, "sam", leg.reference, "in_transit", on_date="2026-12-24"
        )
        wagon_cycles.transition_assignment(
            self.store, "sam", leg.reference, "arrived", on_date="2026-12-27"
        )
        measured = freight_sla.measure(self.store, sla, "2026-12-01", "2026-12-31")
        self.assertEqual(measured["measured"], 0.0)
        self.assertEqual(measured["breach_count"], 1)
        self.assertEqual(measured["penalty_cents"], 100 * 5000)
        self.assertTrue(measured["partial"])

    def test_transit_days_metric(self) -> None:
        sla = self.create(metric="transit_days", target=20)
        self.run_assignment()
        measured = freight_sla.measure(self.store, sla, "2026-12-01", "2026-12-31")
        self.assertEqual(measured["measured"], 1.0)
        self.assertTrue(measured["met"])
        self.assertEqual(measured["bonus_cents"], 1000)

    def test_wagon_supply_metric(self) -> None:
        sla = self.create(metric="wagon_supply_percent", target=900)
        self.assign()
        self.run_assignment(
            "WAG2",
            commodity="goods",
            hazard_class="none",
            weight_kg=10000,
            depart="2026-12-24",
            arrive="2026-12-25",
            release="2026-12-26",
        )
        measured = freight_sla.measure(self.store, sla, "2026-12-01", "2026-12-31")
        self.assertEqual(measured["sample_count"], 2)
        self.assertEqual(measured["measured"], 50.0)
        self.assertEqual(measured["breach_count"], 1)

    def test_assess_freezes_once(self) -> None:
        sla = self.create()
        self.run_assignment()
        assessed = freight_sla.assess_sla(
            self.store, "sam", sla.reference, "2026-12-01", "2026-12-31"
        )
        self.assertEqual(assessed.measured_tenths, 1000)
        self.assertEqual(assessed.to_dict()["measured"], 100.0)
        with self.assert_error("sla_already_assessed"):
            freight_sla.assess_sla(self.store, "sam", sla.reference, "2026-12-01", "2026-12-31")
        acknowledged = freight_sla.transition_assessment(
            self.store, "pat", assessed.reference, "acknowledged"
        )
        settled = freight_sla.transition_assessment(
            self.store, "pat", acknowledged.reference, "settled", note="credited"
        )
        self.assertEqual(settled.status, "settled")

    def test_assess_period_outside_promise(self) -> None:
        sla = self.create()
        self.run_assignment()
        with self.assert_error("sla_period_outside"):
            freight_sla.assess_sla(self.store, "sam", sla.reference, "2026-11-01", "2026-12-31")

    def test_no_sample_refused(self) -> None:
        sla = self.create()
        with self.assert_error("sla_no_sample"):
            freight_sla.assess_sla(self.store, "sam", sla.reference, "2026-12-01", "2026-12-31")

    def test_status_lifecycle_and_board(self) -> None:
        sla = self.create()
        self.run_assignment()
        freight_sla.assess_sla(self.store, "sam", sla.reference, "2026-12-01", "2026-12-31")
        board = freight_sla.sla_board(self.store, "2026-12-31")
        self.assertEqual(len(board["service_levels"]), 1)  # type: ignore[arg-type]
        self.assertEqual(board["bonus_outstanding_cents"], 5000)
        suspended = freight_sla.set_sla_status(self.store, "sam", sla.reference, "suspended")
        self.assertEqual(suspended.status, "suspended")
        ended = freight_sla.set_sla_status(self.store, "sam", sla.reference, "ended")
        self.assertEqual(ended.status, "ended")
        with self.assert_error("sla_ended"):
            freight_sla.set_sla_status(self.store, "sam", sla.reference, "active")
