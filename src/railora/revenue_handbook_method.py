"""Revenue handbook, method shelf: checking the arithmetic itself.

How each stated method is verified -- worked examples recomputed
live, guards refused by name, rounding half-up at the cent --
so trust in a figure rests on reproduction, not reputation.
"""

from __future__ import annotations

import railora.reference_table as reference_table
import railora.values as values

METHOD_TOPICS: dict[str, values.Report] = reference_table.handbook_table(
    {
        "checking_basis_point_maths": (
            "Checking basis-point arithmetic",
            (
                "Adjustment and share both round half-up at the cent. "
                "The worked examples recompute 880 at +1000bp and "
                "1100 at 7000bp live; mismatch means drift."
            ),
            "revenue worked-examples",
        ),
        "checking_retained_definition": (
            "Checking the retained definition",
            (
                "Sold and used at price plus fees; refunded at what "
                "the policy kept. Allocation, yield and forecast "
                "actuals all read the same definition."
            ),
            "revenue method-entry retained_revenue",
        ),
        "checking_split_exactness": (
            "Checking split exactness",
            (
                "Lines take shares half-up and the remainder goes to "
                "the largest share, so lines sum to the total other "
                "operators are paid from, to the cent."
            ),
            "revenue method-entry allocation_split",
        ),
        "checking_elasticity_sign": (
            "Checking elasticity sign",
            (
                "Demand moves against the fare: rises lose volume, "
                "discounts gain it, volume floors at zero. The "
                "verdict compares revenue, not ticket count alone."
            ),
            "revenue method-entry elasticity_verdict",
        ),
        "checking_quota_derivation": (
            "Checking quota derivation",
            (
                "Sold counts live tickets on the entry fare, service "
                "and class. Refunds return seats immediately because "
                "both figures read the same tickets."
            ),
            "revenue method-entry quota_derivation",
        ),
        "checking_accuracy_floor": (
            "Checking the accuracy floor",
            (
                "Accuracy is the whole minus absolute variance share, "
                "floored at zero. A forecast twice actual is not "
                "negative accurate; it is simply wrong."
            ),
            "revenue method-entry forecast_accuracy",
        ),
        "checking_leakage_scaling": (
            "Checking leakage scaling",
            (
                "Retained revenue scaled by invalid over valid "
                "surveyed, accepted surveys only. The estimate is "
                "labelled wherever boards quote it."
            ),
            "revenue method-entry evasion_leakage",
        ),
        "checking_price_bounds": (
            "Checking price bounds",
            (
                "Floor and ceiling are shares of leg price, stated "
                "when they bind. Compounding discounts and "
                "surcharges cannot escape them silently."
            ),
            "revenue method-entry price_bounds",
        ),
        "checking_exposure_definition": (
            "Checking exposure definition",
            (
                "Pending plus invoiced charges; paid and void "
                "excluded. Headroom is limit minus exposure, and "
                "closure refuses while exposure remains."
            ),
            "revenue method-entry corporate_exposure",
        ),
        "checking_tier_arithmetic": (
            "Checking tier arithmetic",
            (
                "Silver five percent, gold ten, points on the tier "
                "price paid. The member quote states every figure "
                "before payment is taken."
            ),
            "revenue method-entry tier_discount",
        ),
        "checking_load_measurement": (
            "Checking load measurement",
            (
                "Sold over capacity in basis points, unjudged when "
                "capacity is unstated. Demand rules never fire on "
                "an invented load."
            ),
            "revenue method-entry load_factor",
        ),
        "checking_notice_measurement": (
            "Checking notice measurement",
            (
                "Travel minus purchase in whole days, advance "
                "windows inclusive. Negative notice refuses "
                "eligibility by name."
            ),
            "revenue method-entry notice_measurement",
        ),
        "checking_threshold_units": (
            "Checking threshold units by kind",
            (
                "Load kinds measure basis points, advance measures "
                "notice hundredths, group measures party hundredths, "
                "calendar kinds carry no threshold."
            ),
            "revenue standards --standard rule_kinds",
        ),
        "checking_rounding_rule": (
            "Checking the rounding rule",
            (
                "Half-up at the cent wherever a share of money is "
                "taken. A rounding rule nobody stated is a dispute "
                "waiting for its first invoice."
            ),
            "revenue method",
        ),
    }
)
