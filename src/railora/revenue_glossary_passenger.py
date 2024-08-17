"""Revenue glossary, passenger shelf: words used at the booking desk.

Price, refund, quota and tier vocabulary as passengers hear it,
pinned to the same figures quotes and boards state, so an
explanation at the desk and an audit afterwards agree.
"""

from __future__ import annotations

from railora import reference_table, values

PASSENGER_TERMS: dict[str, values.Report] = reference_table.glossary_table(
    {
        "quoted_price": (
            "quoted price",
            (
                "The managed price with every step stated: leg, "
                "discount, rules fired, bound applied."
            ),
        ),
        "leg_price": (
            "leg price",
            (
                "Base plus per-zone fare for the journey before any "
                "catalogue discount or pricing rule."
            ),
        ),
        "advance_fare": (
            "advance fare",
            (
                "A discounted entry bought inside its notice window, "
                "capped by quota so it stays an advance fare."
            ),
        ),
        "notice_days": (
            "notice days",
            (
                "Days between purchase and travel; advance windows "
                "and advance rules both measure it."
            ),
        ),
        "refund_rung": (
            "refund rung",
            (
                "The policy tier governing a notice hour: refund share and exchange fee together."
            ),
        ),
        "exchange_fee": (
            "exchange fee",
            (
                "What moving a ticket costs at a notice hour, stated on the same rung as the refund."
            ),
        ),
        "cheap_seats": (
            "cheap seats",
            (
                "Quota-capped advance seats on a service; exhausted "
                "means the cap, not the train, is full."
            ),
        ),
        "peak_surcharge": (
            "peak surcharge",
            (
                "A pricing rule firing on peak hour and load together, bounded by the price ceiling."
            ),
        ),
        "offpeak_discount": (
            "offpeak discount",
            (
                "A rule discounting quiet trains, judged by load below its stated ceiling."
            ),
        ),
        "group_fare": (
            "group fare",
            (
                "Per-person price with group rules fired on party "
                "size, quota judged for the whole party."
            ),
        ),
        "member_price": (
            "member price",
            (
                "Quoted price less tier discount, points earned stated beside it before payment."
            ),
        ),
        "season_multiple": (
            "season multiple",
            (
                "Singles a season pass costs by duration; "
                "break-even trips compare it with managed singles."
            ),
        ),
        "corporate_charge": (
            "corporate charge",
            (
                "A ticket priced through an account discount and "
                "owed by the company, not the traveller."
            ),
        ),
        "eligibility_reason": (
            "eligibility reason",
            (
                "Why an entry does not cover a purchase, every reason named in the refusal."
            ),
        ),
        "price_bound": (
            "price bound",
            (
                "Floor or ceiling share of leg price that held a "
                "compounded quote, stated when it binds."
            ),
        ),
        "waiting_cost_passenger": (
            "waiting cost",
            (
                "Fare calendar's last rung minus its first: what buying later costs this passenger."
            ),
        ),
        "policy_promise": (
            "policy promise",
            (
                "The frozen refund ladder bought against; a different promise is a new policy."
            ),
        ),
        "channel_terms": (
            "channel terms",
            (
                "Where an entry sells, part of the offer; a wrong "
                "channel refusal names the right one."
            ),
        ),
        "tier_standing": (
            "tier standing",
            (
                "Bronze, silver or gold by lifetime points, with the discount each tier carries."
            ),
        ),
        "expiring_points": (
            "expiring points",
            (
                "Points lapsing within thirty days, named in the "
                "member quote while they can still buy travel."
            ),
        ),
    }
)
