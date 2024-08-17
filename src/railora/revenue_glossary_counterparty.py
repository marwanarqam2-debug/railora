"""Revenue glossary, counterparty shelf: operators and accounts.

Share, delta, preview, frozen line, statement, fitted limit --
words counterparties and account holders read in Railora
figures, pinned to the same arithmetic.
"""

from __future__ import annotations

from railora import reference_table, values

COUNTERPARTY_TERMS: dict[str, values.Report] = reference_table.glossary_table(
    {
        "counterparty": (
            "counterparty",
            (
                "An operator sharing retained revenue or an account owing corporate charges."
            ),
        ),
        "share_delta": (
            "share delta",
            ("Money a share shift moves to or from one operator; deltas sum to zero."),
        ),
        "settlement_preview": (
            "settlement preview",
            (
                "A run's split answered without freezing, visible to every operator paid from it."
            ),
        ),
        "frozen_payment": (
            "frozen payment",
            (
                "A settled line as built, traced to dated settlement and never recomputed."
            ),
        ),
        "retained_base": (
            "retained base",
            ("Money refunds kept plus fees, the base every allocation split divides."),
        ),
        "account_statement": (
            "account statement",
            (
                "Exposure, headroom and ageing against terms for one corporate account on a date."
            ),
        ),
        "fitted_limit_term": (
            "fitted limit",
            (
                "Average daily charging times cover days, beside the limit currently stated."
            ),
        ),
        "invoice_link": (
            "invoice link",
            (
                "A charge riding its account customer's freight invoice; paid follows that invoice."
            ),
        ),
        "published_claim": (
            "published claim",
            (
                "Forecast confidence asserted before the period, "
                "judged afterwards without restating."
            ),
        ),
        "shared_survey": (
            "shared survey",
            (
                "An accepted evasion survey quoted to parties "
                "funding inspection, leakage labelled estimate."
            ),
        ),
        "drift_guard": (
            "drift guard",
            (
                "Tests holding contract, schema file and live snapshot to one shape for consumers."
            ),
        ),
        "scope_of_share": (
            "scope of share",
            (
                "Network-wide or one leg; one live share per "
                "operator and scope keeps settlement clear."
            ),
        ),
    }
)
