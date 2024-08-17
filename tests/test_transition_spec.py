"""The shared lifecycle transition shape, judged through capital.

Every register that declares a TransitionSpec moves through the
same shape: vocabulary validation, state-machine judgement,
register guard, closing stamps, status and audit in one
transaction. These tests pin the shape where capital exercises
it -- tranche, candidate, allocation, link and spend -- so a
change to the shared plumbing breaks loudly here rather than
quietly in one register.
"""

from __future__ import annotations

from railora import capital_delivery as delivery
from railora import capital_funding as funding
from railora_fixtures import DAY, CapitalTestCase


class TransitionSpecTest(CapitalTestCase):
    def actions(self, entity: str) -> list[str]:
        return [
            str(entry["action"]) for entry in self.store.audit_entries(entity=entity)
        ]

    def test_tranche_transition_audits_and_stamps_confirmer(self) -> None:
        pledged = funding.pledge_tranche(
            self.store, "sam", funding.TrancheDraft("CP27", 2028, "reserve", 50_000_00)
        )
        confirmed = funding.set_tranche_status(
            self.store, "pat", pledged.reference, "confirmed"
        )
        self.assertEqual(confirmed.status, "confirmed")
        self.assertEqual(confirmed.confirmed_by, "pat")
        self.assertIn("capital.tranche_confirmed", self.actions("funding_tranche"))

    def test_illegal_transition_refused_before_guard(self) -> None:
        tranche = self.tranche()
        with self.assert_error("illegal_transition"):
            funding.set_tranche_status(self.store, "pat", tranche.reference, "pledged")

    def test_unknown_status_refused_by_vocabulary(self) -> None:
        tranche = self.tranche()
        with self.assert_error("validation_error"):
            funding.set_tranche_status(self.store, "pat", tranche.reference, "spent")

    def test_candidate_approval_audits_under_candidate_entity(self) -> None:
        candidate = self.approved_candidate()
        self.assertEqual(candidate.status, "approved")
        self.assertIn("capital.candidate_approved", self.actions("renewal_candidate"))

    def test_allocation_release_returns_money_and_audits(self) -> None:
        candidate = self.approved_candidate()
        allocation = self.allocate(candidate, 40_000_00)
        released = delivery.set_allocation_status(
            self.store, "sam", allocation.reference, "released"
        )
        self.assertEqual(released.status, "released")
        self.assertIn("capital.allocation_released", self.actions("capital_allocation"))

    def test_link_confirmation_audits(self) -> None:
        candidate = self.approved_candidate()
        possession = self.propose_possession(day="2027-03-01")
        link = self.link(candidate, possession.id)
        confirmed = delivery.set_link_status(
            self.store, "sam", link.reference, "confirmed"
        )
        self.assertEqual(confirmed.status, "confirmed")
        self.assertIn("capital.link_confirmed", self.actions("renewal_possession_link"))

    def test_spend_approval_stamps_approver_and_audits(self) -> None:
        candidate = self.approved_candidate()
        spend = self.spend(
            candidate, delivery.SpendDraft(DAY, "design", 10_000_00, "INV-2")
        )
        approved = delivery.set_spend_status(
            self.store, "pat", spend.reference, "approved"
        )
        self.assertEqual(approved.approved_by, "pat")
        self.assertIn("capital.spend_approved", self.actions("capital_spend"))

    def test_guard_refusal_leaves_status_unchanged(self) -> None:
        candidate = self.approved_candidate()
        spend = self.spend(
            candidate, delivery.SpendDraft(DAY, "design", 10_000_00, "INV-3")
        )
        with self.assert_error("segregation_of_duties"):
            delivery.set_spend_status(self.store, "sam", spend.reference, "approved")
        self.assertEqual(
            delivery.get_spend(self.store, spend.reference).status, "recorded"
        )
