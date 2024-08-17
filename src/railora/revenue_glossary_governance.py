"""Revenue glossary, governance shelf: control words precisely used.

Activation, segregation, frozen promise, stated claim, dated
settlement and drift guard -- vocabulary for who may decide
what in the managed fare estate.
"""

from __future__ import annotations

from railora import reference_table, values

GOVERNANCE_TERMS: dict[str, values.Report] = reference_table.glossary_table(
    {
        "activation": (
            "activation",
            (
                "A second person making a draft policy, entry or "
                "rule live; audited with both actors."
            ),
        ),
        "frozen_promise": (
            "frozen promise",
            (
                "An active refund ladder never edited under tickets already sold against it."
            ),
        ),
        "stated_claim": (
            "stated claim",
            (
                "Elasticity or confidence asserted by a named "
                "person and judged afterwards as stated."
            ),
        ),
        "dated_settlement": (
            "dated settlement",
            (
                "Closing an approved run on a stated date from frozen lines, traceable to payment."
            ),
        ),
        "credit_governance": (
            "credit governance",
            ("Limits fitted, headroom judged, suspension without touching owed money."),
        ),
        "quota_governance_term": (
            "quota governance",
            ("Caps sized from demand, spill priced, inventory reconciled weekly."),
        ),
        "rule_governance_term": (
            "rule governance",
            (
                "Approved rules only move prices, inside floor and ceiling bounds stated in quotes."
            ),
        ),
        "contract_governance_term": (
            "contract governance",
            (
                "Snapshot shape drift-guarded by test before counterparties receive data."
            ),
        ),
        "survey_governance_term": (
            "survey governance",
            (
                "Only accepted surveys price leakage; estimates labelled wherever quoted."
            ),
        ),
        "channel_coverage": (
            "channel coverage",
            (
                "Every sales channel carrying live entries or named uncovered on its board."
            ),
        ),
        "offer_sizing": (
            "offer sizing",
            (
                "Loyalty rules matched to rewarded audience, points liability carried openly."
            ),
        ),
        "control_evidence": (
            "control evidence",
            (
                "Audit actions showing creator and approver, so segregation is proven, not asserted."
            ),
        ),
    }
)
