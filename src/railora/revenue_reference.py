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
        "catalogue_board": {
            "standard": "catalogue board",
            "value": "live offers, expiry, gaps",
            "unit": "report",
            "note": "partial when an entry expires inside thirty days",
        },
        "yield_board": {
            "standard": "yield board",
            "value": "retained revenue and average fare",
            "unit": "report",
            "note": "partial when the period retained nothing",
        },
        "refund_exposure_board": {
            "standard": "refund exposure board",
            "value": "future tickets and refundable money",
            "unit": "report",
            "note": "a liability figure, not a refund forecast",
        },
        "quota_board": {
            "standard": "quota board",
            "value": "advance quotas by fullness",
            "unit": "report",
            "note": "exhausted quotas named before nearly-full ones",
        },
        "corporate_board": {
            "standard": "corporate board",
            "value": "exposure, headroom, ageing",
            "unit": "report",
            "note": "partial when charges age past terms",
        },
        "allocation_board": {
            "standard": "allocation board",
            "value": "shares covering today, runs waiting",
            "unit": "report",
            "note": "incomplete shares block settlement honestly",
        },
        "forecast_board": {
            "standard": "forecast board",
            "value": "published forecasts against actuals",
            "unit": "report",
            "note": "missed confidence named by forecast",
        },
        "evasion_board": {
            "standard": "evasion board",
            "value": "leakage beside checks and recovery",
            "unit": "report",
            "note": "partial when leakage exceeds recovery",
        },
        "revenue_mix_board": {
            "standard": "revenue mix board",
            "value": "period money by stream",
            "unit": "report",
            "note": "shares in basis points of the whole",
        },
        "rule_board": {
            "standard": "rule board",
            "value": "rules by kind and spread",
            "unit": "report",
            "note": "draft rules answer partial",
        },
        "channel_board": {
            "standard": "channel board",
            "value": "live entries by channel",
            "unit": "report",
            "note": "uncovered channels named",
        },
        "concentration_board": {
            "standard": "concentration board",
            "value": "corporate exposure concentration",
            "unit": "report",
            "note": "suspended exposure separated and partial",
        },
        "member_board": {
            "standard": "member board",
            "value": "loyalty tiers beside loyalty rules",
            "unit": "report",
            "note": "gaps between audience and offer named",
        },
        "elasticity_scenario": {
            "standard": "elasticity scenario",
            "value": "fare change at stated elasticity",
            "unit": "report",
            "note": "verdict earns, costs or neutral",
        },
        "breakeven_scenario": {
            "standard": "break-even scenario",
            "value": "elasticity that stops earning",
            "unit": "report",
            "note": "one threshold for the whole argument",
        },
        "catalogue_scenario": {
            "standard": "catalogue scenario",
            "value": "expected revenue as train fills",
            "unit": "report",
            "note": "peak load named either way",
        },
        "refund_scenario": {
            "standard": "refund scenario",
            "value": "retained curve by notice hour",
            "unit": "report",
            "note": "steepest step is the complaint cliff",
        },
        "quota_scenario": {
            "standard": "quota scenario",
            "value": "cap against stated demand",
            "unit": "report",
            "note": "spill priced at the entry fare",
        },
        "corporate_scenario": {
            "standard": "corporate scenario",
            "value": "account after one more charge",
            "unit": "report",
            "note": "fits only inside headroom and active",
        },
        "allocation_scenario": {
            "standard": "allocation scenario",
            "value": "share shift between operators",
            "unit": "report",
            "note": "deltas sum to zero by construction",
        },
        "forecast_scenario": {
            "standard": "forecast scenario",
            "value": "forecast restated at growth",
            "unit": "report",
            "note": "confidence claim kept beside expectation",
        },
        "evasion_scenario": {
            "standard": "evasion scenario",
            "value": "inspection uplift recovery",
            "unit": "report",
            "note": "uplift and recovery both stated",
        },
        "fare_calendar": {
            "standard": "fare calendar",
            "value": "entry priced by notice days",
            "unit": "report",
            "note": "waiting cost stated in cents",
        },
        "entry_comparison": {
            "standard": "entry comparison",
            "value": "two entries on one leg",
            "unit": "report",
            "note": "cheaper offer's conditions stay visible",
        },
        "policy_comparison": {
            "standard": "policy comparison",
            "value": "two policies at one notice",
            "unit": "report",
            "note": "more generous policy named",
        },
        "operator_history": {
            "standard": "operator history",
            "value": "agreements and settled lines",
            "unit": "report",
            "note": "frozen registers, not remembered totals",
        },
        "forecast_calibration": {
            "standard": "forecast calibration",
            "value": "confidence against accuracy",
            "unit": "report",
            "note": "mean gap measures optimism",
        },
        "member_quote": {
            "standard": "member quote",
            "value": "managed quote for a loyalty member",
            "unit": "report",
            "note": "tier discount and points stated",
        },
        "pass_comparison": {
            "standard": "pass comparison",
            "value": "season pass against singles",
            "unit": "report",
            "note": "break-even trips named",
        },
        "quota_inventory": {
            "standard": "quota inventory",
            "value": "quota beside inventory buckets",
            "unit": "report",
            "note": "disagreements named, not averaged",
        },
        "group_quote": {
            "standard": "group quote",
            "value": "party priced together",
            "unit": "report",
            "note": "quota judged for every seat at once",
        },
        "method_table": {
            "standard": "arithmetic method table",
            "value": "statement, example, used-by, guard",
            "unit": "report",
            "note": "worked examples recompute live",
        },
        "audit_trail_standard": {
            "standard": "revenue audit trail",
            "value": "revenue-prefixed actions newest first",
            "unit": "report",
            "note": "every mutation audits in its transaction",
        },
        "scenario_partial": {
            "standard": "scenario partial answers",
            "value": "costs, spills, exceeds or disagrees",
            "unit": "report",
            "note": "partial names the work, not a fault",
        },
        "link_partial": {
            "standard": "link partial answers",
            "value": "inactive member, disagreed quota, split party",
            "unit": "report",
            "note": "links judge the passenger's actual options",
        },
        "board_partial": {
            "standard": "board partial answers",
            "value": "work found on that board",
            "unit": "report",
            "note": "each board prompts its own act",
        },
        "digest_partial": {
            "standard": "digest partial answer",
            "value": "attention list non-empty",
            "unit": "report",
            "note": "work the list top to bottom",
        },
        "trend_partial": {
            "standard": "trend partial answer",
            "value": "a month retained nothing",
            "unit": "report",
            "note": "incomplete picture, complete arithmetic",
        },
        "snapshot_partial": {
            "standard": "snapshot partial answer",
            "value": "contract violations stand",
            "unit": "report",
            "note": "violations by register, row and field",
        },
        "quote_partial": {
            "standard": "quote partial answer",
            "value": "a bound bound or load unjudged",
            "unit": "report",
            "note": "steps state which and why",
        },
        "ladder_partial": {
            "standard": "ladder partial answer",
            "value": "price curve not monotonic",
            "unit": "report",
            "note": "check before passengers meet it",
        },
        "statement_partial": {
            "standard": "statement partial answer",
            "value": "charges ageing past terms",
            "unit": "report",
            "note": "billing work named before month end",
        },
        "preview_partial": {
            "standard": "preview partial answer",
            "value": "shares short of the whole",
            "unit": "report",
            "note": "shortfall named, nothing frozen",
        },
        "calibration_partial": {
            "standard": "calibration partial answer",
            "value": "a forecast miscalibrated beyond 1000bp",
            "unit": "report",
            "note": "mean gap measures optimism",
        },
        "concentration_partial": {
            "standard": "concentration partial answer",
            "value": "suspended exposure stands",
            "unit": "report",
            "note": "largest holder named beside it",
        },
        "channel_partial": {
            "standard": "channel partial answer",
            "value": "a channel has no live entry",
            "unit": "report",
            "note": "successor drafting is the act prompted",
        },
        "member_partial": {
            "standard": "member partial answer",
            "value": "rewarded members and rules disagree",
            "unit": "report",
            "note": "audience and offer sized together",
        },
        "desk_deepen": {
            "standard": "deepening a discount",
            "value": "elasticity earns and spill waits",
            "unit": "judgement",
            "note": "deepening into a full train buys nothing",
        },
        "desk_hold_cap": {
            "standard": "holding a quota cap",
            "value": "spill buys dearer seats",
            "unit": "judgement",
            "note": "mix board proves dearer sales happened",
        },
        "desk_raise_cap": {
            "standard": "raising a quota cap",
            "value": "sizing implies more seats",
            "unit": "judgement",
            "note": "raise by implied change, not enthusiasm",
        },
        "desk_retire_rule": {
            "standard": "retiring a pricing rule",
            "value": "never fires, always fires, or harms",
            "unit": "judgement",
            "note": "retirement keeps the row for audit",
        },
        "desk_restate": {
            "standard": "restating a forecast",
            "value": "before the period, superseding openly",
            "unit": "judgement",
            "note": "after actuals, calibration calls it fitting",
        },
        "desk_refuse_charge": {
            "standard": "refusing a corporate charge",
            "value": "headroom, suspension, duplicate ticket",
            "unit": "judgement",
            "note": "refusal names the rule to cure",
        },
        "desk_suspend": {
            "standard": "suspending an account",
            "value": "ageing concentrated exposure",
            "unit": "judgement",
            "note": "new charges stop, owed money untouched",
        },
        "desk_shift_shares": {
            "standard": "shifting allocation shares",
            "value": "deltas priced for every counterparty",
            "unit": "judgement",
            "note": "a shift without deltas is an ambush",
        },
        "desk_resurvey": {
            "standard": "resurveying evasion",
            "value": "inspection, fares or decision changed",
            "unit": "judgement",
            "note": "leakage estimates expire like evidence",
        },
        "desk_publish_policy": {
            "standard": "publishing a refund policy",
            "value": "cliff draws complaints or gives away",
            "unit": "judgement",
            "note": "new promise, new policy, old frozen",
        },
        "desk_open_channel": {
            "standard": "opening a managed channel",
            "value": "passengers offered nothing managed",
            "unit": "judgement",
            "note": "draft, policy, second-person activation",
        },
        "desk_reward_members": {
            "standard": "rewarding loyalty members",
            "value": "audience and offer sized together",
            "unit": "judgement",
            "note": "member board names either gap",
        },
        "desk_trust_elasticity": {
            "standard": "trusting elasticity",
            "value": "measured on this leg and fare",
            "unit": "judgement",
            "note": "break-even bounds how wrong it may be",
        },
        "desk_check_contract": {
            "standard": "checking the snapshot contract",
            "value": "before handover, after schema change",
            "unit": "judgement",
            "note": "violations cheaper here than downstream",
        },
        "desk_daily_routine": {
            "standard": "daily revenue routine",
            "value": "digest, quota, corporate, expiry, drafts",
            "unit": "judgement",
            "note": "today's work named in order",
        },
        "desk_month_close": {
            "standard": "month-end revenue close",
            "value": "mix, yield, trend, digest, preview",
            "unit": "judgement",
            "note": "close signs figures boards showed",
        },
        "season_advance": {
            "standard": "advance sales season",
            "value": "quota caps protect late demand",
            "unit": "season",
            "note": "fare calendars show waiting cost",
        },
        "season_peak": {
            "standard": "peak season surcharges",
            "value": "demand and peak rules inside ceiling",
            "unit": "season",
            "note": "ladders monotonic before season opens",
        },
        "season_quiet": {
            "standard": "quiet month discounts",
            "value": "offpeak rules at stated elasticity",
            "unit": "season",
            "note": "empty seats earn nothing",
        },
        "season_settlement": {
            "standard": "monthly settlement rhythm",
            "value": "preview, build, approve, settle dated",
            "unit": "season",
            "note": "counterparties plan cash from frozen lines",
        },
        "season_forecast": {
            "standard": "seasonal forecast basis",
            "value": "last year shape claimed openly",
            "unit": "season",
            "note": "calibration judges repetition",
        },
        "season_renewal": {
            "standard": "season pass renewal",
            "value": "break-even against weekly rhythm",
            "unit": "season",
            "note": "passes nobody beats are repriced",
        },
        "season_expiry": {
            "standard": "points and entry expiry",
            "value": "thirty-day warnings before lapse",
            "unit": "season",
            "note": "successors drafted in time",
        },
        "season_survey": {
            "standard": "evasion survey season",
            "value": "after inspection or fare changes",
            "unit": "season",
            "note": "accepted before quoted",
        },
        "season_refund_peak": {
            "standard": "refund peak after disruption",
            "value": "exposure stated as liability",
            "unit": "season",
            "note": "rungs quoted, not sympathy",
        },
        "season_year_close": {
            "standard": "year-end revenue close",
            "value": "boards gathered once and signed",
            "unit": "season",
            "note": "figures shown all year",
        },
        "season_successor": {
            "standard": "new year catalogue",
            "value": "channels covered before lapse",
            "unit": "season",
            "note": "no channel starts unmanaged",
        },
        "season_holiday_group": {
            "standard": "school holiday groups",
            "value": "quota judged whole for parties",
            "unit": "season",
            "note": "split parties hear before payment",
        },
        "season_corporate_close": {
            "standard": "corporate year end",
            "value": "ageing and concentration together",
            "unit": "season",
            "note": "suspended exposure named",
        },
        "season_timetable": {
            "standard": "timetable change season",
            "value": "quotas, validity, loads judged first",
            "unit": "season",
            "note": "passengers meet checked prices",
        },
        "counterparty_shares": {
            "standard": "stating shares to operators",
            "value": "scope, validity, basis points together",
            "unit": "counterparty",
            "note": "overlap refusals keep statements clear",
        },
        "counterparty_deltas": {
            "standard": "pricing a share change",
            "value": "deltas sum to zero, priced first",
            "unit": "counterparty",
            "note": "no delta discovered afterwards",
        },
        "counterparty_preview": {
            "standard": "previewing settlement together",
            "value": "same agreements, same retained revenue",
            "unit": "counterparty",
            "note": "lines visible before freezing",
        },
        "counterparty_trace": {
            "standard": "tracing payment to lines",
            "value": "frozen lines run by run",
            "unit": "counterparty",
            "note": "never recomputed after the fact",
        },
        "counterparty_retained": {
            "standard": "explaining retained base",
            "value": "what refunds kept, not gross sales",
            "unit": "counterparty",
            "note": "same definition every month",
        },
        "counterparty_statement": {
            "standard": "statement honesty",
            "value": "exposure, headroom, ageing, links",
            "unit": "counterparty",
            "note": "disputes from visible figures",
        },
        "counterparty_limit": {
            "standard": "fitting limits openly",
            "value": "history times cover days",
            "unit": "counterparty",
            "note": "round numbers defended by habit lose",
        },
        "counterparty_suspension": {
            "standard": "suspension without surprise",
            "value": "ageing read before suspension",
            "unit": "counterparty",
            "note": "owed money continues as stated",
        },
        "counterparty_invoice": {
            "standard": "invoice link discipline",
            "value": "charges ride linked freight invoice",
            "unit": "counterparty",
            "note": "paid follows invoice only",
        },
        "counterparty_forecast": {
            "standard": "sharing forecasts",
            "value": "basis and confidence published first",
            "unit": "counterparty",
            "note": "calibration shared with claim",
        },
        "counterparty_survey": {
            "standard": "sharing evasion surveys",
            "value": "accepted, leakage labelled estimate",
            "unit": "counterparty",
            "note": "recovery beside leakage always",
        },
        "counterparty_contract": {
            "standard": "contract for counterparties",
            "value": "schema published, drift guarded",
            "unit": "counterparty",
            "note": "consumers validate their side",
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
