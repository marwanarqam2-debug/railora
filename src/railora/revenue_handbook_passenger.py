"""Revenue handbook, passenger shelf: answers at the booking desk.

What the desk says when a passenger asks why this price, why
this refund, why the cheap seats are gone -- each answer traced
to a quote, ladder, policy or quota figure the registers state,
so explanations are reproducible rather than improvised.
"""

from __future__ import annotations

from railora import reference_table, values

PASSENGER_TOPICS: dict[str, values.Report] = reference_table.handbook_table(
    {
        "why_this_price": (
            "Why this price",
            (
                "Show the quote steps: leg price, catalogue discount, "
                "each rule that fired, any floor or ceiling bound. A "
                "passenger owed an explanation is owed the arithmetic."
            ),
            "revenue quote ADV21 ALP CRD --travel 2027-02-01 --purchase 2027-01-01",
        ),
        "why_cheaper_yesterday": (
            "Why it was cheaper yesterday",
            (
                "Load rose, notice shrank, or a rule began firing. "
                "The ladder and fare calendar show both curves; name "
                "which one moved for this passenger."
            ),
            "revenue ladder ADV21 ALP CRD --travel 2027-02-01",
        ),
        "why_cheap_seats_gone": (
            "Why the cheap seats are gone",
            (
                "The advance quota capped them, or inventory buckets "
                "closed. Quota figures state sold, remaining and "
                "exhaustion without blaming the passenger's timing."
            ),
            "revenue quotas --status open",
        ),
        "why_this_refund": (
            "Why this refund amount",
            (
                "The policy rung governing their notice, refund share "
                "and exchange fee in exact cents. The ladder was "
                "frozen when they bought; quote it, do not soften it "
                "verbally and harden it later."
            ),
            "revenue refund-quote FLEX --amount 42.00 --hours 30",
        ),
        "exchanging_instead": (
            "Exchanging instead of refunding",
            (
                "The exchange fee at their notice beside the refund "
                "they would receive: both figures from the same rung, "
                "so the choice is priced honestly."
            ),
            "revenue scenario-refund FLEX --amount 42.00 --hours 72,48,24,0",
        ),
        "buying_earlier_next_time": (
            "Buying earlier next time",
            (
                "The fare calendar states cheapest notice and waiting "
                "cost on their leg. Advice with cents attached beats "
                "advice about booking early in general."
            ),
            "revenue fare-calendar ADV21 ALP CRD --travel 2027-03-01 --notice 56,42,28,21",
        ),
        "choosing_between_entries": (
            "Choosing between two entries",
            (
                "Price beside channel, discount, advance window and "
                "refund policy. The cheaper offer's conditions stay "
                "visible before the passenger chooses it."
            ),
            "revenue entry-compare ADV21 ADV10 ALP CRD --travel 2027-02-01 --purchase 2027-01-01",
        ),
        "choosing_a_policy": (
            "Choosing between refund policies",
            (
                "Same amount, same notice, both ladders. Generosity "
                "has a price difference; state it and let the "
                "passenger buy the promise they value."
            ),
            "revenue policy-compare FLEX STRICT --amount 42.00 --hours 72",
        ),
        "member_price_explained": (
            "Explaining a member price",
            (
                "Quoted price, tier discount, points earned and "
                "points expiring: the member's whole position in one "
                "answer, rules fired named."
            ),
            "revenue member-quote M1 ADV21 ALP CRD --travel 2027-02-01 --purchase 2027-01-01",
        ),
        "season_pass_advice": (
            "Advising on a season pass",
            (
                "Break-even trips against their weekly rhythm. A pass "
                "they will not beat is not a saving however it is "
                "presented; say so and sell singles."
            ),
            (
                "revenue pass-compare ADV21 ALP CRD --travel 2027-02-01 "
                "--purchase 2027-01-01 --duration-days 30 --trips-per-week 5"
            ),
        ),
        "group_booking_answer": (
            "Answering a group booking",
            (
                "Per-person and party totals with group rules fired, "
                "quota judged for every seat. Split parties hear it "
                "before payment, with the next fare offered."
            ),
            (
                "revenue group-quote ADV21 ALP CRD --travel 2027-02-01 "
                "--purchase 2027-01-01 --party 12 --service IC1"
            ),
        ),
        "corporate_traveller_answer": (
            "Answering a corporate traveller",
            (
                "Charge priced through the account discount, "
                "headroom stated, invoice link named. The traveller "
                "should never discover the limit at the barrier."
            ),
            "revenue statement ACME --on 2027-02-01",
        ),
        "peak_price_explained": (
            "Explaining a peak price",
            (
                "Peak hours and load threshold both fired; offpeak "
                "entries on the same leg are the honest alternative "
                "to offer beside the surcharge."
            ),
            "revenue rules --status active --kind peak",
        ),
        "offpeak_saving_offered": (
            "Offering the offpeak saving",
            (
                "Quiet trains bought early earn discounts by rule. "
                "Name the saving in cents against the peak quote, "
                "not as a percentage nobody can spend."
            ),
            "revenue catalogue --status active --channel online",
        ),
        "advance_window_refusal": (
            "Explaining an advance-window refusal",
            (
                "Bought too late or too early for the entry, named "
                "exactly, with the entry that does cover the purchase "
                "offered instead of a bare refusal."
            ),
            "revenue entry ADV21",
        ),
        "channel_refusal_explained": (
            "Explaining a channel refusal",
            (
                "The entry sells through another channel; say which, "
                "and price the same leg through this one. Channel "
                "terms are part of the offer, not a trap."
            ),
            "revenue catalogue --status active",
        ),
    }
)
