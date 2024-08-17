"""Revenue glossary, review shelf: quarterly review vocabulary.

Yield, catalogue health, rule spread, credit, settlement,
recovery, member value and mix -- terms for reading the whole
managed estate together once a quarter.
"""

from __future__ import annotations

from railora import reference_table, values

REVIEW_TERMS: dict[str, values.Report] = reference_table.glossary_table(
    {
        "quarterly_yield": (
            "quarterly yield",
            (
                "Retained revenue per ticket and per available "
                "seat across a quarter, beside ticket counts."
            ),
        ),
        "catalogue_health": (
            "catalogue health",
            (
                "Live coverage by channel with expiring offers "
                "and unmanaged entries named for remedy."
            ),
        ),
        "rule_spread": (
            "rule spread",
            (
                "Deepest discount to steepest surcharge across the live pricing rule set as a whole."
            ),
        ),
        "credit_review_term": (
            "credit review",
            (
                "Exposure, ageing and concentration judged "
                "against limits fitted from charging history."
            ),
        ),
        "settlement_review_term": (
            "settlement review",
            (
                "Runs settled dated through a quarter, traced to frozen lines per operator."
            ),
        ),
        "recovery_review_term": (
            "recovery review",
            (
                "Survey leakage beside penalty recovery, inspection planned to a target rate."
            ),
        ),
        "member_value_term": (
            "member value",
            (
                "Tier standing, points liability and loyalty rules sized to rewarded travellers."
            ),
        ),
        "mix_shift": (
            "mix shift",
            (
                "Revenue shares moving between streams, named when penalties replace fare income."
            ),
        ),
    }
)
