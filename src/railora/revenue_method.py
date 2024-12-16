"""Revenue method: the arithmetic every revenue figure follows.

Boards, scenarios and links all reduce to a handful of stated
methods: basis-point adjustment with half-up rounding, retained
revenue from ticket states, allocation splits exact to the
cent, elasticity verdicts, quota derivation from live tickets,
and forecast accuracy against retained actuals. This module
states each method once, with a worked example computed from
the same functions the domain uses, so an auditor can check
the arithmetic without reading every board that applies it.

Money is integer USD cents throughout. Shares, discounts, load
and confidence are integer basis points: 10000 is the whole.
Rounding is half-up at the cent, stated wherever a share of
money is taken, because a rounding rule nobody stated is a
dispute waiting for its first invoice.
"""

from __future__ import annotations

from railora import records, revenue, values
from railora import revenue_allocation as allocation
from railora import revenue_scenarios as scenarios
from railora.store import Store

METHODS: dict[str, dict[str, str]] = {
    "basis_point_adjustment": {
        "statement": "adjusted = amount * (10000 + adjustment_bp) / 10000, half-up",
        "example": "880 cents at +1000bp is 968 cents",
        "used_by": "catalogue discount, pricing rules, tier discount, growth",
        "guard": "adjustments outside the stated range refuse, never clamp",
    },
    "share_of_money": {
        "statement": "share = amount * share_bp / 10000, half-up",
        "example": "1100 cents at 7000bp is 770 cents",
        "used_by": "allocation lines, refund shares, evasion recovery",
        "guard": "shares above the whole refuse at statement time",
    },
    "retained_revenue": {
        "statement": "sold or used: price + class change + exchange fee",
        "example": "a used 1100-cent ticket retains 1100 cents",
        "used_by": "yield, allocation runs, forecast actuals, mix",
        "guard": "refunded tickets retain price minus refund plus fee",
    },
    "allocation_split": {
        "statement": "each line takes its share half-up; remainder to largest",
        "example": "101 cents at 7000/3000bp splits 71 and 30",
        "used_by": "allocation runs, previews and share-shift scenarios",
        "guard": "network shares must sum to 10000bp before a run builds",
    },
    "elasticity_verdict": {
        "statement": "demand movement is fare movement times elasticity, opposed",
        "example": "1000bp dearer at 5000bp elasticity loses 500bp of demand",
        "used_by": "elasticity and discount scenarios",
        "guard": "volume floors at zero; elasticity is stated, never assumed",
    },
    "break_even_elasticity": {
        "statement": "demand may fall 10000*c/(10000+c) for a rise of c bp",
        "example": "a 1000bp rise breaks even at 9090bp elasticity",
        "used_by": "fare-change arguments in the room",
        "guard": "a zero fare movement has nothing to break even against",
    },
    "quota_derivation": {
        "statement": "sold counts live tickets on entry fare, service, class",
        "example": "one sold ticket against a cap of two leaves one seat",
        "used_by": "quota check, quota board, group quote",
        "guard": "refunds hand the quota seat back with the inventory seat",
    },
    "forecast_accuracy": {
        "statement": "accuracy is 10000 minus absolute variance share, floored",
        "example": "1100 actual against 1000 expected is 9000bp accurate",
        "used_by": "forecast view, board and calibration",
        "guard": "confidence is claimed at publication, judged afterwards",
    },
    "evasion_leakage": {
        "statement": "retained revenue scaled by invalid over valid surveyed",
        "example": "1100 retained at 5 invalid of 100 checked leaks about 57",
        "used_by": "evasion board, inspection plan, uplift scenario",
        "guard": "only accepted surveys price leakage",
    },
    "price_bounds": {
        "statement": "managed price held between floor and ceiling of leg price",
        "example": "an 1100-cent leg floors at 55 and ceilings at 3300 cents",
        "used_by": "every managed quote, ladder and scenario price",
        "guard": "the quote states when a bound binds",
    },
    "corporate_exposure": {
        "statement": "pending plus invoiced charges against the credit limit",
        "example": "990 cents charged on a 100000 limit leaves 99010 headroom",
        "used_by": "statement, corporate board, concentration, scenarios",
        "guard": "paid follows the linked invoice, never precedes it",
    },
    "tier_discount": {
        "statement": "bronze none, silver 500bp, gold 1000bp off quoted price",
        "example": "an 880-cent quote is 836 cents for a silver member",
        "used_by": "member quote and member board",
        "guard": "points earn on the tier price actually paid",
    },
    "pass_break_even": {
        "statement": "pass price divided by managed single, rounded up",
        "example": "a 26400-cent pass at 880 singles breaks even at 30 trips",
        "used_by": "pass comparison at the booking desk",
        "guard": "part of a trip cannot be bought to reach break-even",
    },
    "quota_sizing": {
        "statement": "forecast demand scaled to target utilisation, floored at sold",
        "example": "120 demand at 8000bp target implies a cap of 150 seats",
        "used_by": "quota sizing scenario and weekly review",
        "guard": "a cap under sold seats refuses its first passenger",
    },
    "limit_sizing": {
        "statement": "average daily charging times cover days",
        "example": "600 cents a day over 30 cover days fits an 18000 limit",
        "used_by": "corporate limit scenario and billing cycle",
        "guard": "no charge history means no fitted limit is invented",
    },
    "load_factor": {
        "statement": "load is sold seats over capacity in basis points",
        "example": "45 sold of 100 seats is 4500bp load",
        "used_by": "demand, peak and offpeak rules; ladder rungs",
        "guard": "unjudged load answers None, never zero",
    },
    "notice_measurement": {
        "statement": "notice is travel date minus purchase date in days",
        "example": "buying 1 January for 24 January is 23 days",
        "used_by": "advance windows, advance rules, fare calendar",
        "guard": "negative notice refuses eligibility by name",
    },
    "party_measurement": {
        "statement": "group threshold is party size in hundredths",
        "example": "a party of four states threshold 400",
        "used_by": "group pricing rules and group quote",
        "guard": "party size bounds refuse outside one to five hundred",
    },
    "peak_measurement": {
        "statement": "peak needs a peak hour and its load threshold together",
        "example": "08:00 at 8000bp load fires a 5000bp peak rule",
        "used_by": "peak pricing rules and ladder departure hour",
        "guard": "hour alone never surcharges an empty train",
    },
    "channel_scope": {
        "statement": "an entry sells through its channel or every channel",
        "example": "online entries refuse station quotes by name",
        "used_by": "catalogue eligibility and channel board",
        "guard": "wrong channel is a named refusal, not a price",
    },
    "class_scope": {
        "statement": "any sells both classes; standard and first sell their own",
        "example": "a first entry refuses standard quotes",
        "used_by": "catalogue eligibility and quota class",
        "guard": "quota class must match entry scope",
    },
    "validity_window": {
        "statement": "travel date inside valid-from and valid-to inclusive",
        "example": "an entry expiring 31 December sells that day",
        "used_by": "catalogue board expiry and eligibility",
        "guard": "expired entries cannot activate or sell",
    },
    "discount_cap": {
        "statement": "catalogue discount at most 9000bp off the leg price",
        "example": "a 9000bp discount still floors at 500bp of leg",
        "used_by": "catalogue creation and discount scenario",
        "guard": "deepened discount caps at the same maximum",
    },
    "corporate_discount_cap": {
        "statement": "corporate discount at most 5000bp, applied once",
        "example": "1100 cents at 1000bp charges 990 cents",
        "used_by": "ticket-priced corporate charges",
        "guard": "stated charges are not discounted again",
    },
    "quota_cap": {
        "statement": "one quota per entry, service, date and class",
        "example": "a second cap for the same sale refuses",
        "used_by": "quota creation and quota check",
        "guard": "closed quotas refuse with figures stated",
    },
    "share_overlap": {
        "statement": "one live share per operator and scope",
        "example": "overlapping activation refuses by name",
        "used_by": "allocation agreements and board",
        "guard": "leg and network scopes judge separately",
    },
    "forecast_basis": {
        "statement": "trend, seasonal, timetable or manual, stated at creation",
        "example": "a manual forecast says so when it misses",
        "used_by": "forecast view, board and calibration",
        "guard": "basis never restates after publication",
    },
    "survey_acceptance": {
        "statement": "only accepted surveys price leakage",
        "example": "a recorded survey quotes nothing until accepted",
        "used_by": "evasion board, plan and scenario",
        "guard": "invalid above checked refuses at recording",
    },
    "points_expiry": {
        "statement": "points lots expire after their stated life",
        "example": "expiring within thirty days is named in quotes",
        "used_by": "member quote and member board",
        "guard": "expired unspent points stay visible in balance",
    },
    "voucher_expiry": {
        "statement": "vouchers expire after their stated life",
        "example": "live voucher value is liability beside points",
        "used_by": "loyalty report and member board",
        "guard": "applied vouchers never apply twice",
    },
    "pass_duration": {
        "statement": "season durations are seven, thirty or ninety days",
        "example": "a thirty-day pass prices at twenty-four singles",
        "used_by": "pass comparison and pass sale",
        "guard": "other durations refuse rather than interpolate",
    },
    "digest_attention": {
        "statement": "attention items gather expiring, exhausted, ageing, incomplete",
        "example": "one expiring entry and one exhausted quota list two items",
        "used_by": "digest and daily routine",
        "guard": "empty attention answers complete, not partial",
    },
    "trend_chunking": {
        "statement": "calendar months chunk the window, partial months whole",
        "example": "November to January chunks three named months",
        "used_by": "trend board and month-end close",
        "guard": "a month retaining nothing answers partial",
    },
    "mix_shares": {
        "statement": "stream shares are basis points of period total",
        "example": "tickets at 7000bp of mix leave 3000bp to other streams",
        "used_by": "revenue mix and finance close",
        "guard": "streams sum to the whole by construction",
    },
    "concentration_share": {
        "statement": "largest exposure over total exposure in basis points",
        "example": "900 of 1000 exposure is a 9000bp concentration",
        "used_by": "concentration board and credit review",
        "guard": "suspended exposure separated and partial",
    },
    "channel_depth": {
        "statement": "average discount over live entries in a channel",
        "example": "2000 and 1000bp entries average 1500bp depth",
        "used_by": "channel board and discount review",
        "guard": "uncovered channels named, never averaged away",
    },
    "rule_spread": {
        "statement": "deepest discount and steepest surcharge per kind",
        "example": "demand rules from -500 to +1000bp state both ends",
        "used_by": "rule board and weekly review",
        "guard": "draft rules excluded from live spread",
    },
    "member_gap": {
        "statement": "rewarded members and loyalty rules must both exist",
        "example": "gold members without rules name the gap",
        "used_by": "member board and tier review",
        "guard": "either side alone answers partial",
    },
    "quota_reconciliation": {
        "statement": "quota remaining against inventory available",
        "example": "remaining above available names decoration",
        "used_by": "quota-inventory and weekly reconciliation",
        "guard": "closed buckets with quota remaining also named",
    },
    "group_judgement": {
        "statement": "quota judged for every party seat at once",
        "example": "a party of four against two remaining refuses whole",
        "used_by": "group quote and group sales",
        "guard": "split parties hear refusal before payment",
    },
    "pass_rhythm": {
        "statement": "expected trips are weekly rhythm scaled to duration",
        "example": "five a week over thirty days expects twenty-one trips",
        "used_by": "pass comparison and desk advice",
        "guard": "break-even rounds up to whole trips",
    },
    "limit_cover": {
        "statement": "cover days scale average daily charging to a limit",
        "example": "thirty cover days at 600 daily fits 18000",
        "used_by": "limit scenario and billing cycle",
        "guard": "no history invents no fitted limit",
    },
    "share_preview": {
        "statement": "preview splits retained revenue without freezing",
        "example": "1100 retained at 7000bp previews 770 to the holder",
        "used_by": "allocation preview and settlement",
        "guard": "incomplete shares answer partial, lines empty",
    },
    "inspection_excess": {
        "statement": "invalid above target rate, priced at average fare",
        "example": "five invalid, target two, excess three at 800 each",
        "used_by": "inspection plan and evasion review",
        "guard": "no accepted surveys answers partial",
    },
    "calendar_waiting": {
        "statement": "waiting cost is last calendar rung minus first",
        "example": "880 early and 1100 late state 220 waiting cost",
        "used_by": "fare calendar and passenger advice",
        "guard": "notices outside window refuse whole calendar",
    },
    "entry_saving": {
        "statement": "dearer managed price minus cheaper, conditions beside",
        "example": "990 against 880 states 110 saving",
        "used_by": "entry comparison and desk choice",
        "guard": "both entries quote same leg and day",
    },
    "policy_generosity": {
        "statement": "more generous policy refunds more at one notice",
        "example": "900 against 100 refund states 800 difference",
        "used_by": "policy comparison and promise choice",
        "guard": "same amount and hours for both ladders",
    },
    "advance_mix": {
        "statement": "advance quota seats over capacity state early mix",
        "example": "40 quota seats of 240 capacity is 1666bp early mix",
        "used_by": "holiday advance sales and quota review",
        "guard": "spill priced before caps rise",
    },
    "peak_bound": {
        "statement": "peak surcharge compounds inside ceiling share",
        "example": "1100 leg at ceiling 30000bp caps at 3300 cents",
        "used_by": "peak season pricing and ladders",
        "guard": "bound stated when it binds",
    },
    "quiet_discount": {
        "statement": "offpeak discount judged by load below ceiling",
        "example": "load 2000bp under a 3000bp ceiling fires discount",
        "used_by": "quiet months and channel review",
        "guard": "empty seats earn nothing by comparison",
    },
    "settlement_rhythm_method": {
        "statement": "monthly runs freeze retained revenue exactly",
        "example": "January retained splits to the cent each month",
        "used_by": "allocation settlement and previews",
        "guard": "approval second person, settlement dated",
    },
    "seasonal_claim": {
        "statement": "seasonal basis claims last year shape repeats",
        "example": "confidence claimed beside seasonal expectation",
        "used_by": "forecast publication and calibration",
        "guard": "basis never restates after publication",
    },
    "renewal_arithmetic": {
        "statement": "renewal compares break-even with weekly rhythm",
        "example": "thirty trips break-even, twenty-one expected, singles win",
        "used_by": "season pass renewal and desk advice",
        "guard": "part trips cannot reach break-even",
    },
    "expiry_warning": {
        "statement": "expiring points and entries named thirty days out",
        "example": "points lapsing within thirty days warn in quotes",
        "used_by": "member board and catalogue board",
        "guard": "successors drafted before lapse",
    },
    "survey_freshness": {
        "statement": "accepted surveys price leakage until superseded",
        "example": "last season survey ages past its decision",
        "used_by": "evasion review and inspection plan",
        "guard": "recorded surveys quote nothing",
    },
    "exposure_release": {
        "statement": "refund exposure releases as travel dates pass",
        "example": "future tickets become travelled or refunded",
        "used_by": "refund board and finance close",
        "guard": "exposure is ceiling, not forecast",
    },
    "year_close_method": {
        "statement": "year close gathers boards without restating",
        "example": "mix, yield, calibration and settled history agree",
        "used_by": "year-end close and audit",
        "guard": "figures boards showed all year",
    },
    "successor_coverage": {
        "statement": "successor entries cover channels before expiry",
        "example": "every channel live on new year morning",
        "used_by": "catalogue expiry routine",
        "guard": "activation second person before lapse",
    },
    "holiday_party": {
        "statement": "holiday parties judged quota whole",
        "example": "twenty seats against two remaining refuses whole",
        "used_by": "group sales and school holidays",
        "guard": "split parties hear before payment",
    },
    "corporate_close": {
        "statement": "year-end ageing and concentration read together",
        "example": "suspended exposure separated at close",
        "used_by": "corporate billing cycle",
        "guard": "paid follows invoice into new year",
    },
    "timetable_pricing": {
        "statement": "new services capped, covered and ladder-checked",
        "example": "new load points priced before publication",
        "used_by": "timetable change season",
        "guard": "validity covers new dates first",
    },
    "share_statement": {
        "statement": "shares state scope, validity and basis points together",
        "example": "7000bp network-wide through December states its scope",
        "used_by": "operator statements and agreements list",
        "guard": "overlap activation refuses by name",
    },
    "delta_pricing": {
        "statement": "shift deltas price every counterparty before negotiation",
        "example": "plus 500 to largest, minus 500 across others, sum zero",
        "used_by": "share-shift scenario and renegotiation",
        "guard": "deltas sum zero by construction",
    },
    "preview_visibility": {
        "statement": "preview lines visible to every operator paid from them",
        "example": "1100 retained previews 770 and 330 before freezing",
        "used_by": "settlement preview and approval",
        "guard": "incomplete shares preview partial, lines empty",
    },
    "payment_trace": {
        "statement": "settled lines trace payment run by run",
        "example": "January line 770 traces to dated settlement",
        "used_by": "operator history and audit",
        "guard": "frozen lines never recompute",
    },
    "statement_ageing": {
        "statement": "pending charges age against account terms",
        "example": "charged 1 November, terms thirty, overdue in December",
        "used_by": "statements and corporate board",
        "guard": "ageing named before month end",
    },
    "limit_fitting": {
        "statement": "fitted limit argues from charge history openly",
        "example": "600 daily, forty-five cover, 27000 fitted limit",
        "used_by": "limit scenario and account review",
        "guard": "no history invents no limit",
    },
    "suspension_terms": {
        "statement": "suspension stops new charges, owed money continues",
        "example": "suspended exposure separated on concentration board",
        "used_by": "account suspension and billing",
        "guard": "invoice path untouched by suspension",
    },
    "invoice_discipline": {
        "statement": "paid follows linked invoice, never precedes it",
        "example": "invoiced charge waits for invoice payment",
        "used_by": "charge lifecycle and statements",
        "guard": "unpaid invoice refuses paid status",
    },
    "claim_sharing": {
        "statement": "forecast claims publish before periods they judge",
        "example": "confidence stated, accuracy judged afterwards",
        "used_by": "forecast sharing and calibration",
        "guard": "claims never restate after actuals",
    },
    "survey_sharing_method": {
        "statement": "accepted surveys quote leakage as estimate",
        "example": "five invalid of hundred scales retained leakage",
        "used_by": "evasion sharing and inspection funding",
        "guard": "recorded surveys quote nothing",
    },
    "schema_sharing": {
        "statement": "schema travels with snapshot for consumer validation",
        "example": "contract-check passes before handover sends",
        "used_by": "snapshot handover and drift guard",
        "guard": "renamed fields fail gate first",
    },
    "scope_clarity": {
        "statement": "one live share per operator and scope",
        "example": "leg and network shares judge separately",
        "used_by": "agreement activation and board",
        "guard": "overlap refuses activation by name",
    },
    "calibration_gap": {
        "statement": "claimed confidence minus landed accuracy, averaged",
        "example": "claiming 9000 and landing 10000 is a gap of -1000bp",
        "used_by": "forecast calibration and monthly publication",
        "guard": "only published forecasts are judged together",
    },
}


def method_table() -> values.Report:
    """Every stated method with its worked example and guard."""
    return {
        "methods": [{"method": name, **statement} for name, statement in METHODS.items()],
        "method_count": len(METHODS),
        "partial": False,
    }


def method_entry(name: str) -> values.Report:
    """One method whole, or the names that exist."""
    key = name.strip().lower()
    if key not in METHODS:
        return {
            "method": key,
            "known_methods": sorted(METHODS),
            "partial": True,
        }
    return {"method": key, **METHODS[key], "partial": False}


def worked_examples(store: Store) -> values.Report:
    """The worked examples recomputed live from domain functions.

    Each figure is produced by the same arithmetic the boards
    use, beside the stated example, so drift between method
    text and code shows up as a mismatch rather than a rumour.
    """
    split = allocation.split_cents(101, [("HOME", 7000), ("NEIGH", 3000)])
    elasticity = scenarios.elasticity_scenario(
        price_cents=1000, tickets=100, price_change_bp=1000, elasticity_bp=5000
    )
    breakeven = scenarios.breakeven_elasticity(price_change_bp=1000)
    return {
        "adjusted_cents_example": revenue.adjusted_cents(880, 1000),
        "share_cents_example": revenue.share_cents(1100, 7000),
        "split_example": [
            {"operator_code": code, "share_bp": share, "amount_cents": amount}
            for code, share, amount in split
        ],
        "elasticity_tickets_after": elasticity["tickets_after"],
        "elasticity_verdict": elasticity["verdict"],
        "breakeven_elasticity_bp": breakeven["breakeven_elasticity_bp"],
        "price_floor_example": revenue.share_cents(1100, 500),
        "price_ceiling_example": revenue.share_cents(1100, 30000),
        "silver_tier_example": revenue.adjusted_cents(880, -500),
        "schema_version": store.schema_version,
        "partial": False,
    }


def audit_trail(store: Store, *, limit: int = 20) -> values.Report:
    """Recent revenue audit actions, newest first.

    Every revenue mutation writes its audit row in the same
    transaction; this reads the revenue-prefixed actions back
    so the desk can trace who stated, activated, approved or
    settled what, without opening the whole audit register.
    """
    wanted = values.int_range(limit, "limit", 1, 200)
    rows = records.dict_rows(
        store,
        "SELECT actor, action, entity, entity_id, detail, at "
        "FROM audit_log WHERE action LIKE 'revenue.%' "
        "ORDER BY id DESC LIMIT ?",
        (wanted,),
    )
    return {
        "actions": rows,
        "action_count": len(rows),
        "partial": not rows,
    }
