"""Wagon assignments, cycle times, flow balance, segregation."""

from __future__ import annotations

from railora import (
    dangerous_goods,
    freight_flows,
    freight_loads,
    wagon_cycles,
    wagon_inspections,
    wagons,
)
from railora_fixtures import WagonTestCase


class AssignmentTest(WagonTestCase):
    def test_loaded_leg_lifecycle_and_dates(self) -> None:
        leg = self.run_assignment()
        self.assertEqual(leg.status, "released")
        self.assertEqual(leg.transit_days, 1)
        self.assertEqual(leg.dwell_days, 3)
        self.assertEqual(leg.late_days, 0)
        presented = leg.to_dict()
        self.assertTrue(presented["on_time"])

    def test_empty_leg_rules(self) -> None:
        leg = self.assign("WAG3", load_state="empty", origin="CRDT", destination="ALPT")
        self.assertEqual(leg.weight_kg, 0)
        with self.assert_error("empty_leg_loaded"):
            self.assign(
                "WAG2",
                load_state="empty",
                weight_kg=100,
                depart="2026-12-26",
                arrive="2026-12-27",
            )
        with self.assert_error("loaded_leg_weight"):
            self.assign("WAG2", weight_kg=0, depart="2026-12-26", arrive="2026-12-27")

    def test_overlap_refused(self) -> None:
        self.assign()
        with self.assert_error("wagon_assignment_overlap"):
            self.assign(depart="2026-12-25", arrive="2026-12-26")

    def test_detained_wagon_cannot_be_assigned(self) -> None:
        wagon_inspections.detain_wagon(
            self.store,
            "sam",
            "WAG1",
            wagon_inspections.DetentionDraft(
                reason="defect", authority="fleet control", detained_on="2026-12-23"
            ),
        )
        with self.assert_error("wagon_detained"):
            self.assign()

    def test_unfit_and_incompatible_refused(self) -> None:
        with self.assert_error("hazard_type_unsuitable"):
            self.assign("WAG3", hazard_class="flammable", weight_kg=1000)
        with self.assert_error("wagon_overloaded"):
            self.assign(weight_kg=99000)

    def test_illegal_transition_and_dates(self) -> None:
        leg = self.assign()
        with self.assert_error("illegal_transition"):
            wagon_cycles.transition_assignment(
                self.store, "sam", leg.reference, "arrived", on_date="2026-12-25"
            )
        wagon_cycles.transition_assignment(
            self.store, "sam", leg.reference, "in_transit", on_date="2026-12-24"
        )
        with self.assert_error("assignment_arrival_date"):
            wagon_cycles.transition_assignment(
                self.store, "sam", leg.reference, "arrived", on_date="2026-12-23"
            )

    def test_flow_link_judged(self) -> None:
        flow = freight_flows.plan_flow(
            self.store,
            "sam",
            "ALPT",
            "CRDT",
            commodity="diesel",
            weight_kg=40000,
            rate_cents_per_tonne_km=5,
            planned_on="2026-12-24",
            hazard_class="flammable",
            customer_code="ACME",
        )
        leg = self.assign(flow_reference=flow.reference)
        self.assertEqual(leg.flow_reference, flow.reference)
        other = freight_flows.plan_flow(
            self.store,
            "sam",
            "CRDT",
            "ALPT",
            commodity="diesel",
            weight_kg=1000,
            rate_cents_per_tonne_km=5,
            planned_on="2026-12-24",
            hazard_class="flammable",
        )
        with self.assert_error("assignment_flow_corridor"):
            self.assign(
                "WAG2",
                flow_reference=other.reference,
                depart="2026-12-26",
                arrive="2026-12-27",
            )

    def test_list_filters(self) -> None:
        self.assign()
        self.assign("WAG3", load_state="empty", origin="CRDT", destination="ALPT")
        self.assertEqual(len(wagon_cycles.list_assignments(self.store, load_state="empty")), 1)
        self.assertEqual(len(wagon_cycles.list_assignments(self.store, customer_code="ACME")), 1)


class CycleTest(WagonTestCase):
    def test_cycle_times_whole(self) -> None:
        self.run_assignment()
        self.run_assignment(
            load_state="empty",
            origin="CRDT",
            destination="ALPT",
            depart="2026-12-29",
            arrive="2026-12-30",
            release="2026-12-30",
        )
        cycle = wagon_cycles.cycle_times(self.store, "WAG1", "2026-12-01", "2026-12-31")
        self.assertEqual(cycle["legs"], 2)
        self.assertEqual(cycle["loaded_days"], 1)
        self.assertEqual(cycle["empty_days"], 1)
        self.assertEqual(cycle["dwell_days"], 3)
        self.assertEqual(cycle["empty_leg_percent"], 50.0)
        self.assertEqual(cycle["mean_turnaround_days"], 1.0)
        self.assertEqual(cycle["on_time_percent"], 100.0)

    def test_flow_balance_by_corridor(self) -> None:
        self.run_assignment()
        self.assign("WAG3", load_state="empty", origin="CRDT", destination="ALPT")
        balance = wagon_cycles.flow_balance(self.store, "2026-12-01", "2026-12-31")
        self.assertEqual(balance["loaded_legs"], 1)
        self.assertEqual(balance["empty_legs"], 1)
        self.assertEqual(balance["empty_percent"], 50.0)
        self.assertEqual(len(balance["corridors"]), 2)  # type: ignore[arg-type]


class SegregationTest(WagonTestCase):
    def test_seeded_rules_forbid_pairs(self) -> None:
        rules = dangerous_goods.list_rules(self.store, status="active")
        self.assertEqual(len(rules), 4)
        verdict = dangerous_goods.judge_consist(
            self.store,
            [
                dangerous_goods.ConsistEntry("explosive", "WAG1"),
                dangerous_goods.ConsistEntry("none", "WAG3"),
                dangerous_goods.ConsistEntry("flammable", "WAG2"),
            ],
        )
        self.assertFalse(verdict["compliant"])
        self.assertEqual(verdict["violations"][0]["rule_kind"], "forbidden")  # type: ignore[index]

    def test_separation_rule_needs_barriers(self) -> None:
        dangerous_goods.add_rule(
            self.store,
            "sam",
            "toxic",
            "flammable",
            rule="separation",
            separation_wagons=2,
        )
        short = dangerous_goods.judge_consist(
            self.store,
            [
                dangerous_goods.ConsistEntry("toxic"),
                dangerous_goods.ConsistEntry("none"),
                dangerous_goods.ConsistEntry("flammable"),
            ],
        )
        self.assertFalse(short["compliant"])
        enough = dangerous_goods.judge_consist(
            self.store,
            [
                dangerous_goods.ConsistEntry("toxic"),
                dangerous_goods.ConsistEntry("none"),
                dangerous_goods.ConsistEntry("none"),
                dangerous_goods.ConsistEntry("flammable"),
            ],
        )
        self.assertTrue(enough["compliant"])

    def test_rule_lifecycle(self) -> None:
        with self.assert_error("segregation_rule_exists"):
            dangerous_goods.add_rule(self.store, "sam", "flammable", "explosive")
        rule = dangerous_goods.list_rules(self.store, status="active")[0]
        dangerous_goods.retire_rule(self.store, "sam", rule.reference)
        restated = dangerous_goods.add_rule(
            self.store,
            "sam",
            rule.hazard_a,
            rule.hazard_b,
            rule="separation",
            separation_wagons=1,
        )
        self.assertEqual(restated.rule, "separation")
        with self.assert_error("segregation_same_class"):
            dangerous_goods.add_rule(self.store, "sam", "toxic", "toxic")

    def test_load_check_placarding(self) -> None:
        flow = freight_flows.plan_flow(
            self.store,
            "sam",
            "ALPT",
            "CRDT",
            commodity="acid",
            weight_kg=10000,
            rate_cents_per_tonne_km=5,
            planned_on="2026-12-24",
            hazard_class="corrosive",
            customer_code="ACME",
        )
        load = freight_loads.create_load(
            self.store,
            "sam",
            "ALPT",
            "CRDT",
            planned_on="2026-12-24",
            capacity_kg=100000,
        )
        freight_loads.add_flow_to_load(self.store, "sam", load.reference, flow.reference)
        self.assign(
            "WAG1",
            commodity="acid",
            hazard_class="corrosive",
            weight_kg=10000,
            flow_reference=flow.reference,
        )
        verdict = dangerous_goods.check_load(self.store, load.reference)
        self.assertTrue(verdict["compliant"])
        wagons.update_profile(
            self.store,
            "sam",
            "WAG1",
            wagons.ProfileDraft(
                wagon_type="tank",
                tare_kg=20000,
                volume_litres=60000,
                permitted_hazards="none,flammable",
            ),
        )
        verdict = dangerous_goods.check_load(self.store, load.reference)
        self.assertFalse(verdict["compliant"])
        self.assertEqual(
            verdict["placard_problems"][0]["code"],
            "hazard_not_permitted",  # type: ignore[index]
        )
        board = dangerous_goods.segregation_board(self.store)
        self.assertEqual(board["loads_judged"], 1)
        self.assertEqual(board["non_compliant"], 1)

    def test_load_consolidation_reads_rules(self) -> None:
        load = freight_loads.create_load(
            self.store,
            "sam",
            "ALPT",
            "CRDT",
            planned_on="2026-12-24",
            capacity_kg=100000,
        )
        for commodity, hazard in (("fuel", "flammable"), ("charges", "explosive")):
            flow = freight_flows.plan_flow(
                self.store,
                "sam",
                "ALPT",
                "CRDT",
                commodity=commodity,
                weight_kg=1000,
                rate_cents_per_tonne_km=5,
                planned_on="2026-12-24",
                hazard_class=hazard,
            )
            if hazard == "flammable":
                freight_loads.add_flow_to_load(self.store, "sam", load.reference, flow.reference)
            else:
                with self.assert_error("hazard_segregation"):
                    freight_loads.add_flow_to_load(
                        self.store, "sam", load.reference, flow.reference
                    )
