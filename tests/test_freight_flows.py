"""Freight network flows: terminals, routing, hubs, loads, billing."""

from __future__ import annotations

import json

from railora import (
    freight_flow_reports,
    freight_flows,
    freight_loads,
    freight_terminals,
    invoicing,
    invoicing_customers,
    network,
    possessions,
)
from railora.values import parse_clock
from railora_fixtures import DAY, RailoraTestCase, build_network


class FlowTestCase(RailoraTestCase):
    """ALP-BRK-CRD main line, longer ALP-DUN-CRD alternative, three terminals."""

    def setUp(self) -> None:
        super().setUp()
        build_network(self.store)
        network.add_station(self.store, "sam", "DUN", "Dunmore", platforms=2, zone=2)
        network.add_section(self.store, "sam", "ALP", "DUN", length_m=30000)
        network.add_section(self.store, "sam", "DUN", "CRD", length_m=30000)
        self.terminal("ALPT", "ALP", fee=250)
        self.terminal("BRKT", "BRK", fee=100)
        self.terminal("CRDT", "CRD", fee=250)

    def terminal(
        self,
        code: str,
        station: str,
        *,
        fee: int = 0,
        capacity: int = 500000,
        dwell: int = 100,
    ) -> freight_terminals.FreightTerminal:
        return freight_terminals.add_terminal(
            self.store,
            "sam",
            code,
            station,
            f"{station} terminal",
            handling_capacity_kg=capacity,
            handling_fee_cents_per_tonne=fee,
            dwell_fee_cents_per_tonne_day=dwell,
        )

    def plan(
        self,
        *,
        weight: int = 40000,
        hazard: str = "none",
        customer: str | None = None,
        day: str = DAY,
        origin: str = "ALPT",
        destination: str = "CRDT",
        commodity: str = "timber",
    ) -> freight_flows.FreightFlow:
        return freight_flows.plan_flow(
            self.store,
            "sam",
            origin,
            destination,
            commodity=commodity,
            weight_kg=weight,
            rate_cents_per_tonne_km=5,
            planned_on=day,
            hazard_class=hazard,
            customer_code=customer,
        )

    def legs(self, flow: freight_flows.FreightFlow) -> list[str]:
        detail = freight_flows.flow_detail(self.store, flow.reference)
        return [f"{leg['from_code']}-{leg['to_code']}" for leg in detail["legs"]]  # type: ignore[union-attr]

    def move(
        self, flow: freight_flows.FreightFlow, target: str
    ) -> freight_flows.FreightFlow:
        return freight_flows.transition_flow(self.store, "sam", flow.reference, target)

    def hub(
        self,
        flow: freight_flows.FreightFlow,
        kind: str,
        *,
        terminal: str = "BRKT",
        day: str = DAY,
    ) -> dict[str, object]:
        return freight_flows.record_hub_event(
            self.store, "sam", flow.reference, terminal, kind, event_on=day
        )

    def section_kg(
        self, from_code: str, to_code: str, capacity: int
    ) -> dict[str, object]:
        return freight_terminals.set_section_capacity(
            self.store, "sam", from_code, to_code, capacity_kg=capacity
        )

    def terminal_status(
        self, code: str, status: str
    ) -> freight_terminals.FreightTerminal:
        return freight_terminals.set_terminal_status(self.store, "sam", code, status)

    def approve_possession(self, from_code: str = "ALP", to_code: str = "BRK") -> None:
        proposed = possessions.propose_possession(
            self.store,
            "sam",
            from_code,
            to_code,
            DAY,
            start_min=parse_clock("01:00"),
            end_min=parse_clock("05:00"),
            reason="renewal",
        )
        possessions.transition_possession(self.store, "pat", proposed.id, "approved")


class TerminalTests(FlowTestCase):
    def test_terminal_lifecycle_and_uniqueness(self) -> None:
        listed = freight_terminals.list_terminals(self.store, status="active")
        self.assertEqual([t.code for t in listed], ["ALPT", "BRKT", "CRDT"])
        with self.assert_error("terminal_exists"):
            self.terminal("ALPT", "DUN")
        with self.assert_error("station_has_terminal"):
            self.terminal("ALPX", "ALP")
        closed = self.terminal_status("BRKT", "closed")
        self.assertEqual(closed.status, "closed")
        with self.assert_error("terminal_status_unchanged"):
            self.terminal_status("BRKT", "closed")
        reopened = self.terminal_status("BRKT", "active")
        self.assertEqual(reopened.status, "active")
        with self.assert_error("terminal_not_found"):
            freight_terminals.get_terminal(self.store, "NOPE")

    def test_section_capacity_setting(self) -> None:
        view = self.section_kg("BRK", "ALP", 12345)
        self.assertEqual(view["freight_capacity_kg"], 12345)
        with self.assert_error("no_section"):
            self.section_kg("BRK", "DUN", 1)


class RoutingTests(FlowTestCase):
    def test_plan_prices_distance_and_handling(self) -> None:
        flow = self.plan()
        self.assertEqual(self.legs(flow), ["ALP-BRK", "BRK-CRD"])
        self.assertEqual(flow.distance_m, 30400)
        self.assertEqual(flow.price_cents, 6080)  # 40t x 30.4km x 5c
        self.assertEqual(flow.handling_cents, 24000)  # (250+100+250)c x 40t
        self.assertEqual(flow.total_cents, 30080)
        detail = freight_flows.flow_detail(self.store, flow.reference)
        self.assertEqual(detail["billable_cents"], 30080)
        self.assertIsNone(detail["load"])
        self.assertEqual([e["event"] for e in detail["events"]], ["routed"])  # type: ignore[union-attr]

    def test_plan_rejections(self) -> None:
        self.terminal_status("CRDT", "closed")
        with self.assert_error("terminal_closed"):
            self.plan()
        self.terminal_status("CRDT", "active")
        with self.assert_error("customer_not_found"):
            self.plan(customer="NOPE")
        with self.assertRaises(Exception) as caught:
            self.plan(hazard="radioactive")
        self.assertIn("hazard_class", str(caught.exception))

    def test_terminal_capacity_caps_the_day(self) -> None:
        self.terminal_status("BRKT", "closed")
        # Closed hub charges nothing and caps nothing; the flow still runs.
        flow = self.plan()
        self.assertEqual(flow.handling_cents, 20000)
        small = self.terminal("DUNT", "DUN", capacity=10000)
        self.assertEqual(small.handling_capacity_kg, 10000)
        self.section_kg("ALP", "BRK", 0)
        with self.assert_error("terminal_capacity_exceeded"):
            self.plan()

    def test_leg_capacity_forces_the_long_way_round(self) -> None:
        self.section_kg("ALP", "BRK", 30000)
        flow = self.plan()
        self.assertEqual(self.legs(flow), ["ALP-DUN", "DUN-CRD"])
        self.assertEqual(flow.distance_m, 60000)

    def test_possession_reroute_reprices(self) -> None:
        flow = self.plan()
        with self.assert_error("flow_route_unchanged"):
            freight_flows.reroute_flow(self.store, "sam", flow.reference)
        self.approve_possession()
        rerouted = freight_flows.reroute_flow(
            self.store, "sam", flow.reference, reason="possession"
        )
        self.assertEqual(self.legs(rerouted), ["ALP-DUN", "DUN-CRD"])
        self.assertEqual(rerouted.price_cents, 12000)  # 40t x 60km x 5c
        self.assertEqual(rerouted.handling_cents, 20000)  # no hub terminal at DUN
        events = freight_flows.flow_detail(self.store, flow.reference)["events"]
        self.assertEqual([e["event"] for e in events], ["routed", "rerouted"])  # type: ignore[union-attr]

    def test_no_route_when_every_path_is_closed(self) -> None:
        self.section_kg("ALP", "BRK", 0)
        self.section_kg("ALP", "DUN", 0)
        with self.assert_error("flow_no_route"):
            self.plan()

    def test_lifecycle_and_cancel_frees_capacity(self) -> None:
        self.section_kg("ALP", "BRK", 45000)
        flow = self.plan()
        second = self.plan()  # main line full, so via DUN
        self.assertEqual(self.legs(second), ["ALP-DUN", "DUN-CRD"])
        with self.assert_error("illegal_transition"):
            self.move(flow, "delivered")
        cancelled = self.move(flow, "cancelled")
        self.assertEqual(cancelled.status, "cancelled")
        third = self.plan()
        self.assertEqual(self.legs(third), ["ALP-BRK", "BRK-CRD"])
        for target in ("in_transit", "arrived", "delivered"):
            moved = freight_flows.transition_flow(
                self.store, "sam", third.reference, target
            )
        self.assertEqual(moved.status, "delivered")
        with self.assert_error("flow_not_routed"):
            freight_flows.reroute_flow(self.store, "sam", third.reference)
        listed = freight_flows.list_flows(
            self.store, status="delivered", planned_on=DAY
        )
        self.assertEqual([f.reference for f in listed], [third.reference])


class HubDwellTests(FlowTestCase):
    def test_dwell_past_the_free_day_is_charged(self) -> None:
        flow = self.plan()
        with self.assert_error("flow_not_moving"):
            self.hub(flow, "hub_arrived")
        self.move(flow, "in_transit")
        with self.assert_error("flow_not_at_hub"):
            self.hub(flow, "hub_departed")
        self.hub(flow, "hub_arrived")
        with self.assert_error("flow_already_at_hub"):
            self.hub(flow, "hub_arrived")
        detail = self.hub(flow, "hub_departed", day="2026-12-27")
        self.assertEqual(detail["dwell_cents"], 8000)  # 2 chargeable days x 40t x 100c
        self.assertEqual(detail["billable_cents"], 38080)

    def test_hub_event_rejections(self) -> None:
        self.terminal("DUNT", "DUN")
        flow = self.plan()
        self.move(flow, "in_transit")
        with self.assert_error("flow_not_via_terminal"):
            self.hub(flow, "hub_arrived", terminal="DUNT")
        with self.assertRaises(Exception) as caught:
            self.hub(flow, "hub_arrived", day="2026-12-23")
        self.assertIn("before the planned date", str(caught.exception))


class LoadTests(FlowTestCase):
    def load(self, capacity: int = 100000) -> freight_loads.FreightLoad:
        return freight_loads.create_load(
            self.store, "sam", "ALPT", "CRDT", planned_on=DAY, capacity_kg=capacity
        )

    def consolidate(
        self, load: freight_loads.FreightLoad, flow: freight_flows.FreightFlow
    ) -> freight_loads.FreightLoad:
        return freight_loads.add_flow_to_load(
            self.store, "sam", load.reference, flow.reference
        )

    def load_move(
        self, load: freight_loads.FreightLoad, target: str
    ) -> freight_loads.FreightLoad:
        return freight_loads.transition_load(self.store, "sam", load.reference, target)

    def test_consolidation_seal_and_depart(self) -> None:
        load = self.load()
        with self.assert_error("load_empty"):
            self.load_move(load, "sealed")
        first, second = self.plan(), self.plan(weight=30000)
        self.consolidate(load, first)
        filled = self.consolidate(load, second)
        self.assertEqual(
            (filled.flow_count, filled.weight_kg, filled.wagons), (2, 70000, 2)
        )
        with self.assert_error("flow_in_load"):
            self.move(first, "in_transit")
        with self.assert_error("flow_in_load"):
            self.move(first, "cancelled")
        with self.assert_error("flow_already_loaded"):
            self.consolidate(load, first)
        self.load_move(load, "sealed")
        with self.assert_error("load_not_open"):
            freight_loads.add_flow_to_load(
                self.store, "sam", load.reference, self.plan(weight=1000).reference
            )
        departed = self.load_move(load, "departed")
        self.assertEqual(departed.status, "departed")
        self.assertEqual(
            freight_flows.get_flow(self.store, first.reference).status, "in_transit"
        )
        detail = freight_loads.load_detail(self.store, load.reference)
        self.assertEqual(len(detail["flows"]), 2)  # type: ignore[arg-type]
        self.assertEqual(
            [
                entry.reference
                for entry in freight_loads.list_loads(self.store, status="departed")
            ],
            [load.reference],
        )

    def test_load_capacity_corridor_and_segregation(self) -> None:
        load = self.load(capacity=50000)
        explosive = self.plan(weight=40000, hazard="explosive", commodity="gelignite")
        self.consolidate(load, explosive)
        flammable = self.plan(weight=5000, hazard="flammable", commodity="petrol")
        with self.assert_error("hazard_segregation"):
            self.consolidate(load, flammable)
        heavy = self.plan(weight=20000)
        with self.assert_error("load_capacity_exceeded"):
            self.consolidate(load, heavy)
        other_day = self.plan(weight=1000, day="2026-12-25")
        with self.assert_error("load_corridor_mismatch"):
            self.consolidate(load, other_day)

    def test_cancelled_load_releases_its_flows(self) -> None:
        load = self.load()
        flow = self.plan(weight=10000)
        self.consolidate(load, flow)
        self.load_move(load, "cancelled")
        replacement = self.load()
        moved = self.consolidate(replacement, flow)
        self.assertEqual(moved.flow_count, 1)


class FlowBillingTests(FlowTestCase):
    def delivered_flow(
        self, customer: str | None = "ACME"
    ) -> freight_flows.FreightFlow:
        if customer:
            invoicing_customers.add_customer(
                self.store,
                "sam",
                customer,
                "Acme Aggregates",
                credit_limit_cents=1000000,
            )
        flow = self.plan(customer=customer)
        for target in ("in_transit", "arrived", "delivered"):
            freight_flows.transition_flow(self.store, "sam", flow.reference, target)
        return flow

    def test_delivered_flow_bills_through_invoicing(self) -> None:
        flow = self.delivered_flow()
        invoice = freight_loads.invoice_flow(self.store, "sam", flow.reference)
        self.assertEqual((invoice.status, invoice.total_cents), ("draft", 30080))
        detail = invoicing.invoice_detail(self.store, invoice.reference)
        self.assertEqual(detail["lines"][0]["flow"], flow.reference)  # type: ignore[index]
        self.assertIsNone(detail["lines"][0]["consignment"])  # type: ignore[index]
        with self.assert_error("flow_already_invoiced"):
            freight_loads.invoice_flow(self.store, "sam", flow.reference)
        issued = invoicing.issue_invoice(
            self.store, "sam", invoice.reference, issued_on=DAY
        )
        self.assertEqual(issued.balance_cents, 30080)

    def test_flow_billing_rejections(self) -> None:
        flow = self.plan()
        with self.assert_error("flow_not_delivered"):
            freight_loads.invoice_flow(self.store, "sam", flow.reference)
        anonymous = self.delivered_flow(customer=None)
        with self.assert_error("flow_no_customer"):
            freight_loads.invoice_flow(self.store, "sam", anonymous.reference)


class FlowReportTests(FlowTestCase):
    def test_corridors_hubs_and_bottlenecks(self) -> None:
        self.plan()
        self.plan(weight=10000)
        cancelled = self.plan(weight=5000)
        self.move(cancelled, "cancelled")
        report = freight_flow_reports.flow_report(self.store, DAY, DAY)
        self.assertEqual((report["flows"], report["weight_kg"]), (2, 50000))
        corridor = report["corridors"][0]  # type: ignore[index]
        self.assertEqual(corridor["revenue_cents"], 30080 + 7520)
        hubs = {hub["terminal"]: hub for hub in report["hubs"]}  # type: ignore[union-attr]
        self.assertEqual(hubs["BRKT"]["handled_kg"], 50000)
        self.assertEqual(hubs["BRKT"]["utilization_percent"], 10.0)
        bottleneck = report["bottlenecks"][0]  # type: ignore[index]
        self.assertEqual(bottleneck["section"], "ALP-BRK")
        self.assertFalse(report["partial"])
        self.section_kg("ALP", "BRK", 40000)
        over = freight_flow_reports.flow_report(self.store, DAY, DAY)
        self.assertTrue(over["partial"])
        self.assertEqual(over["bottlenecks"][0]["utilization_percent"], 125.0)  # type: ignore[index]


class FlowCliTests(FlowTestCase):
    def run_cli(self, *argv: str) -> str:
        code, out, err = self.run_cli_text(*argv)
        self.assertEqual(code, 0, err)
        return out

    def test_flow_commands_end_to_end(self) -> None:
        out = self.run_cli(
            "--json",
            "--actor",
            "sam",
            "freight",
            "flow-plan",
            "ALPT",
            "CRDT",
            "--commodity",
            "timber",
            "--weight-kg",
            "40000",
            "--rate-per-tonne-km",
            "0.05",
            "--on",
            DAY,
        )
        reference = json.loads(out)["reference"]
        out = self.run_cli("--json", "freight", "flow-show", reference)
        self.assertEqual(json.loads(out)["total_cents"], 30080)
        out = self.run_cli(
            "--json", "freight", "flow-report", "--from", DAY, "--to", DAY
        )
        self.assertEqual(json.loads(out)["weight_kg"], 40000)
        self.run_cli(
            "--actor",
            "sam",
            "freight",
            "terminal-add",
            "DUNT",
            "DUN",
            "Dunmore terminal",
            "--capacity-kg",
            "100000",
            "--handling-fee",
            "1.50",
        )
        out = self.run_cli("freight", "terminal-list")
        self.assertIn("code=DUNT", out)
