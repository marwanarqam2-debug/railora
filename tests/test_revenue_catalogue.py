"""Fare catalogue, refund policies and dynamic pricing."""

from __future__ import annotations

from datetime import date

from railora import revenue
from railora import revenue_pricing as pricing
from railora_fixtures import DAY, RevenueTestCase


class PolicyTest(RevenueTestCase):
    def test_refund_quote_reads_the_governing_rung(self) -> None:
        early = revenue.refund_quote(
            self.store, "FLEX", amount_cents=1000, hours_before=72
        )
        self.assert_fields(
            early, tier_min_hours=48, refund_cents=900, retained_cents=100
        )
        late = revenue.refund_quote(
            self.store, "FLEX", amount_cents=1000, hours_before=3
        )
        self.assert_fields(
            late, tier_min_hours=0, refund_cents=0, exchange_fee_cents=500
        )

    def test_duplicate_rung_refused(self) -> None:
        revenue.create_policy(self.store, "sam", "NEW1", name="New")
        revenue.add_tier(self.store, "sam", "NEW1", min_hours=24, refund_bp=5000)
        with self.assert_error("policy_tier_exists"):
            revenue.add_tier(self.store, "sam", "NEW1", min_hours=24, refund_bp=6000)

    def test_active_policy_ladder_is_frozen(self) -> None:
        with self.assert_error("policy_frozen"):
            revenue.add_tier(self.store, "sam", "FLEX", min_hours=12, refund_bp=1000)

    def test_activation_needs_second_person_and_tiers(self) -> None:
        revenue.create_policy(self.store, "sam", "NEW1", name="New")
        with self.assert_error("policy_no_tiers"):
            revenue.set_policy_status(self.store, "pat", "NEW1", "active")
        revenue.add_tier(self.store, "sam", "NEW1", min_hours=0, refund_bp=0)
        with self.assert_error("segregation_of_duties"):
            revenue.set_policy_status(self.store, "sam", "NEW1", "active")
        active = revenue.set_policy_status(self.store, "pat", "NEW1", "active")
        self.assertTrue(active.live)

    def test_duplicate_policy_refused(self) -> None:
        with self.assert_error("policy_exists"):
            revenue.create_policy(self.store, "sam", "FLEX", name="Again")

    def test_quote_below_every_rung_uses_harshest_fee(self) -> None:
        revenue.create_policy(self.store, "sam", "NEW1", name="New")
        revenue.add_tier(
            self.store,
            "sam",
            "NEW1",
            min_hours=24,
            refund_bp=5000,
            exchange_fee_cents=300,
        )
        quote = revenue.refund_quote(
            self.store, "NEW1", amount_cents=1000, hours_before=2
        )
        self.assert_fields(quote, tier_min_hours=None, refund_cents=0)
        self.assertEqual(quote["exchange_fee_cents"], 300)
        self.assertTrue(quote["partial"])

    def test_empty_policy_quote_refused(self) -> None:
        revenue.create_policy(self.store, "sam", "NEW1", name="New")
        with self.assert_error("policy_no_tiers"):
            revenue.refund_quote(self.store, "NEW1", amount_cents=100, hours_before=1)


class CatalogueTest(RevenueTestCase):
    def draft(self, **kwargs: object) -> revenue.CatalogueDraft:
        defaults: dict[str, object] = {
            "code": "NEW1",
            "fare_code": "STD",
            "title": "New offer",
            "valid_from": "2026-01-01",
            "valid_to": "2027-12-31",
        }
        return revenue.CatalogueDraft(**{**defaults, **kwargs})  # type: ignore[arg-type]

    def test_entry_detail_carries_policy_ladder(self) -> None:
        detail = revenue.entry_detail(self.store, "ADV21")
        self.assert_fields(detail, code="ADV21", fare="STD", channel="online")
        self.assertEqual(len(detail["refund_tiers"]), 2)  # type: ignore[arg-type]

    def test_reversed_validity_and_window_refused(self) -> None:
        with self.assert_error("catalogue_validity"):
            revenue.create_entry(
                self.store,
                "sam",
                self.draft(valid_from="2027-01-01", valid_to="2026-01-01"),
            )
        with self.assert_error("catalogue_advance_window"):
            revenue.create_entry(
                self.store, "sam", self.draft(advance_min_days=30, advance_max_days=7)
            )

    def test_duplicate_entry_refused(self) -> None:
        with self.assert_error("catalogue_exists"):
            revenue.create_entry(self.store, "sam", self.draft(code="ADV21"))

    def test_activation_guards(self) -> None:
        revenue.create_entry(self.store, "sam", self.draft())
        with self.assert_error("segregation_of_duties"):
            revenue.set_entry_status(self.store, "sam", "NEW1", "active", on_date=DAY)
        revenue.create_policy(self.store, "sam", "DRAFT1", name="Draft")
        revenue.create_entry(
            self.store, "sam", self.draft(code="NEW2", refund_policy_code="DRAFT1")
        )
        with self.assert_error("policy_not_active"):
            revenue.set_entry_status(self.store, "pat", "NEW2", "active", on_date=DAY)
        revenue.create_entry(
            self.store,
            "sam",
            self.draft(code="OLD1", valid_from="2020-01-01", valid_to="2020-12-31"),
        )
        with self.assert_error("catalogue_expired"):
            revenue.set_entry_status(self.store, "pat", "OLD1", "active", on_date=DAY)

    def test_eligibility_names_every_reason(self) -> None:
        entry = revenue.get_entry(self.store, "ADV21")
        reasons = revenue.eligibility_reasons(
            entry,
            travel_day=date(2026, 12, 24),
            purchase_day=date(2026, 12, 20),
            travel_class="first",
            channel="station",
        )
        self.assertEqual(len(reasons), 2)
        self.assertIn("station", reasons[0])
        self.assertIn("21", reasons[1])

    def test_list_filters(self) -> None:
        self.assertEqual(len(revenue.list_entries(self.store, status="active")), 1)
        self.assertEqual(len(revenue.list_entries(self.store, channel="station")), 0)
        self.assertEqual(len(revenue.list_policies(self.store, status="active")), 1)


class PricingTest(RevenueTestCase):
    def quote(self, **kwargs: object) -> dict[str, object]:
        defaults: dict[str, object] = {
            "catalogue_code": "ADV21",
            "origin": "ALP",
            "destination": "CRD",
            "travel_date": "2027-01-24",
            "purchase_date": "2027-01-01",
        }
        request = pricing.QuoteRequest(**{**defaults, **kwargs})  # type: ignore[arg-type]
        return pricing.managed_quote(self.store, request)

    def test_catalogue_discount_applies(self) -> None:
        quote = self.quote()
        # STD ALP-CRD is 500 + 2 zones * 300 = 1100; 20% off is 880.
        self.assert_fields(quote, leg_price_cents=1100, price_cents=880)
        self.assertTrue(quote["partial"])

    def test_demand_rule_compounds_after_discount(self) -> None:
        self.add_rule()
        quote = self.quote(load_bp=8000)
        self.assertEqual(quote["price_cents"], 968)
        self.assertEqual(len(quote["rules_fired"]), 1)  # type: ignore[arg-type]
        quiet = self.quote(load_bp=1000)
        self.assertEqual(quiet["price_cents"], 880)

    def test_ineligible_quote_refuses_with_reasons(self) -> None:
        with self.assert_error("catalogue_ineligible"):
            self.quote(purchase_date="2027-01-20")

    def test_rule_threshold_validation(self) -> None:
        cases = [
            ("demand", 0),
            ("advance", 50),
            ("group", 100),
            ("weekend", 500),
        ]
        for index, (kind, threshold) in enumerate(cases):
            with self.assert_error("rule_threshold"):
                pricing.create_rule(
                    self.store,
                    "sam",
                    pricing.RuleDraft(
                        catalogue_code="ADV21",
                        name=f"Bad {kind}",
                        kind=kind,
                        threshold_bp=threshold,
                        adjustment_bp=500,
                        priority=50 + index,
                    ),
                )

    def test_zero_adjustment_refused(self) -> None:
        with self.assert_error("rule_adjustment_zero"):
            pricing.create_rule(
                self.store,
                "sam",
                pricing.RuleDraft(
                    catalogue_code="ADV21",
                    name="Flat",
                    kind="weekend",
                    adjustment_bp=0,
                    priority=60,
                ),
            )

    def test_live_priority_is_unique(self) -> None:
        self.add_rule()
        second = pricing.create_rule(
            self.store,
            "sam",
            pricing.RuleDraft(
                catalogue_code="ADV21",
                name="Second",
                kind="weekend",
                adjustment_bp=500,
                priority=10,
            ),
        )
        with self.assert_error("rule_priority_taken"):
            pricing.set_rule_status(self.store, "pat", second.reference, "active")

    def test_rule_activation_second_person(self) -> None:
        rule = pricing.create_rule(
            self.store,
            "sam",
            pricing.RuleDraft(
                catalogue_code="ADV21",
                name="Weekend",
                kind="weekend",
                adjustment_bp=500,
                priority=20,
            ),
        )
        with self.assert_error("segregation_of_duties"):
            pricing.set_rule_status(self.store, "sam", rule.reference, "active")

    def test_weekend_and_group_rules_fire(self) -> None:
        self.add_rule(kind="weekend", threshold_bp=0, adjustment_bp=1000, priority=10)
        # 2027-01-24 is a Sunday.
        self.assertEqual(self.quote()["price_cents"], 968)
        self.add_rule(
            kind="group",
            threshold_bp=400,
            adjustment_bp=-1000,
            priority=20,
            name="Group",
        )
        grouped = self.quote(party_size=4)
        self.assertEqual(grouped["price_cents"], 871)
        self.assertEqual(grouped["party_total_cents"], 871 * 4)

    def test_price_floor_binds(self) -> None:
        self.add_rule(kind="loyalty", threshold_bp=0, adjustment_bp=-9000, priority=10)
        self.add_rule(
            kind="advance",
            threshold_bp=2100,
            adjustment_bp=-9000,
            priority=20,
            name="Early",
        )
        quote = self.quote(loyalty_member=True)
        self.assert_fields(quote, bound_applied="floor", price_cents=55)

    def test_ladder_is_monotonic_under_demand(self) -> None:
        self.add_rule()
        ladder = pricing.price_ladder(
            self.store,
            "ADV21",
            origin="ALP",
            destination="CRD",
            travel_date="2027-01-24",
        )
        self.assertTrue(ladder["monotonic"])
        self.assertEqual(len(ladder["rungs"]), 7)  # type: ignore[arg-type]

    def test_recommended_adjustment_bands(self) -> None:
        self.assertEqual(pricing.recommended_adjustment_bp(9500, 2), 2500)
        self.assertEqual(pricing.recommended_adjustment_bp(6000, 2), 0)
        self.assertEqual(pricing.recommended_adjustment_bp(1000, 30), -1800)

    def test_load_factor_from_live_tickets(self) -> None:
        self.sell()
        self.sell()
        load = pricing.load_factor_bp(self.store, "IC1", DAY, "standard")
        self.assertEqual(load, 2000)

    def test_adjusted_cents_exactness(self) -> None:
        self.assertEqual(revenue.adjusted_cents(105, 1000), 116)
        self.assertEqual(revenue.share_cents(105, 5000), 53)
