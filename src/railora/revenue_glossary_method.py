"""Revenue glossary, method shelf: arithmetic words precisely used.

Basis point, half-up, remainder, floor and ceiling, variance
and calibration -- the small vocabulary every revenue figure
depends on, pinned to the method table's statements.
"""

from __future__ import annotations

from railora import reference_table, values

METHOD_TERMS: dict[str, values.Report] = reference_table.glossary_table(
    {
        "half_up_rounding": (
            "half-up rounding",
            (
                "Shares of money round half a cent upward, stated wherever basis points meet cents."
            ),
        ),
        "rounding_remainder": (
            "rounding remainder",
            (
                "Cents left after split lines take shares half-up; "
                "given to the largest share so lines sum exactly."
            ),
        ),
        "variance_share": (
            "variance share",
            (
                "Absolute forecast variance over expectation in "
                "basis points; accuracy is the whole minus it."
            ),
        ),
        "accuracy_floor": (
            "accuracy floor",
            (
                "Accuracy never below zero, however far actuals land from the published expectation."
            ),
        ),
        "volume_floor": (
            "volume floor",
            (
                "Elasticity volume never below zero tickets; a railway cannot sell negative travel."
            ),
        ),
        "threshold_units": (
            "threshold units",
            (
                "What a rule threshold measures by kind: load, "
                "notice hundredths, party hundredths, or nothing."
            ),
        ),
        "inclusive_window": (
            "inclusive window",
            (
                "Validity and advance windows include both ends; the last day sells like the first."
            ),
        ),
        "unjudged_load": (
            "unjudged load",
            (
                "Load answered as absent when capacity is unstated, "
                "never invented as zero for rules to fire on."
            ),
        ),
        "exact_cents": (
            "exact cents",
            (
                "Integer USD cents throughout; money parsing is "
                "exact and refusals name unusable amounts."
            ),
        ),
        "whole_basis_points": (
            "whole basis points",
            (
                "Integer shares only: 10000 is the whole, and "
                "settlement shares must sum to it exactly."
            ),
        ),
        "signed_adjustment": (
            "signed adjustment",
            (
                "Pricing adjustments carry sign: surcharges "
                "positive, discounts negative, zero refused."
            ),
        ),
        "compounding_rules": (
            "compounding rules",
            (
                "Rules apply in priority order to the running price, each step stated in the quote."
            ),
        ),
        "derived_figure": (
            "derived figure",
            (
                "A number read live from registers -- sold, "
                "exposure, load -- never counted into a column."
            ),
        ),
        "stated_figure": (
            "stated figure",
            (
                "A number a person asserted -- elasticity, "
                "confidence, forecast demand -- labelled as stated."
            ),
        ),
    }
)
