"""Revenue glossary, training shelf: words a new analyst learns first.

Register, lifecycle, quote step, board, scenario, settlement,
calibration and audit trail -- the desk's vocabulary in the
order it is taught.
"""

from __future__ import annotations

from railora import reference_table, values

TRAINING_TERMS: dict[str, values.Report] = reference_table.glossary_table(
    {
        "register": (
            "register",
            (
                "One revenue table with a lifecycle: policies, "
                "catalogue, rules, quotas, accounts and more."
            ),
        ),
        "lifecycle": (
            "lifecycle",
            (
                "Draft to active to retired, or the register's own "
                "states, transitions guarded and audited."
            ),
        ),
        "quote_step": (
            "quote step",
            (
                "One stated price movement: discount, rule fired, "
                "bound applied, running price after each."
            ),
        ),
        "board_reading": (
            "board reading",
            (
                "Judging a board's partial answer as its work list, each item naming its act."
            ),
        ),
        "scenario_judgement": (
            "scenario judgement",
            (
                "Stated change priced against live registers, writing nothing, verdict named."
            ),
        ),
        "settlement_craft": (
            "settlement craft",
            ("Preview, build, approve, settle dated, trace frozen lines to payment."),
        ),
        "billing_craft": (
            "billing craft",
            (
                "Charges, headroom, invoice links and ageing read before statements go out."
            ),
        ),
        "forecast_honesty": (
            "forecast honesty",
            (
                "Confidence claimed before the period and judged afterwards without restating."
            ),
        ),
        "evasion_evidence": (
            "evasion evidence",
            (
                "Accepted surveys pricing leakage as estimate, recovery beside it always."
            ),
        ),
        "member_offer": (
            "member offer",
            (
                "Tier discount and loyalty rules sized to the rewarded audience that exists."
            ),
        ),
        "traceability": (
            "traceability",
            (
                "Every figure joins to an audited act with actor and entity key in one transaction."
            ),
        ),
        "method_arithmetic": (
            "method arithmetic",
            (
                "Basis points, half-up cents and retained definition, worked examples live."
            ),
        ),
    }
)
