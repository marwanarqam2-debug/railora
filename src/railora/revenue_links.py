"""Revenue links: managed fares beside loyalty, passes and inventory.

A catalogue entry does not sell in a vacuum. The same passenger
may hold loyalty points, a season pass, or a group booking; the
same seat sits inside nested inventory buckets as well as under
an advance quota. These reports put the managed fare beside
those registers so the desk answers the passenger's actual
question -- which of my options is cheapest, and may I still
buy it -- from one set of figures instead of three screens.
"""

from __future__ import annotations

from dataclasses import dataclass

from railora import inventory, loyalty, passes, records, revenue, values
from railora import revenue_pricing as pricing
from railora import revenue_quotas as quotas
from railora.records import money_fields
from railora.store import Store

TIER_DISCOUNT_BP = {"bronze": 0, "silver": 500, "gold": 1000}


@dataclass(frozen=True)
class Journey:
    """One leg as the booking desk asks it, shared by link reports."""

    catalogue_code: str
    origin: str
    destination: str
    travel_date: str
    purchase_date: str

    def quote_request(self, **extra: object) -> pricing.QuoteRequest:
        """The managed-quote request this journey names."""
        return pricing.QuoteRequest(
            catalogue_code=self.catalogue_code,
            origin=self.origin,
            destination=self.destination,
            travel_date=self.travel_date,
            purchase_date=self.purchase_date,
            **extra,  # type: ignore[arg-type]
        )


def member_quote(
    store: Store, member_code: str, journey: Journey, *, on_date: str | None = None
) -> values.Report:
    """A managed quote for a named loyalty member, tier stated.

    Method: balance and tier read live from loyalty lots; the
    quote runs with the loyalty flag so rules fire as at sale;
    tier discount applies to the quoted price, and points earn
    on the tier price actually paid.

    The quote itself runs through the pricing rules with the
    loyalty flag set, so a loyalty rule fires exactly as it
    would at sale. The member's tier discount is stated beside
    it as the standing offer, and points the purchase would earn
    are priced at one point per whole dollar retained.
    """
    balance = loyalty.points_balance(store, member_code, on_date=on_date)
    tier = str(balance["tier"])
    quote = pricing.managed_quote(store, journey.quote_request(loyalty_member=True))
    price = int(str(quote["price_cents"]))
    tier_price = revenue.adjusted_cents(price, -TIER_DISCOUNT_BP[tier])
    return {
        "member": balance["member"],
        "member_status": balance["status"],
        "tier": tier,
        "balance_points": balance["balance_points"],
        "expiring_within_30_days": balance["expiring_within_30_days"],
        "catalogue": journey.catalogue_code.strip().upper(),
        **money_fields(
            quoted_price=price,
            tier_price=tier_price,
            tier_saving=price - tier_price,
        ),
        "tier_discount_bp": TIER_DISCOUNT_BP[tier],
        "points_earned": tier_price // 100,
        "rules_fired": quote["rules_fired"],
        "partial": balance["status"] != "active",
    }


def pass_comparison(
    store: Store, journey: Journey, *, duration_days: int, trips_per_week: int
) -> values.Report:
    """Season pass against repeated catalogue singles, break-even named.

    Method: pass price through the season multiple on the
    entry fare product, singles through the managed quote,
    break-even rounded up because part of a trip cannot be
    bought to reach it.

    The pass prices through the season multiple on the entry's
    fare product; singles price through the managed quote. The
    break-even trip count is where the pass starts earning, and
    the stated weekly rhythm says whether this passenger reaches
    it inside the pass's life.
    """
    entry = revenue.get_entry(store, journey.catalogue_code)
    duration = passes.require_duration(duration_days)
    weekly = values.int_range(trips_per_week, "trips_per_week", 1, 50)
    pass_cents, _fare_id, first, second = passes.pass_price(
        store,
        entry.fare_code,
        journey.origin,
        journey.destination,
        "first" if entry.travel_class == "first" else "standard",
        duration,
    )
    quote = pricing.managed_quote(
        store,
        pricing.QuoteRequest(
            catalogue_code=entry.code,
            origin=first,
            destination=second,
            travel_date=journey.travel_date,
            purchase_date=journey.purchase_date,
            travel_class="first" if entry.travel_class == "first" else "standard",
            channel=entry.channel if entry.channel != "all" else "online",
        ),
    )
    single = int(str(quote["price_cents"]))
    break_even = -(-pass_cents // single) if single else None
    expected_trips = weekly * duration // 7
    singles_total = single * expected_trips
    return {
        "catalogue": entry.code,
        "duration_days": duration,
        "trips_per_week": weekly,
        "expected_trips": expected_trips,
        "break_even_trips": break_even,
        **money_fields(
            season_pass=pass_cents,
            single_fare=single,
            singles_total=singles_total,
            saving_with_pass=singles_total - pass_cents,
        ),
        "pass_earns": singles_total > pass_cents,
        "partial": entry.status != "active",
    }


def quota_inventory(store: Store, reference: str) -> values.Report:
    """One quota beside the inventory buckets of its service.

    The quota caps managed sales; nested buckets protect seats
    for dearer fares. When the quota's remaining seats exceed
    what inventory can still sell, the cap is decoration; when
    buckets close while quota remains, the entry promises seats
    inventory will not release. Both disagreements are named.
    """
    quota = quotas.get_quota(store, reference)
    view = inventory.inventory_view(
        store,
        quota.service_code,
        quota.service_date,
        travel_class=quota.travel_class,
    )
    available = view["available"]
    buckets = values.report_rows(view["buckets"])
    open_buckets = [b for b in buckets if b["status"] == "open"]
    disagreements: list[str] = []
    if available is not None and quota.remaining > int(str(available)):
        disagreements.append("quota_remaining_exceeds_inventory_available")
    if quota.remaining and buckets and not open_buckets:
        disagreements.append("buckets_closed_with_quota_remaining")
    if view["partial"]:
        disagreements.append("no_inventory_stated")
    return {
        "quota": quota.reference,
        "catalogue": quota.catalogue_code,
        "service": quota.service_code,
        "date": quota.service_date,
        "class": quota.travel_class,
        "quota_seats": quota.quota_seats,
        "quota_sold": quota.sold,
        "quota_remaining": quota.remaining,
        "inventory_capacity": view.get("capacity"),
        "inventory_available": available,
        "open_buckets": len(open_buckets),
        "buckets": buckets,
        "disagreements": disagreements,
        "partial": bool(disagreements),
    }


def group_quote(
    store: Store,
    journey: Journey,
    *,
    party_size: int,
    service_code: str | None = None,
) -> values.Report:
    """A party priced together, quota judged for the whole party.

    Group rules fire on party size inside the managed quote;
    where a service is named the advance quota is judged for
    every seat at once, because a party split by a cap is a
    refusal the desk should give before taking payment.
    """
    party = values.int_range(party_size, "party_size", 1, 500)
    quote = pricing.managed_quote(
        store, journey.quote_request(party_size=party, service_code=service_code)
    )
    verdict: values.Report | None = None
    if service_code:
        verdict = quotas.check_quota(
            store,
            quotas.QuotaSale(
                catalogue_code=journey.catalogue_code,
                service_code=service_code,
                service_date=journey.travel_date,
                seats=party,
            ),
        )
    return {
        "catalogue": journey.catalogue_code.strip().upper(),
        "party_size": party,
        **money_fields(
            per_person=int(str(quote["price_cents"])),
            party_total=int(str(quote["party_total_cents"])),
        ),
        "rules_fired": quote["rules_fired"],
        "quota": verdict,
        "partial": bool(verdict and not verdict["allowed"]),
    }


def member_board(store: Store, *, on_date: str | None = None) -> values.Report:
    """Loyalty tiers beside the loyalty rules that reward them.

    A loyalty pricing rule with no gold members, or gold members
    with no rule, is a promise pointing at nobody. Tiers,
    outstanding points liability and live loyalty rules are
    stated together so the offer can be sized to its audience.
    """
    report = loyalty.loyalty_report(store, on_date=on_date)
    rules = [
        rule
        for rule in pricing.list_rules(store, status="active")
        if rule.kind == "loyalty"
    ]
    tiers = report["tiers"] if isinstance(report["tiers"], dict) else {}
    rewarded = records.as_int(tiers.get("silver", 0)) + records.as_int(
        tiers.get("gold", 0)
    )
    gaps: list[str] = []
    if rules and not rewarded:
        gaps.append("loyalty_rules_without_rewarded_members")
    if rewarded and not rules:
        gaps.append("rewarded_members_without_loyalty_rules")
    return {
        "on_date": report["on_date"],
        "members": report["members"],
        "tiers": tiers,
        "outstanding_points": report["outstanding_points"],
        "outstanding_liability_cents": report["outstanding_liability_cents"],
        "loyalty_rules": [rule.reference for rule in rules],
        "tier_discount_bp": TIER_DISCOUNT_BP,
        "gaps": gaps,
        "partial": bool(gaps),
    }
