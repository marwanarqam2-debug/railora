"""Lost property registration, claims, return and disposal."""

from __future__ import annotations

import unittest

from railora_fixtures import DAY, TicketingTestCase

from railora import lost_property
from railora.errors import RailoraError


class LostPropertyTests(TicketingTestCase):
    def register(self, **overrides: object) -> lost_property.FoundItem:
        register_options: dict[str, object] = {
            "found_at_station": "BRK",
            "found_on": DAY,
            "service_code": "IC1",
            "estimated_value_cents": 4000,
        }
        register_options.update(overrides)
        return lost_property.register_item(
            self.store,
            "sam",
            "bag",
            "Blue rucksack with a torn left strap",
            **register_options,  # type: ignore[arg-type]
        )

    def test_register_reference_and_retention(self) -> None:
        registered = self.register()
        self.assertTrue(registered.reference.startswith("LP"))
        self.assertEqual(registered.status, "stored")
        self.assertEqual(registered.retention_until, "2027-03-24")
        listed = lost_property.list_items(self.store, station="BRK")
        self.assertEqual([row.reference for row in listed], [registered.reference])

    def test_claim_approved_by_second_person_with_id(self) -> None:
        item = self.register()
        claimed = lost_property.lodge_claim(
            self.store,
            "pat",
            item.reference,
            claimant="Mina Member",
            proof="Blue rucksack, torn left strap, gym kit inside",
            claimed_on=DAY,
        )
        self.assertEqual(claimed.status, "claim_pending")
        with self.assertRaises(RailoraError) as caught:
            lost_property.decide_claim(
                self.store,
                "sam",
                item.reference,
                approve=True,
                decided_on=DAY,
                identification="passport",
            )
        self.assertEqual(caught.exception.code, "segregation_of_duties")
        returned = lost_property.decide_claim(
            self.store,
            "pat",
            item.reference,
            approve=True,
            decided_on=DAY,
            identification="passport",
        )
        self.assertEqual(returned.status, "returned")
        self.assertEqual(returned.claimed_by, "Mina Member")

    def test_rejected_claim_returns_item_to_store(self) -> None:
        item = self.register()
        lost_property.lodge_claim(
            self.store,
            "pat",
            item.reference,
            claimant="Wrong Person",
            proof="It is red, I think",
            claimed_on=DAY,
        )
        rejected = lost_property.decide_claim(
            self.store,
            "pat",
            item.reference,
            approve=False,
            decided_on=DAY,
            reason="description does not match",
        )
        self.assertEqual(rejected.status, "stored")
        self.assertIsNone(rejected.claimed_by)

    def test_disposal_waits_for_retention_and_witness_for_valuables(self) -> None:
        item = self.register(estimated_value_cents=25000)
        with self.assertRaises(RailoraError) as caught:
            lost_property.dispose_item(
                self.store,
                "pat",
                item.reference,
                disposed_on="2027-01-01",
                method="donated",
                witness="sam",
            )
        self.assertEqual(caught.exception.code, "lost_property_retention")
        with self.assertRaises(RailoraError) as caught:
            lost_property.dispose_item(
                self.store,
                "pat",
                item.reference,
                disposed_on="2027-04-01",
                method="donated",
            )
        self.assertEqual(caught.exception.code, "segregation_of_duties")
        disposed = lost_property.dispose_item(
            self.store,
            "pat",
            item.reference,
            disposed_on="2027-04-01",
            method="donated",
            witness="sam",
        )
        self.assertEqual(disposed.status, "disposed")

    def test_retention_due_search_and_report(self) -> None:
        returned_item = self.register()
        lost_property.lodge_claim(
            self.store,
            "pat",
            returned_item.reference,
            claimant="Mina Member",
            proof="torn strap",
            claimed_on=DAY,
        )
        lost_property.decide_claim(
            self.store,
            "pat",
            returned_item.reference,
            approve=True,
            decided_on=DAY,
            identification="driving licence",
        )
        self.register(found_on="2026-09-01")
        due = lost_property.retention_due(self.store, on_date=DAY)
        self.assertEqual(due["count"], 1)
        public = lost_property.search_items(self.store, category="bag")
        self.assertEqual(public["count"], 1)
        self.assertNotIn("description", public["matches"][0])  # type: ignore[index]
        summary = lost_property.lost_property_report(self.store, "2026-09-01", DAY)
        self.assertEqual(summary["found"], 2)
        self.assertEqual(summary["return_rate_percent"], 50.0)


if __name__ == "__main__":
    unittest.main()
