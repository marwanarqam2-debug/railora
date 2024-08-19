"""Revenue handbook, second shelf: scenarios, links and comparisons.

The first shelf states how registers are written; this shelf
states how decisions are argued from them -- elasticity and
break-even, quota sizing, credit limits from history, allocation
previews, inspection planning, member and group quotes, season
pass comparison, and the comparisons that put two offers or two
policies on one leg at one notice. Every command named is a leaf
of the ``revenue`` group.
"""

from __future__ import annotations

from railora import reference_table, values

HANDBOOK_MORE: dict[str, values.Report] = reference_table.handbook_table(
    {
        "arguing_a_fare_rise": (
            "Arguing a fare rise",
            (
                "State the elasticity you believe, then read the verdict: "
                "tickets after, revenue after, and whether the rise earns "
                "or costs. If the room disputes elasticity, the break-even "
                "leaf converts the dispute into one threshold number."
            ),
            (
                "revenue scenario-elasticity --price 42.00 --tickets 800 "
                "--price-change-bp 1000 --elasticity-bp 5000"
            ),
        ),
        "finding_break_even": (
            "Finding break-even elasticity",
            (
                "Demand may fall by the share that exactly cancels the "
                "fare movement. Below that elasticity the change earns; "
                "above it, the railway is paying passengers to stay away."
            ),
            "revenue scenario-breakeven --price-change-bp 1500",
        ),
        "pricing_the_filling_train": (
            "Pricing the filling train",
            (
                "The catalogue scenario prices expected revenue at each "
                "load point and names the peak. A surcharge that empties "
                "the train shows up as a peak below full load, before "
                "passengers demonstrate it."
            ),
            (
                "revenue scenario-catalogue ADV21 ALP CRD --travel 2027-02-01 "
                "--purchase 2027-01-01 --capacity 240"
            ),
        ),
        "reading_the_retained_curve": (
            "Reading the retained curve",
            (
                "Quote a policy at several notice hours and read what it "
                "retains. The steepest step is the cliff where a "
                "passenger an hour late loses most; soften it with a "
                "rung, or defend it knowingly."
            ),
            "revenue scenario-refund FLEX --amount 42.00 --hours 96,72,48,24,0",
        ),
        "pricing_quota_spill": (
            "Pricing quota spill",
            (
                "Demand above the cap is spill priced at the entry fare. "
                "Raise the cap when spill is large and inventory is "
                "empty; hold it when spill buys dearer seats instead."
            ),
            "revenue scenario-quota QTA1 --demand 160 --fare 8.80",
        ),
        "checking_corporate_headroom": (
            "Checking corporate headroom before charging",
            (
                "Price the next charge against exposure and limit before "
                "raising it. Utilisation after the charge states how "
                "much of the account's credit one journey consumes."
            ),
            "revenue scenario-corporate ACME --extra 1250.00",
        ),
        "shifting_allocation_shares": (
            "Shifting allocation shares",
            (
                "Move basis points toward the largest holder in "
                "proportion to everyone else's share, and read the delta "
                "column: it sums to zero, because counterparties argue "
                "from exactly who pays for whose gain."
            ),
            "revenue scenario-allocation --total 50000.00 --shift-bp 500 --on 2027-02-01",
        ),
        "restating_a_forecast": (
            "Restating a forecast at growth",
            (
                "Growth scales expected tickets and money together while "
                "the claimed confidence stays beside them, so optimism "
                "argues with its own claim rather than replacing it."
            ),
            "revenue scenario-forecast FCT1 --growth-bp 1000",
        ),
        "pricing_inspection_uplift": (
            "Pricing inspection uplift",
            (
                "State the share of evaded fares extra inspection would "
                "catch and the share of caught fares actually collected; "
                "the survey prices the leakage both act on."
            ),
            "revenue scenario-evasion EVS1 --uplift-bp 5000 --recovery-bp 8000",
        ),
        "reading_the_rule_board": (
            "Reading the rule board",
            (
                "Kinds, live counts, deepest discount and steepest "
                "surcharge per kind: the whole rule set summarised, "
                "because a set nobody can summarise was never approved "
                "as a whole. Draft rules answer partial."
            ),
            "revenue rule-board",
        ),
        "reading_the_channel_board": (
            "Reading the channel board",
            (
                "Live entries by channel with average discount depth. A "
                "channel with no live entry offers passengers nothing "
                "managed, however good the other channels look."
            ),
            "revenue channel-board --on 2027-02-01",
        ),
        "reading_concentration": (
            "Reading exposure concentration",
            (
                "One account holding most corporate exposure is a credit "
                "decision taken by default. Shares, the largest holder "
                "and suspended exposure are named together."
            ),
            "revenue concentration-board",
        ),
        "comparing_two_entries": (
            "Comparing two entries on one leg",
            (
                "Same leg, same day, both managed prices, with channel, "
                "discount, advance window and refund policy beside each. "
                "The cheaper offer's conditions stay visible."
            ),
            "revenue entry-compare ADV21 ADV10 ALP CRD --travel 2027-02-01 --purchase 2027-01-01",
        ),
        "comparing_two_policies": (
            "Comparing two refund policies",
            (
                "One amount, one notice, both ladders quoted. The more "
                "generous policy and the refund difference state what "
                "the promise costs at that hour."
            ),
            "revenue policy-compare FLEX STRICT --amount 42.00 --hours 72",
        ),
        "reading_the_fare_calendar": (
            "Reading the fare calendar",
            (
                "One entry priced by notice days. The cheapest notice "
                "and the cost of waiting state what advance purchase is "
                "worth on this leg, in cents rather than slogans."
            ),
            "revenue fare-calendar ADV21 ALP CRD --travel 2027-03-01 --notice 56,42,28,21",
        ),
        "tracing_an_operator": (
            "Tracing one operator's history",
            (
                "Agreements in date order beside settled lines from "
                "every run: what the counterparty was paid, under which "
                "shares, from the frozen registers."
            ),
            "revenue operator-history HOME",
        ),
        "judging_forecast_calibration": (
            "Judging forecast calibration",
            (
                "Accuracy beside claimed confidence for every published "
                "forecast. A desk claiming ninety and landing seventy "
                "is miscalibrated, and the mean gap says by how much."
            ),
            "revenue forecast-calibration",
        ),
        "deepening_discount_safely": (
            "Deepening a discount safely",
            (
                "Judge the deepened discount from the fare passengers "
                "pay now, at stated elasticity, with current and "
                "deepened discount both stated. The price floor still "
                "bounds the result however deep it runs."
            ),
            (
                "revenue scenario-discount ADV21 --fare 8.80 "
                "--extra-discount-bp 500 --tickets 400 --elasticity-bp 12000"
            ),
        ),
        "sizing_quota_from_demand": (
            "Sizing a quota from forecast demand",
            (
                "Forecast demand scaled to a target utilisation, never "
                "below seats already sold. The change in seats states "
                "the decision in the unit the desk controls."
            ),
            "revenue scenario-quota-sizing QTA1 --demand 120 --target-utilisation-bp 8000",
        ),
        "sizing_limit_from_history": (
            "Sizing a limit from charge history",
            (
                "Average daily charging scaled to the cover wanted "
                "between invoice runs, beside the limit as stated. No "
                "charges yet means no history to size from, and the "
                "answer says so instead of inventing one."
            ),
            "revenue scenario-limit ACME --cover-days 45",
        ),
        "previewing_before_approval": (
            "Previewing a settlement before approval",
            (
                "The preview answers the split a run would freeze, "
                "writing nothing, so the second person approves figures "
                "already seen. Incomplete shares answer partial with "
                "the shortfall named."
            ),
            "revenue allocation-preview --from 2027-01-01 --to 2027-01-31",
        ),
        "planning_to_a_target_rate": (
            "Planning inspection to a target rate",
            (
                "Excess invalid tickets above target, priced at the "
                "surveyed average fare, state what closing the gap is "
                "worth before shifts are rostered to close it."
            ),
            "revenue inspection-plan --from 2027-01-01 --to 2027-01-31 --target-rate-bp 200",
        ),
    }
)
