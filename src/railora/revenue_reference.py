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
from railora.revenue_standards_more import more_standards


def _standards() -> dict[str, values.Report]:
    """Revenue limits read back from the domain constants."""
    return {
        **reference_table.standards_table(
            {
                "channels": (
                    "catalogue channels",
                    ", ".join(revenue.CHANNELS),
                    "codes",
                    "all sells through every channel",
                ),
                "class_scopes": (
                    "catalogue class scopes",
                    ", ".join(revenue.CLASS_SCOPES),
                    "codes",
                    "any sells both classes",
                ),
                "lifecycle": (
                    "catalogue and policy lifecycle",
                    ", ".join(revenue.LIFECYCLE_STATUSES),
                    "codes",
                    "activation is a second person; retirement keeps the row",
                ),
                "max_discount": (
                    "maximum catalogue discount",
                    revenue.MAX_DISCOUNT_BP,
                    "basis points",
                    "the price floor binds below this in any case",
                ),
                "advance_window": (
                    "advance purchase window",
                    f"0-{revenue.MAX_ADVANCE_DAYS}",
                    "days of notice",
                    "stated per entry as minimum and maximum",
                ),
                "rule_kinds": (
                    "pricing rule kinds",
                    ", ".join(pricing.RULE_KINDS),
                    "codes",
                    "the threshold means what the kind measures",
                ),
                "adjustment_range": (
                    "pricing adjustment range",
                    f"{pricing.MIN_ADJUSTMENT_BP}..{pricing.MAX_ADJUSTMENT_BP}",
                    "basis points",
                    "signed; zero is refused as not a rule",
                ),
                "peak_hours": (
                    "peak departure hours",
                    ", ".join(str(hour) for hour in pricing.PEAK_HOURS),
                    "hours",
                    "peak rules also need their load threshold",
                ),
                "price_floor": (
                    "dynamic price floor",
                    pricing.PRICE_FLOOR_BP,
                    "basis points of leg price",
                    "compounding discounts bind here and the quote says so",
                ),
                "price_ceiling": (
                    "dynamic price ceiling",
                    pricing.PRICE_CEILING_BP,
                    "basis points of leg price",
                    "surcharges answer demand, they do not triple by accident",
                ),
                "quota_statuses": (
                    "quota lifecycle",
                    ", ".join(quotas.QUOTA_STATUSES),
                    "codes",
                    "closed quotas refuse managed sales with the figures",
                ),
                "max_quota_seats": (
                    "maximum quota seats",
                    quotas.MAX_QUOTA_SEATS,
                    "seats",
                    "one quota per entry, service and class",
                ),
                "account_statuses": (
                    "corporate account lifecycle",
                    ", ".join(corporate.ACCOUNT_STATUSES),
                    "codes",
                    "closure refuses while exposure remains",
                ),
                "charge_statuses": (
                    "corporate charge lifecycle",
                    ", ".join(corporate.CHARGE_STATUSES),
                    "codes",
                    "paid follows the invoice, never precedes it",
                ),
                "max_corporate_discount": (
                    "maximum corporate discount",
                    corporate.MAX_CORPORATE_DISCOUNT_BP,
                    "basis points",
                    "applied once when a ticket charge is priced",
                ),
                "agreement_statuses": (
                    "allocation agreement lifecycle",
                    ", ".join(allocation.AGREEMENT_STATUSES),
                    "codes",
                    "one live share per operator and scope",
                ),
                "run_statuses": (
                    "allocation run lifecycle",
                    ", ".join(allocation.RUN_STATUSES),
                    "codes",
                    "approval is a second person; settlement is dated",
                ),
                "share_total": (
                    "allocation share total",
                    10000,
                    "basis points",
                    "network-wide shares covering a period sum to the whole",
                ),
                "forecast_bases": (
                    "forecast bases",
                    ", ".join(allocation.FORECAST_BASES),
                    "codes",
                    "the basis is stated so a miss can be learned from",
                ),
                "survey_statuses": (
                    "evasion survey lifecycle",
                    ", ".join(allocation.SURVEY_STATUSES),
                    "codes",
                    "accepted surveys are the quoted figure",
                ),
                "scenario_loads": (
                    "catalogue scenario load points",
                    ", ".join(str(load) for load in scenarios.SCENARIO_LOADS_BP),
                    "basis points of capacity",
                    "expected revenue is priced at each stated load",
                ),
                "max_elasticity": (
                    "maximum stated elasticity",
                    scenarios.MAX_ELASTICITY_BP,
                    "basis points per basis point",
                    "elasticity is stated by the caller, never assumed",
                ),
                "tier_discounts": (
                    "loyalty tier discounts",
                    ", ".join(
                        f"{tier} {bp}bp" for tier, bp in links.TIER_DISCOUNT_BP.items()
                    ),
                    "basis points off the quoted price",
                    "the standing offer beside any loyalty rule",
                ),
                "points_earning": (
                    "points earned per purchase",
                    "1 per whole dollar retained",
                    "points",
                    "priced in the member quote before payment",
                ),
                "catalogue_board": (
                    "catalogue board",
                    "live offers, expiry, gaps",
                    "report",
                    "partial when an entry expires inside thirty days",
                ),
                "yield_board": (
                    "yield board",
                    "retained revenue and average fare",
                    "report",
                    "partial when the period retained nothing",
                ),
                "refund_exposure_board": (
                    "refund exposure board",
                    "future tickets and refundable money",
                    "report",
                    "a liability figure, not a refund forecast",
                ),
                "quota_board": (
                    "quota board",
                    "advance quotas by fullness",
                    "report",
                    "exhausted quotas named before nearly-full ones",
                ),
                "corporate_board": (
                    "corporate board",
                    "exposure, headroom, ageing",
                    "report",
                    "partial when charges age past terms",
                ),
                "allocation_board": (
                    "allocation board",
                    "shares covering today, runs waiting",
                    "report",
                    "incomplete shares block settlement honestly",
                ),
                "forecast_board": (
                    "forecast board",
                    "published forecasts against actuals",
                    "report",
                    "missed confidence named by forecast",
                ),
                "evasion_board": (
                    "evasion board",
                    "leakage beside checks and recovery",
                    "report",
                    "partial when leakage exceeds recovery",
                ),
                "revenue_mix_board": (
                    "revenue mix board",
                    "period money by stream",
                    "report",
                    "shares in basis points of the whole",
                ),
                "rule_board": (
                    "rule board",
                    "rules by kind and spread",
                    "report",
                    "draft rules answer partial",
                ),
                "channel_board": (
                    "channel board",
                    "live entries by channel",
                    "report",
                    "uncovered channels named",
                ),
                "concentration_board": (
                    "concentration board",
                    "corporate exposure concentration",
                    "report",
                    "suspended exposure separated and partial",
                ),
                "member_board": (
                    "member board",
                    "loyalty tiers beside loyalty rules",
                    "report",
                    "gaps between audience and offer named",
                ),
                "elasticity_scenario": (
                    "elasticity scenario",
                    "fare change at stated elasticity",
                    "report",
                    "verdict earns, costs or neutral",
                ),
                "breakeven_scenario": (
                    "break-even scenario",
                    "elasticity that stops earning",
                    "report",
                    "one threshold for the whole argument",
                ),
                "catalogue_scenario": (
                    "catalogue scenario",
                    "expected revenue as train fills",
                    "report",
                    "peak load named either way",
                ),
                "refund_scenario": (
                    "refund scenario",
                    "retained curve by notice hour",
                    "report",
                    "steepest step is the complaint cliff",
                ),
                "quota_scenario": (
                    "quota scenario",
                    "cap against stated demand",
                    "report",
                    "spill priced at the entry fare",
                ),
                "corporate_scenario": (
                    "corporate scenario",
                    "account after one more charge",
                    "report",
                    "fits only inside headroom and active",
                ),
                "allocation_scenario": (
                    "allocation scenario",
                    "share shift between operators",
                    "report",
                    "deltas sum to zero by construction",
                ),
                "forecast_scenario": (
                    "forecast scenario",
                    "forecast restated at growth",
                    "report",
                    "confidence claim kept beside expectation",
                ),
                "evasion_scenario": (
                    "evasion scenario",
                    "inspection uplift recovery",
                    "report",
                    "uplift and recovery both stated",
                ),
                "fare_calendar": (
                    "fare calendar",
                    "entry priced by notice days",
                    "report",
                    "waiting cost stated in cents",
                ),
                "entry_comparison": (
                    "entry comparison",
                    "two entries on one leg",
                    "report",
                    "cheaper offer's conditions stay visible",
                ),
                "policy_comparison": (
                    "policy comparison",
                    "two policies at one notice",
                    "report",
                    "more generous policy named",
                ),
                "operator_history": (
                    "operator history",
                    "agreements and settled lines",
                    "report",
                    "frozen registers, not remembered totals",
                ),
                "forecast_calibration": (
                    "forecast calibration",
                    "confidence against accuracy",
                    "report",
                    "mean gap measures optimism",
                ),
                "member_quote": (
                    "member quote",
                    "managed quote for a loyalty member",
                    "report",
                    "tier discount and points stated",
                ),
                "pass_comparison": (
                    "pass comparison",
                    "season pass against singles",
                    "report",
                    "break-even trips named",
                ),
                "quota_inventory": (
                    "quota inventory",
                    "quota beside inventory buckets",
                    "report",
                    "disagreements named, not averaged",
                ),
                "group_quote": (
                    "group quote",
                    "party priced together",
                    "report",
                    "quota judged for every seat at once",
                ),
                "method_table": (
                    "arithmetic method table",
                    "statement, example, used-by, guard",
                    "report",
                    "worked examples recompute live",
                ),
                "audit_trail_standard": (
                    "revenue audit trail",
                    "revenue-prefixed actions newest first",
                    "report",
                    "every mutation audits in its transaction",
                ),
            }
        ),
        **more_standards(),
    }


serving = reference_table.ReferenceServing(HANDBOOK, GLOSSARY, _standards)
serving.install(globals())
