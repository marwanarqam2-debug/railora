"""Revenue handbook, training shelf: teaching the revenue desk.

How a new revenue analyst learns the estate: registers first,
then quotes, boards, scenarios, settlement and audit -- each
step with the leaf that shows it and the refusal that guards it.
"""

from __future__ import annotations

import railora.reference_table as reference_table
import railora.values as values

TRAINING_TOPICS: dict[str, values.Report] = reference_table.handbook_table(
    {
        "learning_the_registers": (
            "Learning the revenue registers",
            (
                "Policies, catalogue, rules, quotas, accounts, "
                "operators, agreements, runs, forecasts and surveys: "
                "thirteen registers, each with a lifecycle and a "
                "second person where money promises begin."
            ),
            "revenue snapshot",
        ),
        "learning_to_quote": (
            "Learning to quote a managed fare",
            (
                "Leg price, discount, rules in priority order, "
                "bounds stated. Reproduce a quote by hand before "
                "trusting the ladder that draws its curve."
            ),
            "revenue quote ADV21 ALP CRD --travel 2027-02-01 --purchase 2027-01-01",
        ),
        "learning_the_boards": (
            "Learning to read boards",
            (
                "Partial means work found, named exactly. Read "
                "catalogue, quota, corporate, allocation, forecast "
                "and evasion boards until each prompts its act."
            ),
            "revenue digest --from 2027-01-01 --to 2027-01-31 --on 2027-02-01",
        ),
        "learning_scenarios": (
            "Learning scenario judgement",
            (
                "Elasticity stated, break-even named, spill priced, "
                "deltas summed to zero. Scenarios write nothing; "
                "decisions audit, arguments do not."
            ),
            "revenue scenario-breakeven --price-change-bp 1000",
        ),
        "learning_settlement": (
            "Learning allocation settlement",
            (
                "Preview, build, approve, settle dated, trace "
                "frozen lines. Retained revenue is the base; gross "
                "sales never settle."
            ),
            "revenue allocation-preview --from 2027-01-01 --to 2027-01-31",
        ),
        "learning_corporate_billing": (
            "Learning corporate billing",
            (
                "Charges priced through discount, headroom judged, "
                "invoices linked, paid following invoice. Ageing "
                "and concentration read before statements."
            ),
            "revenue corporate-board --on 2027-02-01",
        ),
        "learning_forecast_honesty": (
            "Learning forecast honesty",
            (
                "Publish basis and confidence before the period; "
                "calibration afterwards separates luck from "
                "optimism without restating claims."
            ),
            "revenue forecast-calibration",
        ),
        "learning_evasion_evidence": (
            "Learning evasion evidence",
            (
                "Surveys accepted before quoted, leakage labelled "
                "estimate, recovery beside it. Inspection plans "
                "price excess above target rate."
            ),
            "revenue inspection-plan --from 2027-01-01 --to 2027-01-31 --target-rate-bp 200",
        ),
        "learning_member_offers": (
            "Learning member offers",
            (
                "Tier discount, loyalty rules, points earned and "
                "expiring: the member's whole position in one "
                "quote, sized to its audience."
            ),
            "revenue member-board --on 2027-02-01",
        ),
        "learning_audit_trails": (
            "Learning to trace audit trails",
            (
                "Every mutation audits in its transaction with "
                "actor and entity key. Trace a figure to its act "
                "before arguing about its size."
            ),
            "revenue audit-trail --limit 20",
        ),
        "learning_method_arithmetic": (
            "Learning the method arithmetic",
            (
                "Basis points, half-up cents, retained definition, "
                "split remainder, accuracy floor: worked examples "
                "recompute live beside each statement."
            ),
            "revenue worked-examples",
        ),
        "learning_refusals": (
            "Learning from refusals",
            (
                "Typed codes name the rule: quota exhausted, shares "
                "incomplete, over limit, ineligible purchase. A "
                "refusal is teaching with its reason attached."
            ),
            "revenue handbook --topic reading_eligibility",
        ),
    }
)
