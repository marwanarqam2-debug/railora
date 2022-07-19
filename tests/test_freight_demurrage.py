"""Freight delivery proof and demurrage past the free storage days."""

from __future__ import annotations

import unittest
from datetime import date

from railora import freight, freight_reports
from railora_fixtures import DAY, TicketingTestCase, build_freight_service


class DemurrageTests(TicketingTestCase):
    def setUp(self) -> None:
        super().setUp()
        build_freight_service(self.store, through_to_crd=True)

    def in_transit(self, weight_kg: int = 6000) -> freight.Consignment:
        consignment = self.book_freight(weight_kg=weight_kg)
        for target in ("loaded", "in_transit"):
            consignment = freight.transition_consignment(
                self.store, "sam", consignment.reference, target
            )
        return consignment

    def deliver(self, reference: str, on_date: str) -> freight.Consignment:
        return freight.deliver_consignment(
            self.store,
            "sam",
            reference,
            received_by="Ada Lovelace",
            proof="POD-42",
            on_date=on_date,
        )

    def test_free_days_then_per_tonne_day_charge(self) -> None:
        # Service 2022-12-24; free through 12-26. Delivering 12-29 is
        # 3 chargeable days at 6 tonnes * 150 = 2700.
        delivered = self.deliver(self.in_transit().reference, "2026-12-29")
        self.assertEqual(delivered.demurrage_cents, 2700)
        self.assertEqual(delivered.total_cents, delivered.price_cents + 2700)
        self.assertEqual(delivered.delivered_to, "Ada Lovelace")
        self.assertEqual(delivered.delivery_proof, "POD-42")
        events = freight_reports.consignment_events(self.store, delivered.reference)
        self.assertIn("demurrage 27.00", events[-1].note)

    def test_tonnes_round_up_and_free_period_is_free(self) -> None:
        self.assertEqual(freight.demurrage_cents(1, DAY, date(2026, 12, 26)), 0)
        self.assertEqual(freight.demurrage_cents(1001, DAY, date(2026, 12, 27)), 300)
        delivered = self.deliver(self.in_transit(weight_kg=1000).reference, "2026-12-26")
        self.assertEqual(delivered.demurrage_cents, 0)

    def test_proof_required_and_no_early_delivery(self) -> None:
        consignment = self.in_transit()
        with self.assert_error("delivery_proof_required"):
            freight.transition_consignment(self.store, "sam", consignment.reference, "delivered")
        with self.assert_error("delivery_before_service"):
            self.deliver(consignment.reference, "2026-12-23")
        with self.assertRaises(Exception) as caught:
            freight.deliver_consignment(
                self.store,
                "sam",
                consignment.reference,
                received_by="  ",
                proof="POD-1",
                on_date=DAY,
            )
        self.assertEqual(getattr(caught.exception, "code", ""), "validation_error")

    def test_report_states_demurrage_apart(self) -> None:
        self.deliver(self.in_transit().reference, "2026-12-29")
        report = freight_reports.freight_report(self.store, DAY, DAY)
        self.assertEqual(report["demurrage_cents"], 2700)
        self.assertEqual(report["demurrage"], "27.00")
        self.assertEqual(report["revenue_cents"], 72000)


if __name__ == "__main__":
    unittest.main()
