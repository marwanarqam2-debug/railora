"""Revenue handbook, glossary and standards.

The revenue desk, the booking desk and finance share words --
catalogue entry, load factor, quota, exposure, retained revenue,
leakage -- that must mean one thing when a price is argued over.
Each handbook topic states the working method, each glossary term
is pinned to the meaning the code enforces, and each standard is
read back from the domain constants themselves, so guidance and
refusal stay aligned.
"""

from __future__ import annotations

import railora.reference_table as reference_table
import railora.revenue as revenue
import railora.values as values
from railora import revenue_allocation as allocation
from railora import revenue_corporate as corporate
from railora import revenue_links as links
from railora import revenue_pricing as pricing
from railora import revenue_quotas as quotas
from railora import revenue_scenarios as scenarios
from railora.revenue_glossary import GLOSSARY as GLOSSARY
from railora.revenue_handbook import HANDBOOK as HANDBOOK


def _standards() -> dict[str, values.Report]:
    """Revenue limits read back from the domain constants."""
    return {
        "channels": {
            "standard": "catalogue channels",
            "value": ", ".join(revenue.CHANNELS),
            "unit": "codes",
            "note": "all sells through every channel",
        },
        "class_scopes": {
            "standard": "catalogue class scopes",
            "value": ", ".join(revenue.CLASS_SCOPES),
            "unit": "codes",
            "note": "any sells both classes",
        },
        "lifecycle": {
            "standard": "catalogue and policy lifecycle",
            "value": ", ".join(revenue.LIFECYCLE_STATUSES),
            "unit": "codes",
            "note": "activation is a second person; retirement keeps the row",
        },
        "max_discount": {
            "standard": "maximum catalogue discount",
            "value": revenue.MAX_DISCOUNT_BP,
            "unit": "basis points",
            "note": "the price floor binds below this in any case",
        },
        "advance_window": {
            "standard": "advance purchase window",
            "value": f"0-{revenue.MAX_ADVANCE_DAYS}",
            "unit": "days of notice",
            "note": "stated per entry as minimum and maximum",
        },
        "rule_kinds": {
            "standard": "pricing rule kinds",
            "value": ", ".join(pricing.RULE_KINDS),
            "unit": "codes",
            "note": "the threshold means what the kind measures",
        },
        "adjustment_range": {
            "standard": "pricing adjustment range",
            "value": f"{pricing.MIN_ADJUSTMENT_BP}..{pricing.MAX_ADJUSTMENT_BP}",
            "unit": "basis points",
            "note": "signed; zero is refused as not a rule",
        },
        "peak_hours": {
            "standard": "peak departure hours",
            "value": ", ".join(str(hour) for hour in pricing.PEAK_HOURS),
            "unit": "hours",
            "note": "peak rules also need their load threshold",
        },
        "price_floor": {
            "standard": "dynamic price floor",
            "value": pricing.PRICE_FLOOR_BP,
            "unit": "basis points of leg price",
            "note": "compounding discounts bind here and the quote says so",
        },
        "price_ceiling": {
            "standard": "dynamic price ceiling",
            "value": pricing.PRICE_CEILING_BP,
            "unit": "basis points of leg price",
            "note": "surcharges answer demand, they do not triple by accident",
        },
        "quota_statuses": {
            "standard": "quota lifecycle",
            "value": ", ".join(quotas.QUOTA_STATUSES),
            "unit": "codes",
            "note": "closed quotas refuse managed sales with the figures",
        },
        "max_quota_seats": {
            "standard": "maximum quota seats",
            "value": quotas.MAX_QUOTA_SEATS,
            "unit": "seats",
            "note": "one quota per entry, service and class",
        },
        "account_statuses": {
            "standard": "corporate account lifecycle",
            "value": ", ".join(corporate.ACCOUNT_STATUSES),
            "unit": "codes",
            "note": "closure refuses while exposure remains",
        },
        "charge_statuses": {
            "standard": "corporate charge lifecycle",
            "value": ", ".join(corporate.CHARGE_STATUSES),
            "unit": "codes",
            "note": "paid follows the invoice, never precedes it",
        },
        "max_corporate_discount": {
            "standard": "maximum corporate discount",
            "value": corporate.MAX_CORPORATE_DISCOUNT_BP,
            "unit": "basis points",
            "note": "applied once when a ticket charge is priced",
        },
        "agreement_statuses": {
            "standard": "allocation agreement lifecycle",
            "value": ", ".join(allocation.AGREEMENT_STATUSES),
            "unit": "codes",
            "note": "one live share per operator and scope",
        },
        "run_statuses": {
            "standard": "allocation run lifecycle",
            "value": ", ".join(allocation.RUN_STATUSES),
            "unit": "codes",
            "note": "approval is a second person; settlement is dated",
        },
        "share_total": {
            "standard": "allocation share total",
            "value": 10000,
            "unit": "basis points",
            "note": "network-wide shares covering a period sum to the whole",
        },
        "forecast_bases": {
            "standard": "forecast bases",
            "value": ", ".join(allocation.FORECAST_BASES),
            "unit": "codes",
            "note": "the basis is stated so a miss can be learned from",
        },
        "survey_statuses": {
            "standard": "evasion survey lifecycle",
            "value": ", ".join(allocation.SURVEY_STATUSES),
            "unit": "codes",
            "note": "accepted surveys are the quoted figure",
        },
        "scenario_loads": {
            "standard": "catalogue scenario load points",
            "value": ", ".join(str(load) for load in scenarios.SCENARIO_LOADS_BP),
            "unit": "basis points of capacity",
            "note": "expected revenue is priced at each stated load",
        },
        "max_elasticity": {
            "standard": "maximum stated elasticity",
            "value": scenarios.MAX_ELASTICITY_BP,
            "unit": "basis points per basis point",
            "note": "elasticity is stated by the caller, never assumed",
        },
        "tier_discounts": {
            "standard": "loyalty tier discounts",
            "value": ", ".join(f"{tier} {bp}bp" for tier, bp in links.TIER_DISCOUNT_BP.items()),
            "unit": "basis points off the quoted price",
            "note": "the standing offer beside any loyalty rule",
        },
        "points_earning": {
            "standard": "points earned per purchase",
            "value": "1 per whole dollar retained",
            "unit": "points",
            "note": "priced in the member quote before payment",
        },
        "handbook_topics": {
            "standard": "revenue handbook topics",
            "value": len(HANDBOOK),
            "unit": "topics",
            "note": "guidance served from the same constants the domain enforces",
        },
        "glossary_terms": {
            "standard": "revenue glossary terms",
            "value": len(GLOSSARY),
            "unit": "terms",
            "note": "each term pinned to the meaning the code enforces",
        },
    }


serving = reference_table.ReferenceServing(HANDBOOK, GLOSSARY, _standards)
serving.install(globals())
