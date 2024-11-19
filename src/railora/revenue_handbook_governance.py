"""Revenue handbook, governance shelf: who may decide what.

Second-person activation, segregation of duties, frozen
promises, stated elasticity, published confidence and dated
settlement: the controls that keep managed pricing a governed
estate rather than a collection of individual judgements.
"""

from __future__ import annotations

import railora.reference_table as reference_table
import railora.values as values

GOVERNANCE_TOPICS: dict[str, values.Report] = reference_table.handbook_table(
    {
        "second_person_activation": (
            "Second-person activation",
            (
                "Policies, entries and rules activate by someone "
                "other than their creator. The audit trail shows "
                "both actors; segregation is evidence."
            ),
            "revenue audit-trail --limit 20",
        ),
        "frozen_promises": (
            "Frozen promises to passengers",
            (
                "Active refund ladders never edit under sold "
                "tickets. A different promise is a new policy, "
                "activated openly, sold from its own date."
            ),
            "revenue policies --status active",
        ),
        "stated_elasticity_governance": (
            "Stated elasticity governance",
            (
                "Fare changes argue at elasticity somebody stated "
                "and owns. Break-even bounds how wrong the claim "
                "may be before the change costs."
            ),
            "revenue scenario-breakeven --price-change-bp 1000",
        ),
        "published_confidence": (
            "Published forecast confidence",
            (
                "Confidence claims publish before periods and "
                "judge afterwards without restating. Calibration "
                "separates luck from systematic optimism."
            ),
            "revenue forecast-calibration",
        ),
        "dated_settlement_control": (
            "Dated settlement control",
            (
                "Runs approve by second person and settle dated "
                "from frozen lines. Payment traces to acts, "
                "actors and figures that never recompute."
            ),
            "revenue runs --status settled",
        ),
        "credit_limit_governance": (
            "Credit limit governance",
            (
                "Limits fitted from history, headroom judged "
                "before charges, suspension without touching "
                "owed money. Concentration named monthly."
            ),
            "revenue concentration-board",
        ),
        "quota_governance": (
            "Quota governance",
            (
                "Caps sized from demand at target utilisation, "
                "spill priced before raising, reconciliation "
                "with inventory weekly."
            ),
            "revenue quota-board --on 2027-02-01",
        ),
        "rule_governance": (
            "Pricing rule governance",
            (
                "Kinds, thresholds in their own units, priority "
                "order, floor and ceiling bounds. No price moves "
                "except by an approved rule."
            ),
            "revenue rule-board",
        ),
        "contract_governance": (
            "Snapshot contract governance",
            (
                "Contract, schema and live snapshot drift-guarded "
                "by test. Handovers check before sending; "
                "consumers validate their side."
            ),
            "revenue contract-check",
        ),
        "survey_governance": (
            "Evasion survey governance",
            (
                "Recorded, accepted, voided: only accepted "
                "surveys price leakage. Estimates labelled "
                "wherever boards quote them."
            ),
            "revenue surveys --status accepted",
        ),
        "channel_governance": (
            "Channel governance",
            (
                "Every channel covered by live entries or named "
                "uncovered. Discount depth by channel read "
                "against yield in the same period."
            ),
            "revenue channel-board --on 2027-02-01",
        ),
        "member_offer_governance": (
            "Member offer governance",
            (
                "Tier discounts stated, loyalty rules sized to "
                "rewarded audience, points liability carried "
                "openly until travel is taken."
            ),
            "revenue member-board --on 2027-02-01",
        ),
    }
)
