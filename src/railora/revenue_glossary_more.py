"""Revenue glossary, second shelf: scenario and link vocabulary.

Terms the scenario, comparison and link reports use, pinned to
the meanings their arithmetic enforces: elasticity and its
break-even, spill and sizing, cover and concentration, preview
and calibration, tier discounts and break-even trips.
"""

from __future__ import annotations

from railora import reference_table, values

GLOSSARY_MORE: dict[str, values.Report] = reference_table.glossary_table(
    {
        "demand_response": (
            "demand response",
            (
                "How ticket volume answers a fare movement, stated in "
                "basis points of demand per basis point of price."
            ),
        ),
        "waiting_cost": (
            "waiting cost",
            (
                "The fare calendar's last rung minus its first: what "
                "buying later costs on one entry and leg."
            ),
        ),
        "cheapest_notice": (
            "cheapest notice",
            (
                "The notice days at which an entry's calendar rung is "
                "lowest, stated beside the whole curve."
            ),
        ),
        "target_utilisation": (
            "target utilisation",
            (
                "The share of a quota cap forecast demand should fill; "
                "sizing divides demand by it to imply seats."
            ),
        ),
        "average_daily_charging": (
            "average daily charging",
            (
                "An account's live charges over their history span, "
                "the rate a credit limit is sized from."
            ),
        ),
        "share_shift": (
            "share shift",
            (
                "Basis points moved between allocation operators in "
                "proportion to share, deltas summing to zero."
            ),
        ),
        "calibration_gap": (
            "calibration gap",
            (
                "Claimed confidence minus landed accuracy; a positive "
                "mean gap is optimism measured, not alleged."
            ),
        ),
        "tier_discount": (
            "tier discount",
            (
                "The standing loyalty offer by tier -- bronze none, "
                "silver five percent, gold ten -- beside any rule."
            ),
        ),
        "points_earned": (
            "points earned",
            (
                "One point per whole dollar retained, priced in the "
                "member quote before payment is taken."
            ),
        ),
        "break_even_trips": (
            "break-even trips",
            (
                "Singles at the managed price that equal a season "
                "pass; beyond it the pass earns its holder money."
            ),
        ),
        "expected_trips": (
            "expected trips",
            (
                "Weekly rhythm scaled to a pass duration, the trips "
                "a comparison honestly expects to happen."
            ),
        ),
        "quota_disagreement": (
            "quota disagreement",
            (
                "Quota remaining beyond inventory available, or "
                "buckets closed with quota remaining: cap and "
                "inventory telling different stories."
            ),
        ),
        "party_total": (
            "party total",
            (
                "Per-person managed price times party size, group "
                "rules already fired inside the quote."
            ),
        ),
        "rewarded_member": (
            "rewarded member",
            (
                "A silver or gold loyalty member: the audience a "
                "loyalty pricing rule exists to reward."
            ),
        ),
        "excess_invalid": (
            "excess invalid",
            (
                "Invalid tickets above a target rate in accepted "
                "surveys, priced at the surveyed average fare."
            ),
        ),
        "improvement_value": (
            "improvement value",
            (
                "Excess invalid tickets at the average fare: what "
                "closing the evasion gap to target is worth."
            ),
        ),
        "settled_line": (
            "settled line",
            (
                "One operator's frozen share of a settled run, the "
                "payment history counterparties trace."
            ),
        ),
        "covering_share": (
            "covering share",
            (
                "Network-wide shares covering a date or period; "
                "settlement requires the whole 10000 basis points."
            ),
        ),
        "deepened_discount": (
            "deepened discount",
            (
                "An entry's discount plus a stated extra, capped at "
                "the maximum catalogue discount the domain allows."
            ),
        ),
        "fitted_limit": (
            "fitted limit",
            (
                "A credit limit sized from charge history and cover "
                "days, beside the limit as currently stated."
            ),
        ),
    }
)
