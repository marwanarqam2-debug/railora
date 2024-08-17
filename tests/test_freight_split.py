"""Freight split and merge: weight and price conservation."""

from __future__ import annotations

import unittest

from railora import freight, freight_changes, freight_reports
from railora_fixtures import DAY, FreightTestCase


class FreightSplitTests(FreightTestCase):
    def test_split_conserves_weight_price_and_history(self) -> None:
        original = self.book_freight(weight_kg=6000)
        result = freight_changes.split_consignment(
            self.store, "pat", original.reference, 2500, note="two wagons"
        )
        kept = freight.get_consignment(self.store, original.reference)
        split_ref = result["split"]["reference"]  # type: ignore[index]
        split = freight.get_consignment(self.store, split_ref)  # type: ignore[arg-type]
        self.assertEqual((kept.weight_kg, split.weight_kg), (3500, 2500))
        self.assertEqual(kept.price_cents + split.price_cents, original.price_cents)
        self.assertEqual(split.commodity, "timber")
        self.assertEqual(
            [
                event.status
                for event in freight_reports.consignment_events(
                    self.store, kept.reference
                )
            ],
            ["booked", "amended"],
        )
        split_events = freight_reports.consignment_events(self.store, split.reference)
        self.assertIn(f"split from {original.reference}", split_events[0].note)
        with self.assert_error("split_weight_too_large"):
            freight_changes.split_consignment(self.store, "pat", kept.reference, 3500)

    def test_merge_recombines_and_cancels_the_absorbed_part(self) -> None:
        first = self.book_freight(weight_kg=4000)
        second = self.book_freight(weight_kg=2000)
        merged = freight_changes.merge_consignments(
            self.store, "pat", first.reference, second.reference
        )
        self.assertEqual((merged.weight_kg, merged.price_cents), (6000, 72000))
        absorbed = freight.get_consignment(self.store, second.reference)
        self.assertEqual(absorbed.status, "cancelled")
        events = freight_reports.consignment_events(self.store, second.reference)
        self.assertIn(f"merged into {first.reference}", events[-1].note)
        report = freight_reports.freight_report(self.store, DAY, DAY)
        self.assertEqual(report["revenue_cents"], 72000)

    def test_merge_refuses_mismatches_self_and_loaded(self) -> None:
        first = self.book_freight(weight_kg=1000)
        steel = self.book_freight(weight_kg=1000, commodity="steel")
        with self.assert_error("merge_mismatch"):
            freight_changes.merge_consignments(
                self.store, "pat", first.reference, steel.reference
            )
        with self.assert_error("merge_with_self"):
            freight_changes.merge_consignments(
                self.store, "pat", first.reference, first.reference
            )
        freight.transition_consignment(self.store, "sam", first.reference, "loaded")
        with self.assert_error("consignment_not_booked"):
            freight_changes.split_consignment(self.store, "pat", first.reference, 100)
        with self.assert_error("consignment_not_booked"):
            freight_changes.merge_consignments(
                self.store, "pat", steel.reference, first.reference
            )


if __name__ == "__main__":
    unittest.main()
