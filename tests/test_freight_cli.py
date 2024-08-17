"""Freight dispatch through the CLI: consignments to flows.

The freight group had domain coverage but no suite driving its
own dispatch table. These tests walk it on the freight stage:
a consignment booked on FR1, terminals registered, a flow
planned and priced between them, a load opened over it.
"""

from __future__ import annotations

import unittest

from railora_fixtures import DAY, FreightTestCase


class FreightCliTests(FreightTestCase):
    def ok(self, words: str) -> dict[str, object]:
        """One freight leaf stated as the operator would type it."""
        return self.cli_ok(*words.split())

    def add_terminals(self) -> None:
        self.ok(
            "freight terminal-add ALPT ALP Alpine-terminal --capacity-kg 500000 "
            "--handling-fee 2.50 --dwell-fee 1.00"
        )
        self.ok(
            "freight terminal-add BRKT BRK Brookfield-terminal "
            "--capacity-kg 500000 --handling-fee 2.50"
        )

    def test_book_and_list_consignment(self) -> None:
        booked = self.ok(
            f"freight book FR1 {DAY} ALP BRK --commodity timber --weight-kg 6000 --rate-per-kg 0.12"
        )
        self.assert_fields(booked, commodity="timber", origin="ALP", destination="BRK")
        self.assertEqual(booked["price_cents"], 72000)
        listed = self.cli_list("freight", "list", "FR1", DAY)
        self.assertEqual([row["reference"] for row in listed], [booked["reference"]])

    def test_terminal_registration_states_fees_in_cents(self) -> None:
        self.add_terminals()
        terminals = self.cli_list("freight", "terminal-list")
        by_code = {row["code"]: row for row in terminals}
        self.assertEqual(by_code["ALPT"]["handling_fee_cents_per_tonne"], 250)
        self.assertEqual(by_code["ALPT"]["dwell_fee_cents_per_tonne_day"], 100)
        self.assertEqual(by_code["BRKT"]["station_code"], "BRK")

    def test_flow_plan_prices_distance_and_handling(self) -> None:
        self.add_terminals()
        flow = self.ok(
            "freight flow-plan ALPT BRKT --commodity timber --weight-kg 40000 "
            f"--rate-per-tonne-km 0.05 --on {DAY}"
        )
        self.assert_fields(flow, origin_terminal="ALPT", destination_terminal="BRKT")
        self.assertEqual(flow["distance_m"], 18400)
        self.assertEqual(flow["handling_cents"], 20000)
        flows = self.cli_list("freight", "flow-list", "--on", DAY)
        self.assertEqual([row["reference"] for row in flows], [flow["reference"]])

    def test_load_create_and_list(self) -> None:
        self.add_terminals()
        load = self.ok(f"freight load-create ALPT BRKT --on {DAY} --capacity-kg 100000")
        self.assert_fields(load, status="open", capacity_kg=100000, free_kg=100000)
        loads = self.cli_list("freight", "load-list")
        self.assertEqual([row["reference"] for row in loads], [load["reference"]])

    def test_flow_report_counts_the_corridor(self) -> None:
        self.add_terminals()
        self.ok(
            "freight flow-plan ALPT BRKT --commodity timber --weight-kg 40000 "
            f"--rate-per-tonne-km 0.05 --on {DAY}"
        )
        report = self.cli_ok("freight", "flow-report", "--from", DAY, "--to", DAY)
        corridors = report["corridors"]
        self.assertIsInstance(corridors, list)
        self.assertEqual(corridors[0]["flows"], 1)  # type: ignore[index]
        self.assertGreater(int(corridors[0]["revenue_cents"]), 0)  # type: ignore[index]

    def test_customer_registration_states_credit_in_cents(self) -> None:
        customer = self.ok(
            "freight customer-add WAGCO Wagon-Chemicals --credit-limit 100000.00"
        )
        self.assert_fields(customer, code="WAGCO", credit_limit_cents=10000000)

    def test_booking_on_unknown_service_is_negative(self) -> None:
        words = f"freight book ZZ9 {DAY} ALP BRK --commodity timber --weight-kg 10"
        status, _payload = self.run_cli(*words.split(), "--rate-per-kg", "0.12")
        self.assertIn(status, (1, 2))


if __name__ == "__main__":
    unittest.main()
