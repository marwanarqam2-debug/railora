"""Allocations, possession links, spend and whole-life cost."""

from __future__ import annotations

from railora import capital_delivery as delivery
from railora import capital_funding as funding
from railora import capital_lifecycle as lifecycle
from railora.values import parse_clock
from railora_fixtures import DAY, CapitalTestCase


class AllocationTest(CapitalTestCase):
    def test_allocate_within_every_envelope(self) -> None:
        candidate = self.approved_candidate()
        allocation = self.allocate(candidate, 100_000_00)
        self.assertEqual(allocation.status, "allocated")
        self.assertEqual(allocation.programme_code, "CP27")
        tranche = funding.get_tranche(self.store, self.tranche().reference)
        self.assertEqual(tranche.allocated_cents, 100_000_00)
        self.assertEqual(tranche.unallocated_cents, 300_000_00)

    def test_envelopes_refuse_by_name(self) -> None:
        candidate = self.approved_candidate()
        with self.assert_error("allocation_beyond_estimate"):
            self.allocate_from(candidate, self.tranche(), 100_001_00)
        big = self.approved_candidate(
            "PTS1", reason="condition", estimated_cost_cents=500_000_00
        )
        with self.assert_error("allocation_beyond_tranche"):
            delivery.allocate(
                self.store,
                "sam",
                big.reference,
                self.tranche().reference,
                amount_cents=450_000_00,
            )

    def test_year_headroom_binds(self) -> None:
        first = self.tranche()
        second = funding.pledge_tranche(
            self.store, "sam", funding.TrancheDraft("CP27", 2027, "loan", 400_000_00)
        )
        funding.set_tranche_status(self.store, "pat", second.reference, "confirmed")
        candidate = self.approved_candidate(
            estimated_cost_cents=460_000_00, annual_benefit_cents=90_000_00
        )
        self.allocate_from(candidate, first, 400_000_00)
        with self.assert_error("allocation_beyond_year"):
            self.allocate_from(candidate, second, 60_000_00)

    def test_unapproved_and_unconfirmed_refused(self) -> None:
        candidate = self.candidate()
        with self.assert_error("candidate_not_approved"):
            self.allocate_from(candidate, self.tranche(), 100)
        approved = self.approved_candidate("PTS1", reason="condition")
        pledged = funding.pledge_tranche(
            self.store, "sam", funding.TrancheDraft("CP27", 2028, "reserve", 100_000_00)
        )
        with self.assert_error("tranche_not_confirmed"):
            delivery.allocate(
                self.store,
                "sam",
                approved.reference,
                pledged.reference,
                amount_cents=100,
            )

    def test_release_returns_money(self) -> None:
        candidate = self.approved_candidate()
        allocation = self.allocate(candidate, 50_000_00)
        released = delivery.set_allocation_status(
            self.store, "sam", allocation.reference, "released"
        )
        self.assertEqual(released.status, "released")
        tranche = funding.get_tranche(self.store, self.tranche().reference)
        self.assertEqual(tranche.allocated_cents, 0)
        with self.assert_error("illegal_transition"):
            delivery.set_allocation_status(
                self.store, "sam", allocation.reference, "spent"
            )


class PossessionLinkTest(CapitalTestCase):
    def test_link_on_the_assets_section(self) -> None:
        candidate = self.approved_candidate()
        possession = self.propose_possession(day="2027-03-01")
        link = self.link(candidate, possession.id, note="rail renewal")
        self.assertEqual(link.section, "ALP-BRK")
        self.assertEqual(link.status, "planned")
        with self.assert_error("link_exists"):
            self.link(candidate, possession.id)
        confirmed = delivery.set_link_status(
            self.store, "sam", link.reference, "confirmed"
        )
        self.assertEqual(confirmed.status, "confirmed")

    def test_wrong_section_refused(self) -> None:
        candidate = self.approved_candidate()
        possession = self.propose_possession(
            day="2027-03-01", from_code="BRK", to_code="CRD"
        )
        with self.assert_error("link_section_mismatch"):
            self.link(candidate, possession.id)

    def test_cancelled_possession_refused(self) -> None:
        candidate = self.approved_candidate()
        possession = self.propose_possession(day="2027-03-01")
        from railora import possessions

        possessions.transition_possession(self.store, "sam", possession.id, "cancelled")
        with self.assert_error("possession_cancelled"):
            self.link(candidate, possession.id)


class SpendTest(CapitalTestCase):
    def test_record_approve_reverse(self) -> None:
        candidate = self.approved_candidate()
        spend = self.spend(
            candidate,
            delivery.SpendDraft("2027-03-02", "materials", 90_000_00, "INV-1"),
        )
        with self.assert_error("segregation_of_duties"):
            delivery.set_spend_status(self.store, "sam", spend.reference, "approved")
        approved = delivery.set_spend_status(
            self.store, "pat", spend.reference, "approved"
        )
        self.assertEqual(approved.approved_by, "pat")
        reversed_row = delivery.set_spend_status(
            self.store, "sam", spend.reference, "reversed", note="wrong invoice"
        )
        self.assertEqual(reversed_row.status, "reversed")

    def test_spend_before_approval_refused(self) -> None:
        candidate = self.candidate()
        with self.assert_error("candidate_not_approved"):
            self.spend(candidate, delivery.SpendDraft(DAY, "design", 100))


class WholeLifeTest(CapitalTestCase):
    def test_profile_and_judgement(self) -> None:
        profile = lifecycle.set_profile(
            self.store,
            "sam",
            "RAIL1",
            lifecycle.ProfileDraft(
                maintenance_cents_per_year=5_000_00,
                inspection_cents_per_year=1_000_00,
                failure_cents_per_year=8_000_00,
                residual_value_cents=2_000_00,
                disposal_cost_cents=3_000_00,
            ),
        )
        self.assertEqual(profile.annual_cost_cents, 14_000_00)
        judgement = lifecycle.whole_life_cost(self.store, "RAIL1")
        self.assertTrue(judgement["profile_stated"])
        self.assertEqual(judgement["failure_multiplier"], 3)
        self.assertEqual(judgement["cheaper"], "renew")
        self.assertGreater(int(str(judgement["saving_cents"])), 0)
        self.assertFalse(judgement["partial"])

    def test_unprofiled_asset_is_partial(self) -> None:
        judgement = lifecycle.whole_life_cost(self.store, "SIG1", years=10)
        self.assertFalse(judgement["profile_stated"])
        self.assertTrue(judgement["partial"])
        self.assertEqual(judgement["years"], 10)

    def test_restate_profile_whole(self) -> None:
        lifecycle.set_profile(
            self.store,
            "sam",
            "PTS1",
            lifecycle.ProfileDraft(maintenance_cents_per_year=100),
        )
        restated = lifecycle.set_profile(
            self.store,
            "pat",
            "PTS1",
            lifecycle.ProfileDraft(maintenance_cents_per_year=200),
        )
        self.assertEqual(restated.maintenance_cents_per_year, 200)
        self.assertEqual(restated.updated_by, "pat")
        self.assertEqual(len(lifecycle.list_profiles(self.store)), 1)

    def test_sensitivity_across_discount_rates(self) -> None:
        lifecycle.set_profile(
            self.store,
            "sam",
            "RAIL1",
            lifecycle.ProfileDraft(
                maintenance_cents_per_year=5_000_00,
                failure_cents_per_year=8_000_00,
            ),
        )
        judged = lifecycle.sensitivity(self.store, "RAIL1")
        self.assertEqual(judged["rates_bp"], [0, 175, 350, 700])
        self.assertEqual(len(judged["rows"]), 4)  # type: ignore[arg-type]
        self.assertFalse(judged["partial"])
        self.assertIn("verdict_stable", judged)
        custom = lifecycle.sensitivity(self.store, "RAIL1", rates_bp=(350,))
        self.assertTrue(custom["verdict_stable"])
        with self.assert_error("sensitivity_rates"):
            lifecycle.sensitivity(self.store, "RAIL1", rates_bp=())

    def test_possession_clock_helper_sanity(self) -> None:
        # The fixture possession helper parses clocks; stated here so
        # a helper change breaks loudly beside its capital user.
        self.assertEqual(parse_clock("22:00"), 1320)
