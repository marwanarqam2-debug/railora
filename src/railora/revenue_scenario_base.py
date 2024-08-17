"""Shared scenario helpers: bounded inputs and entry quotes."""

from __future__ import annotations

from railora import revenue, values
from railora import revenue_pricing as pricing
from railora.records import money_fields
from railora.store import Store

MAX_ELASTICITY_BP = 30000


def _bounded(value: int, field: str, low: int, high: int) -> int:
    return values.int_range(value, field, low, high)


def _entry_quote(
    store: Store,
    entry: revenue.CatalogueEntry,
    leg: tuple[str, str, str, str],
    **extra: object,
) -> values.Report:
    """Managed quote for an entry on its own channel and class scope.

    Channel and travel class come from the entry itself, so a
    scenario prices the offer passengers on that channel meet,
    not an idealised version of it.
    """
    origin, destination, travel_date, purchase_date = leg
    return pricing.managed_quote(
        store,
        pricing.QuoteRequest(
            catalogue_code=entry.code,
            origin=origin,
            destination=destination,
            travel_date=travel_date,
            purchase_date=purchase_date,
            travel_class="first" if entry.travel_class == "first" else "standard",
            channel=entry.channel if entry.channel != "all" else "online",
            **extra,  # type: ignore[arg-type]
        ),
    )


def elasticity_scenario(
    *,
    price_cents: int,
    tickets: int,
    price_change_bp: int,
    elasticity_bp: int,
) -> values.Report:
    """One fare change judged against stated demand elasticity.

    Method: demand movement is price movement times elasticity,
    signed against the fare; volume is floored at zero because a
    railway cannot sell negative tickets however elastic the
    market is claimed to be. Revenue compares priced volume at
    both fares in exact cents, so rounding never decides the
    verdict on its own.

    ``elasticity_bp`` is demand movement per price movement:
    10000 means a 10% rise loses 10% of demand. Revenue after is
    priced tickets at the new fare, rounded the way money is;
    the verdict names whether the change earns or costs.
    """
    fare = _bounded(price_cents, "price_cents", 1, 10**9)
    volume = _bounded(tickets, "tickets", 0, 10**7)
    change = _bounded(price_change_bp, "price_change_bp", -9000, 30000)
    elasticity = _bounded(elasticity_bp, "elasticity_bp", 0, MAX_ELASTICITY_BP)
    demand_bp = -(change * elasticity // 10000)
    new_fare = revenue.adjusted_cents(fare, change)
    new_volume = max(
        volume + revenue.share_cents(volume, demand_bp)
        if demand_bp >= 0
        else volume - revenue.share_cents(volume, -demand_bp),
        0,
    )
    before = fare * volume
    after = new_fare * new_volume
    return {
        "price_change_bp": change,
        "elasticity_bp": elasticity,
        "demand_change_bp": demand_bp,
        "tickets_before": volume,
        "tickets_after": new_volume,
        **money_fields(
            fare_before=fare,
            fare_after=new_fare,
            revenue_before=before,
            revenue_after=after,
            revenue_delta=after - before,
        ),
        "revenue_delta_cents": after - before,
        "verdict": "earns"
        if after > before
        else "costs"
        if after < before
        else "neutral",
        "partial": after < before,
    }
